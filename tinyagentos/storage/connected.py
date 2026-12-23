"""Is the drive behind a stored home really there? Ask before ANY write or move.

With a drive unplugged its mount point is an ordinary empty folder on the system
disk, so writing to (or moving into) that path "works" and the data ends up
where nobody will look for it. Every writer calls :func:`require` first; reads
do not. A path that is on no stored drive (no home set, an environment override,
the install default) is not checked and ``lsblk`` is never run for it.
"""
from __future__ import annotations

import logging
import os
from pathlib import Path

from tinyagentos.storage import homes, inventory

logger = logging.getLogger(__name__)


class DriveNotConnected(RuntimeError):
    """The drive holding this path is missing, replaced, or cannot be checked."""


def _within(path: str, parent: str) -> bool:
    return path == parent or path.startswith(parent.rstrip("/") + "/")


def drive_for(path: Path | str) -> dict | None:
    """``{area_id, mount_point, name}`` of the stored root holding ``path``."""
    wanted = os.path.abspath(path)
    matches = [(root, drive) for root, drive in homes.root_drives()
               if _within(wanted, os.path.abspath(root))]
    return max(matches, key=lambda m: len(m[0]))[1] if matches else None


def _top_mount(path: str) -> tuple[str, str] | None:
    """``(source, mount_point)`` of the mount a write to ``path`` would reach."""
    best: tuple[str, str] | None = None
    for line in inventory._read_mountinfo().splitlines():
        for source, mounts in inventory.parse_mountinfo(line).items():
            point = mounts[0]["mount_point"]
            # Later lines are mounted over earlier ones, so ties go to the later.
            if _within(path, point) and (best is None or len(point) >= len(best[1])):
                best = (source, point)
    return best


def check(drive: dict, path: Path | str) -> None:
    """Raise unless ``path`` really is on the drive ``drive`` names."""
    name, mount_point = drive["name"], drive["mount_point"]
    try:
        # Resolve links FIRST: a link inside a home that points at another disk
        # would otherwise keep looking like a write to the drive it belongs to,
        # while the write lands on the other disk.
        top = _top_mount(os.path.realpath(os.path.abspath(path)))
        areas = inventory.collect() if top and top[1] == mount_point else []
    except inventory.InventoryError as exc:
        raise DriveNotConnected(
            f"cannot check that drive {name} is connected, so nothing was written: {exc}") from exc
    for area in areas:
        if area["id"] == drive["area_id"] and os.path.realpath(area["path"]) == os.path.realpath(top[0]):
            return
    raise DriveNotConnected(
        f"drive {name} is not connected (expected at {mount_point}); nothing was changed")


def require(*paths: Path | str) -> None:
    """Every path that lies on a stored drive must be on that drive right now."""
    for path in paths:
        drive = drive_for(path)
        if drive is not None:
            check(drive, path)


def mkdir_if_connected(path: Path) -> None:
    """Start-up form of :func:`require`: create ``path``, or warn and leave it.

    A damaged storage-homes file must not stop the controller from starting:
    ``require`` reads the stored drives through ``homes``, which raises
    ``HomesFileError`` when the file cannot be read. That is a read-time fault,
    so it is warned about and skipped here (writes refuse separately via
    ``homes.fault()``), exactly like a drive that is not connected.
    """
    try:
        require(path)
    except (DriveNotConnected, homes.HomesFileError) as exc:
        logger.warning("not creating %s: %s", path, exc)
        return
    path.mkdir(parents=True, exist_ok=True)
