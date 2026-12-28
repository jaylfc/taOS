"""Shared-store guard for the watched-folder ingestor (taOS #128, tsk-7tvmao).

RED-first (bounce fix): the watcher wiring must reuse the routes' LibraryStore
so the watcher and the /api/library routes see ONE store object on ONE
connection at the routes' canonical db path. The pre-bounce wiring built a
second LibraryStore at ``data_dir/library/library.db`` (the routes' accessor
uses ``data_dir/library.db``) and overwrote ``app.state.library_store``, so
the watcher and the routes could diverge onto two databases.

This test imports the wiring helper the fix adds
(``tinyagentos.library_watcher_wiring``); on the pre-fix tree that module does
not exist, so collection fails RED. The existing watcher behaviour tests
(tests/test_library_watcher.py) are unaffected and pass in both states.
"""

from __future__ import annotations

import tempfile
from pathlib import Path

import pytest


@pytest.mark.asyncio
async def test_watcher_and_routes_share_one_store():
    """The watcher's store IS the store the library routes resolve to."""
    from tinyagentos.app import create_app
    from tinyagentos.library_watcher_wiring import install
    from tinyagentos.routes.library import _get_library_store

    with tempfile.TemporaryDirectory() as tmp:
        data_dir = Path(tmp)
        app = create_app(data_dir=data_dir)
        tasks: set = set()

        await install(app, data_dir, tasks)

        watcher = app.state.library_watcher
        store = app.state.library_store
        assert store is not None, "wiring did not set app.state.library_store"
        assert watcher is not None, "wiring did not set app.state.library_watcher"

        # One store object: the watcher holds the same one the routes resolve.
        assert watcher._store is store

        from starlette.requests import Request

        # A real Request whose scope carries the app (request.app reads
        # scope["app"]); _get_library_store only touches request.app.
        req = Request({"type": "http", "method": "GET", "path": "/", "app": app, "state": {}})
        route_store = await _get_library_store(req)
        assert route_store is store, (
            "routes resolved a different LibraryStore than the watcher"
        )

        # One canonical db path (the routes' convention), not a second db.
        assert Path(store.db_path) == data_dir / "library.db", (
            f"watcher store db_path {store.db_path} != routes' {data_dir / 'library.db'}"
        )