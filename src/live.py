# SPDX-FileCopyrightText: 2026 JramJAM
# SPDX-License-Identifier: GPL-3.0-or-later

"""Apply presets to Plezy's embedded MPV player over local IPC."""

from contextlib import closing
import hashlib
import sqlite3
import sys
from typing import NamedTuple

from auto_shaders import AutoShaders, OPTION
from presets import option_lines
from shows import ShowDetector, media_locator, resolve_capture, video_key
if sys.platform == "win32":
    from windows import MpvError, Pipe
else:
    from linux_player import MpvError, Pipe, check_socket_directory, socket_name


IPC_OPTION = "input-ipc-server"
MANAGED_OPTIONS = {IPC_OPTION, "input-ipc-client"}
PLEZY_PROPERTIES = {"hdr-enabled", "hdr-tone-mapping"}
if sys.platform.startswith("linux"):
    # Plezy owns the embedded video plane and keeps a separate HDR cache.
    PLEZY_PROPERTIES.update({"vo", "gpu-context", "gpu-api", "target-trc", "target-prim",
                             "target-peak", "tone-mapping"})
# These options have Plezy-controlled defaults. Without a captured value,
# resetting them to libmpv defaults could override Plezy's own settings.
PLEZY_DEFAULTS = {
    "aid", "audio-delay", "audio-device", "audio-exclusive", "audio-spdif",
    "deinterlace", "gpu-api", "hdr-compute-peak", "http-header-fields", "hwdec",
    "input-media-keys", "msg-level", "mute", "pause", "secondary-sid", "sid",
    "speed", "start", "sub-ass", "sub-back-color", "sub-bold", "sub-border-color",
    "sub-border-size", "sub-border-style", "sub-color", "sub-delay", "sub-font",
    "sub-font-size", "sub-italic", "sub-use-margins", "target-colorspace-hint",
    "target-contrast", "tone-mapping", "vf", "vo", "volume", "volume-max", "wid",
}
CORE_STATE = "user-data/conf-edit"
SUBTITLE_OPTIONS = ("sub-pos", "sub-scale", "sub-ass-override")
BITMAP_CODECS = {"hdmv_pgs_subtitle", "dvd_subtitle", "dvb_subtitle", "xsub"}


class Playback(NamedTuple):
    key: str | None
    token: str


def playback_source(pipe, session=0):
    """Separate the durable video key from the current playlist entry."""
    try:
        raw = pipe.command("get_property", "path")
    except MpvError:
        raw = None
    entry = None
    try:
        index = pipe.command("get_property", "playlist-playing-pos")
        if type(index) is int and index >= 0:
            entry = pipe.command("get_property", f"playlist/{index}/id")
    except MpvError:
        pass
    source = repr((session, pipe.pid.value, entry, raw)).encode("utf-8", "replace")
    return media_locator(raw), Playback(video_key(raw), hashlib.sha256(source).hexdigest())


def live_options(text):
    options = {}
    for key, value in option_lines(text).items():
        if key not in MANAGED_OPTIONS:
            options["screenshot-directory" if key == "screenshot-dir" else key] = value
    return options


