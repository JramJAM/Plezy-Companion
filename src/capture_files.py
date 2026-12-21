# SPDX-FileCopyrightText: 2026 JramJAM
# SPDX-License-Identifier: GPL-3.0-or-later

"""Move completed Plezy screenshots without replacing existing files."""

from contextlib import contextmanager
import ctypes
import errno
import os
from pathlib import Path
import re
import stat
import tempfile


def _portable(text):
    # Treat titles and stems as single path components on both desktops.
    text = re.sub(r'[<>:"/\\|?*\x00-\x1f\x7f]', "_", text)
    text = text.strip(" .").encode("utf-8")[:120].decode("utf-8", "ignore").rstrip(" .")
    device = text.partition(".")[0].rstrip().upper()
    if re.fullmatch(r"CON|PRN|AUX|NUL|CONIN\$|CONOUT\$|(?:COM|LPT)[0-9¹²³]", device):
        return "_" + text
    return text


class RecoveryRequired(OSError):
    """Stop the watcher and show the user where to look for a preserved file."""


def _is_link(info):
    # Includes Windows junctions on Python versions without Path.is_junction().
    return stat.S_ISLNK(info.st_mode) or (
        getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
    )


def _directory(root, context):
    if _is_link(root.lstat()):
        raise ValueError("Choose a destination folder without links.")
    title = _portable(context[2] or "") if context else ""
    directory = root / ("_Unsorted" if title.casefold() == "unsorted" else title or "Unsorted")
    directory.mkdir(exist_ok=True)
    if _is_link(directory.lstat()):
        raise ValueError("A screenshot folder is a link.")
    return directory


def _check_source(info, expected):
    if (_is_link(info) or not stat.S_ISREG(info.st_mode) or info.st_nlink != 1
            or not os.path.samestat(info, expected) or info.st_size != expected.st_size
            or info.st_mtime_ns != expected.st_mtime_ns):
        raise ValueError("The screenshot changed or is not a regular file.")


def _complete(stream, extension, size):
    # Check the container boundaries without decoding arbitrary images.
    header = stream.read(16)
    if extension == ".png" and header == b"\x89PNG\r\n\x1a\n\0\0\0\rIHDR" and size >= 57:
        stream.seek(-12, os.SEEK_END)
        return stream.read(12) == b"\0\0\0\0IEND\xaeB\x60\x82"
    if extension in (".jpg", ".jpeg") and header.startswith(b"\xff\xd8\xff") and size > 16:
        stream.seek(-2, os.SEEK_END)
        return stream.read(2) == b"\xff\xd9"
    if extension == ".webp" and header[:4] == b"RIFF" and size > 20:
        return (header[8:] in (b"WEBPVP8 ", b"WEBPVP8L", b"WEBPVP8X")
                and int.from_bytes(header[4:8], "little") == size - 8)
    return False


if os.name == "nt":
    _move = ctypes.WinDLL("kernel32", use_last_error=True).MoveFileExW
    _move.argtypes = ctypes.c_wchar_p, ctypes.c_wchar_p, ctypes.c_uint
else:
    _move = getattr(ctypes.CDLL(None, use_errno=True), "renameat2", None)


def _rename(source, target):
    """Atomically refuse any existing target, including on restoration."""
    if os.name == "nt":
        # MOVEFILE_WRITE_THROUGH, without REPLACE_EXISTING or COPY_ALLOWED.
        if not _move(str(source), str(target), 8):
            error = ctypes.get_last_error()
            if error == 17:  # ERROR_NOT_SAME_DEVICE
                raise OSError(errno.EXDEV, "Different volumes")
            raise ctypes.WinError(error)
    else:
        # Linux renameat2 with AT_FDCWD and RENAME_NOREPLACE.
        if _move is None:
            raise OSError("Safe rename is unavailable.")
        if _move(-100, os.fsencode(source), -100, os.fsencode(target), 1):
            error = ctypes.get_errno()
            raise OSError(error, os.strerror(error))


def _check_folder(directory, folder):
    if not os.path.samestat(directory.lstat(), folder) or directory.resolve(strict=True) != directory:
        raise ValueError("The screenshot destination changed.")


