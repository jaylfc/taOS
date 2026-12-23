"""Move a model folder so that a failure part-way never loses or half-shows it.

Two rules keep concurrent movers from destroying each other's work:

* One lock per target: a mover that cannot claim ``.<target>.moving.lock`` does
  not stage at all, so two movers never race for the same staging folder.
* A unique staging name per run: ``tempfile.mkdtemp`` hands out a name nobody
  else can have picked, so a mover never removes a folder another mover is
  writing into.

A leftover staging folder is removed only when its run is dead (no live lock
holder for the target) and it carries our marker; one without the marker is not
ours to touch and is left alone.
"""
from __future__ import annotations

import errno
import os
import shutil
import tempfile
from pathlib import Path

from tinyagentos.storage import connected

# Written into the staging folder before its contents land: a leftover staging
# folder that carries this marker is ours (an earlier try that was cut off) and
# may be replaced; one without it belongs to someone else and is left alone.
_MARKER = ".taos-moving"


def _copy_and_sync(src: str, dst: str) -> str:
    shutil.copy2(src, dst)
    with open(dst, "rb") as fh:
        os.fsync(fh.fileno())
    return dst


def _sync_dir(path: Path) -> None:
    fd = os.open(path, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def _missing_ancestors(folder: Path) -> list[Path]:
    """The ancestors of ``folder`` that do not exist yet, outermost first.

    Collected before the folders are created: each one must reach the drive (be
    fsync'd) once it holds a renamed folder, or a crash can leave the rename
    pointing at a folder that never reached the drive.
    """
    out = []
    probe = folder
    while not probe.exists():
        out.append(probe)
        parent = probe.parent
        if parent == probe:
            break
        probe = parent
    return list(reversed(out))


def _lock_path(target: Path) -> Path:
    """The per-target lock file; one mover per target, never per staging name."""
    return target.with_name(f".{target.name}.moving.lock")


def _lock_holder_alive(lock: Path) -> bool:
    """Is the process that wrote ``lock`` still running?

    The lock file carries the holder's pid. A run that was cut off (power loss,
    a kill) never releases the lock, so a bare "the lock file exists" test would
    wedge the target forever; asking whether the holder's pid is gone is what
    tells a live mover from a dead one.
    """
    try:
        pid = int(lock.read_text().strip())
    except (ValueError, OSError):
        return False  # empty or unreadable: treat the holder as gone
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False  # no such process: the holder is gone
    except PermissionError:
        return True   # the pid exists, we just may not signal it
    except OSError:
        return False
    return True


def _claim_lock(target: Path) -> bool:
    """Claim the per-target lock, or return False when a LIVE mover holds it.

    O_CREAT | O_EXCL makes the claim atomic: two movers racing for the same
    target, one wins. When the lock is already there the holder may be a run
    that crashed and never released it; if its pid is gone the lock is stale and
    is stolen, so a crash does not wedge the target. A live holder means we
    refuse to stage into the same folder.
    """
    lock = _lock_path(target)
    try:
        lock.parent.mkdir(parents=True, exist_ok=True)
    except OSError:
        return False
    for _ in range(3):
        try:
            fd = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o644)
        except FileExistsError:
            if _lock_holder_alive(lock):
                return False  # a live mover holds it
            try:
                lock.unlink()  # stale lock of a crashed run: steal it
            except OSError:
                return False
            continue
        os.write(fd, str(os.getpid()).encode())
        os.close(fd)
        return True
    return False


def _release_lock(target: Path) -> None:
    try:
        _lock_path(target).unlink()
    except OSError:
        pass


def _sweep_dead_staging(target: Path) -> None:
    """Remove leftover staging folders of this target whose run is dead.

    Called only after this mover has claimed the per-target lock, so no live
    mover is staging for this target: any leftover staging folder carrying our
    marker is from a run that was cut off (it never released the lock, and we
    stole it because its holder is gone), and is safe to remove. A folder
    WITHOUT our marker is not ours to remove and is left alone. This is the
    crash-before-the-final-rename cleanup: a run cut off after staging but
    before the rename leaves its staging folder behind, and the next run of the
    same target removes it.
    """
    for candidate in target.parent.glob(f".{target.name}.moving*"):
        if candidate.is_dir() and (candidate / _MARKER).exists():
            shutil.rmtree(candidate, ignore_errors=True)


