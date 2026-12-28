"""``POST /api/cluster/sso/node-saver`` (tsk-ygd2aw): a paired worker computer
asks for a screensaver key for the person logged in on it.

Authenticated like ``node-issue`` (worker HMAC, single-use nonce). Unlike it,
this never raises a link Decision and never links anybody: a screensaver that
starts by itself must not ask the owner anything.

The audit keeps only the newest rows and is shared with the real sign-ins, and
a refused computer asks again every few minutes. So a refusal is written when
its code is new for that computer account; every key that is issued is written.
The memory of it lasts as long as the process.
"""
from __future__ import annotations

import logging

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from tinyagentos.routes.cluster_sso_node import UID_MAX, UID_MIN, _audit, _authenticate, _err
from tinyagentos.saver_access import person_refusal
from tinyagentos.saver_tokens import TTL_SECONDS

logger = logging.getLogger(__name__)

router = APIRouter(tags=["cluster-sso"])

NODE_SAVER_PATH = "/api/cluster/sso/node-saver"
ACTIVITY_PATH = "/api/saver/v1/activity"
_REMEMBERED = 1000  # computer accounts whose last refusal is kept in mind

_DETAIL = {
    "unlinked": "this account is not linked to a person",
    "pending_approval": "waiting for the owner to approve this computer",
    "not_opted_in": "sign-in from this computer is off for this person",
    "switched_off": "the screensaver on this computer may not show agents",
}


async def _refusal_or_person(request: Request, node_did: str, uid: int) -> tuple[str | None, str]:
    state = request.app.state
    if not (UID_MIN <= uid < UID_MAX):
        return "unlinked", ""
    user_id = await state.sso.get_node_link(node_did=node_did, local_uid=uid)
    if user_id is None:
        asked = await state.sso.get_link_request(node_did=node_did, local_uid=uid)
        return ("pending_approval" if asked and asked["status"] == "pending" else "unlinked"), ""
    code = await person_refusal(state, node_did, uid, user_id)
    if code in (None, "switched_off"):  # Settings shows that the computer still asks
        await state.sso.saver_seen(node_did=node_did, local_uid=uid, user_id=user_id)
    return code, user_id


def _is_news(memory: dict, account: tuple[str, int], code: str) -> bool:
    """True when *code* is not the last refusal noted for *account*."""
    if memory.get(account) == code:
        return False
    memory.pop(account, None)
    while len(memory) >= _REMEMBERED:
        del memory[next(iter(memory))]
    memory[account] = code
    return True


@router.post(NODE_SAVER_PATH)
async def node_saver(request: Request):
    got = await _authenticate(request)
    if isinstance(got, JSONResponse):
        return got
    node_did, _name, _fp, body = got
    sso, uid = request.app.state.sso, body["local_uid"]
    try:
        code, user_id = await _refusal_or_person(request, node_did, uid)
    except Exception:  # noqa: BLE001 - a check that cannot be made counts as no
        logger.warning("screensaver key: could not check, refused", exc_info=True)
        return _err("unavailable", 503)
    state = request.app.state
    memory = state.saver_refusals = getattr(state, "saver_refusals", {})
    if code is not None:
        if _is_news(memory, (node_did, uid), code):
            await _audit(sso, node_did, "saver_refused", user_id=user_id, code=code)
        return _err(code, 403, _DETAIL[code])
    key, _grant = request.app.state.saver_tokens.mint(user_id=user_id, node_did=node_did, local_uid=uid)
    memory.pop((node_did, uid), None)
    await _audit(sso, node_did, "saver_issued", user_id=user_id)
    return JSONResponse(
        {"key": key, "expires_in": TTL_SECONDS, "path": ACTIVITY_PATH, "user_id": user_id},
        headers={"Cache-Control": "no-store"},
    )
