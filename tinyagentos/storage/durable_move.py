"""Move a model folder so that a failure part-way never loses or half-shows it."""
from __future__ import annotations

import errno
import os
import shutil
from pathlib import Path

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


def _free_staging(target: Path) -> Path:
    """A staging folder to use, never one carrying someone else's data.

    The canonical ``.<name>.moving`` is used when it is free or carries our marker
    (an earlier try of ours that was cut off). When it holds a folder WITHOUT our
    marker, that folder is not ours to touch: stage at the next free name instead, so
    the move completes without destroying data we did not create.
    """
    canonical = target.with_name(f".{target.name}.moving")
    if not canonical.exists() or (canonical / _MARKER).exists():
        return canonical
    n = 1
    while True:
        candidate = target.with_name(f".{target.name}.moving.{n}")
        if not candidate.exists():
            return candidate
        n += 1


def copy_into(source: Path, target: Path) -> None:
    """Copy ``source`` into ``target`` durably, without renaming ``source``.

    Promotion copies (the archive copy stays), but the copy must not half-show in
    the home when the drive goes away mid-way: it lands in a hidden staging folder
    beside ``target``, is flushed to the drive, and only then renamed into place.
    A failure removes the staging folder, leaving nothing half-written behind.
    """
    staging = _free_staging(target)
    if staging.exists():
        shutil.rmtree(staging)  # our own cut-off leftover (carries the marker)
    new_parents = _missing_ancestors(target.parent)
    try:
        staging.mkdir(parents=True, exist_ok=True)
        (staging / _MARKER).write_text("")  # ours from the first moment
        shutil.copytree(source, staging, symlinks=True, copy_function=_copy_and_sync,
                        dirs_exist_ok=True)
        for folder, _, _ in os.walk(staging):
            _sync_dir(Path(folder))
        (staging / _MARKER).unlink()  # the marker is not part of the copied tree
        os.rename(staging, target)
        for folder in new_parents:  # every newly created parent folder,
            _sync_dir(folder)       # outermost first
        if target.parent not in new_parents:  # an existing parent still gets flushed
            _sync_dir(target.parent)
    except BaseException:
        shutil.rmtree(staging, ignore_errors=True)
        raise


def move_tree(source: Path, target: Path, before_delete=lambda: None) -> None:
    """Move ``source`` to ``target``, which must not exist yet.

    Across filesystems: copy to a hidden sibling of ``target``, flush it to the
    drive, rename it into place, call ``before_delete`` (it raises to keep the
    source), and only then remove the source.
    """
    try:
        os.rename(source, target)
        return
    except OSError as exc:
        if exc.errno != errno.EXDEV:
            raise
    staging = _free_staging(target)
    if staging.exists():
        shutil.rmtree(staging)  # our own cut-off leftover (carries the marker)
    new_parents = _missing_ancestors(target.parent)
    try:
        staging.mkdir(parents=True, exist_ok=True)
        (staging / _MARKER).write_text("")  # ours from the first moment
        shutil.copytree(source, staging, symlinks=True, copy_function=_copy_and_sync,
                        dirs_exist_ok=True)
        for folder, _, _ in os.walk(staging):
            _sync_dir(Path(folder))
        (staging / _MARKER).unlink()  # the marker is not part of the moved tree
        os.rename(staging, target)
        for folder in new_parents:  # every newly created parent folder,
            _sync_dir(folder)       # outermost first
        if target.parent not in new_parents:  # an existing parent still gets flushed
            _sync_dir(target.parent)
    except BaseException:
        shutil.rmtree(staging, ignore_errors=True)
        raise
    before_delete()
    shutil.rmtree(source)
