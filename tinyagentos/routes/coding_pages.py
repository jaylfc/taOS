"""The text of a coding session, one page at a time.

A device with ``sessions:content`` asks; the collector on the session's machine
answers. Whose session it is, is looked up again for every page, and an admin
sees no more than anybody else. Nothing is stored or logged.
"""
from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import JSONResponse

from tinyagentos.coding_live import pages
from tinyagentos.coding_live.containers import still_stands
from tinyagentos.coding_live.limits import page_limited, page_work_limited
from tinyagentos.coding_live.store import CREDENTIAL_PREFIX
from tinyagentos.device_auth import device_scope, extract_bearer
from tinyagentos.device_scopes import SESSIONS_CONTENT

router = APIRouter()

_COLLECTOR = "/api/coding-sessions/collector/pages"
_PRIVATE = {"Cache-Control": "no-store"}


async def _collector(request: Request) -> dict | JSONResponse:
    token = extract_bearer(request)
    who = (await request.app.state.coding_live_store.by_credential(token)
           if token and token.startswith(CREDENTIAL_PREFIX) else None)
    if who is None or request.app.state.auth.get_user_by_id(who["user_id"]) is None \
            or not await still_stands(request.app.state, who):
        return JSONResponse({"error": "invalid_collector_credential"}, status_code=401)
    if who["approved_at"] is None:
        return JSONResponse({"error": "waiting_for_approval"}, status_code=403)
    return page_work_limited(request, who["user_id"]) or who


@router.post(_COLLECTOR + "/next")
async def next_ask(request: Request):
    who = await _collector(request)
    if isinstance(who, JSONResponse):
        return who
    # The device listener stops with the server. One that never ran says nothing about it.
    running = getattr(request.app.state, "device_tls_running", None)
    going = running if running is not None and running() else (lambda: True)
    return await pages.relay(request.app.state).next(who["collector_id"], going) or {"ask": None}


@router.post(_COLLECTOR + "/answer")
async def answer(request: Request):
    who = await _collector(request)
    if isinstance(who, JSONResponse):
        return who
    body = bytearray()
    async for chunk in request.stream():
        body += chunk
        if len(body) > pages.MAX_BODY_BYTES:
            return JSONResponse({"error": "payload_too_large"}, status_code=413)
    try:
        given = pages.parse_answer(bytes(body))
    except pages.InvalidAnswer:
        return JSONResponse({"error": "invalid_answer"}, status_code=422)
    return {"ok": pages.relay(request.app.state).answer(who["collector_id"], given)}


@router.get("/api/device/v1/coding-sessions/{session_id}/messages")
async def messages(
    session_id: str, request: Request,
    before: Annotated[pages.Place | None, Query()] = None,
    after: Annotated[pages.Place | None, Query()] = None,
    device: dict = Depends(device_scope(SESSIONS_CONTENT)),
):
    if (limited := page_limited(request, device["user_id"])) is not None:
        return limited
    if before is not None and after is not None:
        return JSONResponse({"error": "before_or_after"}, status_code=422)
    where = await request.app.state.coding_live_store.where_is(device["user_id"], session_id)
    if where is None:
        return JSONResponse({"error": "not_found"}, status_code=404)
    who, online, key = where
    if not online or not await still_stands(request.app.state, who):
        return JSONResponse({"error": "not_reachable"}, status_code=504)
    try:
        got = await pages.relay(request.app.state).ask(
            who["collector_id"], {**key, "before": before, "after": after})
    except pages.NotReachable:
        return JSONResponse({"error": "not_reachable"}, status_code=504)
    if got.error is not None:
        return JSONResponse({"error": got.error}, status_code=409, headers=_PRIVATE)
    page = got.page.model_dump(exclude={"entries"})
    page["entries"] = [e.model_dump(exclude_defaults=True) for e in got.page.entries]
    return JSONResponse(page, headers=_PRIVATE)
