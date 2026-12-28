"""Collector credentials, and the one route such a credential can call.

A signed-in person creates, approves and revokes; "signed in" means a session
cookie, not the host token, an agent token or a device token. The sync route is
exempt from the session gate and checks the collector credential itself: it
takes owner and machine from it and never reads ``request.state``.
"""
from __future__ import annotations

import re

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, field_validator

from tinyagentos.activity.answers import record_answers
from tinyagentos.coding_live import wire
from tinyagentos.coding_live.containers import remember_off, still_stands, with_containers
from tinyagentos.coding_live.limits import sync_limited
from tinyagentos.coding_live.store import CREDENTIAL_PREFIX, SyncRefused
from tinyagentos.device_auth import extract_bearer
from tinyagentos.device_removal import CHANGED, announce
from tinyagentos.device_scopes import device_tls_port
from tinyagentos.request_sweep import answered_requests

router = APIRouter()

SYNC_PATH = "/api/coding-sessions/collector/sync"
_CREDENTIALS = "/api/coding-sessions/collector/credentials"
_MACHINE = re.compile(r"[A-Za-z0-9][A-Za-z0-9 ._-]{0,63}")


def signed_in_person(request: Request) -> str:
    """The user id behind a session cookie, or 401/403."""
    via = getattr(request.state, "via", None)
    user_id = getattr(request.state, "user_id", None)
    if not user_id:
        raise HTTPException(status_code=401, detail="authentication required")
    if via != "session":
        raise HTTPException(status_code=403, detail="a signed-in person is required")
    return user_id


def _pin(request: Request) -> dict | None:
    """The certificate fingerprint and port a collector pins, or None while the
    secure device port is not running."""
    fingerprint = getattr(request.app.state, "device_tls_fingerprint", None)
    running = getattr(request.app.state, "device_tls_running", None)
    if not fingerprint or running is None or not running():
        return None
    return {"server_cert_fingerprint": fingerprint, "tls_port": device_tls_port()}


def _no_port() -> JSONResponse:
    return JSONResponse({"error": "the secure device port is not running"}, status_code=503)


class CollectorIn(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    machine: str

    @field_validator("machine")
    @classmethod
    def _name(cls, v: str) -> str:
        if not _MACHINE.fullmatch(v) or v != " ".join(v.split()):
            raise ValueError("letters, digits, space, dot, dash and underscore, at most 64")
        return v


def _not_found() -> JSONResponse:
    return JSONResponse({"error": "not found"}, status_code=404)


@router.post(_CREDENTIALS, status_code=201)
async def create_credential(
    body: CollectorIn, request: Request, user_id: str = Depends(signed_in_person)
):
    if (pin := _pin(request)) is None:
        return _no_port()
    made = await request.app.state.coding_live_store.create_collector(user_id, body.machine)
    if made is None:
        return JSONResponse(
            {"error": "machine already has a credential, or too many machines"}, status_code=409)
    return {**made, **pin}  # the only time the credential is readable


@router.get(_CREDENTIALS)
async def list_credentials(request: Request, user_id: str = Depends(signed_in_person)):
    store = request.app.state.coding_live_store
    lines = await store.list_collectors(user_id, with_allowed=True)
    return {"collectors": await with_containers(request.app.state, user_id, lines)}


@router.post(_CREDENTIALS + "/{collector_id}/approve")
async def approve_credential(
    collector_id: str, request: Request, user_id: str = Depends(signed_in_person)
):
    if (pin := _pin(request)) is None:
        return _no_port()
    if not await request.app.state.coding_live_store.approve(user_id, collector_id):
        return _not_found()
    return {"approved": True, **pin}


@router.delete(_CREDENTIALS + "/{collector_id}")
async def revoke_credential(
    collector_id: str, request: Request, user_id: str = Depends(signed_in_person)
):
    store = request.app.state.coding_live_store
    switched = await remember_off(request.app.state, user_id, collector_id)
    if switched:  # after the flag: an issue under way sees it or is ended here
        await store.end_where("container_id", switched)
    answered = await answered_requests(request.app.state, user_id)
    if not (await store.cancel_requests(user_id, collector_id, answered) or switched):
        return _not_found()
    await announce(request.app.state, user_id, CHANGED, "")
    return {"revoked": True}


async def _capped_body(request: Request) -> bytes | None:
    """The body, or None as soon as it passes the limit."""
    body = bytearray()
    async for chunk in request.stream():
        body += chunk
        if len(body) > wire.MAX_BODY_BYTES:
            return None
    return bytes(body)


@router.post(SYNC_PATH)
async def collector_sync(request: Request):
    store = request.app.state.coding_live_store
    token = extract_bearer(request)
    who = (
        await store.by_credential(token)
        if token and token.startswith(CREDENTIAL_PREFIX) else None
    )
    if who is None or request.app.state.auth.get_user_by_id(who["user_id"]) is None \
            or not await still_stands(request.app.state, who):
        return JSONResponse({"error": "invalid_collector_credential"}, status_code=401)
    if who["approved_at"] is None:
        return JSONResponse({"error": "waiting_for_approval"}, status_code=403)
    if (limited := sync_limited(request, who["user_id"])) is not None:
        return limited
    try:
        body = await _capped_body(request)
        if body is None:
            raise SyncRefused(413, "payload_too_large", limit_bytes=wire.MAX_BODY_BYTES)
        message = wire.parse(body)
        held = await store.apply(who["collector_id"], message)
        await record_answers(request.app.state, who, message)
    except wire.TooManySessions:
        refusal = SyncRefused(413, "too_many_sessions", limit=wire.MAX_SESSIONS)
    except wire.InvalidMessage as exc:
        refusal = SyncRefused(422, "invalid_message", field=exc.field)
    except SyncRefused as exc:
        refusal = exc
    else:
        takes = ["activity", "answers"]
        if await store.limits_on(who["user_id"]):
            takes.append("limits")  # the collector sets itself up only on seeing this
        return {"ok": True, "sessions": held, "takes": takes}
    if refusal.status in (413, 422):
        await store.mark_refused(who["collector_id"], who["syncs"])
    return JSONResponse(refusal.body, status_code=refusal.status)
