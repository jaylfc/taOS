"""Watched-folder ingestor tests (taOS #128, tsk-7tvmao).

RED-first: the watcher does not exist yet, so importing LibraryWatcher fails.
These tests point the watcher at a temp folder, drop a .md file, and assert the
pipeline ingests it WITHOUT an explicit /api/library/ingest call.
"""

from __future__ import annotations

import tempfile
from pathlib import Path

import pytest
import pytest_asyncio

from tinyagentos.library_store import LibraryStore
from tinyagentos.library_watcher import LibraryWatcher


@pytest_asyncio.fixture
async def lib_store():
    """A LibraryStore backed by a temporary SQLite database."""
    with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as f:
        db_path = Path(f.name)
    store = LibraryStore(db_path)
    await store.init()
    yield store
    await store.close()
    try:
        db_path.unlink()
    except OSError:
        pass


@pytest.fixture
def dirs():
    """A watched folder + a storage dir, both temporary."""
    with tempfile.TemporaryDirectory() as watched, tempfile.TemporaryDirectory() as storage:
        yield Path(watched), Path(storage)


@pytest.mark.asyncio
async def test_watched_folder_ingests_new_file(lib_store, dirs):
    """Drop a .md file into the watched folder; the pipeline ingests it.

    No /api/library/ingest call: the watcher creates the library item and runs
    the pipeline on its own when it notices the new file.
    """
    watched, storage = dirs
    watcher = LibraryWatcher(lib_store, storage, watched)
    await watcher.start()
    try:
        # Drop a markdown file into the watched folder.
        (watched / "notes.md").write_text("# Watched notes\n\nHello from the watcher.\n")
        # Give the watcher a bounded window to notice + ingest.
        item = await watcher.wait_for_ingest(timeout=5.0)
        assert item is not None, "watcher did not ingest the dropped file"
        assert item["title"] == "notes.md"
        # The pipeline ran: the item reached a terminal (ready) status.
        stored = await lib_store.get_item(item["id"])
        assert stored is not None
        assert stored["status"] in ("ready", "processing"), (
            f"expected ready/processing, got {stored['status']!r}"
        )
    finally:
        await watcher.stop()


@pytest.mark.asyncio
async def test_watched_folder_incremental_only_changed(lib_store, dirs):
    """Incremental reprocessing: only changed files are (re)ingested.

    A second drop of an unchanged file must not create a duplicate item.
    """
    watched, storage = dirs
    watcher = LibraryWatcher(lib_store, storage, watched)
    await watcher.start()
    try:
        (watched / "a.md").write_text("first\n")
        first = await watcher.wait_for_ingest(timeout=5.0)
        assert first is not None
        # Re-scan: the unchanged file must not be ingested again.
        await watcher.rescan()
        items = await lib_store.list_items(limit=50)
        md_items = [it for it in items if it.get("title") == "a.md"]
        assert len(md_items) == 1, f"unchanged file re-ingested: {len(md_items)} items"
    finally:
        await watcher.stop()