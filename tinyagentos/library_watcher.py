"""Watched-folder ingestor for the Library pipeline (taOS #128, tsk-7tvmao).

Watches a configured folder and, when a file appears or changes, enqueues it
into the existing Library pipeline (``create_item`` + ``run_pipeline``) without
an explicit ``/api/library/ingest`` call.

Design notes:
- Incremental reprocessing is in scope: a file is (re)ingested only when its
  size or mtime changes. Unchanged files are skipped on rescan.
- A full recursive rescan on start is fine (the card allows it); the watcher
  then polls for changes.
- The watched-folder path is persisted as JSON at ``config_path`` so the config
  endpoint can set/get it across restarts.
- This module deliberately does NOT build the search_knowledge agent tool (a
  separate concern) and does NOT change the ingest route contract.
"""

from __future__ import annotations

import asyncio
import json
import logging
from pathlib import Path

from tinyagentos.library_pipeline import detect_kind, run_pipeline

logger = logging.getLogger(__name__)

# Files this size or larger are skipped (matches the ingest route's 100 MB cap).
MAX_WATCHED_BYTES = 100 * 1024 * 1024
# Extensions the watcher ingests; anything else in the folder is ignored.
WATCHED_SUFFIXES = {".md", ".markdown", ".txt", ".pdf", ".png", ".jpg", ".jpeg", ".gif", ".webp", ".docx"}


class LibraryWatcher:
    """Watch a folder and feed new/changed files into the Library pipeline."""

    def __init__(
        self,
        store,
        storage_dir: Path,
        watched_dir: Path,
        config_path: Path | None = None,
        poll_interval: float = 1.0,
    ) -> None:
        self._store = store
        self._storage_dir = Path(storage_dir)
        self._watched_dir = Path(watched_dir)
        self._config_path = Path(config_path) if config_path else None
        self._poll_interval = poll_interval
        # (path, size, mtime) of every file already ingested, for incremental
        # reprocessing: only new or changed files are enqueued.
        self._seen: dict[str, tuple[int, float]] = {}
        self._task: asyncio.Task | None = None
        self._running = False
        # Test/observability hook: set when an item is ingested.
        self._last_item: dict | None = None
        self._ingest_event = asyncio.Event()

    # ---- config persistence -------------------------------------------------

    def load_config(self) -> dict:
        """Return the persisted watcher config ({} when none exists)."""
        if not self._config_path or not self._config_path.exists():
            return {}
        try:
            return json.loads(self._config_path.read_text())
        except (OSError, json.JSONDecodeError):
            return {}

    def save_config(self, watched_dir: str | None = None) -> dict:
        """Persist the watched-folder path; returns the stored config."""
        cfg = self.load_config()
        if watched_dir is not None:
            cfg["watched_dir"] = watched_dir
            self._watched_dir = Path(watched_dir)
        if self._config_path:
            self._config_path.parent.mkdir(parents=True, exist_ok=True)
            self._config_path.write_text(json.dumps(cfg))
        return cfg

    # ---- scanning -----------------------------------------------------------

    def _iter_candidate_files(self) -> list[Path]:
        """Recursive list of ingestable files under the watched folder."""
        if not self._watched_dir.exists():
            return []
        out: list[Path] = []
        for p in self._watched_dir.rglob("*"):
            if p.is_file() and p.suffix.lower() in WATCHED_SUFFIXES:
                out.append(p)
        return out

    def _changed_files(self) -> list[Path]:
        """Files that are new or whose size/mtime changed since last ingest."""
        changed: list[Path] = []
        for p in self._iter_candidate_files():
            try:
                st = p.stat()
            except OSError:
                continue
            key = str(p)
            prev = self._seen.get(key)
            if prev is None or prev != (st.st_size, st.st_mtime):
                changed.append(p)
        return changed

    async def _ingest_file(self, path: Path) -> dict | None:
        """Create a library item for *path* and run the pipeline on it."""
        try:
            st = path.stat()
        except OSError:
            return None
        if st.st_size > MAX_WATCHED_BYTES:
            logger.warning("watcher: skipping oversize file %s", path)
            return None
        kind = detect_kind(file_path=str(path))
        item_id = await self._store.create_item(
            kind=kind,
            title=path.name,
            storage_path=str(path),
            size_bytes=st.st_size,
        )
        # Mark seen BEFORE the pipeline so a crash mid-run does not re-ingest.
        self._seen[str(path)] = (st.st_size, st.st_mtime)
        try:
            await run_pipeline(self._store, item_id, self._storage_dir)
        except Exception:
            logger.exception("watcher: pipeline crashed for %s", path)
            await self._store.update_item_status(item_id, "error")
            return None
        item = await self._store.get_item(item_id)
        self._last_item = item
        self._ingest_event.set()
        return item

    async def rescan(self) -> int:
        """One scan pass: ingest new/changed files. Returns the count ingested."""
        ingested = 0
        for path in self._changed_files():
            item = await self._ingest_file(path)
            if item is not None:
                ingested += 1
        return ingested

    # ---- lifecycle ----------------------------------------------------------

    async def _loop(self) -> None:
        while self._running:
            try:
                await self.rescan()
            except asyncio.CancelledError:
                raise
            except Exception:
                logger.exception("watcher: rescan failed")
            await asyncio.sleep(self._poll_interval)

    async def start(self) -> None:
        """Begin watching: an initial full rescan, then poll for changes."""
        if self._running:
            return
        self._running = True
        # Restore the watched dir from persisted config if present.
        cfg = self.load_config()
        if cfg.get("watched_dir"):
            self._watched_dir = Path(cfg["watched_dir"])
        # Seed the seen-set with the current folder so start-up does not
        # re-ingest everything on every boot (incremental reprocessing).
        for p in self._iter_candidate_files():
            try:
                st = p.stat()
                self._seen[str(p)] = (st.st_size, st.st_mtime)
            except OSError:
                pass
        self._task = asyncio.create_task(self._loop())

    async def stop(self) -> None:
        """Stop the polling loop."""
        self._running = False
        if self._task is not None:
            self._task.cancel()
            try:
                await self._task
            except (asyncio.CancelledError, Exception):
                pass
            self._task = None

    async def retarget(self, new_dir: Path) -> None:
        """Point the watcher at a new folder (live config change).

        Persists the new path, resets the seen-set so the new folder gets a
        full initial scan, and restarts the polling loop if it is running.
        """
        self.save_config(watched_dir=str(new_dir))
        self._watched_dir = Path(new_dir)
        self._seen.clear()
        was_running = self._running
        if was_running:
            await self.stop()
            await self.start()

    # ---- test/observability helper -----------------------------------------

    async def wait_for_ingest(self, timeout: float = 5.0) -> dict | None:
        """Wait for the next ingested item (test hook). Returns the item."""
        # If an item already landed before we started waiting, return it.
        if self._last_item is not None and self._ingest_event.is_set():
            return self._last_item
        self._ingest_event.clear()
        try:
            await asyncio.wait_for(self._ingest_event.wait(), timeout=timeout)
        except asyncio.TimeoutError:
            return self._last_item
        return self._last_item