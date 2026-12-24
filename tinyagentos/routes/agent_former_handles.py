"""Former handles of registry agents: showing them, releasing one, and what
has to happen when a handle changes.  Mounted by ``routes/agent_registry``.
"""
from __future__ import annotations

import logging

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse

from tinyagentos.auth_context import CurrentUser, current_user
from tinyagentos.projects.a2a import backfill_all

logger = logging.getLogger(__name__)

router = APIRouter()


async def with_former_handles(store, records):
    """Add ``former_handles`` to one registry record or to a list of them."""
    former = await store.former_handles_by_agent()
    if isinstance(records, dict):
        return {**records, "former_handles": former.get(records["canonical_id"], [])}
    return [{**r, "former_handles": former.get(r["canonical_id"], [])} for r in records]


async def after_rename(request: Request, before: dict, updated: dict) -> dict:
    """Bring project channels to the new handle at once, without a restart."""
    state = request.app.state
    if updated.get("handle") != before.get("handle"):
        channels = getattr(state, "chat_channels", None)
        projects = getattr(state, "project_store", None)
        if channels is not None and projects is not None:
            # Best effort: the rename is already saved and the old handle still
            # reaches the agent, so a sync failure must not fail the request.
            try:
                await backfill_all(
                    channels, projects, config=state.config,
                    agent_registry=state.agent_registry,
                )
            except Exception:  # noqa: BLE001
                logger.warning(
                    "channel resync after renaming %s failed",
                    updated.get("canonical_id"), exc_info=True,
                )
    return await with_former_handles(state.agent_registry, updated)


@router.delete("/api/agents/registry/{canonical_id}/former-handles/{handle}")
async def release_former_handle(
    request: Request,
    canonical_id: str,
    handle: str,
    user: CurrentUser = Depends(current_user),
):
    """Give up a former handle early, so another agent may take it.

    The agent's owner or an admin; anyone else gets the same 404 as an unknown id.
    """
    store = request.app.state.agent_registry
    record = await store.get(canonical_id)
    if record is None or (not user.is_admin and user.user_id != record["user_id"]):
        return JSONResponse({"error": "not found"}, status_code=404)
    if not await store.release_former_handle(canonical_id, handle):
        return JSONResponse(
            {"error": "this agent does not hold that former handle"}, status_code=404
        )
    logger.info("former handle of %s released by %s", canonical_id, user.user_id)
    return await with_former_handles(store, record)
