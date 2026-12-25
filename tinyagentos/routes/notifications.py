from __future__ import annotations

import html
import json
import time
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from tinyagentos.account_cleanup import account_gone, remove_account_devices
from tinyagentos.agent_token_auth import check_agent_scope_for_project, registry_agent_caller
from tinyagentos.auth import get_current_user
from tinyagentos.notifications import DELIVERY_STYLES, VALID_LEVELS, OsIdConflict
from tinyagentos.rate_limit import MovingWindowLimiter
from tinyagentos.routes.auth import _require_admin

router = APIRouter()

# Per-canonical_id rate limit for agent notification posts: 10 per 10 minutes.
_AGENT_NOTIF_WINDOW_SECS = 600
_AGENT_NOTIF_MAX_PER_WINDOW = 10
_agent_notif_limiter = MovingWindowLimiter(_AGENT_NOTIF_MAX_PER_WINDOW, _AGENT_NOTIF_WINDOW_SECS)
_agent_notif_rate_hits = _agent_notif_limiter.hits


def _notif_user_id(request: Request) -> str:
    """Resolve the calling user the way the rest of the app does.

    AuthMiddleware sets ``request.state.user_id`` for BOTH the session cookie
    and the local token (``Authorization: Bearer <token>``, which it maps to
    the primary user), so browser sessions, ``taosctl`` and host scripts all
    resolve here. A cookie-only dependency such as ``get_current_user`` would
    401 every local-token caller. Same idiom as ``routes/event_stream.py`` and
    ``routes/desktop_control.py``.
    """
    uid = getattr(request.state, "user_id", None)
    if not uid:
        raise HTTPException(status_code=401, detail="Authentication required")
    return str(uid)


def _format_ts(ts: int) -> str:
    """Format a unix timestamp as a relative or short date string."""
    delta = int(time.time()) - ts
    if delta < 60:
        return "just now"
    if delta < 3600:
        return f"{delta // 60}m ago"
    if delta < 86400:
        return f"{delta // 3600}h ago"
    return f"{delta // 86400}d ago"


@router.get("/api/notifications")
async def list_notifications(request: Request, unread_only: bool = False):
    store = request.app.state.notifications
    # tsk-f75p3z: a registry JWT is accepted here (it used to 401), resolved
    # like _authorize_task_actor: a session wins, otherwise the Bearer must
    # carry notifications_write.  An agent reads back ONLY what it posted
    # (source ``agent:<canonical_id>``, stamped server-side by
    # create_notification), with the recipient's read flag, never the user's
    # other notifications.
    agent_cid = await registry_agent_caller(request, "notifications_write")
    if agent_cid is not None:
        return await store.list(unread_only=unread_only, source=f"agent:{agent_cid}")
    user_id = _notif_user_id(request)
    items = await store.list(unread_only=unread_only, user_id=user_id)
    # Return HTML for HTMX requests, JSON otherwise
    if request.headers.get("hx-request"):
        if not items:
            return HTMLResponse("<div style='padding:0.5rem; color:var(--pico-muted-color);'>No notifications</div>")
        html_parts = []
        for item in items:
            cls = "notif-item unread" if not item["read"] else "notif-item"
            level_icon = {"warning": "&#x26A0;&#xFE0F;", "error": "&#x274C;", "info": "&#x2139;&#xFE0F;"}.get(item["level"], "")
            # title and message are agent-supplied (the reason from
            # POST /api/broker/request lands here verbatim), so escape them at the HTML sink; the
            # JSON branch below still returns the raw text. level_icon is a
            # fixed entity literal and cls is derived from a bool.
            html_parts.append(
                f'<div class="{cls}">'
                f'<div class="notif-title">{level_icon} {html.escape(item["title"])}</div>'
                f'<div class="notif-meta">{html.escape(item["message"])} &middot; {_format_ts(item["timestamp"])}</div>'
                f'</div>'
            )
        return HTMLResponse("".join(html_parts))
    return items


class CreateNotificationRequest(BaseModel):
    title: str
    message: str
    level: str = "info"
    source: str = "system"
    data: dict | None = None


