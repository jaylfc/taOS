"""The person's own switches for the screensaver of a paired computer
(tsk-ygd2aw). A signed-in session with CSRF only, and only their own rows:
no agent, no device, no host token and no admin bypass.

Included into ``cluster_sso.approvals_router``, which carries the CSRF check.
"""
from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, StrictBool

from tinyagentos.device_link_policy import require_owner_session

router = APIRouter(tags=["cluster-sso"])

_Level = Literal["all", "names", "none"]


class SaverIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    shown: StrictBool | None = None
    open_level: _Level | None = None
    locked_level: _Level | None = None


def _view(row: dict) -> dict:
    parts = row["node_did"].split(":")
    return {
        "node_did": row["node_did"],
        "computer": parts[1] if len(parts) == 3 else row["node_did"],
        "local_uid": row["local_uid"],
        "shown": row["shown"] == 1,
        "open_level": row["open_level"],
        "locked_level": row["locked_level"],
        "last_seen": row["last_seen"],
    }


@router.get("/api/settings/cluster-sso/savers")
async def list_savers(request: Request):
    user_id = await require_owner_session(request)
    sso = getattr(request.app.state, "sso", None)
    if sso is None:
        return JSONResponse({"error": "unavailable"}, status_code=503)
    return {"savers": [_view(r) for r in await sso.list_savers(user_id=user_id)]}


@router.put("/api/settings/cluster-sso/savers/{node_did}/{local_uid}")
async def set_saver(request: Request, node_did: str, local_uid: int, body: SaverIn):
    user_id = await require_owner_session(request)
    changes = body.model_dump(exclude_unset=True)
    if not changes or None in changes.values():
        return JSONResponse({"error": "bad_request", "detail": "nothing to change"}, status_code=400)
    sso = getattr(request.app.state, "sso", None)
    if sso is None:
        return JSONResponse({"error": "unavailable"}, status_code=503)
    if not await sso.set_saver(node_did=node_did, local_uid=local_uid, user_id=user_id, **changes):
        return JSONResponse({"error": "not_found"}, status_code=404)
    await sso.record_audit(node_did=node_did, user_id=user_id, outcome="saver_settings")
    return _view(await sso.get_saver(node_did=node_did, local_uid=local_uid, user_id=user_id))
