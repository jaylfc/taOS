"""Replacing a settings file that another program writes too, without losing
what it wrote."""
from __future__ import annotations

import ctypes
import errno
import os
import tempfile
from pathlib import Path

from tinyagentos.atomic_io import _fsync_dir, durable_replace


class _Leave(Exception):
    pass


def _stamp(path: Path) -> tuple[int, int, int] | None:
    try:
        found = os.lstat(path)
    except FileNotFoundError:
        return None
    # the size too: two writes within one tick of the clock share a time
    return found.st_ino, found.st_mtime_ns, found.st_size


def _unchanged(path: Path, stamp: tuple[int, int, int] | None) -> bool:
    return _stamp(path) == stamp


def _exchange(one: Path, other: Path) -> bool:
    """Swap two files in one step (Linux). False: this system cannot."""
    swap = getattr(ctypes.CDLL(None, use_errno=True), "renameat2", None)
    if swap is None:
        return False
    at_cwd, exchange = -100, 2
    if swap(at_cwd, os.fsencode(one), at_cwd, os.fsencode(other), exchange) == 0:
        return True
    error = ctypes.get_errno()
    if error in (errno.ENOSYS, errno.EINVAL, errno.EOPNOTSUPP):
        return False
    raise OSError(error, os.strerror(error))


def _write_unless_changed(path: Path, data: bytes, mode: int, stamp) -> bool:
    """Through a temporary file, and only when the file is still what it was
    when read. False: it was not."""
    fd, temporary = tempfile.mkstemp(prefix=".taos-limits-", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as out:
            os.fchmod(out.fileno(), mode)
            out.write(data)
            out.flush()
            os.fsync(out.fileno())
        if not _unchanged(path, stamp):
            return False
        written = _stamp(Path(temporary))
        if stamp is None or not _exchange(Path(temporary), path):
            durable_replace(Path(temporary), path)
            return True
        # The swap kept what was there: was it still what we had read?
        if _stamp(Path(temporary)) != stamp:
            if _stamp(path) == written:
                _exchange(Path(temporary), path)  # no: theirs goes back
            return False
        _fsync_dir(path.parent)
        return True
    finally:
        Path(temporary).unlink(missing_ok=True)
