"""Admin routes that move agent registry rows between controllers.

GET  /api/agents/registry/export      - this machine's registry as a versioned JSON document
POST /api/agents/registry/import      - insert an export's rows, canonical_ids unchanged (409 on any clash)
POST /api/agents/registry/mark-moved  - after a successful import: mark rows moved to the controller
POST /api/agents/registry/adopt       - make an imported row a local agent (config entry, tokens, grants)

All three are admin-only (admin session or the host local token; never an
agent token). The engine is tinyagentos/agent_registry_transfer.py; taosctl
wraps these as ``agent-registry export|import|mark-moved|adopt``; adopt's
engine is tinyagentos/agent_adopt.py.

Mounted BEFORE routes/agent_registry.py so ``/export`` is not captured by
``GET /api/agents/registry/{canonical_id}``.
"""
from __future__ import annotations

import logging
import socket
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict

from tinyagentos.agent_adopt import AdoptError, adopt_moved_agent

from tinyagentos.agent_registry_store import TOKEN_STORAGE_GUIDANCE
from tinyagentos.agent_registry_transfer import (
    ImportConflict,
    TransferError,
    export_registry,
    import_registry,
    mark_moved,
    transfer_info,
)
from tinyagentos.auth_context import require_admin

logger = logging.getLogger(__name__)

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


class AdoptRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    canonical_id: str
    # The config name (a slug); default: the slug inside the canonical_id.
    name: Optional[str] = None
    display_name: Optional[str] = None
    framework: Optional[str] = None
    model: Optional[str] = None
    fallback_models: list[str] = []
    memory_plugin: Optional[str] = "taosmd"
    memory_mode: Optional[str] = "both"
    soul_md: Optional[str] = None
    agent_md: Optional[str] = None
    host: Optional[str] = None
    color: Optional[str] = None
    emoji: Optional[str] = None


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


@router.post("/api/agents/registry/adopt", dependencies=[Depends(require_admin)])
async def adopt_route(request: Request, body: AdoptRequest):
    """Adopt a moved agent: config entry with its own canonical_id, tokens, grants.

    The registry JWT, local token and LLM key are in this response only; it is
    never cached and never replayed (no Idempotency-Key).
    """
    # Same plugin/mode rule as deploy, so an adopt cannot store a pair deploy refuses.
    from tinyagentos.routes.agents import _memory_selection_error

    _store(request)
    if body.memory_mode is None:
        # As deploy derives it: with no taOSmd plugin only "framework" is left.
        body.memory_mode = "framework" if body.memory_plugin in (None, "none") else "both"
    error = _memory_selection_error(body.memory_plugin, body.memory_mode)
    if error is not None:
        raise HTTPException(status_code=422, detail=error)
    actor = getattr(request.state, "user_id", None) or ""
    try:
        result = await adopt_moved_agent(request.app.state, body.model_dump(), actor)
    except AdoptError as exc:
        return JSONResponse({"error": exc.message}, status_code=exc.status)
    await _ensure_adopted_dm(request, result["name"])
    from tinyagentos.routes.agent_registry import _audit_governance

    await _audit_governance(
        request,
        action="adopt-moved",
        canonical_id=result["canonical_id"],
        actor_user_id=actor or "local-token",
        before_status="active",
        after_status="active",
        name=result["name"],
        imported_from=result["imported_from"],
    )
    return JSONResponse(
        {**result, "storage_guidance": TOKEN_STORAGE_GUIDANCE},
        headers={"Cache-Control": "no-store"},
    )


async def _ensure_adopted_dm(request: Request, name: str) -> None:
    """The 1:1 DM channel Messages opens, created as a deploy creates it.

    Never fatal: the adoption has happened and its secrets must reach the
    caller; a missing channel is logged, as on the deploy path.
    """
    from tinyagentos.agent_db import find_agent
    from tinyagentos.config import save_config_locked
    from tinyagentos.routes.agent_import import _ensure_dm_channel

    config = request.app.state.config
    entry = find_agent(config, name)
    if entry is None or entry.get("chat_channel_id"):
        return
    try:
        await _ensure_dm_channel(request, name, entry)
        if entry.get("chat_channel_id"):
            await save_config_locked(config, config.config_path)
    except Exception:  # noqa: BLE001 - see docstring
        logger.exception("adopt %s: DM channel not created", name)


async def moved_answer(store, canonical_id: str) -> JSONResponse:
    """The resolver's answer for a row that moved: where it lives now (410)."""
    moved_to = (await transfer_info(store, canonical_id)).get("moved_to", "")
    return JSONResponse(
        {"error": f"agent moved to {moved_to or 'another controller'}",
         "canonical_id": canonical_id, "status": "moved", "moved_to": moved_to},
        status_code=410,
    )