@router.post("/api/notifications")
async def create_notification(request: Request, body: CreateNotificationRequest):
    """Create a notification through the internal store.

    Human path (session/local token): admin-only via _require_admin.
    Agent path (registry JWT with notifications_write grant): the route
    verifies the JWT + grant + project binding. Delivery goes through the
    same store.add path so SSE and web-push fire.
    """
    # Check for the agent bearer token first so the dual-auth contract is
    # explicit: either path is valid, but the route decides which one applies.
    agent_cid = None
    auth_header = request.headers.get("authorization", "")
    if auth_header.lower().startswith("bearer "):
        presented = auth_header[7:].strip()
        if presented:
            try:
                agent_cid = await check_agent_scope_for_project(
                    request, "notifications_write", body.data.get("project_id") if body.data else None
                )
            except HTTPException:
                # Bad token, missing grant, or project mismatch: fall through
                # to the human path (which will 401/403 on its own merits).
                agent_cid = None

    if agent_cid is not None:
        # Agent path: rate-limit per canonical_id.
        if not _agent_notif_limiter.check(agent_cid):
            retry = _agent_notif_limiter.retry_after(agent_cid)
            return JSONResponse(
                {"error": "rate_limited", "retry_after": retry},
                status_code=429,
                headers={"Retry-After": str(max(1, int(retry)))},
            )

        # Enforce caps only on the agent path (after agent_cid is resolved).
        if len(body.title) > 120:
            raise HTTPException(status_code=422, detail="title must be at most 120 characters")
        if len(body.message) > 1000:
            raise HTTPException(status_code=422, detail="message must be at most 1000 characters")
        if body.data is not None and len(json.dumps(body.data).encode("utf-8")) > 4096:
            raise HTTPException(status_code=422, detail="data must be at most 4 KB serialized")

        # Level: agents may post info|warning only.
        if body.level not in ("info", "warning"):
            raise HTTPException(
                status_code=400,
                detail=f"agent may only post level info or warning, got {body.level!r}",
            )

        # Resolve the recipient user_id from the grant, NOT from the body.
        project_id = body.data.get("project_id") if body.data else None
        if project_id is not None:
            project = await request.app.state.project_store.get_project(project_id)
            if project is None:
                raise HTTPException(status_code=400, detail="project_id not found")
            user_id = project.get("user_id") or ""
            if not user_id:
                raise HTTPException(status_code=409, detail="project has no owner to notify")
        else:
            admins = [u for u in request.app.state.auth.list_users() if u.get("is_admin")]
            if not admins:
                raise HTTPException(status_code=409, detail="no admin to receive an OS-level notification")
            user_id = admins[0]["id"]

        # Source comes from the grant, NOT the body.
        source = f"agent:{agent_cid}"
        # Stamp from_agent on the data payload.
        data = dict(body.data) if body.data else {}
        data["from_agent"] = agent_cid

        store = request.app.state.notifications
        await store.add(
            title=body.title,
            message=body.message,
            level=body.level,
            source=source,
            data=data,
            user_id=user_id,
        )
        return {"ok": True}

    # Human path (session/local token): unchanged.
    ok, err = _require_admin(request)
    if not ok:
        return err
    if body.level not in VALID_LEVELS:
        raise HTTPException(
            status_code=400,
            detail=f"level must be one of {sorted(VALID_LEVELS)}",
        )
    store = request.app.state.notifications
    await store.add(
        title=body.title,
        message=body.message,
        level=body.level,
        source=body.source,
        data=body.data,
    )
    return {"ok": True}


# ---------------------------------------------------------------------------
# OS (freedesktop) notifications: POST /api/notifications/os
#
# The per-person desktop session's notification daemon (taos-notifyd) posts
# every Notify call it accepted here. Loopback only, as the signed-in person
# (session cookie, or the local token which maps to the primary person); the
# recipient is ALWAYS the caller, never a body field.
# ---------------------------------------------------------------------------

_OS_MAX_BODY_BYTES = 16 * 1024
_OS_RATE_MAX = 120          # per person
_OS_RATE_WINDOW_SECS = 60
_OS_MAX_AGE_SECS = 30 * 86400   # a buffered row may be at most this old
_OS_ID_PATTERN = r"^[A-Za-z0-9._:-]{1,64}$"
_OS_LEVELS = {"low": "info", "normal": "info", "critical": "warning"}


