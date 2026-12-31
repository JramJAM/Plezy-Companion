# SPDX-FileCopyrightText: 2026 JramJAM
# SPDX-License-Identifier: GPL-3.0-or-later

"""GTK event sources for playback, explicit desktop commands and focused keys."""
import time

import gi
gi.require_version("Gtk", "3.0")
from gi.repository import GLib, Gtk

from linux_desktop import MOD_CONTROL, MOD_SHIFT, KeyboardShortcut, favorite_key, receive_shortcut
from linux_player import launch, request_close
from playback import COMPARISON_HOTKEY, PlaybackController
from wayland_switcher import FloatingSwitcher, key_from_event, record_key, shortcut_dialog


class PlaybackMixin(PlaybackController):
    def init_playback(self):
        self.init_player()
        self.switcher = None
        self.shortcuts = {}
        self.unavailable_shortcuts = set()
        self.tick_job = self.socket_job = None
        self.native_dialog = None

    def run_native_dialog(self, dialog):
        # A portal can present the chooser in another process. It won't
        # necessarily appear in Gtk.Window.list_toplevels() or own a GTK grab.
        previous, self.native_dialog = self.native_dialog, dialog
        try:
            return dialog.run()
        finally:
            self.native_dialog = previous

    def dialog_active(self):
        # A nested Gtk.Dialog.run() continues dispatching GLib sources.
        return self.native_dialog is not None or Gtk.grab_get_current() is not None or any(
            window.get_modal() and window.get_visible() for window in Gtk.Window.list_toplevels())

    def start_playback(self):
        self.window.connect("key-press-event", self.focused_shortcut)
        if self.server is not None:
            self.socket_job = GLib.io_add_watch(self.server.fileno(), GLib.PRIORITY_DEFAULT,
                                                GLib.IO_IN, self.desktop_command)
        if not self.fixture and self.store.launch_options.get("auto_launch"):
            self.open_plezy(automatic=True)
        self.tick()

    def stop_playback(self):
        for job in (self.tick_job, self.socket_job):
            if job is not None:
                GLib.source_remove(job)
        if self.switcher:
            self.switcher.window.destroy()
        self.stop_player()

    def subtitle_save_error(self, error):
        self.error_dialog(str(error))

    @property
    def favorite_rows(self):
        return self.store.favorite_rows(self.document["presets"])

    @property
    def comparison_rows(self):
        return self.store.comparison_rows(self.document["presets"])

    def set_comparison_preset(self, side, row):
        presets = self.document["presets"]
        try:
            self.store.set_comparison_preset(side, presets[row] if 0 <= row < len(presets) else None)
        except OSError as error:
            self.error_dialog(str(error))
        self.refresh()

    def open_switcher(self):
        if not self.switcher:
            self.switcher = FloatingSwitcher(self)
        self.refresh_switcher()
        self.switcher.window.present()

    def refresh_switcher(self):
        self.sync_shortcuts()
        if self.switcher:
            self.switcher.refresh()

    def open_shortcuts(self):
        shortcut_dialog(self)

    def open_comparison_key(self, parent=None):
        record_key(self, parent or self.window)

    def sync_shortcuts(self):
        requested = {}
        self.unavailable_shortcuts = set()
        if not self.fixture and self.shortcut_video_active and self.pids:
            if self.store.shortcuts_enabled:
                for slot in self.favorite_rows:
                    requested[KeyboardShortcut(favorite_key(slot), MOD_CONTROL | MOD_SHIFT)] = slot
            key = self.comparison_shortcut
            if key and self.comparison_target(None):
                if key in requested:
                    self.unavailable_shortcuts.add(COMPARISON_HOTKEY)
                else:
                    requested[key] = COMPARISON_HOTKEY
        self.shortcuts = requested

    def focused_shortcut(self, _window, event):
        slot = self.shortcuts.get(key_from_event(event))
        if slot and not self.dialog_active():
            self.dispatch_shortcut(slot)
            return True
        return False

    def desktop_command(self, _fd, _condition):
        slot = receive_shortcut(self.server)
        if slot in self.shortcuts.values() and not self.dialog_active():
            self.dispatch_shortcut(slot)
        return GLib.SOURCE_CONTINUE

    def dispatch_shortcut(self, slot):
        # Desktop commands have no access to the player's window. Recheck the
        # process and video on a dedicated IPC connection before every change.
        try:
            pids = self.find_plezy()
        except OSError:
            pids = set()
        if pids != self.pids or not pids:
            self.shortcut_video_active = False
            self.sync_shortcuts()
            return
        requested = self.shortcuts

        def apply(active):
            if not active:
                self.shortcut_video_active = False
                self.sync_shortcuts()
            elif self.shortcuts == requested and not self.dialog_active():
                if slot == COMPARISON_HOTKEY:
                    self.toggle_comparison()
                else:
                    self.use_favorite(slot)

        self.check_playback("shortcut", self.player.confirm_video, apply)

    def open_plezy(self, *, automatic=False):
        if self.fixture or self.restart_deadline is not None:
            return
        try:
            self.pids = self.find_plezy()
            if automatic and self.pids:
                return
            if not self.executable.is_file():
                raise OSError("Install Plezy or set JAM_PLEZY_EXECUTABLE to its launcher.")
            if self.pids:
                targets = frozenset(self.pids)
                if self.confirm("Restart Plezy? After confirming, close Plezy yourself within one minute. "
                                "Companion will save queued changes and reopen Plezy."):
                    if targets != self.find_plezy() or self.restart_deadline is not None:
                        raise OSError("The player changed. Check playback and try again.")
                    request_close(targets)
                    self.restart_deadline = time.monotonic() + 60
                return
            self.flush()
            if self.store.pending:
                raise OSError(self.error or "Queued changes could not be saved.")
            self.pids = {launch(self.executable)}
        except (OSError, ValueError) as error:
            self.error_dialog(str(error))
        finally:
            self.refresh()

    def apply_launch_options(self):
        self.launch_windows_pending = self.dialog_active()
        if self.launch_windows_pending:
            return
        options = self.store.launch_options
        if options.get("open_switcher"):
            self.open_switcher()
        if options.get("minimize_editor"):
            self.window.iconify()

    def tick(self):
        self.tick_job = None
        try:
            self.check_player(launch)
        finally:
            if not self.closing:
                self.tick_job = GLib.timeout_add(250 if self.pids else 750, self.tick)
        self.refresh()
        return GLib.SOURCE_REMOVE

    def playback_summary(self):
        enabled = self.player.enabled(self.document["active"])
        configured = self.player.enabled(self.store.disk["active"])
        state, failures = self.live_status
        if self.error:
            return self.error
        if self.restart_deadline is not None:
            return "Close Plezy now to complete the restart"
        if enabled != configured:
            return "Restart Plezy to apply the live switching change"
        if not self.pids:
            return "Plezy is closed"
        if not configured:
            status = "Live switching is off"
        elif state == "partial":
            status = "Could not apply " + ", ".join(failures)
        elif state == "applying":
            status = "Applying selected preset…"
        elif state == "live" and self.playing_video:
            status = self.playback_preset or "Playing"
        else:
            status = "Waiting for Plezy playback"
        title = self.playing_show[1] if self.playing_show else self.video_title
        shader = self.playback_shader if self.store.auto_shaders["enabled"] else None
        pending = "Queued until Plezy closes" if self.store.pending else None
        return "  ·  ".join(filter(None, (title, status, shader, pending)))
