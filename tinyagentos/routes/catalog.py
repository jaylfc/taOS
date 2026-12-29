"""Session Catalog API routes — timeline browsing and pipeline control."""

from __future__ import annotations

import logging
import re
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse

from taosmd import SessionCatalog, CatalogPipeline

from tinyagentos.auth_context import require_admin

logger = logging.getLogger(__name__)

# The catalog holds the sessions of the whole house and its entries carry no
# owner, so there is nobody but an admin to show them to.
router = APIRouter(tags=["catalog"], dependencies=[Depends(require_admin)])

# Paths on this machine: of no use to a client.
_HOST_PATH_KEYS = frozenset({"archive_file", "split_file", "split_files"})


def _without_host_paths(answer):
    """The answer without the keys that name files on the controller."""
    if isinstance(answer, dict):
        return {k: _without_host_paths(v) for k, v in answer.items() if k not in _HOST_PATH_KEYS}
    if isinstance(answer, list):
        return [_without_host_paths(v) for v in answer]
    return answer

_DATE_RE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")


def _is_calendar_date(value) -> bool:
    """True only for a real ``YYYY-MM-DD`` date.

    The pipeline splits the date on ``-`` and joins the parts into archive and
    session paths (taosmd ``SessionCatalog.split_day``), so a value such as
    ``../../x/y-z-w`` would read and write outside the data dir.
    """
    if not isinstance(value, str) or not _DATE_RE.fullmatch(value):
        return False
    try:
        datetime.strptime(value, "%Y-%m-%d")
    except ValueError:
        return False
    return True


async def _get_catalog(request: Request) -> SessionCatalog:
    """Get or create session catalog from app state."""
    catalog = getattr(request.app.state, "session_catalog", None)
    if catalog is None:
        from pathlib import Path
        data_dir = getattr(request.app.state, "data_dir", Path("data"))
        catalog = SessionCatalog(
            db_path=data_dir / "session-catalog.db",
            archive_dir=data_dir / "archive",
            sessions_dir=data_dir / "sessions",
        )
        await catalog.init()
        request.app.state.session_catalog = catalog
    return catalog


@router.get("/api/memory/catalog/stats")
async def catalog_stats(request: Request):
    try:
        catalog = await _get_catalog(request)
        return await catalog.stats()
    except Exception:
        logger.exception("session catalog: stats failed")
        return JSONResponse({"error": "The session catalog could not be read."}, status_code=500)


@router.get("/api/memory/catalog/date/{date}")
async def catalog_date(date: str, request: Request):
    catalog = await _get_catalog(request)
    sessions = await catalog.lookup_date(date)
    return _without_host_paths(sessions)


@router.get("/api/memory/catalog/range")
async def catalog_range(start: str, end: str, request: Request):
    catalog = await _get_catalog(request)
    sessions = await catalog.lookup_range(start, end)
    return _without_host_paths(sessions)


@router.get("/api/memory/catalog/search")
async def catalog_search(q: str, request: Request, limit: int = 20):
    catalog = await _get_catalog(request)
    return _without_host_paths(await catalog.search_topic(q, limit=limit))


@router.get("/api/memory/catalog/session/{session_id}")
async def catalog_session(session_id: int, request: Request):
    catalog = await _get_catalog(request)
    session = await catalog.get_session(session_id)
    if not session:
        raise HTTPException(404, "Session not found")
    return _without_host_paths(session)


@router.get("/api/memory/catalog/session/{session_id}/context")
async def catalog_session_context(session_id: int, request: Request):
    catalog = await _get_catalog(request)
    ctx = await catalog.get_session_context(session_id)
    if not ctx:
        raise HTTPException(404, "Session not found")
    return _without_host_paths(ctx)


@router.get("/api/memory/catalog/recent")
async def catalog_recent(request: Request, limit: int = 20):
    catalog = await _get_catalog(request)
    return _without_host_paths(await catalog.recent(limit=limit))


@router.post("/api/memory/catalog/index")
async def catalog_index(request: Request):
    """Trigger indexing for a date or date range."""
    body = await request.json()
    date = body.get("date")
    start_date = body.get("start_date")
    end_date = body.get("end_date")
    force = body.get("force", False)
    for value in (date, start_date, end_date):
        if value and not _is_calendar_date(value):
            return JSONResponse({"error": "dates must be YYYY-MM-DD"}, status_code=400)

    from pathlib import Path
    data_dir = getattr(request.app.state, "data_dir", Path("data"))

    pipeline = CatalogPipeline(
        archive_dir=data_dir / "archive",
        sessions_dir=data_dir / "sessions",
        catalog_db=data_dir / "session-catalog.db",
        crystals_db=data_dir / "crystals.db",
        kg_db=data_dir / "knowledge-graph.db",
    )
    await pipeline.init()

    try:
        if date:
            result = await pipeline.index_day(date, force=force)
        elif start_date and end_date:
            result = await pipeline.index_range(start_date, end_date, force=force)
        else:
            result = await pipeline.index_yesterday()
        return _without_host_paths(result)
    finally:
        await pipeline.close()


@router.post("/api/memory/catalog/rebuild")
async def catalog_rebuild(request: Request):
    """Rebuild entire catalog from archives."""
    from pathlib import Path
    data_dir = getattr(request.app.state, "data_dir", Path("data"))

    pipeline = CatalogPipeline(
        archive_dir=data_dir / "archive",
        sessions_dir=data_dir / "sessions",
        catalog_db=data_dir / "session-catalog.db",
        crystals_db=data_dir / "crystals.db",
        kg_db=data_dir / "knowledge-graph.db",
    )
    await pipeline.init()
    try:
        return _without_host_paths(await pipeline.rebuild())
    finally:
        await pipeline.close()