def _stage(source: Path, target: Path) -> Path:
    """Copy ``source`` into a unique staging folder beside ``target`` and flush it.

    The staging name is handed out by ``tempfile.mkdtemp`` (unique per run), so
    no two movers can pick the same one. The marker is written first and left in
    place until AFTER the rename (the caller removes it), so a run cut off
    before the rename leaves a marker-carrying folder the sweep recognises.
    Returns the staging folder; the caller renames it into place and syncs.
    """
    new_parents = _missing_ancestors(target.parent)
    target.parent.mkdir(parents=True, exist_ok=True)
    staging = Path(tempfile.mkdtemp(prefix=f".{target.name}.moving-", dir=target.parent))
    try:
        (staging / _MARKER).write_text("")  # ours from the first moment
        shutil.copytree(source, staging, symlinks=True, copy_function=_copy_and_sync,
                        dirs_exist_ok=True)
        for folder, _, _ in os.walk(staging):
            _sync_dir(Path(folder))
    except BaseException:
        shutil.rmtree(staging, ignore_errors=True)
        raise
    for folder in new_parents:  # every newly created parent folder,
        _sync_dir(folder)       # outermost first
    if target.parent not in new_parents:  # an existing parent still gets flushed
        _sync_dir(target.parent)
    return staging


def copy_into(source: Path, target: Path) -> None:
    """Copy ``source`` into ``target`` durably, without renaming ``source``.

    Promotion copies (the archive copy stays), but the copy must not half-show in
    the home when the drive goes away mid-way: it lands in a hidden staging folder
    beside ``target``, is flushed to the drive, and only then renamed into place.
    A failure removes the staging folder, leaving nothing half-written behind.

    The drive is re-checked right before the final rename: if it went away after
    the first check, the move is refused instead of landing on the system disk
    and reporting success.
    """
    if not _claim_lock(target):
        raise RuntimeError(
            f"another move is already in progress for {target}; refusing to stage "
            "into the same folder"
        )
    staging = None
    try:
        _sweep_dead_staging(target)
        connected.require(target.parent)  # the drive must be there before copying
        staging = _stage(source, target)
        connected.require(target.parent)  # re-check right before the final rename
        os.rename(staging, target)
        try:
            (target / _MARKER).unlink()  # not part of the moved tree
        except OSError:
            pass
        _sync_dir(target.parent)
    except BaseException:
        if staging is not None:
            shutil.rmtree(staging, ignore_errors=True)
        raise
    finally:
        _release_lock(target)


def move_tree(source: Path, target: Path, before_delete=lambda: None) -> None:
    """Move ``source`` to ``target``, which must not exist yet.

    Across filesystems: copy to a hidden sibling of ``target``, flush it to the
    drive, rename it into place, call ``before_delete`` (it raises to keep the
    source), and only then remove the source. The drive is re-checked right
    before the final rename, and the per-target lock keeps two movers from
    staging into the same folder.
    """
    try:
        os.rename(source, target)
        return
    except OSError as exc:
        if exc.errno != errno.EXDEV:
            raise
    if not _claim_lock(target):
        raise RuntimeError(
            f"another move is already in progress for {target}; refusing to stage "
            "into the same folder"
        )
    staging = None
    try:
        _sweep_dead_staging(target)
        connected.require(target.parent)  # the drive must be there before copying
        staging = _stage(source, target)
        connected.require(target.parent)  # re-check right before the final rename
        os.rename(staging, target)
        try:
            (target / _MARKER).unlink()  # not part of the moved tree
        except OSError:
            pass
        _sync_dir(target.parent)
    except BaseException:
        if staging is not None:
            shutil.rmtree(staging, ignore_errors=True)
        raise
    finally:
        _release_lock(target)
    before_delete()
    shutil.rmtree(source)