class _OsAction(BaseModel):
    model_config = ConfigDict(extra="forbid")
    key: str = Field(min_length=1, max_length=64)
    label: str = Field(max_length=128)


class OsNotificationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str = Field(pattern=_OS_ID_PATTERN)          # client-chosen, for idempotent retries
    app_name: str = Field(max_length=128)
    desktop_entry: str = Field(default="", max_length=128)
    summary: str = Field(max_length=256)
    body: str = Field(default="", max_length=2048)   # markup already stripped by the daemon
    urgency: str = Field(default="normal", pattern=r"^(low|normal|critical)$")
    category: str = Field(default="", max_length=64)
    icon: str = Field(default="", max_length=256)    # icon name or path, stored as given
    actions: list[_OsAction] = Field(default_factory=list, max_length=8)
    replaces: str | None = Field(default=None, pattern=_OS_ID_PATTERN)  # client id of the row to update
    expire_timeout_ms: int = Field(default=-1, ge=-1, le=86_400_000)
    transient: bool = False
    posted_at: int | None = None                     # when the app raised it (buffered rows arrive late)


def _os_source(req: OsNotificationRequest) -> str:
    slug = "".join(ch if ch.isalnum() or ch in "._-" else "-" for ch in (req.desktop_entry or req.app_name).lower())
    return "os:" + (slug.strip("-")[:48] or "app")


@router.post("/api/notifications/os")
async def post_os_notification(request: Request):
    user_id = getattr(request.state, "user_id", None)
    if not user_id or getattr(request.state, "agent_name", None):
        raise HTTPException(status_code=401, detail="Authentication required")
    client = request.client
    peer_ok = False
    if client is not None:
        try:
            import ipaddress
            peer_ok = ipaddress.ip_address(client.host).is_loopback
        except ValueError:
            peer_ok = False
    if not peer_ok or "x-forwarded-for" in request.headers or "forwarded" in request.headers:
        return JSONResponse({"error": "loopback_only"}, status_code=403)

    raw = b""
    async for chunk in request.stream():
        raw += chunk
        if len(raw) > _OS_MAX_BODY_BYTES:
            return JSONResponse({"error": "body_too_large", "limit": _OS_MAX_BODY_BYTES}, status_code=413)
    try:
        payload = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        return JSONResponse({"error": "malformed_json"}, status_code=400)
    try:
        req = OsNotificationRequest.model_validate(payload)
    except ValidationError as exc:
        return JSONResponse(
            {"error": "invalid", "detail": [{"loc": list(e["loc"]), "msg": e["msg"]} for e in exc.errors()]},
            status_code=422,
        )

    limiter = getattr(request.app.state, "os_notif_limiter", None)
    if limiter is None:
        limiter = request.app.state.os_notif_limiter = MovingWindowLimiter(_OS_RATE_MAX, _OS_RATE_WINDOW_SECS)
    if not limiter.check(str(user_id)):
        retry = limiter.retry_after(str(user_id))
        return JSONResponse(
            {"error": "rate_limited", "retry_after": retry},
            status_code=429,
            headers={"Retry-After": str(max(1, int(retry)))},
        )

    if req.transient:
        return {"id": None, "duplicate": False, "stored": False}

    now = int(time.time())
    posted = now if req.posted_at is None else min(max(req.posted_at, now - _OS_MAX_AGE_SECS), now)
    data = {"os": {
        "client_id": req.id,
        "app_name": req.app_name,
        "desktop_entry": req.desktop_entry,
        "urgency": req.urgency,
        "category": req.category,
        "icon": req.icon,
        "actions": [a.model_dump() for a in req.actions],
        "expire_timeout_ms": req.expire_timeout_ms,
    }}
    store = request.app.state.notifications
    # The fields that matter for a replay; posted_at and the id itself are not part of it.
    import hashlib
    digest = hashlib.sha256(json.dumps(
        req.model_dump(exclude={"id", "posted_at"}), sort_keys=True, separators=(",", ":")
    ).encode()).hexdigest()
    try:
        row_id, created = await store.add_os(
            user_id=str(user_id),
            client_id=req.id,
            title=req.summary or req.app_name,
            message=req.body,
            level=_OS_LEVELS[req.urgency],
            source=_os_source(req),
            data=data,
            timestamp=posted,
            replaces=req.replaces,
            digest=digest,
        )
    except OsIdConflict:
        return JSONResponse({"error": "id_reused_with_different_content"}, status_code=409)
    if row_id is None:
        return {"id": None, "duplicate": False, "stored": False, "reason": "muted"}
    return {"id": row_id, "duplicate": not created}


