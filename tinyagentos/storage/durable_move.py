"""Move a model folder so that a failure part-way never loses or half-shows it."""
from __future__ import annotations

import errno
import os
import shutil
from pathlib import Path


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
    staging = target.with_name(f".{target.name}.moving")
    if staging.exists():
        shutil.rmtree(staging)  # left by an earlier try that was cut off
    try:
        shutil.copytree(source, staging, symlinks=True, copy_function=_copy_and_sync)
        for folder, _, _ in os.walk(staging):
            _sync_dir(Path(folder))
        os.rename(staging, target)
        _sync_dir(target.parent)
    except BaseException:
        shutil.rmtree(staging, ignore_errors=True)
        raise
    before_delete()
    shutil.rmtree(source)
