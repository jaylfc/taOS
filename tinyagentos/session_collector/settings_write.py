"""Replacing a settings file that another program writes too, without losing
what it wrote."""
from __future__ import annotations

import contextlib
import ctypes
import errno
import fcntl
import logging
import os
import tempfile
import time
from pathlib import Path

from tinyagentos.atomic_io import _fsync_dir

logger = logging.getLogger(__name__)


class _Leave(Exception):
    pass


@contextlib.contextmanager
def one_collector(folder: Path):
    """One collector at a time writes in *folder*: two would share the name the
    old file is moved to. The lock is on the folder, so it leaves no file and
    ends with the process that holds it."""
    fd = os.open(folder, os.O_RDONLY | os.O_DIRECTORY)
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise _Leave("another collector is writing it; tried again later") from None
        yield
    finally:
        os.close(fd)


def _stamp(path: Path) -> tuple[int, int, int] | None:
    try:
        found = os.lstat(path)
    except FileNotFoundError:
        return None
    # the size too: two writes within one tick of the clock share a time
    return found.st_ino, found.st_mtime_ns, found.st_size


def _unchanged(path: Path, stamp: tuple[int, int, int] | None) -> bool:
    return _stamp(path) == stamp


def _link(one: Path, other: Path) -> None:
    """A second name for a file. Never over one that is there."""
    os.link(one, other, follow_symlinks=False)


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


def _keep(file: Path, path: Path) -> Path:
    """Gives *file* a name beside *path* that nothing writes over, and says it."""
    kept = path.with_name(f"{path.name}.taos-kept-{time.time_ns()}")
    os.rename(file, kept)
    _fsync_dir(path.parent)
    logger.warning("a copy of the settings as they were is kept at %s", kept)
    return kept


def _moved(path: Path) -> Path:
    return path.with_name(path.name + ".taos-moved")


def _put_back(file: Path, path: Path) -> None:
    """*file* returns to *path*, unless another is there by now: then both stay."""
    try:
        _link(file, path)
    except FileExistsError:
        _keep(file, path)
        raise _Leave("a concurrent edit was kept beside it") from None
    file.unlink()
    _fsync_dir(path.parent)


def _restore(path: Path) -> None:
    """What a collector stopped in the middle of ``_move_in`` left behind: back to
    *path* when there is no file, else kept and named."""
    moved = _moved(path)
    if not os.path.lexists(moved):
        return
    if os.path.lexists(path):
        _keep(moved, path)
    else:
        _put_back(moved, path)


def _create(temporary: Path, path: Path) -> bool:
    """There was no file: make one, never over one made meanwhile."""
    try:
        _link(temporary, path)
    except FileExistsError:
        return False
    except OSError as exc:
        raise _Leave(f"a new file cannot be made safely here ({exc.strerror})") from None
    _fsync_dir(path.parent)
    return True


def _move_in(temporary: Path, path: Path, stamp) -> bool:
    """Without a swap. A check and then a replace would destroy an edit made
    between them, so theirs is moved aside and ours is linked into the empty
    name: neither step writes over anything. For that instant there is no file.
    What was replaced is kept: a tool that had it open may still write to it."""
    probe = temporary.with_name(temporary.name + ".probe")
    try:
        _link(temporary, probe)
    except OSError as exc:
        raise _Leave(f"it cannot be changed safely on this filesystem ({exc.strerror})") from None
    probe.unlink()
    moved = _moved(path)
    if os.path.lexists(moved):
        _keep(moved, path)
    try:
        os.rename(path, moved)
    except FileNotFoundError:
        return False
    if _stamp(moved) != stamp:
        _put_back(moved, path)  # no: theirs goes back
        return False
    try:
        _link(temporary, path)
    except FileExistsError:
        _keep(moved, path)  # a file was made meanwhile: it stays
        return False
    except OSError:
        _put_back(moved, path)
        raise
    _fsync_dir(path.parent)
    _keep(moved, path)
    return True


def _write_unless_changed(path: Path, data: bytes, mode: int, stamp) -> bool:
    """Through a temporary file, and only when the file is still what it was
    when read. False: it was not. No edit of another program is written over."""
    fd, name = tempfile.mkstemp(prefix=".taos-limits-", dir=path.parent)
    temporary = Path(name)
    written, swapped = None, False
    try:
        with os.fdopen(fd, "wb") as out:
            os.fchmod(out.fileno(), mode)
            out.write(data)
            out.flush()
            os.fsync(out.fileno())
        if not _unchanged(path, stamp):
            return False
        written = _stamp(temporary)
        if stamp is None:
            return _create(temporary, path)
        if not _exchange(temporary, path):
            return _move_in(temporary, path, stamp)
        swapped = True
        # The swap kept what was there: was it still what we had read?
        if _stamp(temporary) != stamp:
            if _stamp(path) == written:
                _exchange(temporary, path)  # no: theirs goes back
            return False
        _fsync_dir(path.parent)
        return True
    finally:
        _discard(temporary, path, (written, stamp) if swapped else None)


def _discard(temporary: Path, path: Path, known: tuple | None) -> None:
    """Removes the temporary file. After a swap it may hold another program's
    edit: only our own bytes, or what we had read, are removed."""
    found = _stamp(temporary)
    if found is None:
        return
    if known is None or found in known:
        temporary.unlink()
        return
    _keep(temporary, path)
    raise _Leave("a concurrent edit was kept beside it")