class LivePlayer:
    def __init__(self, preferences):
        if sys.platform == "win32":
            suffix = hashlib.sha256(str(preferences).lower().encode("utf-8")).hexdigest()[:24]
            self.name = "\\\\.\\pipe\\PlezyPresetEditor-" + suffix
        else:
            self.name = socket_name(preferences)
        self.line = IPC_OPTION + "=" + self.name
        self.pipe = None
        self.applied = {}
        self.baseline = {}
        self.last_request = None
        self.last_result = None
        self.cancelled = False
        self.detector = ShowDetector(preferences)
        self.session = 0
        self.file_started = False
        self.playback = None
        self.change_playback(None)
        self.reapply = set()

    def poll(self, pids, startup, desired, subtitles=None, global_settings=None, videos=None, temporary=None,
             shaders=None):
        status = self.update(pids, startup, desired, subtitles or {}, global_settings, videos or {}, temporary, shaders)
        active = status[0] in ("live", "partial") and self.playback is not None
        return status, self.detector.locator, self.detector.show, active, self.playback if active else None

    @staticmethod
    def has_video(pipe):
        try:
            return (not pipe.command("get_property", "idle-active")
                    and not pipe.command("get_property", "eof-reached")
                    and bool(pipe.command("get_property", "video-params/w")))
        except (OSError, ValueError):
            return False

    def confirm_video(self, pids):
        try:
            pipe = Pipe(self.name, pids)
            try:
                return self.has_video(pipe)
            finally:
                pipe.close()
        except (OSError, ValueError):
            return False

    def current_locator(self, pids):
        # Recheck at the instant of a manual selection, even between polling ticks.
        try:
            pipe = Pipe(self.name, pids)
            try:
                if not pipe.command("get_property", "idle-active"):
                    return media_locator(pipe.command("get_property", "path"))
            finally:
                pipe.close()
        except (OSError, ValueError):
            pass
        return None

    def current_playback(self, pids):
        session = self.session
        try:
            pipe = Pipe(self.name, pids)
            try:
                if self.has_video(pipe):
                    return playback_source(pipe, session)[1]
            finally:
                pipe.close()
        except (OSError, ValueError):
            pass
        return None

    def capture_context(self, pids):
        """Check a dedicated IPC connection on both sides of a fresh cache lookup."""
        if self.cancelled or not pids:
            return None
        session = self.session
        try:
            with closing(Pipe(self.name, pids)) as pipe:
                if not self.has_video(pipe):
                    return None
                locator, playback = playback_source(pipe, session)
                if not locator or not playback.key:
                    return None
                show = resolve_capture(self.detector.database, locator)
                if (show and self.has_video(pipe) and playback_source(pipe, session)[1] == playback
                        and self.session == session and not self.cancelled):
                    return playback, *show
        except (OSError, ValueError, TypeError, AttributeError, sqlite3.Error):
            pass
        return None

    def enabled(self, text):
        return option_lines(text).get(IPC_OPTION) == self.name

    def strip(self, text):
        # The editor inserts exactly one final line with one leading separator.
        if text == self.line:
            return ""
        if text.endswith("\n" + self.line):
            return text[:-len(self.line) - 1]
        return "".join(line for line in text.splitlines(keepends=True) if not self.enabled(line))

    def decorate(self, text, enabled):
        text = self.strip(text)
        if not enabled:
            return text
        if IPC_OPTION in option_lines(text):
            raise ValueError("This configuration already defines input-ipc-server. Remove that line to use Live playback.")
        if sys.platform.startswith("linux"):
            check_socket_directory(self.name)
        return (text + "\n" if text else "") + self.line

    def disconnect(self):
        if self.pipe is not None:
            try:
                self.shaders.restore(self)
            except (OSError, ValueError):
                pass
            try:
                if self.local_original and self.same_playback() and not self.local_options_expired():
                    self.set_subtitles({})
            except (OSError, ValueError):
                pass
            self.pipe.close()
        self.pipe = None
        self.change_playback(None)
        self.reapply.clear()
        self.detector.detect(None)
        self.last_request = None

    def change_playback(self, playback):
        # MPV restores file-local options itself at unload. Never carry the
        # previous file's captured values into a different stream.
        if self.playback and not playback:
            self.session += 1
        self.playback = playback
        self.shaders = AutoShaders()
        self.media_title = None
        self.local_original = {}
        self.local_values = {}
        self.local_failures = ()

    def playback_event(self, event):
        # A seamless replay can reuse both the path and playlist entry ID.
        if event.get("event") == "start-file":
            self.file_started = True

    def same_playback(self):
        return self.has_video(self.pipe) and playback_source(self.pipe, self.session)[1] == self.playback

    def local_options_expired(self):
        # Replaying an anonymous playlist entry can reuse both its path and
        # its ID. MPV clears local flags on unload, even on a seamless loop.
        if not self.local_original:
            return False
        key = next(iter(self.local_original))
        try:
            return self.pipe.command("get_property", f"option-info/{key}/set-locally") is False
        except MpvError:
            return False

    def subtitle_settings(self, show, subtitles, global_settings, videos, temporary):
        if not self.playback:
            return None
        if global_settings:
            return global_settings
        if show:
            return (subtitles or {}).get(show[0])
        if self.playback.key:
            return (videos or {}).get(self.playback.key)
        if temporary and temporary[0] == self.playback:
            return temporary[1]
        return None

    def update(self, pids, startup, desired, subtitles=None, global_settings=None, videos=None, temporary=None,
               shaders=None):
        if self.cancelled or not pids or not self.enabled(startup) or not self.enabled(desired):
            self.disconnect()
            return "off", ()
        if self.pipe is not None:
            try:
                self.pipe.available()
                if self.pipe.pid.value not in pids:
                    self.disconnect()
            except OSError:
                self.disconnect()
        try:
            if self.pipe is None:
                self.pipe = Pipe(self.name, pids)
            watching = shaders and shaders["enabled"]
            if watching:
                self.pipe.on_event = self.playback_event
            # Plezy applies its startup config before opening media.
            if self.pipe.command("get_property", "idle-active"):
                self.detector.detect(None)
                self.change_playback(None)
                return "waiting", ()
            if self.last_request is None:
                self.read_core_state(startup)
            target = live_options(desired)
            locator, playback = playback_source(self.pipe, self.session) if self.has_video(self.pipe) else (None, None)
            if self.file_started:
                self.file_started = False
                if watching:
                    self.shaders = AutoShaders()
            if playback and playback == self.playback and self.local_options_expired():
                self.change_playback(None)
                locator, playback = playback_source(self.pipe, self.session)
            if playback != self.playback:
                self.change_playback(playback)
                if self.reapply:
                    self.last_request = None
            show = self.detector.detect(locator)
            if playback and not show and self.media_title is None:
                # MPV can fall back to a URL or path. Never display those as titles.
                self.media_title = ""
                try:
                    title = self.pipe.command("get_property", "media-title")
                    if isinstance(title, str) and not any(char in title for char in "/\\?#"):
                        self.media_title = " ".join(title.split())
                except MpvError:
                    pass
            settings = self.subtitle_settings(show, subtitles, global_settings, videos, temporary)
            if target != self.last_request:
                if self.local_original:
                    if not self.same_playback():
                        return "waiting", ()
                    self.set_subtitles({})
                    if self.local_failures:
                        return "partial", self.local_failures
                if self.shaders.applied is not None and self.applied.get(OPTION) != target.get(OPTION):
                    # A manual Conf Control change must capture the original
                    # preset baseline, never the temporary automatic shader.
                    self.shaders.restore(self)
                    self.shaders.status = "Shader changed in Conf Control."
                self.last_result = self.apply(target)
                self.last_request = target
            values = self.subtitle_values(settings)
            if values != self.local_values or self.local_failures:
                # A cache lookup can outlast a video. Recheck before writing.
                if not self.same_playback():
                    return "waiting", ()
                self.set_subtitles(values)
            if playback and not self.cancelled and (watching or self.shaders.applied is not None):
                self.shaders.update(self, shaders)
            if not watching and self.shaders.applied is None and getattr(self.pipe, "on_event", None):
                self.shaders = AutoShaders()
                self.pipe.on_event = None
            if self.local_failures:
                return "partial", self.last_result[1] + self.local_failures
            return self.last_result
        except MpvError:
            self.detector.detect(None)
            return "waiting", ()
        except (OSError, ValueError):
            self.disconnect()
            return "waiting", ()

    def subtitle_values(self, settings):
        if not settings:
            return {}
        scale = settings["size"] / 100
        position = {"bottom": 100, "center": 55, "top": 4}[settings["position"]]
        if settings["position"] == "top":
            try:
                # MPV translates an authored bitmap instead of laying out
                # text. Leave room for two lines and for growth around its center.
                if self.pipe.command("get_property", "current-tracks/sub/codec") in BITMAP_CODECS:
                    position = 30 + max(0, scale - 1) * 5
            except MpvError:
                pass  # No track selected yet. Recheck on the next poll.
        return {"sub-pos": position, "sub-scale": scale, "sub-ass-override": "scale"}

    def set_subtitles(self, values):
        # Keep the overlay out of the core's preset history. This also lets
        # MPV undo it at file end if Companion is no longer connected.
        failures = []
        paused_at = self.paused_cue()
        for key in SUBTITLE_OPTIONS:
            try:
                if values:
                    if self.local_values.get(key) == values[key] and key not in self.local_failures:
                        continue
                    original = (self.local_original[key] if key in self.local_original else
                                self.pipe.command("get_property", "options/" + key))
                    self.pipe.command("set_property", "file-local-options/" + key, values[key])
                    self.local_original[key] = original
                elif key in self.local_original:
                    self.pipe.command("set_property", "file-local-options/" + key, self.local_original[key])
                    del self.local_original[key]
            except MpvError:
                failures.append(key)
        self.restore_cue(paused_at)
        self.local_values = values
        self.local_failures = tuple(failures)

    def paused_cue(self):
        try:
            if self.pipe.command("get_property", "pause") and self.pipe.command("get_property", "sub-text"):
                return self.pipe.command("get_property", "time-pos")
        except MpvError:
            pass
        return None

    def restore_cue(self, paused_at):
        # Changing ASS renderer mode can drop the current subtitle packet.
        if paused_at is not None:
            try:
                if (self.pipe.command("get_property", "pause")
                        and self.pipe.command("get_property", "time-pos") == paused_at
                        and not self.pipe.command("get_property", "sub-text")):
                    self.pipe.command("seek", paused_at, "absolute+exact")
            except MpvError:
                pass

    def read_core_state(self, startup):
        # MPV owns this state for the lifetime of its core, including when
        # Conf Control closes and later reconnects to the same video.
        try:
            state = self.pipe.command("get_property", CORE_STATE)
        except MpvError:
            state = None
        if (isinstance(state, dict) and isinstance(state.get("applied"), dict)
                and isinstance(state.get("baseline"), dict)
                and not MANAGED_OPTIONS.intersection(state["applied"])
                and all(isinstance(value, str) for value in state["applied"].values())):
            self.applied, self.baseline = state["applied"], state["baseline"]
        else:
            self.applied, self.baseline = live_options(startup), {}
        if sys.platform.startswith("linux"):
            # Plezy skips these even at startup. Report them as unapplied
            # instead of assuming a matching configuration is active.
            for key in PLEZY_PROPERTIES:
                self.applied.pop(key, None)

    def restore_value(self, key):
        if key in self.baseline:
            return self.baseline[key]
        if key == "screenshot-directory":
            return "~/Pictures"
        if key in PLEZY_DEFAULTS:
            raise MpvError("Plezy sets the default for this option.")
        info = self.pipe.command("get_property", "option-info/" + key)
        if not isinstance(info, dict) or "default-value" not in info:
            raise MpvError("MPV did not report a default for this option.")
        return info["default-value"]

    def apply(self, target):
        failures = []
        changed = False
        change_renderer = self.applied.get("sub-ass-override") != target.get("sub-ass-override")
        paused_at = self.paused_cue() if change_renderer else None
        for key in dict.fromkeys([*target, *self.applied, *self.reapply]):
            if self.cancelled:
                break
            if self.applied.get(key) == target.get(key) and key not in self.reapply:
                continue
            if key in PLEZY_PROPERTIES:
                failures.append(key)
                continue
            try:
                if key in target:
                    if key not in self.applied and key not in self.baseline:
                        try:
                            self.baseline[key] = self.pipe.command("get_property", "options/" + key)
                        except MpvError:
                            pass
                    self.pipe.command("set", key, target[key])
                    self.applied[key] = target[key]
                else:
                    self.pipe.command("set_property", key, self.restore_value(key))
                    self.applied.pop(key, None)
                # An ordinary preset change underneath a file-local override
                # will also roll back on unload. Reassert it on the next file.
                if key in SUBTITLE_OPTIONS or key == OPTION:
                    self.reapply.discard(key)
                    try:
                        if self.pipe.command("get_property", f"option-info/{key}/set-locally"):
                            self.reapply.add(key)
                    except MpvError:
                        pass
                changed = True
            except MpvError:
                failures.append(key)
        if changed:
            self.restore_cue(paused_at)
            try:
                self.pipe.command("set_property", CORE_STATE, {"applied": self.applied, "baseline": self.baseline})
            except MpvError:
                pass  # Older MPV builds can still switch while this connection stays open.
        return ("partial" if failures else "live"), tuple(failures)
