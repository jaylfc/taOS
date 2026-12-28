"""Watched-folder config routes for the Library ingestor (taOS #128, tsk-7tvmao).

Separate module so the new config endpoints do not grow the baselined
``tinyagentos/routes/library.py`` (685). Mounted in ``routes/__init__.py``
alongside the library router.

GET /api/library/watched-folder  -> {"watched_dir": "..."} ("" when unset)
PUT /api/library/watched-folder  -> set the watched folder (admin-only)
"""

from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse

from tinyagentos.auth_context import require_admin
from tinyagentos.routes.library import _library_dir

router = APIRouter()


def _watcher_config_path(request: Request) -> Path:
    return _library_dir(request) / "watcher_config.json"


@router.get("/api/library/watched-folder")
async def get_watched_folder(request: Request):
    """Return the configured watched folder (empty string when unset)."""
    from tinyagentos.library_watcher import LibraryWatcher

    cfg = LibraryWatcher(
        None, _library_dir(request), Path("."), _watcher_config_path(request),
    ).load_config()
    return {"watched_dir": cfg.get("watched_dir", "")}


@router.put("/api/library/watched-folder", dependencies=[Depends(require_admin)])
async def set_watched_folder(request: Request):
    """Set the watched folder the ingestor monitors (admin-only)."""
    try:
        body = await request.json()
    except Exception:
        return JSONResponse({"error": "Request body must be JSON"}, status_code=400)
    watched = (body or {}).get("watched_dir", "") if isinstance(body, dict) else ""
    if not isinstance(watched, str) or not watched.strip():
        return JSONResponse(
            {"error": "watched_dir must be a non-empty string"}, status_code=400,
        )
    from tinyagentos.library_watcher import LibraryWatcher

    target = Path(watched.strip())
    w = LibraryWatcher(None, _library_dir(request), target, _watcher_config_path(request))
    w.save_config(watched_dir=watched.strip())
    # Apply live if the watcher is running on this app.
    live = getattr(request.app.state, "library_watcher", None)
    if live is not None:
        await live.retarget(target)
    return {"watched_dir": watched.strip(), "status": "saved"}