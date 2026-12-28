"""``GET /api/saver/v1/activity?locked=0|1&lock=<32 hex>&boot=&after=``
(tsk-ygd2aw): the one address a screensaver key opens.

Exempt from session auth by method and path, because it checks the key itself:
only a ``tsaver_`` key in the ``Authorization`` header counts. That all still
stands is checked at every request, and whatever cannot be checked or read
counts as no. The server picks the level from the person's row; the program
only says whether the computer is locked and can never ask for more.
"""
from __future__ import annotations

import logging
import re

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from tinyagentos import saver_cards, saver_view
from tinyagentos.activity.tokens import TokenRate
from tinyagentos.activity.view import answer, people
from tinyagentos.device_scopes import ACTIVITY_READ, AGENTS_READ, SESSIONS_READ
from tinyagentos.routes.cluster_sso_saver import ACTIVITY_PATH
from tinyagentos.saver_access import node_is_live, person_refusal
from tinyagentos.sso_saver_store import level_for

logger = logging.getLogger(__name__)

router = APIRouter(tags=["cluster-sso"])

_RIGHTS = frozenset({AGENTS_READ, SESSIONS_READ, ACTIVITY_READ})
_LOCK = re.compile(r"^[0-9a-f]{32}$")
_NO_STORE = {"Cache-Control": "no-store"}


def _no(code: str, status: int) -> JSONResponse:
    return JSONResponse({"error": code}, status_code=status, headers=_NO_STORE)


def _key(request: Request) -> str | None:
    scheme, _, value = request.headers.get("authorization", "").partition(" ")
    return value.strip() if scheme.lower() == "bearer" else None


async def _stands(state, grant) -> bool:
    if not await node_is_live(state, grant.node_did):
        return False
    if await state.sso.get_node_link(node_did=grant.node_did, local_uid=grant.local_uid) != grant.user_id:
        return False
    return await person_refusal(state, grant.node_did, grant.local_uid, grant.user_id) is None


def _tokens(state, owner: str) -> dict:
    """The model servers belong to the hub, not to one person: only an admin sees how busy they are."""
    if not (state.auth.get_user_by_id(owner) or {}).get("is_admin"):
        return {}
    counter = getattr(state, "token_rate", None)
    if counter is None:
        counter = state.token_rate = TokenRate()
    rate = counter.rate(state.config.backends or [], getattr(state, "http_client", None))
    return {} if rate is None else {"tokens": {"rate": rate}}


async def _build(request: Request, grant, locked: bool, lock: str, boot: str | None, after: int | None) -> dict:
    state, owner = request.app.state, grant.user_id
    row = await state.sso.get_saver(node_did=grant.node_did, local_uid=grant.local_uid, user_id=owner)
    level = level_for(row, locked=locked)
    who = await people(request, owner)
    if who.names:
        await state.activity_bus.read(sorted(who.everybody))
    told = answer(state.activity_feed, who, owner, _RIGHTS, boot, after)
    names = saver_view.shown_agents(told)
    rows = await saver_cards.devices_rows(request, owner, names)
    asking = await saver_cards.questions(state, who, owner, names)
    sessions = await saver_cards.own_sessions(state, who, owner, rows)
    body = saver_view.readable(told, saver_cards.agent_nodes(names, rows, asking, sessions), facts=level == "all")

    def new_id(real: str) -> str:
        # Open and without a lock value, the ids last as long as the key.
        return state.saver_tokens.hidden_id(lock or grant.key_hash, real)

    if level == "none":
        return {**saver_view.nameless(body, new_id), "level": level}
    body["cards"] = saver_cards.question_cards(asking, text=level == "all") \
        + saver_cards.work_cards(sessions, asking, text=level == "all")
    if level == "all":
        body["cards"] += await saver_cards.line_cards(state, owner, rows)
        body.update(_tokens(state, owner))
    if locked:
        body = saver_view.hidden(body, new_id)
    return {**body, "level": level}


@router.get(ACTIVITY_PATH)
async def saver_activity(request: Request):
    state = request.app.state
    grant = state.saver_tokens.resolve(_key(request))
    if grant is None:
        return _no("unauthorized", 401)
    if not state.saver_tokens.allow(grant):
        return _no("too_many_requests", 429)
    try:
        if not await _stands(state, grant):
            return _no("refused", 403)
    except Exception:  # noqa: BLE001 - a check that cannot be made counts as no
        logger.warning("screensaver: could not check, refused", exc_info=True)
        return _no("unavailable", 503)
    query = request.query_params
    locked = query.getlist("locked") != ["0"]  # anything but one "0" is locked
    lock, boot, after = query.get("lock") or "", query.get("boot"), query.get("after")
    if (lock and not _LOCK.match(lock)) or (locked and not lock) or (boot is not None and len(boot) > 32) \
            or (after is not None and not (after.isdecimal() and len(after) <= 18)):
        return _no("bad_request", 400)
    try:
        body = await _build(request, grant, locked, lock, boot, None if after is None else int(after))
    except Exception:  # noqa: BLE001 - half an answer could show more than it may
        logger.warning("screensaver: could not read the activity", exc_info=True)
        return _no("unavailable", 503)
    return JSONResponse(body, headers=_NO_STORE)