@router.get("/api/notifications/count", response_class=HTMLResponse)
async def notification_count(request: Request):
    user_id = _notif_user_id(request)
    store = request.app.state.notifications
    count = await store.unread_count(user_id=user_id)
    return f"<span class='notif-badge' data-count='{count}'>{count if count else ''}</span>"


@router.get("/api/notifications/archived")
async def list_archived_notifications(request: Request):
    """History view: dismissed notifications, newest first (nothing deleted)."""
    user_id = _notif_user_id(request)
    store = request.app.state.notifications
    return await store.list_archived(user_id=user_id)


@router.get("/api/notifications/history")
async def list_notification_history(request: Request):
    """Searchable notification history with filters and keyset paging.

    Query params:
      q: search title or message (literal % and _ via ESCAPE)
      source: repeatable, filter by source
      level: repeatable, filter by level
      since: epoch seconds, lower bound on timestamp
      until: epoch seconds, upper bound on timestamp
      state: all | unread | read | archived | active (default all)
      before: opaque cursor "<timestamp>:<id>" for keyset paging (strictly older)
      limit: page size 1..200 (default 50)
    Returns: {"items": [...], "next_before": "<cursor>" or null}
    """
    user_id = _notif_user_id(request)
    store = request.app.state.notifications

    q = request.query_params.get("q")
    sources = request.query_params.getlist("source")
    levels = request.query_params.getlist("level")
    since_raw = request.query_params.get("since")
    until_raw = request.query_params.get("until")
    state = request.query_params.get("state", "all")
    before = request.query_params.get("before")
    limit_raw = request.query_params.get("limit", "50")

    try:
        since = int(since_raw) if since_raw is not None else None
        until = int(until_raw) if until_raw is not None else None
        limit = int(limit_raw)
    except ValueError:
        raise HTTPException(status_code=400, detail="invalid numeric parameter")

    if state not in ("all", "unread", "read", "archived", "active"):
        raise HTTPException(status_code=400, detail="invalid state")

    if before is not None:
        try:
            before_ts, before_id = before.split(":", 1)
            int(before_ts)
            int(before_id)
        except (ValueError, AttributeError):
            raise HTTPException(status_code=400, detail="invalid cursor")

    limit = max(1, min(limit, 200))

    items = await store.search(
        user_id=user_id,
        q=q,
        sources=sources if sources else None,
        levels=levels if levels else None,
        since=since,
        until=until,
        state=state,
        before=before,
        limit=limit,
    )

    next_before = None
    if items and len(items) == limit:
        last = items[-1]
        next_before = f"{last['timestamp']}:{last['id']}"

    return {"items": items, "next_before": next_before}


@router.get("/api/notifications/history/sources")
async def list_notification_history_sources(request: Request):
    """Distinct notification sources visible to the calling user, sorted."""
    user_id = _notif_user_id(request)
    store = request.app.state.notifications
    sources = await store.history_sources(user_id=user_id)
    return {"sources": sources}


@router.post("/api/notifications/{notif_id}/read")
async def mark_read(request: Request, notif_id: int):
    user_id = _notif_user_id(request)
    store = request.app.state.notifications
    affected = await store.mark_read(notif_id, user_id=user_id)
    if affected == 0:
        raise HTTPException(status_code=404, detail="notification not found")
    return {"ok": True}


