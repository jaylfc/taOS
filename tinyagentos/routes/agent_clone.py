"""Clone-from-archive route (jaylfc/taOS#126).

A small dedicated router so the clone endpoint does not grow the baselined
``routes/agents.py`` (lead ruling on tsk-mrtjby, 2026-12-11). The clone logic
lives in ``tinyagentos/agent_archive_clone.py``; this module is only the HTTP
surface plus the archive-ownership check.

Mounted transitively through ``routes/agent_versions.py`` (an already-mounted,
unbaselined agent router with a plain ``APIRouter()``), so
``routes/__init__.py`` stays at its baseline and no new ``_mount`` line is
needed.
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse

from tinyagentos.agent_archive_clone import clone_archived
from tinyagentos.auth_context import CurrentUser, current_user, require_agent_owner_or_admin

router = APIRouter()


def _archived_registry_id(entry: dict) -> str:
    """The registry id that owns an archive entry.

    The entry ``id`` is the agent's config id, which the registry does not
    know, and the slug can be reused by a later agent, so only the canonical
    id saved at deploy counts. An entry without one is admin-only. Mirrors the
    helper in ``routes/agents.py`` so the clone route applies the same archive
    ownership rule as restore/purge without importing that baselined module.
    """
    original = entry.get("original")
    return (original.get("registry_canonical_id") or "") if isinstance(original, dict) else ""


def _archive_owner_id(request: Request, archive_id: str) -> str:
    """``_archived_registry_id`` of the archive entry *archive_id*, or ``""``.

    A per-agent local token is marked admin, which would skip the ownership
    check, and an agent has no business cloning an archive.
    """
    if getattr(request.state, "agent_name", None):
        raise HTTPException(status_code=403, detail="forbidden")
    entry = next((a for a in request.app.state.config.archived_agents if a.get("id") == archive_id), None)
    return _archived_registry_id(entry) if entry else ""


@router.post("/api/agents/{name}/archive/{archive_id}/clone")
async def clone_archived_agent(
    request: Request, name: str, archive_id: str, user: CurrentUser = Depends(current_user)
):
    """Clone an archived agent into a NEW identity (new system id, source link,
    memory copied not shared). See jaylfc/taOS#126. The source archive stays
    intact; the clone is added stopped and is never auto-deployed."""
    await require_agent_owner_or_admin(request, user, _archive_owner_id(request, archive_id), exact=True)
    result = await clone_archived(request, archive_id)
    if "error" in result:
        return JSONResponse({"error": result["error"]}, status_code=result["status_code"])
    return result