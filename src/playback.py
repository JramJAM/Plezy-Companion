# SPDX-FileCopyrightText: 2026 JramJAM
# SPDX-License-Identifier: GPL-3.0-or-later

"""Playback observations and saved choices shared by the desktop interfaces."""
from concurrent.futures import ThreadPoolExecutor
import time

from desktop import KeyboardShortcut
from live import LivePlayer
from presets import FAVORITE_COUNT, preset_row


COMPARISON_HOTKEY = FAVORITE_COUNT + 1
LAUNCH_OPTIONS = {
    "auto_launch": "Launch Plezy when JAM Plezy Companion opens",
    "open_switcher": "Open floating switcher when Plezy opens",
    "minimize_editor": "Minimize JAM Plezy Companion when Plezy opens",
    "start_screenshot_watching": "Start screenshot watching when Plezy launches",
}


class PlaybackController:
    def init_player(self):
        self.find_plezy = self.store.is_running
        self.player = LivePlayer(self.store.preferences)
        self.pool = ThreadPoolExecutor(max_workers=1)
        self.live_task = None
        self.requested_preset = self.playback_preset = None
        self.video_title = self.playback_shader = None
        self.shader_readout = (self.player.shaders.status, None)
        self.shader_rate = None
        self.live_status = ("off", ())
        self.live_query = None
        self.live_started = self.video_sample = 0
        self.playing_locator = self.playing_show = self.pending_show_choice = None
        self.playing_video = self.temporary_subtitles = None
        self.preset_context = None
        self.pids = self.find_plezy()
        self.shortcut_video_active = False
        self.observed_pids = set()
        self.launch_windows_pending = False
        self.restart_deadline = None

    def stop_player(self):
        self.player.cancelled = True
        self.pool.submit(self.player.disconnect)
        self.pool.shutdown(wait=False)

    def check_player(self, launch):
        try:
            previous_pids = self.observed_pids
            self.pids = self.find_plezy()
            if previous_pids != self.pids:
                self.playback_preset = self.video_title = self.playback_shader = None
                self.shortcut_video_active = False
                self.sync_shortcuts()
            if not self.pids and previous_pids and not self.store.pending:
                self.store.reload()
            self.observed_pids = self.pids
            if previous_pids and self.pids.isdisjoint(previous_pids):
                self.organizer.player_closed()
            if self.pids and self.pids.isdisjoint(previous_pids):
                self.organizer.player_started()
            if not self.pids:
                self.launch_windows_pending = False
            elif self.pids.isdisjoint(previous_pids) or self.launch_windows_pending:
                self.apply_launch_options()
            saved = self.flush()
            if self.document != (self.store.pending["after"] if self.store.pending else self.store.disk):
                if self.dirty():
                    self.error = "Plezy changed its MPV settings. Reload before saving."
                else:
                    self.document = self.store.current
                    self.show(self.active_index())
            elif saved:
                self.draw_list()
            if self.restart_deadline is not None:
                if not self.pids:
                    self.restart_deadline = None
                    if not self.store.pending:
                        self.pids = {launch(self.executable)}
                elif time.monotonic() >= self.restart_deadline:
                    self.restart_deadline = None
                    self.error = "Plezy stayed open. Exit it to save changes, then open it again."
            self.poll_live()
        except (OSError, ValueError) as error:
            self.error = str(error)

    def active_name(self, row):
        if isinstance(row, int):
            return self.document["presets"][row]["name"]
        return "Custom configuration" if self.player.strip(self.document["active"]).strip() else "Plezy defaults"

    @property
    def comparison_shortcut(self):
        return KeyboardShortcut.from_saved(self.store.comparison_key)

    def comparison_target(self, active):
        a, b = self.comparison_rows.get("A"), self.comparison_rows.get("B")
        if a is None or b is None or a == b:
            return None
        return "B" if active == a else "A"

    def toggle_comparison(self):
        target = self.comparison_target(self.active_index())
        if target:
            self.use_saved_preset(self.comparison_rows[target])

    def use_favorite(self, slot):
        row = self.favorite_rows.get(slot)
        if row is not None:
            self.use_saved_preset(row)

    def subtitle_scope(self):
        override = self.store.global_subtitles
        if override.get("enabled"):
            return "Global", None, override["settings"]
        if self.pids and self.player.enabled(self.document["active"]):
            if self.playing_show:
                return "This show", self.playing_show, self.store.subtitles.get(self.playing_show[0])
            video = self.playing_video
            if video and video.key:
                return "This video", video, self.store.video_subtitles.get(video.key)
            if video:
                temporary = self.temporary_subtitles
                saved = temporary[1] if temporary and temporary[0] == video else None
                return "This playback", video, saved
        return None, None, None

    def save_subtitles(self, reset=False):
        context = self.subtitle_scope()
        scope, source, _ = context
        locator = self.playing_locator
        expected = locator if scope == "This show" else source
        settings = self.subtitle_controls()

        def save(current):
            try:
                if scope == "Global":
                    self.store.configure_global_subtitles(True, settings)
                elif not current or context != self.subtitle_scope() or current != expected:
                    self.error = "Playback changed. Check the current video and apply subtitles again."
                    self.update_status()
                    return
                elif scope == "This show":
                    self.store.save_subtitles(source[0], None if reset else settings)
                elif scope == "This video":
                    self.store.save_video_subtitles(source.key, None if reset else settings)
                else:
                    self.temporary_subtitles = None if reset else (source, settings)
            except OSError as error:
                self.subtitle_save_error(error)
                return
            self.error = ""
            self.poll_live()
            self.refresh_subtitles()

        if scope == "Global":
            save(None)
        elif scope == "This show":
            self.check_playback("subtitles", self.player.current_locator, save)
        elif scope:
            self.check_playback("subtitles", self.player.current_playback, save)

    def poll_live(self):
        override = self.store.global_subtitles
        global_settings = override.get("settings") if override.get("enabled") else None
        query = (frozenset(self.pids), self.store.disk["active"], self.document["active"], self.store.subtitles,
                 global_settings, self.store.video_subtitles, self.temporary_subtitles, self.store.auto_shaders)
        if query != self.live_query:
            self.live_status = ("applying", ())
            self.playback_shader = None
        if self.live_task is not None and self.live_task.done():
            task, self.live_task = self.live_task, None
            if query == self.live_query:
                try:
                    self.live_status, locator, show, active, video = task.result()
                except Exception:
                    self.live_status, locator, show, active, video = ("waiting", ()), None, None, False, None
                    self.error = "Playback could not be checked. Reload to retry."
                # Only a completed poll for this request can confirm the preset.
                # Keep it separate from the selection while a new one is applying.
                self.playback_preset = self.requested_preset if active and self.live_status[0] == "live" else None
                shaders = self.player.shaders
                self.playback_shader = shaders.confirmed_name if active else None
                self.shader_readout = (shaders.status, shaders.band)
                self.shader_rate = shaders.rate
                self.video_title = self.player.media_title if active else None
                self.video_sample = self.live_started if active else 0
                if video != self.playing_video:
                    self.temporary_subtitles = None
                    self.playing_video = video
                if active != self.shortcut_video_active:
                    self.shortcut_video_active = active
                    self.sync_shortcuts()
                self.observe_show(locator if active else None, show if active else None)
        if self.live_task is None:
            self.live_query = (query[0], query[1], self.document["active"], self.store.subtitles,
                               global_settings, self.store.video_subtitles, self.temporary_subtitles, self.store.auto_shaders)
            self.requested_preset = self.active_name(self.active_index())
            self.live_started = time.time_ns()
            self.live_task = self.pool.submit(self.player.poll, *self.live_query)

    def observe_show(self, locator, show):
        self.playing_locator, self.playing_show = locator, show
        if show:
            self.store.remember_titles({show[0]: show[1]})
        if self.store.preset_override or "preset" in self.checks:
            return
        presets = self.document["presets"]
        if self.pending_show_choice:
            source, reference = self.pending_show_choice
            if source == locator and not show:
                return
            self.pending_show_choice = None
            if source == locator and show and (row := preset_row(presets, reference)) is not None:
                self.store.stage(self.document, self.document, self.store.selected_name,
                                 show_choice=(show[0], row))
                return
        # With live switching disabled the running player cannot report its show.
        if self.pids and self.live_status[0] == "off":
            return
        active = self.shortcut_video_active
        row = self.store.show_row(show[0], presets) if show else None
        if row is None:
            row = self.store.default_row(presets)
        context = (active, locator, show, row)
        changed = self.preset_context != context
        self.preset_context = context
        if row is not None and (changed or not active) and row != self.active_index():
            self.use_saved_preset(row, automatic=True)
            if active:
                self.live_status = ("applying", ())