@router.post("/api/notifications/{notif_id}/archive")
async def archive_notification(request: Request, notif_id: int):
    """Dismiss a notification by archiving it; it stays in the History view."""
    user_id = _notif_user_id(request)
    store = request.app.state.notifications

    # Server-side guard: do not archive bells for still-pending requests.
    # Load the row first to check its source and request_id.
    row = await store.get(notif_id)
    if row is not None:
        # Verify the notification belongs to the calling user (or is a broadcast)
        row_user_id = row.get("user_id")
        if row_user_id is not None and row_user_id != user_id:
            # Not the owner and not a broadcast: treat as not found
            raise HTTPException(status_code=404, detail="notification not found")

        source = row.get("source")
        data = row.get("data") or {}
        request_id = data.get("request_id")

        if source == "agent_scope_requests" and request_id is not None:
            scope_store = getattr(request.app.state, "agent_scope_requests", None)
            if scope_store is not None:
                req = await scope_store.get(str(request_id))
                if req is not None and req.get("status") == "pending":
                    # Request is still pending: mark read but do not archive.
                    await store.mark_read(notif_id, user_id=user_id)
                    return {"ok": True, "kept": "pending-request"}

        elif source == "auth_requests" and request_id is not None:
            auth_store = getattr(request.app.state, "auth_requests", None)
            if auth_store is not None:
                req = await auth_store.get(str(request_id))
                if req is not None and req.get("status") == "pending":
                    # Request is still pending: mark read but do not archive.
                    await store.mark_read(notif_id, user_id=user_id)
                    return {"ok": True, "kept": "pending-request"}

    # Any other case: proceed with normal archive.
    affected = await store.archive(notif_id, user_id=user_id)
    if affected == 0:
        raise HTTPException(status_code=404, detail="notification not found")
    return {"ok": True}


@router.post("/api/notifications/read-all")
async def mark_all_read(request: Request):
    user_id = _notif_user_id(request)
    store = request.app.state.notifications
    count = await store.mark_all_read(user_id=user_id)
    return {"ok": True, "marked": count}


@router.post("/api/notifications/mark-all-read")
async def mark_all_read_counted(request: Request):
    user_id = _notif_user_id(request)
    store = request.app.state.notifications
    count = await store.mark_all_read(user_id=user_id)
    return {"marked": count}


@router.get("/api/notifications/prefs")
async def get_notification_prefs(request: Request):
    store = request.app.state.notifications
    return await store.get_event_prefs(_notif_user_id(request))


@router.put("/api/notifications/prefs/{event_type}")
async def set_notification_pref(request: Request, event_type: str):
    store = request.app.state.notifications
    user_id = _notif_user_id(request)
    if event_type not in store.EVENT_TYPES:
        return JSONResponse({"error": "unknown_event_type"}, status_code=404)
    try:
        body = await request.json()
    except json.JSONDecodeError:
        return JSONResponse({"error": "Invalid JSON body"}, status_code=400)
    if not isinstance(body, dict):
        return JSONResponse({"error": "Invalid JSON body"}, status_code=400)
    updates = {}
    if "muted" in body:
        if not isinstance(body["muted"], bool):
            return JSONResponse({"error": "muted must be a boolean"}, status_code=400)
        updates["muted"] = body["muted"]
    if "style" in body:
        if body["style"] not in DELIVERY_STYLES:
            return JSONResponse({"error": "unknown delivery style"}, status_code=400)
        updates["style"] = body["style"]
    if "show_centre" in body:
        if not isinstance(body["show_centre"], bool):
            return JSONResponse(
                {"error": "show_centre must be a boolean"}, status_code=400
            )
        updates["show_centre"] = body["show_centre"]
    if not updates:
        return JSONResponse(
            {"error": "one of muted, style, show_centre required"}, status_code=400
        )
    return await store.set_event_pref(user_id, event_type, **updates)


@router.get("/api/notifications/dnd")
async def get_notification_dnd(request: Request):
    store = request.app.state.notifications
    return await store.get_dnd(_notif_user_id(request))


