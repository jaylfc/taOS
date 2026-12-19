"""Per-source storage cap routes (taOS #2057).

Exposes the per-source cap configuration and the resume trigger that the
``library_cap`` module implements. Kept in its own router module because
``routes/library.py`` is over the file-size ratchet baseline and cannot grow;
the router is mounted next to the library router in ``routes/__init__.py``.

Endpoints:
- GET  /api/library/source-caps        - per-source cap config + usage
- PUT  /api/library/source-caps        - set the default / a source's cap
                                         (admin); a raise auto-resumes
- POST /api/library/source-caps/resume - manual resume of paused downloads
"""
from __future__ import annotations

import logging

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse

from tinyagentos import library_cap
from tinyagentos.auth_context import require_admin
from tinyagentos.routes.library import _get_library_store, _library_dir

logger = logging.getLogger(__name__)

router = APIRouter()


@router.get("/api/library/source-caps")
async def get_source_caps(request: Request):
    """Return the per-source cap configuration: the global default cap and the
    per-source override map."""
    store = await _get_library_store(request)
    settings = await library_cap.get_source_cap_settings(store)
    return {
        "default_cap_bytes": settings["default_cap_bytes"],
        "overrides": settings["overrides"],
    }


@router.put("/api/library/source-caps", dependencies=[Depends(require_admin)])
async def update_source_caps(request: Request):
    """Set the per-source cap from a JSON body.

    Admin-only (library-wide settings; a plain member must not change them for
    everyone - same rule as the global cap, #2060 review). Accepts either
    ``{"default_cap_bytes": <int>}`` to set the global per-source default, or
    ``{"source": <key>, "cap_bytes": <int>}`` to set (or, with a cap of 0,
    clear) one source's override. A raise or clear automatically resumes the
    downloads that source had paused.
    """
    store = await _get_library_store(request)
    try:
        body = await request.json()
    except Exception:
        return JSONResponse(
            {"error": "Request body must be JSON"}, status_code=400,
        )
    if not isinstance(body, dict):
        return JSONResponse(
            {"error": "Request body must be a JSON object"}, status_code=400,
        )
    storage_dir = _library_dir(request)
    try:
        if "source" in body:
            key = body.get("source")
            cap = body.get("cap_bytes")
            if not isinstance(key, str) or not key:
                return JSONResponse(
                    {"error": "'source' must be a non-empty string"},
                    status_code=400,
                )
            settings = await library_cap.set_source_cap(
                store, key, cap, storage_dir=storage_dir,
            )
        elif "default_cap_bytes" in body:
            settings = await library_cap.set_source_cap(
                store, None, body["default_cap_bytes"], storage_dir=storage_dir,
            )
        else:
            return JSONResponse(
                {"error": "Provide 'source' + 'cap_bytes' or 'default_cap_bytes'"},
                status_code=400,
            )
    except ValueError as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)
    return settings


@router.post("/api/library/source-caps/resume")
async def resume_source_caps(request: Request):
    """Manually resume heavy downloads paused at a per-source cap.

    The automatic resume fires when a cap is raised or cleared (the PUT above);
    this endpoint is the manual recovery for an operator who wants to retry the
    paused downloads without changing a cap. Accepts an optional ``source`` to
    resume only one source's paused downloads.
    """
    store = await _get_library_store(request)
    body = {}
    try:
        body = await request.json()
    except Exception:
        body = {}
    key = body.get("source") if isinstance(body, dict) else None
    storage_dir = _library_dir(request)
    resumed = await library_cap.resume_paused_for_source(
        store, storage_dir, changed_key=key,
    )
    return {"resumed": len(resumed), "items": [i["id"] for i in resumed]}