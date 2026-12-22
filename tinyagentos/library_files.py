"""Removing the files a Library item records, without touching another's.

Downloads and video thumbnails go in a folder per item. Libraries from before
that keep them in folders shared by every item, named by video id, so two items
can record the same file. Such a file is removed only when no other item points
to it.
"""

from __future__ import annotations

import asyncio
import logging
import os
import weakref
from pathlib import Path

logger = logging.getLogger(__name__)

# Folders under the library directory that hold one sub-folder per item.
ITEM_FOLDERS = ("downloads", "youtube")

_locks: "weakref.WeakKeyDictionary[object, asyncio.Lock]" = weakref.WeakKeyDictionary()


def file_lock(store) -> asyncio.Lock:
    """Held from the check of who uses a file until this item's rows are gone.

    Without it, two items that share a file and are deleted at once would each
    see the other and both leave the file behind.
    """
    return _locks.setdefault(store, asyncio.Lock())


async def _used_by_others(store, item_id: str) -> set[str]:
    rows = await store._db.execute_fetchall(
        "SELECT storage_path FROM library_items WHERE id != ?1 "
        "UNION SELECT download_path FROM library_items WHERE id != ?1 "
        "UNION SELECT path FROM library_artifacts WHERE item_id != ?1",
        (item_id,),
    )
    return {os.path.realpath(row[0]) for row in rows if row[0]}


async def remove_unshared(store, item_id: str, paths) -> None:
    """Remove each of *paths* that no other item uses.

    The caller holds :func:`file_lock`.
    """
    used = await _used_by_others(store, item_id)
    for path in {p for p in paths if p}:
        p = Path(path)
        if not p.exists() or os.path.realpath(p) in used:
            continue
        try:
            p.unlink()
        except OSError:
            logger.warning("Failed to remove file %s for item %s", path, item_id)


async def release_artifacts(store, item: dict, artifacts: list[dict]) -> None:
    """Drop an item's artifacts before it is processed again.

    The uploaded source file is kept. An item whose download is dropped no
    longer records it, so a file it shared is removed with its last other user
    and the item does not count or claim a download it has given up.
    """
    item_id, source = item["id"], item.get("storage_path", "")
    paths = [art["path"] for art in artifacts if art.get("path") != source]
    async with file_lock(store):
        await remove_unshared(store, item_id, paths)
        for art in artifacts:
            await store.delete_artifact(art["id"])
        if item.get("download_path") and item["download_path"] in paths:
            gone = {"download_path": "", "download_bytes": 0, "downloaded_at": None}
            if not source:
                gone["bytes"] = 0
            await store.update_item(item_id, **gone)


async def delete_item_and_files(store, item: dict, library_dir: Path) -> None:
    """Delete an item's rows, its own folders and every file only it uses."""
    item_id = item["id"]
    async with file_lock(store):
        folders = [library_dir / name / item_id for name in ITEM_FOLDERS]
        paths = [item.get("storage_path", ""), item.get("download_path", "")]
        paths += [art.get("path", "") for art in await store.get_artifacts(item_id)]
        # Also what no row names: captions and part-finished downloads.
        paths += [str(f) for d in folders if d.is_dir() for f in d.iterdir()]
        await remove_unshared(store, item_id, paths)
        for folder in folders:
            try:
                if folder.is_dir() and not any(folder.iterdir()):
                    folder.rmdir()
            except OSError:
                logger.warning("Failed to remove folder %s for item %s",
                               folder, item_id)
        await store.delete_item(item_id)