def _publish(staged, original, directory, folder, identity, cancelled):
    stem = _portable(original.stem) or "Screenshot"
    for number in range(1, 10001):
        if cancelled():
            raise InterruptedError("Watching stopped.")
        suffix = f" ({number})" if number > 1 else ""
        target = directory / (stem + suffix + original.suffix)
        if target.exists():
            continue
        _check_folder(directory, folder)
        _check_source(staged.lstat(), identity)
        try:
            _rename(staged, target)
            return target
        except FileExistsError:
            continue
    raise FileExistsError("Too many screenshots have this name.")


@contextmanager
def _claim(source, expected):
    # An image can be replaced between stat and rename. Check what we actually
    # took before publishing it, and never unlink the public source path.
    recovery = Path(tempfile.mkdtemp(dir=source.parent, prefix=".plezy-recovery-"))
    held = recovery / source.name
    try:
        _rename(source, held)
        try:
            _check_source(held.lstat(), expected)
            yield held
        except BaseException:
            try:
                _rename(held, source)
            except OSError as error:
                raise RecoveryRequired(f"Check {recovery.name} in the source folder before restarting.") from error
            raise
    finally:
        try:
            recovery.rmdir()
        except OSError:
            if not held.exists():
                raise RecoveryRequired(f"Check {recovery.name} in the source folder.")


def _verify_copy(held, target, expected, identity):
    if os.name != "nt":
        # Persist the file name and its possibly new show folder.
        for directory in (target.parent, target.parent.parent):
            fd = os.open(directory, os.O_RDONLY | os.O_DIRECTORY)
            try:
                os.fsync(fd)
            finally:
                os.close(fd)
    with held.open("rb") as original, target.open("rb") as copy:
        _check_source(os.fstat(original.fileno()), expected)
        _check_source(os.fstat(copy.fileno()), identity)
        while chunk := original.read(1024 * 1024):
            if copy.read(len(chunk)) != chunk:
                raise ValueError("The saved screenshot differs from the original.")
        if copy.read(1):
            raise ValueError("The saved screenshot is larger than the original.")
    _check_source(target.lstat(), identity)
    _check_source(held.lstat(), expected)


def _cross_volume(held, directory, folder, expected, cancelled):
    # Only remove our privately held original after a durable, byte-for-byte
    # verified destination is visible. Never delete an unverified public file.
    output = tempfile.NamedTemporaryFile(dir=directory, suffix=".tmp", delete=False)
    temporary = Path(output.name)
    identity = None
    try:
        with output, held.open("rb") as stream:
            identity = os.fstat(output.fileno())
            remaining = expected.st_size
            while remaining:
                if cancelled():
                    raise InterruptedError("Watching stopped.")
                data = stream.read(min(remaining, 1024 * 1024))
                if not data:
                    raise ValueError("The screenshot was truncated.")
                output.write(data)
                remaining -= len(data)
            output.flush()
            os.fsync(output.fileno())
        _check_source(held.lstat(), expected)
        info = temporary.lstat()
        if not os.path.samestat(info, identity) or info.st_size != expected.st_size:
            raise ValueError("The temporary screenshot changed.")
        target = _publish(temporary, held, directory, folder, info, cancelled)
    finally:
        if identity and temporary.exists() and os.path.samestat(temporary.lstat(), identity):
            temporary.unlink()
    try:
        _check_folder(directory, folder)
        _verify_copy(held, target, expected, info)
        held.unlink()
    except (ValueError, OSError) as error:
        raise RecoveryRequired("Check the screenshot in both folders before restarting.") from error
    return target


def file_capture(source: Path, destination: Path, context, expected: os.stat_result, *, cancelled=lambda: False) -> Path:
    """Move just the observed screenshot, returning its final collision-free path."""
    _check_source(source.lstat(), expected)
    with source.open("rb") as stream:
        _check_source(os.fstat(stream.fileno()), expected)
        if not _complete(stream, source.suffix.lower(), expected.st_size):
            raise ValueError("The screenshot is incomplete or unsupported.")
    if cancelled():
        raise InterruptedError("Watching stopped.")
    directory = _directory(destination, context)
    folder = directory.lstat()
    with _claim(source, expected) as held:
        try:
            return _publish(held, held, directory, folder, expected, cancelled)
        except OSError as error:
            if error.errno != errno.EXDEV:
                raise
        return _cross_volume(held, directory, folder, expected, cancelled)
