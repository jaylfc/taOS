"""Lifespan wiring for the watched-folder Library ingestor (taOS #128, tsk-7tvmao).

Owns the watcher start-up that used to be inlined in app.py's lifespan so the
size-ratcheted app.py carries one call line (plus its comment) instead of the
wiring block, normally formatted. The store is NOT constructed here: it is
reused from the library routes' ``_get_library_store`` accessor, which creates
it once (lock-guarded) at the routes' canonical db path and caches it on
``app.state``. That keeps ONE LibraryStore and ONE connection shared by the
watcher and the /api/library routes, instead of a second store on a second
database. Never fatal: a failure is logged and the app starts without the
watcher.
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)


async def install(app: Any, data_dir: Path, tasks: set) -> None:
    """Share the routes' LibraryStore and start the watched-folder watcher.

    Reuses ``routes.library._get_library_store`` so the watcher and the routes
    resolve the same store object at the canonical db path. Degrades silently:
    any failure is logged and the app continues without the watcher.
    """
    try:
        from starlette.requests import Request

        from tinyagentos.library_watcher import LibraryWatcher
        from tinyagentos.routes.library import _get_library_store
        from tinyagentos.task_utils import _create_supervised_task

        # The accessor creates the store once (lock-guarded) at the routes'
        # canonical path and caches it on app.state; a minimal Request whose
        # scope carries the app is all it reads (request.app).
        scope = {"type": "http", "method": "GET", "path": "/", "app": app, "state": {}}
        store = await _get_library_store(Request(scope))

        library_dir = Path(data_dir) / "library"
        library_dir.mkdir(parents=True, exist_ok=True)
        watcher = LibraryWatcher(
            store,
            library_dir,
            library_dir / "watched",
            library_dir / "watcher_config.json",
        )
        app.state.library_watcher = watcher
        _create_supervised_task(watcher.start(), tasks)
    except Exception:
        logger.exception("library watcher start failed (non-fatal)")