@router.put("/api/notifications/dnd")
async def set_notification_dnd(request: Request):
    store = request.app.state.notifications
    user_id = _notif_user_id(request)
    try:
        body = await request.json()
    except json.JSONDecodeError:
        return JSONResponse({"error": "Invalid JSON body"}, status_code=400)
    if not isinstance(body, dict):
        return JSONResponse({"error": "Invalid JSON body"}, status_code=400)
    enabled = body.get("enabled")
    if not isinstance(enabled, bool):
        return JSONResponse({"error": "enabled must be a boolean"}, status_code=400)
    timezone = body.get("timezone", "UTC")
    if not isinstance(timezone, str):
        return JSONResponse({"error": "timezone must be a string"}, status_code=400)
    try:
        return await store.set_dnd(
            user_id,
            enabled=enabled,
            start=body.get("start"),
            end=body.get("end"),
            timezone=timezone,
        )
    except ValueError:
        return JSONResponse(
            {
                "error": "start/end must be zero-padded HH:MM times "
                "and timezone a valid IANA name"
            },
            status_code=400,
        )


# ---------------------------------------------------------------------------
# OS-level PWA web-push (VAPID). Separate key + store from the Browser copilot
# push. All three routes require a session (the auth middleware also gates
# /api/*), so the public key is only handed to a logged-in user.
# ---------------------------------------------------------------------------


@router.get("/api/notifications/push/vapid-public-key")
async def get_notifications_vapid_public_key(
    request: Request,
    current_user: dict[str, Any] = Depends(get_current_user),  # noqa: B008
) -> dict[str, str]:
    """Return the server's VAPID public key for PushManager.subscribe()."""
    keypair = getattr(request.app.state, "notif_vapid_keypair", None)
    if not keypair:
        return JSONResponse({"error": "web push not available"}, status_code=503)
    public_key, _ = keypair
    return {"public_key": public_key}


class _NotifSubscribeKeys(BaseModel):
    p256dh: str
    auth: str

    @field_validator("p256dh", "auth")
    @classmethod
    def _non_empty(cls, v: str) -> str:
        if not v or not v.strip():
            raise ValueError("key must not be empty")
        return v


class _NotifSubscription(BaseModel):
    endpoint: str
    keys: _NotifSubscribeKeys

    @field_validator("endpoint")
    @classmethod
    def _https(cls, v: str) -> str:
        if not v.startswith("https://"):
            raise ValueError("endpoint must start with https://")
        return v


class NotifSubscribeRequest(BaseModel):
    subscription: _NotifSubscription


@router.post("/api/notifications/push/subscribe")
async def subscribe_notifications_push(
    request: Request,
    body: NotifSubscribeRequest,
    current_user: dict[str, Any] = Depends(get_current_user),  # noqa: B008
):
    user_id = str(current_user.get("id") or "")
    if not user_id:
        return JSONResponse({"error": "session has no user id"}, status_code=401)
    store = getattr(request.app.state, "notif_push_store", None)
    if store is None:
        return JSONResponse({"error": "web push not available"}, status_code=503)
    sub = body.subscription
    await store.upsert(
        user_id=user_id,
        endpoint=sub.endpoint,
        p256dh=sub.keys.p256dh,
        auth=sub.keys.auth,
    )
    if account_gone(request.app.state, user_id):
        # Removed while this request was on its way: keep nothing.
        await remove_account_devices(request.app.state, user_id)
        return JSONResponse({"error": "this account no longer exists"}, status_code=401)
    return {"ok": True}


class NotifUnsubscribeRequest(BaseModel):
    endpoint: str


@router.post("/api/notifications/push/unsubscribe")
async def unsubscribe_notifications_push(
    request: Request,
    body: NotifUnsubscribeRequest,
    current_user: dict[str, Any] = Depends(get_current_user),  # noqa: B008
):
    user_id = str(current_user.get("id") or "")
    if not user_id:
        return JSONResponse({"error": "session has no user id"}, status_code=401)
    store = getattr(request.app.state, "notif_push_store", None)
    if store is None:
        return JSONResponse({"error": "web push not available"}, status_code=503)
    # Ownership-scoped: a user can only unsubscribe their own endpoint. Deleting
    # by endpoint alone would let any authed user drop (or probe) another user's
    # subscription. Return 404 when nothing was deleted so the endpoint cannot
    # be used as an ownership oracle.
    deleted = await store.delete_for_user(user_id, body.endpoint)
    if deleted == 0:
        return JSONResponse({"ok": False, "error": "not found"}, status_code=404)
    return {"ok": True}
