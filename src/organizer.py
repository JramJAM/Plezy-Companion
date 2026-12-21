# SPDX-FileCopyrightText: 2026 JramJAM
# SPDX-License-Identifier: GPL-3.0-or-later

"""Follow Plezy's actual MPV screenshot notifications on a dedicated IPC connection."""

from dataclasses import dataclass
import os
from pathlib import Path
import re
import stat
from threading import Event
import time

from capture_files import RecoveryRequired, file_capture
from live import Pipe


class FolderConflict(ValueError):
    """An active player folder would overlap the organized files."""


class CaptureFeed:
    """Keep only completed screenshot paths. Never log or retain general player messages."""

    def __init__(self, name):
        self.name = name
        self.pipe = None
        self.paths = set()

    def _event(self, event):
        if (event.get("event") == "log-message" and event.get("prefix") == "cplayer"
                and event.get("level") == "info" and isinstance(event.get("text"), str)):
            match = re.fullmatch(r"Screenshot: '([^\x00-\x1f\ufffd]+)'\r?\n?", event["text"])
            if match:
                self.paths.add(Path(match[1]))

    def read(self, pids):
        if self.pipe and self.pipe.pid.value not in pids:
            self.close()
        if not self.pipe:
            self.pipe = Pipe(self.name, pids)
            self.pipe.on_event = self._event
            self.pipe.command("request_log_messages", "info")
        folder = self.pipe.command("get_property", "options/screenshot-directory")
        if not isinstance(folder, str) or not folder.strip():
            raise ValueError("No screenshot folder.")
        # MPV expands ~ in its own environment, which can differ from Companion's.
        expanded = self.pipe.command("expand-path", folder)
        if not isinstance(expanded, str) or not Path(expanded).is_absolute():
            raise ValueError("Uncertain screenshot folder.")
        paths, self.paths = self.paths, set()
        return Path(expanded), paths

    def close(self):
        self.paths.clear()
        if self.pipe:
            pipe, self.pipe = self.pipe, None
            pipe.on_event = None
            pipe.close()


@dataclass
class Candidate:
    info: os.stat_result
    context: tuple | None
    observed: float


class Watcher:
    """Only confirmed files from a continuously observed source are eligible."""

    def __init__(self, destination, player):
        self.destination = Path(destination)
        self.feed = CaptureFeed(player.name)
        self.identify = player.capture_context
        self.stopped = Event()
        self.pending = {}
        self.source = self.previous = self.pids = None
        self.count = 0
        self.last = "Waiting for a new Plezy screenshot."

    def start(self):
        if not self.destination.is_absolute():
            raise ValueError("Choose a destination using a full path.")
        destination = self.destination.resolve(strict=True)
        if not destination.is_dir() or not os.access(destination, os.W_OK):
            raise ValueError("Choose a writable destination folder.")
        self.destination = destination
        self.target = destination.stat()

    def close(self):
        self.feed.close()
        self.pending.clear()
        self.source = self.previous = self.pids = None

    def _follow(self, source, pids):
        folder = source.resolve(strict=True)
        if folder.is_relative_to(self.destination) or folder.samefile(self.destination):
            raise FolderConflict("Stop watching and choose a destination separate from the player folder "
                                 "or inside it. The destination cannot contain the player folder.")
        if not folder.is_dir():
            raise ValueError("Plezy’s screenshot folder is unavailable.")
        current = folder.stat()
        if (self.source == source and self.folder == folder and self.pids == pids
                and os.path.samestat(self.original, current)):
            return True
        self.pending.clear()
        self.previous = None
        self.source, self.folder, self.pids = source, folder, pids
        self.original = current
        self.existing = {os.path.normcase(name) for name in os.listdir(folder)}
        self.started = time.time_ns()
        self.last = "Waiting for a new Plezy screenshot."
        return False

    def _observe(self, paths):
        new = {}
        for path in paths:
            if (path.parent != self.source or os.path.normcase(path.name) in self.existing or path.name in self.pending
                    or path.suffix.lower() not in (".jpg", ".jpeg", ".png", ".webp")):
                continue
            try:
                info = (self.folder / path.name).lstat()
            except OSError:
                continue
            if (stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and info.st_size
                    and self.started <= info.st_mtime_ns <= time.time_ns()):
                new[path.name] = info
        return new

    def _context(self, previous, playback, sampled):
        if not previous or not playback or previous[0] != playback:
            return None
        wall = time.time_ns()
        if not wall - 3_000_000_000 <= previous[1] <= sampled <= wall:
            return None
        context = self.identify(self.pids)
        return context if context and context[0] == playback else None

    def _move_ready(self, context):
        for name, item in list(self.pending.items()):
            if self.stopped.is_set():
                break
            if context != item.context:
                item.context = None
            if time.monotonic() - item.observed < 1:
                continue
            del self.pending[name]
            try:
                result = file_capture(self.folder / name, self.destination, item.context, item.info,
                                      cancelled=self.stopped.is_set)
            except RecoveryRequired:
                raise
            except (OSError, ValueError):
                self.last = "Could not safely move a screenshot. Check the original and folder permissions."
            else:
                self.count += 1
                self.last = f"Last move  ·  {result.relative_to(self.destination)}"

    def scan(self, pids, playback, sampled):
        if (not os.path.samestat(self.destination.lstat(), self.target)
                or self.destination.resolve(strict=True) != self.destination):
            raise OSError("The destination changed.")
        if len(pids) != 1:
            self.close()
            return "Open Plezy and play a video." if not pids else "Waiting for a single Plezy player."
        try:
            source, paths = self.feed.read(pids)
            ready = self._follow(source, pids)
        except FolderConflict as error:
            self.close()
            return str(error)
        except (OSError, ValueError, RuntimeError):
            self.close()
            return "Waiting for Plezy to confirm its screenshot folder. Enable live switching and play a video."
        previous = self.previous
        self.previous = (playback, sampled) if playback else None
        new = self._observe(paths) if ready else {}
        if new or self.pending:
            context = self._context(previous, playback, sampled)
            for name, info in new.items():
                show = context if context and previous[1] <= info.st_mtime_ns else None
                self.pending[name] = Candidate(info, show, time.monotonic())
            self._move_ready(context)
        return "Checking new screenshots…" if self.pending else self.last
