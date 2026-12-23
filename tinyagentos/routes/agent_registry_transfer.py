"""Admin routes that move agent registry rows between controllers.

GET  /api/agents/registry/export      - this machine's registry as a versioned JSON document
POST /api/agents/registry/import      - insert an export's rows, canonical_ids unchanged (409 on any clash)
POST /api/agents/registry/mark-moved  - after a successful import: mark rows moved to the controller

All three are admin-only (admin session or the host local token; never an
agent token). The engine is tinyagentos/agent_registry_transfer.py; taosctl
wraps these as ``agent-registry export|import|mark-moved``.

Mounted BEFORE routes/agent_registry.py so ``/export`` is not captured by
``GET /api/agents/registry/{canonical_id}``.
"""
from __future__ import annotations

import socket
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from tinyagentos.agent_registry_transfer import (
    ImportConflict,
    TransferError,
    export_registry,
    import_registry,
    mark_moved,
    transfer_info,
)
from tinyagentos.auth_context import require_admin

router = APIRouter()


class ImportRequest(BaseModel):
    document: dict
    include_inactive: bool = False
    # Optional: give every imported row this owner. A user id is local to the
    # machine that minted it, so the controller's owner usually differs.
    owner_user_id: Optional[str] = None


class MarkMovedRequest(BaseModel):
    controller: str
    canonical_ids: list[str]


def _store(request: Request):
    store = getattr(request.app.state, "agent_registry", None)
    if store is None or store._db is None:
        raise HTTPException(status_code=503, detail="agent registry not ready")
    return store


def _conflict_summary(conflicts: list[dict]) -> str:
    parts = []
    for c in conflicts:
        if c["reason"] == "different_fields":
            parts.append(f"{c['canonical_id']} exists with different {', '.join(c['fields'])}")
        elif c["reason"] == "handle_taken":
            parts.append(f"{c['canonical_id']}: handle {c['handle']} is held by {c['held_by']}")
        else:
            parts.append(f"{c['canonical_id']}: sponsorship in {c['project_id']!r} differs")
    return f"nothing imported; {len(conflicts)} conflicting row(s): " + "; ".join(parts)


@router.get("/api/agents/registry/export", dependencies=[Depends(require_admin)])
async def export_route(request: Request, source: Optional[str] = None):
    try:
        return await export_registry(_store(request), source or socket.gethostname())
    except TransferError as exc:
        raise HTTPException(status_code=422, detail=str(exc))


@router.post("/api/agents/registry/import", dependencies=[Depends(require_admin)])
async def import_route(request: Request, body: ImportRequest):
    try:
        return await import_registry(
            _store(request),
            body.document,
            include_inactive=body.include_inactive,
            owner_user_id=body.owner_user_id,
        )
    except TransferError as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    except ImportConflict as exc:
        return JSONResponse(
            {"error": _conflict_summary(exc.conflicts), "conflicts": exc.conflicts},
            status_code=409,
        )


@router.post("/api/agents/registry/mark-moved", dependencies=[Depends(require_admin)])
async def mark_moved_route(request: Request, body: MarkMovedRequest):
    try:
        return await mark_moved(_store(request), body.controller, body.canonical_ids)
    except TransferError as exc:
        raise HTTPException(status_code=422, detail=str(exc))


async def moved_answer(store, canonical_id: str) -> JSONResponse:
    """The resolver's answer for a row that moved: where it lives now (410)."""
    moved_to = (await transfer_info(store, canonical_id)).get("moved_to", "")
    return JSONResponse(
        {"error": f"agent moved to {moved_to or 'another controller'}",
         "canonical_id": canonical_id, "status": "moved", "moved_to": moved_to},
        status_code=410,
    )
