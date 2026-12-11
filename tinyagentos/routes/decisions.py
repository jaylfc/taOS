"""Decisions API: the human-in-the-loop inbox.

An agent posts a decision (a choice it needs from the user); it queues until
answered. Consent and explicitly-blocking decisions raise a higher-priority
notification; everything else is a normal badge + notification.
"""

from __future__ import annotations

import asyncio
import contextvars
import logging
import os
import sqlite3
import time
from dataclasses import dataclass
from pathlib import Path

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, model_validator

from tinyagentos.auth_context import CurrentUser
from tinyagentos.decisions.action_log import (
    HIGH_RISK_COMMIT_DELAY,
    HIGH_RISK_KINDS,
    ActionLog,
)
from tinyagentos.decisions.decision_store import DECISION_TYPES, PRIORITIES
from tinyagentos.device_auth import current_user_or_device
from tinyagentos.events.bus import SystemEvent
from tinyagentos.notification_labels import actor_label

logger = logging.getLogger(__name__)

# The request being served, so the answer post-back (whose signature the
# kind-specific handlers and their tests share) can reach the registry, the
# controller's service credential and the notification store.
_CURRENT_REQUEST: contextvars.ContextVar[Request | None] = contextvars.ContextVar(
    "decisions_current_request", default=None
)


async def _bind_request(request: Request) -> None:
    _CURRENT_REQUEST.set(request)


router = APIRouter(dependencies=[Depends(_bind_request)])

# Answer-routing: when a decision is answered, post the answer back to the
# asking agent on the A2A bus so off-session agents (taOSmd-dev, owl lanes,
# deployed agents) can pick it up. @taOS-dev polls the API instead.
_DEFAULT_BUS_URL = "http://127.0.0.1:7900"
_ANSWER_THREAD = "decisions"

# Decision metadata kinds that carry privileged grant authority.  The human
# answer path must refuse these from device bearers (a phone is a notification
# surface, not an approval channel), and the agent mirror path must refuse them
# so an agent cannot self-approve a gate it created.  Keeping the list in one
# place prevents drift between the two call sites and the applier functions.
#: Kinds answered only from a signed-in owner or admin session, never a token
#: and never a paired device key.
SESSION_ONLY_KINDS = ("memory_store_convert",)
GATE_DECISION_KINDS = ("execution_gate", "delegation_gate", "app_grant", "collab_delegation_gate", "shell_command", "memory_store_convert")

# Server-stamped provenance marker for gate decisions (tsk-mul5pa).  The
# public create path strips this key so an API caller can never self-stamp a
# privileged gate; only the internal raisers (peer-inbox delegation dispatch,
# execution-gate raiser, device-pairing raiser, app-grant flow, collab
# delegation-gate raiser) set it.  Every
# _apply_*_grant handler refuses to act when it is absent, so a caller-supplied
# metadata.kind can never mint a grant on approval.
SERVER_RAISED_KEY = "_server_raised"

# Server-owned metadata kinds (tsk-mul5pa, Jay ruling 2026-09-02).  Only the
# internal raisers may create a decision carrying one of these; the public
# create path answers HTTP 400 whoever the caller is.  The human approving a
# card sees the caller's free-text question, not the metadata that drives the
# grant, so a privileged kind supplied over the wire is refused outright.
SERVER_OWNED_KINDS = (
    "execution_gate",
    "delegation_gate",
    "device_pairing",
    "app_grant",
    "project_create",
    "collab_delegation_gate",
    "memory_store_convert",
)


def _bus_url() -> str:
    return os.environ.get("TAOS_A2A_BUS_URL", _DEFAULT_BUS_URL).rstrip("/")


def _request_device(request: Request) -> str:
    """The device the approval came from, or ``session`` for a signed-in
    owner session. Device bearers are stashed on request.state._device by
    current_user_or_device (Invariant c) and never on request.state.user_id."""
    device = getattr(request.state, "_device", None)
    if isinstance(device, dict) and device.get("device_id"):
        return device["device_id"]
    return "session"


def _owner_session(request: Request) -> bool:
    """True only for a signed-in owner session. Agent bearers (registry JWT
    or agent local token) and device bearers are not owner sessions."""
    return (
        getattr(request.state, "via", None) == "session"
        and bool(getattr(request.state, "user_id", None))
    )


def _require_owner_session(request: Request) -> None:
    """Undo/Revoke are owner-session-only acts: agent and device bearers get
    403."""
    if not _owner_session(request):
        raise HTTPException(status_code=403, detail="forbidden")


def _answer_text(decision: dict, value) -> str:
    """Render a select answer using its option labels; pass others through."""
    opts = {o.get("value"): o.get("label") for o in (decision.get("options") or [])}
    vals = value if isinstance(value, list) else [value]
    return ", ".join(str(opts.get(v, v)) for v in vals)


async def _asker_handle(request: Request, decision: dict) -> str:
    """The asking agent's bus handle: looked up from the registry by its
    identity (a registry asker is ``slug-date-time``, not an ``@handle``); a
    legacy ``@handle`` asker is used as is. Empty when it cannot be resolved."""
    agent = (decision.get("from_agent") or "").strip()
    if agent.startswith("@"):
        return agent
    registry = getattr(request.app.state, "agent_registry", None)
    if registry is None or not agent:
        return ""
    try:
        record = await registry.get(agent)
    except Exception:
        return ""
    return ((record or {}).get("handle") or "").strip()


def _controller_bus_credential(request: Request) -> tuple[str, str] | None:
    """(identity, token) of the controller's own service identity, or None.

    The post-back is sent as the controller, with its signed service token, so
    a bus that enforces senders (T09) accepts it and an unauthenticated poster
    is never needed. None (token file missing, unverifiable or expired) means
    NO message is sent: there is no unauthenticated fallback."""
    from tinyagentos.agent_registry_store import verify_registry_token
    from tinyagentos.controller_service_identity import controller_token_path

    state = request.app.state
    data_dir = getattr(state, "data_dir", None)
    keypair = getattr(state, "agent_registry_keypair", None)
    if data_dir is None or keypair is None:
        return None
    try:
        raw = controller_token_path(data_dir).read_text(encoding="utf-8").strip()
        claims = verify_registry_token(raw, keypair[1])
    except (OSError, ValueError):
        return None
    sub = claims.get("sub")
    if not raw or not isinstance(sub, str) or not sub:
        return None
    return sub, raw


async def _post_to_asker(decision: dict, text: str) -> None:
    """Best-effort: post *text* to the asking agent on the A2A bus by its
    registered handle, authenticated as the controller. Never raises; the
    answer is already persisted and the agent can also poll the API.

    TODO(T09): once the bus enforces senders the controller's service identity
    must be accepted there (see the skipped test naming this dependency)."""
    request = _CURRENT_REQUEST.get()
    if request is None:
        return
    handle = await _asker_handle(request, decision)
    if not handle:
        return
    cred = _controller_bus_credential(request)
    if cred is None:
        logger.warning("decision %s: no controller bus credential, not posting back", decision.get("id"))
        return
    from tinyagentos.routes.a2a_bus import _credential_may_cross

    bus = _bus_url()
    if not _credential_may_cross(bus):
        logger.warning("decision %s: bus destination does not accept the credential, not posting back", decision.get("id"))
        return
    sender, token = cred
    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            await client.post(
                f"{bus}/a2a/send",
                json={"from": sender, "thread": _ANSWER_THREAD, "body": f"{handle} {text}"},
                headers={"Authorization": f"Bearer {token}"},
            )
    except Exception:
        # Delivery is best-effort; do not fail the answer on a bus hiccup.
        pass


async def _route_answer_to_agent(decision: dict, value, note: str | None = None) -> None:
    """Post the recorded answer back to the asking agent (see _post_to_asker)."""
    text = _answer_text(decision, value)
    if note:
        text = f"{text} (note: {note})"
    await _post_to_asker(
        decision,
        f"decision {decision.get('id')} answered: {decision.get('question', '')} -> {text}",
    )


async def _route_note_to_agent(decision: dict, note_text: str, source: str) -> None:
    """Post a note back to the asking agent (see _post_to_asker)."""
    await _post_to_asker(
        decision,
        f"decision {decision.get('id')} noted: {decision.get('question', '')} -> {note_text}",
    )


async def _close_decision_notification(request: Request, decision: dict) -> None:
    """On answer or withdrawal, archive the Decision's notification (found by
    its Decision reference) and tell the owner's live channel so the bell, feed
    and bar dot drop it at once. Idempotent and best-effort.

    NOT withdrawn here: a web push already delivered to a device and a desktop
    toast already on screen. Neither has a server-to-device recall path today
    (the push payload carries a collapse tag, the service worker has no close
    handler)."""
    notifs = getattr(request.app.state, "notifications", None)
    if notifs is None:
        return
    try:
        hit = await notifs.archive_by_data_ref("decisions", "decision_id", decision.get("id"))
    except Exception:
        logger.warning("could not archive notification for decision %s", decision.get("id"), exc_info=True)
        return
    bus = getattr(request.app.state, "event_bus", None)
    if bus is None or not hit:
        return
    for uid in sorted({h["user_id"] for h in hit if h.get("user_id")}):
        try:
            await bus.publish_to(f"user:{uid}", SystemEvent(
                kind="notification.archived",
                source="decisions",
                targets=["user"],
                payload={
                    "decision_id": decision.get("id"),
                    "source": "decisions",
                    "ids": [h["id"] for h in hit if h.get("user_id") == uid],
                },
            ))
        except Exception:
            logger.warning("notification.archived broadcast failed for %s", decision.get("id"), exc_info=True)


async def _keep_later_answer_as_note(
    request: Request, decision_id: str, value, source: str, author: str, shown: str,
) -> dict | None:
    """First answer wins; a later one is never dropped. Store it as a note on
    the Decision with its place, time and text. Returns the decision with the
    note, or None if the Decision is gone. The asker is told only when the
    later answer DIFFERS from the stored one."""
    store = request.app.state.decision_store
    current = await store.get(decision_id)
    if current is None:
        return None
    stored = (current.get("answer") or {}).get("value")
    stamp = time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime())
    text = f"Later answer ({source}, {stamp} UTC): {shown}"
    updated = await store.add_note(decision_id, text, author, source=source)
    if updated is not None:
        await _publish_note_event(request, updated)
        if value != stored:
            await _route_note_to_agent(updated, text, source)
    return updated


async def _publish_answer_event(request: Request, decision: dict) -> None:
    """Best-effort: push a ``decision.answered`` event to SSE clients so every open
    surface (the chat thread that rendered the block, plus the Decisions app)
    updates live without a refresh.

    Published to the owner's ``user:<id>`` channel, NOT broadcast: the payload is
    the full decision record and the list/get routes scope decisions per user, so
    a broadcast would hand every connected user (and, via the replay buffer,
    every late connector) other users' decision content. An ownerless decision
    is skipped -- live update is best-effort and the apps refetch on focus.
    It never runs consent side effects and never breaks the answer if the
    emitter is absent (e.g. on hosts where the event bus has not been started)
    or fails.
    """
    bus = getattr(request.app.state, "event_bus", None)
    if bus is None:
        return
    payload = dict(decision) if isinstance(decision, dict) else {"id": decision.get("id")}
    payload["decision_id"] = payload.get("id")
    owner = str(payload.get("user_id") or "").strip()
    if not owner:
        return
    try:
        await bus.publish_to(f"user:{owner}", SystemEvent(
            kind="decision.answered",
            source="decisions",
            targets=["user"],
            payload=payload,
        ))
    except Exception:
        logger.warning(
            "decision.answered SSE broadcast failed for %s",
            decision.get("id"),
            exc_info=True,
        )


async def _publish_note_event(request: Request, decision: dict) -> None:
    """Best-effort: push a ``decision.note`` event to SSE clients so open
    Decisions windows refresh live when a note is added."""
    bus = getattr(request.app.state, "event_bus", None)
    if bus is None:
        return
    payload = dict(decision) if isinstance(decision, dict) else {"id": decision.get("id")}
    payload["decision_id"] = payload.get("id")
    owner = str(payload.get("user_id") or "").strip()
    if not owner:
        return
    try:
        await bus.publish_to(f"user:{owner}", SystemEvent(
            kind="decision.note",
            source="decisions",
            targets=["user"],
            payload=payload,
        ))
    except Exception:
        logger.warning(
            "decision.note SSE broadcast failed for %s",
            decision.get("id"),
            exc_info=True,
        )


class OptionIn(BaseModel):
    label: str
    value: str | None = None
    recommended: bool = False
    rationale: str = ""

    @model_validator(mode="after")
    def _default_value_to_label(self) -> "OptionIn":
        # value is optional for callers, but the whole stack keys on it: the
        # inbox uses it as each option's identity (without it a multi_select
        # checks every option at once) and answer validation builds its valid
        # set from non-null values. Fall back to the label so every option has
        # a distinct, non-null value.
        if not (self.value and self.value.strip()):
            self.value = self.label
        return self


class DecisionIn(BaseModel):
    from_agent: str
    question: str
    type: str
    options: list[OptionIn] = []
    context: str = ""
    priority: str = "normal"
    project_id: str | None = None
    deadline: float | None = None
    parent_decision_id: str | None = None
    checkpoint_ref: str | None = None
    timeline_id: str | None = None
    metadata: dict = Field(default_factory=dict)
    # Repeat-safe create: the same key from the same asker returns the same
    # Decision instead of a second one.
    idempotency_key: str | None = Field(default=None, max_length=200)

    @model_validator(mode="after")
    def _dedupe_option_values(self) -> "DecisionIn":
        # Per-option defaulting makes value fall back to label, but two options
        # sharing a label (e.g. both "Other") would then collide and the inbox
        # would treat them as one identity again. Keep the first occurrence and
        # suffix later collisions so every option's value stays distinct; labels
        # are untouched (display) since value is the identity the stack keys on.
        seen: set[str] = set()
        for opt in self.options:
            base = opt.value or ""
            value = base
            n = 2
            while value in seen:
                value = f"{base} ({n})"
                n += 1
            opt.value = value
            seen.add(value)
        return self


class AnswerIn(BaseModel):
    value: object
    other_value: str | None = None
    note: str | None = None
    answered_by: str = ""
    source: str = "in_app"


class NoteIn(BaseModel):
    text: str
    source: str = "in_app"


class WithdrawIn(BaseModel):
    # Defaults to "" so a missing reason lands on the route's own 400 rather
    # than a 422: an empty and an absent reason are the same refusal.
    reason: str = ""


class UndoIn(BaseModel):
    reason: str = ""


class RevokeIn(BaseModel):
    reason: str = ""


@dataclass
class _DecisionActor:
    """Who is creating a decision, and who should decide it."""

    kind: str                # "agent" or "user"
    from_agent: str | None   # agent handle (agent path); None on the human path
    decider_user_id: str     # the human the decision is addressed to
    is_admin: bool           # human-path admin flag; always False for agents


async def _authenticate_request(request: Request) -> str | None:
    """Verify a registry JWT bearer identity BEFORE body parsing.

    FastAPI evaluates route dependencies before the body model, so probing the
    bearer here guarantees a bad/invalid token raises 401 before Pydantic body
    validation can surface a 422. Without this, a garbage bearer token paired
    with a malformed body returned 422 (field errors) and only a valid body ever
    reached the 401 -- so a dead token falsely looked authorized.

    Returns the canonical_id for a present-and-valid Bearer registry JWT, or
    None when no Bearer is present (the human/session path is handled later by
    _resolve_decision_actor). Any Bearer that is not a valid registry JWT
    (malformed, bad signature, inactive agent) raises 401/403 and never reaches
    the body.
    """
    from tinyagentos.agent_token_auth import check_agent_identity
    return await check_agent_identity(request)


async def _resolve_decision_actor(
    request: Request, project_id: str | None, agent_cid: str | None
) -> _DecisionActor:
    """Authorize the caller as either a granted agent or a human session.

    ``agent_cid`` is the agent's canonical_id, identity-verified up front by the
    _authenticate_request dependency, which runs BEFORE body parsing. So a bad
    bearer token 401s before Pydantic body validation can surface a 422 -- closing
    the auth-leak where a garbage token plus a malformed body returned 422 and
    falsely looked authorized.

    When ``agent_cid`` is None no Bearer was presented and the human/session
    path is taken: the session user (already resolved by the auth middleware)
    creates the decision and is the decider.

    Agent path (bearer token with a decisions_write grant): the decision is
    attributed to the authenticated agent, and the decider is resolved from the
    target - the project owner for a project decision, or the instance admin for
    an OS-level (null-project) decision. A global grant authorizes only
    null-project posts; a per-project grant authorizes only that project.

    Human path (session, no bearer token): unchanged - the session user creates
    and is the decider.
    """
    from tinyagentos.agent_token_auth import check_agent_scope_for_project

    if agent_cid is not None:
        # Bearer present and identity verified by the dependency; now enforce
        # the grant + project binding. check_agent_scope_for_project re-verifies
        # the token identity idempotently (as the answer/agent route already
        # does) and raises 401/403 on a missing or project-mismatched grant.
        cid = await check_agent_scope_for_project(request, "decisions_write", project_id)
        if project_id is not None:
            project = await request.app.state.project_store.get_project(project_id)
            if project is None:
                raise HTTPException(status_code=400, detail="project_id not found")
            decider = project.get("user_id") or ""
            if not decider:
                raise HTTPException(status_code=409, detail="project has no owner to decide")
        else:
            # The person the asking agent is registered to; never "the first
            # admin" and never a user chosen by position. A registered owner
            # who no longer exists fails closed. An agent that never had an
            # owner is addressed to the one person on the install, if there
            # is exactly one; otherwise it fails closed too.
            auth = request.app.state.auth
            registry = getattr(request.app.state, "agent_registry", None)
            record = await registry.get(cid) if registry is not None else None
            decider = (record or {}).get("user_id") or ""
            if decider:
                if auth.get_user_by_id(decider) is None:
                    raise HTTPException(status_code=409, detail="the agent's owner no longer exists")
            else:
                people = [u for u in auth.list_users() if not u.get("pending")]
                if len(people) != 1:
                    raise HTTPException(status_code=409, detail="agent has no owner to receive an OS-level decision")
                decider = people[0]["id"]
        return _DecisionActor(kind="agent", from_agent=cid, decider_user_id=decider, is_admin=False)

    uid = getattr(request.state, "user_id", None)
    if not uid:
        raise HTTPException(status_code=401, detail="authentication required")
    is_admin = bool(getattr(request.state, "is_admin", False))
    return _DecisionActor(kind="user", from_agent=None, decider_user_id=uid, is_admin=is_admin)


@router.post("/api/decisions")
async def create_decision(
    request: Request,
    body: DecisionIn,
    agent_cid: str | None = Depends(_authenticate_request),
):
    if body.type not in DECISION_TYPES:
        return JSONResponse({"error": f"type must be one of {DECISION_TYPES}"}, status_code=400)
    if body.priority not in PRIORITIES:
        return JSONResponse({"error": f"priority must be one of {PRIORITIES}"}, status_code=400)
    if body.type in ("single_select", "multi_select") and not body.options:
        return JSONResponse({"error": "select types require options"}, status_code=400)
    if isinstance(body.metadata, dict) and body.metadata.get("kind") in SERVER_OWNED_KINDS:
        return JSONResponse(
            {"error": f"metadata.kind {body.metadata['kind']!r} is server-owned and cannot be set via the API"},
            status_code=400,
        )

    actor = await _resolve_decision_actor(request, body.project_id, agent_cid)
    # Agent identity is authoritative; a human may set from_agent in the body.
    from_agent = actor.from_agent or body.from_agent

    store = request.app.state.decision_store

    # L1 revisit/supersede: a decision may replace an earlier one going forward.
    # A human supersedes their own (or any, if admin); an agent supersedes only
    # decisions it raised itself.
    parent_id = body.parent_decision_id
    if parent_id:
        parent = await store.get(parent_id)
        if parent is None:
            return JSONResponse({"error": "parent_decision_id not found"}, status_code=400)
        if actor.kind == "user":
            if not actor.is_admin and parent["user_id"] != actor.decider_user_id:
                return JSONResponse({"error": "parent_decision_id not found"}, status_code=400)
        elif parent.get("from_agent") != from_agent:
            return JSONResponse({"error": "parent_decision_id not found"}, status_code=400)

    # tsk-mul5pa: an API caller cannot stamp server provenance.  Strip the
    # marker before persisting so the _apply_*_grant handlers refuse any gate
    # decision whose metadata was supplied over the wire.
    metadata = dict(body.metadata) if isinstance(body.metadata, dict) else {}
    metadata.pop(SERVER_RAISED_KEY, None)
    key = (body.idempotency_key or "").strip() or None
    if key:
        # Repeat-safe: this asker already created this Decision. Return it, and
        # raise nothing again (no second notification).
        repeat = await store.find_by_key(from_agent, actor.decider_user_id, key)
        if repeat is not None:
            return repeat
    try:
        decision = await _create_decision_row(
            store, body, from_agent, actor, parent_id, metadata, key
        )
    except sqlite3.IntegrityError:
        # A concurrent create with the same key won the race: return its row.
        repeat = await store.find_by_key(from_agent, actor.decider_user_id, key) if key else None
        if repeat is None:
            raise
        return repeat
    return await _announce_decision(request, store, body, from_agent, actor, parent_id, decision)


async def _create_decision_row(store, body, from_agent, actor, parent_id, metadata, key):
    return await store.create(
        from_agent=from_agent,
        question=body.question,
        type=body.type,
        options=[o.model_dump() for o in body.options],
        context=body.context,
        priority=body.priority,
        project_id=body.project_id,
        user_id=actor.decider_user_id,
        deadline=body.deadline,
        parent_decision_id=parent_id,
        checkpoint_ref=body.checkpoint_ref,
        timeline_id=body.timeline_id,
        metadata=metadata,
        idempotency_key=key,
    )


async def _announce_decision(request, store, body, from_agent, actor, parent_id, decision):
    # Mark the parent superseded only after the replacement is persisted.
    if parent_id:
        await store.supersede(parent_id)

    notifs = getattr(request.app.state, "notifications", None)
    if notifs is not None:
        # Best effort: a notification failure must not fail the queued decision.
        try:
            raw_options = [o.model_dump() for o in body.options]
            capped = [
                {"label": o.get("label", "")[:40], "value": o.get("value", o.get("label", ""))}
                for o in raw_options[:4]
            ]
            await notifs.add(
                title="Decision needed",
                message=(
                    f"{await actor_label(request.app.state, from_agent)} needs a decision: "
                    f"{body.question[:120]}"
                ),
                level="warning" if body.priority == "blocking" else "info",
                source="decisions",
                data={
                    "decision_type": body.type,
                    "options": capped,
                    "decision_id": decision["id"],
                    "kind": "decision",
                    "url": f"/decisions/{decision['id']}",
                    "priority": body.priority,
                    "from_agent": from_agent,
                },
                # Only the decider's bell and push devices, never a broadcast.
                user_id=actor.decider_user_id,
            )
        except Exception:
            pass
    return decision


@router.get("/api/decisions")
async def list_decisions(
    request: Request,
    status: str | None = None,
    project_id: str | None = None,
    limit: int = 200,
):
    # tsk-f75p3z: a registry JWT is accepted here (it used to 401), resolved
    # like _authorize_task_actor: a session wins, otherwise the Bearer must
    # carry decisions_write.  An agent sees ONLY the decisions it raised in its
    # granted projects (the GET /api/decisions/agent set), never the user's
    # inbox.  Device bearers keep the current_user_or_device path below.
    from tinyagentos.agent_token_auth import registry_agent_caller

    agent_cid = await registry_agent_caller(request, "decisions_write")
    if agent_cid is not None:
        items = await _agent_own_decisions(
            request, agent_cid, status=status, project_id=project_id
        )
        return {"items": items[: max(1, min(int(limit), 500))]}

    user = await current_user_or_device(request)
    store = request.app.state.decision_store
    # Non-admins see only their own decisions; admins see all.
    uid = None if user.is_admin else user.user_id
    # Only forward project_id when the caller specified one; an absent query
    # param means "no project filter", which is the store's default (_UNSET).
    kwargs: dict[str, object] = {"status": status, "user_id": uid, "limit": limit}
    if project_id is not None:
        kwargs["project_id"] = project_id
    items = await store.list(**kwargs)
    return {"items": items}


# Agent-decisions list (filtered by the asking agent). Must be registered
# BEFORE the parameterised GET /api/decisions/{decision_id} so the literal
# "agent" segment is not captured as a decision_id.
@router.get("/api/decisions/agent")
async def list_decisions_as_agent(request: Request):
    """Agent-facing list: filter by from_agent (the asking agent).  Only
    returns decisions whose project the agent holds an active decisions_write
    grant for.  A global (null-project) grant covers null-project decisions,
    matching _resolve_decision_actor's posting rule; each per-project grant
    covers that project.  An agent holding both sees the union.  The store
    layer enforces the from_agent binding so there is no cross-agent leakage.

    LIMIT INTERACTION: each granted scope (null project or one project) is
    queried with the project filter INSIDE the store query, and the merged
    result is capped at 500 newest first, so the limit applies AFTER scoping
    (issue #2194) however many grants the agent holds."""
    from tinyagentos.agent_token_auth import check_agent_scope

    canonical_id = await check_agent_scope(request, "decisions_write")
    if canonical_id is None:
        return JSONResponse({"error": "agent identity not found"}, status_code=401)
    return {"items": await _agent_own_decisions(request, canonical_id)}


async def _agent_own_decisions(
    request: Request,
    canonical_id: str,
    status: str | None = None,
    project_id: str | None = None,
) -> list[dict]:
    """The decisions *canonical_id* raised, limited to the projects it holds an
    active decisions_write grant for (rules in list_decisions_as_agent).
    Shared by GET /api/decisions/agent and the registry-JWT path of
    GET /api/decisions.  A *project_id* narrows the scope inside the store
    query, so the row limit applies after that filter."""
    from datetime import datetime, timezone

    from tinyagentos.agent_token_auth import _grant_unexpired

    # Collect project IDs the agent has active decisions_write grants for.
    grants_store = request.app.state.agent_grants
    now = datetime.now(timezone.utc)
    grants = await grants_store.list_grants(canonical_id)
    allowed_projects: set[str | None] = {
        g.get("project_id")
        for g in grants
        if g["scope"] == "decisions_write" and _grant_unexpired(g.get("expires_at"), now)
    }

    store = request.app.state.decision_store
    # A global (null-project) grant covers null-project decisions, matching
    # _resolve_decision_actor's posting rule; each per-project grant covers
    # that project.  The allowed set is the union of both.  A requested
    # project_id narrows the set to that one project (or nothing when not
    # granted).
    if project_id is not None:
        allowed_projects &= {project_id}
    if not allowed_projects:
        return []
    # Push the project filter into the store query so the limit applies after
    # scoping (issue #2194).  Each allowed scope (None means IS NULL) is queried
    # on its own, then the results are merged newest first and capped.
    items: list[dict] = []
    for scope in allowed_projects:
        items.extend(
            await store.list(from_agent=canonical_id, project_id=scope, status=status, limit=500)
        )
    items.sort(key=lambda d: d.get("created_at") or 0, reverse=True)
    return items[:500]


@router.get("/api/decisions/{decision_id}")
async def get_decision(decision_id: str, request: Request, user: CurrentUser = Depends(current_user_or_device)):
    # Session-only path: human reading their own or admin reading any
    store = request.app.state.decision_store
    d = await store.get(decision_id)
    if d is None or (not user.is_admin and d["user_id"] != user.user_id):
        return JSONResponse({"error": "not found"}, status_code=404)
    return d


@router.get("/api/decisions/{decision_id}/agent")
async def get_decision_as_agent(decision_id: str, request: Request):
    # JWT-first: validate the bearer token before touching the decision
    # store so invalid tokens cannot probe decision existence via timing.
    from tinyagentos.agent_token_auth import (
        PROJECT_SCOPE_MISMATCH_DETAIL,
        check_agent_identity,
        check_agent_scope_for_project,
    )
    caller = await check_agent_identity(request)
    if caller is None:
        return JSONResponse({"error": "not found"}, status_code=404)

    store = request.app.state.decision_store
    d = await store.get(decision_id)
    if d is None:
        return JSONResponse({"error": "not found"}, status_code=404)

    # Project-scoped (least privilege): the agent must hold decisions_write
    # on the decision's OWN project, not just any project.  5d207ec
    # mistakenly swapped this for project-agnostic check_agent_scope,
    # letting any decisions_write grant on ANY project authorize read
    # on EVERY project.  Restored from 6410e3c.
    # Collapse PROJECT_SCOPE_MISMATCH to 404 so the route is not an
    # existence oracle (never distinguish 403-vs-404 to a caller).
    try:
        cid = await check_agent_scope_for_project(
            request, "decisions_write", d.get("project_id")
        )
    except HTTPException as exc:
        if exc.status_code == 403 and exc.detail == PROJECT_SCOPE_MISMATCH_DETAIL:
            return JSONResponse({"error": "not found"}, status_code=404)
        raise
    if cid is None or d.get("from_agent") != cid:
        return JSONResponse({"error": "not found"}, status_code=404)
    return d


@router.get("/api/decisions/{decision_id}/history")
async def decision_history(decision_id: str, request: Request, user: CurrentUser = Depends(current_user_or_device)):
    """The supersession lineage for a decision, oldest first: walk the
    parent_decision_id chain (L1). Cycle-guarded."""
    store = request.app.state.decision_store
    chain: list[dict] = []
    seen: set[str] = set()
    cur_id: str | None = decision_id
    while cur_id and cur_id not in seen:
        seen.add(cur_id)
        d = await store.get(cur_id)
        if d is None:
            break
        if not user.is_admin and d["user_id"] != user.user_id:
            return JSONResponse({"error": "not found"}, status_code=404)
        chain.append(d)
        cur_id = d.get("parent_decision_id")
    if not chain:
        return JSONResponse({"error": "not found"}, status_code=404)
    chain.reverse()
    return {"items": chain}


@router.get("/api/decisions/{decision_id}/action-log")
async def decision_action_log(
    decision_id: str, request: Request, user: CurrentUser = Depends(current_user_or_device)
):
    """The append-only action log for a decision: who approved, when, device,
    risk tier, and the grants/tokens/members/links created (no raw secrets).

    Owner-session-only: agent and device bearers get 403.
    """
    if not _owner_session(request) and not getattr(request.state, "is_admin", False):
        return JSONResponse({"error": "forbidden"}, status_code=403)
    store = request.app.state.decision_store
    d = await store.get(decision_id)
    if d is None:
        return JSONResponse({"error": "not found"}, status_code=404)
    uid = getattr(request.state, "user_id", None) or ""
    if not getattr(request.state, "is_admin", False) and d["user_id"] != uid:
        return JSONResponse({"error": "not found"}, status_code=404)
    log = await _get_action_log(request)
    entries = await log.get_decision_log(decision_id)
    return {"decision_id": decision_id, "entries": entries}


@router.post("/api/decisions/{decision_id}/undo")
async def undo_decision(decision_id: str, body: UndoIn, request: Request):
    """Undo an approval.

    For a high-risk approval whose 10-second commit window is still open this
    cancels the commit before any agent can exercise the grant. For a committed
    approval it runs the inverse. Either way the decision moves answered ->
    reverted and the response reports already_exercised. Owner-session-only.
    """
    actor = getattr(request.state, "user_id", None) or "user"
    return await _revert_decision(request, decision_id, actor, body.reason, "undo")


@router.post("/api/decisions/{decision_id}/revoke")
async def revoke_decision(decision_id: str, body: RevokeIn, request: Request):
    """Revoke a committed approval: run the inverse, move the decision
    answered -> reverted, append an audit note, and report already_exercised.
    Owner-session-only."""
    actor = getattr(request.state, "user_id", None) or "user"
    return await _revert_decision(request, decision_id, actor, body.reason, "revoke")


def _validate_and_normalize_answer(
    existing: dict,
    value: object,
    other_value: str | None = None,
    *,
    strict_approve_deny: bool = False,
) -> tuple[object, str | None]:
    """Validate an answer against *existing*'s type and declared options.

    Returns ``(stored_value, None)`` on success or ``(None, error_message)`` on
    validation failure. Shared by the human route and device-link answer route.
    """
    dtype = existing.get("type")
    if dtype in ("single_select", "multi_select"):
        if other_value is not None:
            if dtype == "single_select":
                if value is not None and isinstance(value, str) and value.strip():
                    return None, "cannot combine value with other_value"
            else:
                vals = value if isinstance(value, list) else None
                if vals is None:
                    return None, "invalid answer value shape"
                valid = {
                    o.get("value")
                    for o in (existing.get("options") or [])
                    if o.get("value") is not None
                }
                if not vals and not (other_value or "").strip():
                    return None, "answer requires at least one option or other_value"
                if valid and any(v not in valid for v in vals):
                    return None, "answer must be a subset of the options"
        else:
            valid = {
                o.get("value")
                for o in (existing.get("options") or [])
                if o.get("value") is not None
            }
            if valid:
                try:
                    if dtype == "single_select":
                        if value not in valid:
                            return None, "answer is not one of the options"
                    else:
                        vals = value if isinstance(value, list) else None
                        if not vals or any(v not in valid for v in vals):
                            return None, "answer must be a subset of the options"
                except TypeError:
                    return None, "invalid answer value shape"
    elif strict_approve_deny and dtype == "approve_deny":
        valid = {
            o.get("value")
            for o in (existing.get("options") or [])
            if o.get("value") is not None
        } or {"approve", "deny"}
        if value not in valid:
            return None, "answer is not one of the options"

    if dtype == "single_select" and other_value is not None:
        return other_value.strip(), None
    if dtype == "multi_select" and other_value is not None:
        vals = list(value) if isinstance(value, list) else []
        return [*vals, other_value.strip()], None
    return value, None


async def _fanout_decision_state(
    request: Request,
    decision: dict,
    state: str,
    *,
    exclude_peer_did: str | None = None,
) -> None:
    """Best-effort: clear mirrored decision cards across all opted-in peers."""
    dl = getattr(request.app.state, "device_link", None)
    dec_id = decision.get("id")
    if dl is None or not dec_id:
        return
    try:
        await dl.enqueue_state_sync(
            origin_did=dl.device_id,
            origin_id=f"decision:{dec_id}",
            state=state,
            user_id=decision.get("user_id") or None,
            exclude_peer_did=exclude_peer_did,
        )
    except Exception:
        logger.warning("device_link: decision state fan-out failed for %s", dec_id, exc_info=True)


async def _finalize_answered_decision(
    request: Request,
    updated: dict,
    stored_value,
    *,
    note: str | None = None,
    answering_did: str | None = None,
    defer_grant: str | None = None,
) -> None:
    """Broadcast live updates, close local/mirrored bells, apply grants, and
    route A2A reply. When ``defer_grant`` names a high-risk kind, that kind's
    grant application (and the agent reply) are skipped so the commit can be
    held open for the 10-second Undo window; the caller schedules the commit
    separately.
    """
    await _publish_answer_event(request, updated)
    await _close_decision_notification(request, updated)
    await _fanout_decision_state(request, updated, "answered", exclude_peer_did=answering_did)
    routed_app = False if defer_grant == "app_grant" else await _apply_app_grant(request, updated, stored_value)
    routed_exec = False if defer_grant == "execution_gate" else await _apply_execution_grant(request, updated, stored_value)
    routed_deleg = False if defer_grant == "delegation_gate" else await _apply_delegation_grant(request, updated, stored_value)
    routed_pair = False if defer_grant == "device_pairing" else await _apply_device_pairing_grant(request, updated, stored_value)
    routed_project_create = (
        False if defer_grant == "project_create" else await _apply_project_create_grant(request, updated, stored_value)
    )
    routed_collab = (
        False if defer_grant == "collab_delegation_gate" else await _apply_collab_delegation_grant(request, updated, stored_value)
    )
    routed_shell = False if defer_grant == "shell_command" else await _apply_shell_command_grant(request, updated, stored_value)
    routed_memory_store = (
        False if defer_grant == "memory_store_convert" else await _apply_memory_store_convert_grant(request, updated, stored_value)
    )
    if answering_did:
        meta = updated.get("metadata") or {}
        kind = meta.get("kind") if isinstance(meta, dict) else None
        if kind in GATE_DECISION_KINDS or kind in SERVER_OWNED_KINDS:
            try:
                from tinyagentos.routes.agent_registry import _audit_governance

                await _audit_governance(
                    request,
                    action="decision-gate-answer",
                    canonical_id=updated.get("from_agent") or "",
                    actor_user_id=updated.get("user_id") or "",
                    before_status="pending",
                    after_status="answered",
                    decision_id=updated.get("id") or "",
                    kind=kind or "",
                    answered_via="device-link",
                    answering_did=answering_did,
                )
            except Exception:
                logger.warning("governance audit failed for device-link gate answer %s", updated.get("id"), exc_info=True)
    if not defer_grant and not (
        routed_app
        or routed_exec
        or routed_deleg
        or routed_pair
        or routed_project_create
        or routed_collab
        or routed_shell
        or routed_memory_store
    ):
        await _route_answer_to_agent(updated, stored_value, note=note)


def _is_approval(kind: str | None, value) -> bool:
    """True when an answer to a decision is an approval that creates (or would
    create) a live grant and therefore needs an action log entry + inverse."""
    if value == "approve":
        return True
    if kind == "app_grant":
        return bool(value) if isinstance(value, list) else value == "approve"
    return False


def _approval_record(decision: dict, value) -> tuple[dict, str, dict]:
    """Describe the grants/tokens/members/links an approval creates, without
    storing any raw token secret, plus its inverse operation and params."""
    meta = decision.get("metadata") or {}
    kind = meta.get("kind") if isinstance(meta, dict) else None
    grants: dict = {}
    inverse_op = ""
    inverse_params: dict = {}
    if kind == "execution_gate":
        grants = {
            "kind": kind,
            "agent_name": meta.get("agent_name"),
            "action_class": meta.get("action_class"),
            "tool": meta.get("tool"),
            "grant": "execution_grant",
        }
        inverse_op = "revoke_execution_grant"
        inverse_params = {
            "agent_name": meta.get("agent_name"),
            "action_class": meta.get("action_class"),
        }
    elif kind == "shell_command":
        grants = {
            "kind": kind,
            "program": meta.get("program"),
            "user_id": meta.get("user_id"),
            "grant": "shell_rule",
        }
        inverse_op = "revoke_shell_rule"
        inverse_params = {"user_id": meta.get("user_id"), "program": meta.get("program")}
    elif kind == "delegation_gate":
        grants = {
            "kind": kind,
            "from_agent": meta.get("from_agent"),
            "to_agent": meta.get("to_agent"),
            "task_id": meta.get("task_id"),
            "grant": "delegate_grant",
        }
        inverse_op = "revoke_delegate_grant"
        inverse_params = {
            "from_agent": meta.get("from_agent"),
            "scope": "delegate",
            "project_id": decision.get("project_id"),
        }
    elif kind == "collab_delegation_gate":
        grants = {
            "kind": kind,
            "contact_id": meta.get("contact_id"),
            "agent_slug": meta.get("agent_slug"),
            "project_id": meta.get("project_id"),
            "grant": "collab_invite",
        }
        inverse_op = "revoke_collab_invite"
        inverse_params = {
            "contact_id": meta.get("contact_id"),
            "agent_slug": meta.get("agent_slug"),
            "project_id": meta.get("project_id"),
        }
    elif kind == "app_grant":
        caps = meta.get("capabilities") or []
        granted = set(value) if isinstance(value, list) else ({value} if value == "approve" else set())
        grants = {
            "kind": kind,
            "app_id": meta.get("app_id"),
            "capabilities": caps,
            "granted": sorted(granted),
        }
        inverse_op = "revoke_app_grant"
        inverse_params = {"user_id": decision.get("user_id"), "app_id": meta.get("app_id")}
    return grants, inverse_op, inverse_params


async def _get_action_log(request: Request) -> ActionLog:
    log = getattr(request.app.state, "action_log", None)
    if log is None:
        log = ActionLog(Path(request.app.state.data_dir) / "decision_action_log.db")
        request.app.state.action_log = log
    await log.ensure_initialized()
    return log


def _schedule_high_risk_commit(request: Request, decision: dict, value, entry: dict) -> None:
    """Hold the high-risk grant open for HIGH_RISK_COMMIT_DELAY seconds so Undo
    can cancel before any agent exercises it. The commit re-applies the grant
    and routes the agent reply once the window elapses."""

    async def _commit() -> None:
        try:
            await asyncio.sleep(HIGH_RISK_COMMIT_DELAY)
            log = await _get_action_log(request)
            current_entry = await log.get_entry(entry["id"])
            if (
                current_entry is None
                or current_entry.get("reverted")
                or current_entry.get("committed")
            ):
                return
            store = request.app.state.decision_store
            current = await store.get(decision["id"])
            if current is None or current.get("status") == "reverted":
                return
            meta = current.get("metadata") or {}
            kind = meta.get("kind") if isinstance(meta, dict) else None
            if kind == "execution_gate":
                await _apply_execution_grant(request, current, value)
            elif kind == "shell_command":
                await _apply_shell_command_grant(request, current, value)
            elif kind == "delegation_gate":
                await _apply_delegation_grant(request, current, value)
            elif kind == "collab_delegation_gate":
                await _apply_collab_delegation_grant(request, current, value)
            elif kind == "app_grant":
                await _apply_app_grant(request, current, value)
            await log.mark_committed(entry["id"])
            await _publish_answer_event(request, current)
            await _route_answer_to_agent(current, value)
        except Exception:  # noqa: BLE001 - a held commit must never fail the answer
            logger.warning(
                "high-risk delayed commit failed for decision %s", decision.get("id"), exc_info=True
            )

    task = asyncio.create_task(_commit())
    tasks = getattr(request.app.state, "_high_risk_commit_tasks", None)
    if tasks is None:
        tasks = set()
        request.app.state._high_risk_commit_tasks = tasks
    task.add_done_callback(tasks.discard)
    tasks.add(task)


async def _run_inverse(request: Request, decision: dict, kind: str | None, value) -> None:
    """Run the inverse of a committed approval: revoke the grant/token/member/
    link that the approval created. Best-effort; a store hiccup is logged,
    never raised, so the revert itself still completes."""
    meta = decision.get("metadata") or {}
    try:
        if kind == "execution_gate":
            policies = getattr(request.app.state, "execution_policies", None)
            if policies is not None and meta.get("agent_name") and meta.get("action_class"):
                await policies.revoke_grant(meta["agent_name"], meta["action_class"])
        elif kind == "shell_command":
            store = getattr(request.app.state, "desktop_settings", None)
            if store is not None and meta.get("program") and meta.get("user_id"):
                from tinyagentos.taos_agent_shell_profile import set_rule

                await set_rule(store, meta["user_id"], meta["program"], "deny")
        elif kind == "delegation_gate":
            policies = getattr(request.app.state, "execution_policies", None)
            if policies is not None and meta.get("from_agent"):
                await policies.revoke_grant(meta["from_agent"], "delegate")
        elif kind == "collab_delegation_gate":
            invite_id = meta.get("invite_id")
            if invite_id:
                invite_store = request.app.state.project_invites
                await invite_store.revoke(invite_id)
        elif kind == "app_grant":
            grants = getattr(request.app.state, "app_grants", None)
            user_id = decision.get("user_id") or ""
            app_id = meta.get("app_id")
            if grants is not None and app_id:
                granted = set(value) if isinstance(value, list) else ({value} if value == "approve" else set())
                for cap in meta.get("capabilities") or []:
                    if cap in granted:
                        await grants.revoke(user_id, app_id, cap)
    except Exception:  # noqa: BLE001 - the revert proceeds even if an inverse store write hiccups
        logger.warning("inverse revoke failed for decision %s kind %s", decision.get("id"), kind, exc_info=True)


async def _publish_reverted_event(request: Request, decision: dict) -> None:
    """Best-effort: push a ``decision.reverted`` event to the owner's channel."""
    bus = getattr(request.app.state, "event_bus", None)
    if bus is None:
        return
    payload = dict(decision) if isinstance(decision, dict) else {"id": decision.get("id")}
    payload["decision_id"] = payload.get("id")
    owner = str(payload.get("user_id") or "").strip()
    if not owner:
        return
    try:
        await bus.publish_to(f"user:{owner}", SystemEvent(
            kind="decision.reverted",
            source="decisions",
            targets=["user"],
            payload=payload,
        ))
    except Exception:
        logger.warning("decision.reverted SSE broadcast failed for %s", decision.get("id"), exc_info=True)


async def _finalize_approval(
    request: Request,
    decision: dict,
    stored_value,
    *,
    note: str | None = None,
    answered_by: str | None = None,
    device: str = "session",
    answering_did: str | None = None,
) -> None:
    """Record an approval in the action log and apply (or schedule) its grant.

    High-risk approvals (agent auth, scope grants, shell or execution gates)
    commit on the 10-second delay that Undo can cancel. Low-risk approvals
    commit immediately and Undo runs the inverse.
    """
    meta = decision.get("metadata") or {}
    kind = meta.get("kind") if isinstance(meta, dict) else None
    if stored_value == "approve" and _is_approval(kind, stored_value):
        log = await _get_action_log(request)
        grants_payload, inverse_op, inverse_params = _approval_record(decision, stored_value)
        reversible = meta.get("reversible", True) is not False
        irreversible_reason = meta.get("irreversible_reason") or ""
        risk_tier = "high" if kind in HIGH_RISK_KINDS else "low"
        if risk_tier == "high":
            entry = await log.record_approval(
                decision_id=decision["id"],
                actor=answered_by or "user",
                device=device,
                risk_tier="high",
                grants=grants_payload,
                inverse_op=inverse_op,
                inverse_params=inverse_params,
                delay_seconds=HIGH_RISK_COMMIT_DELAY,
                reversible=reversible,
                irreversible_reason=irreversible_reason or None,
            )
            await _finalize_answered_decision(
                request,
                decision,
                stored_value,
                note=note,
                answering_did=answering_did,
                defer_grant=kind,
            )
            _schedule_high_risk_commit(request, decision, stored_value, entry)
        else:
            await _finalize_answered_decision(
                request, decision, stored_value, note=note, answering_did=answering_did
            )
            entry = await log.record_approval(
                decision_id=decision["id"],
                actor=answered_by or "user",
                device=device,
                risk_tier="low",
                grants=grants_payload,
                inverse_op=inverse_op,
                inverse_params=inverse_params,
                delay_seconds=0,
                reversible=reversible,
                irreversible_reason=irreversible_reason or None,
            )
            await log.mark_committed(entry["id"])
    else:
        await _finalize_answered_decision(
            request, decision, stored_value, note=note, answering_did=answering_did
        )


async def _revert_decision(
    request: Request,
    decision_id: str,
    actor: str,
    reason: str,
    mode: str,
):
    """Undo or revoke an answered decision.

    Transitions answered -> reverted (only via this action-log path), appends
    an audit note, runs the inverse when the grant was committed, and reports
    already_exercised so the owner knows immediately if anything ran.
    """
    _require_owner_session(request)
    store = request.app.state.decision_store
    existing = await store.get(decision_id)
    if existing is None:
        return JSONResponse({"error": "not found", "already_exercised": False}, status_code=404)
    if existing.get("status") != "answered":
        return JSONResponse(
            {"error": "decision is not answered", "already_exercised": False}, status_code=409
        )
    meta = existing.get("metadata") or {}
    if not isinstance(meta, dict):
        meta = {}
    if meta.get("reversible") is False:
        return JSONResponse(
            {
                "error": meta.get("irreversible_reason") or "this decision cannot be undone or revoked",
                "already_exercised": False,
                "irreversible": True,
            },
            status_code=409,
        )
    log = await _get_action_log(request)
    entry = await log.get_latest_entry(decision_id)
    already_exercised = bool(entry.get("already_exercised")) if entry else False
    if entry and entry.get("committed") and not entry.get("reverted"):
        kind = meta.get("kind") if isinstance(meta, dict) else None
        value = (existing.get("answer") or {}).get("value")
        await _run_inverse(request, existing, kind, value)
    updated = await store.revert(decision_id, reason or "undone by owner", actor)
    if updated is None:
        return JSONResponse({"error": "could not revert decision", "already_exercised": False}, status_code=409)
    if entry:
        await log.mark_reverted(entry["id"], already_exercised, reason or None)
    await _publish_reverted_event(request, updated)
    await _fanout_decision_state(request, updated, "reverted")
    return {
        "ok": True,
        "status": "reverted",
        "decision_id": decision_id,
        "already_exercised": already_exercised,
        "mode": mode,
    }


async def apply_device_link_decision_answer(
    request: Request,
    *,
    peer: dict,
    decision_id: str,
    answer: object,
    other_value: str | None = None,
    note: str | None = None,
) -> tuple[int, dict, str | None]:
    """Validate and apply a verified device-link decision answer on the origin controller.

    Returns ``(status_code, response_body, refusal_code)``.
    """
    token = _CURRENT_REQUEST.set(request)
    try:
        store = request.app.state.decision_store
        if (
            isinstance(answer, dict)
            or (isinstance(answer, list) and not all(isinstance(v, (str, int, float, bool)) for v in answer))
            or (other_value is not None and not isinstance(other_value, str))
            or (note is not None and not isinstance(note, str))
            or (isinstance(other_value, str) and len(other_value) > 2000)
            or (isinstance(note, str) and len(note) > 2000)
        ):
            return 400, {"error": "invalid_answer", "detail": "invalid answer shape"}, "invalid_answer"
        existing = await store.get(decision_id)
        # A decision that belongs to someone else looks exactly like a missing
        # one, so a peer cannot learn which decision ids exist.
        if existing is None or existing.get("user_id") != peer["local_user_id"]:
            return 404, {"error": "decision_not_found", "detail": "decision not found"}, "decision_not_found"
        # Session-only kinds are the owner's explicit act at a signed-in screen;
        # a paired device key never answers them, same as the token refusal on
        # the person-facing route.
        if (existing.get("metadata") or {}).get("kind") in SESSION_ONLY_KINDS:
            return (
                403,
                {"error": "session_only_kind", "detail": "this card can only be answered from a signed-in session"},
                "session_only_kind",
            )
        if existing.get("status") != "pending":
            return (
                409,
                {"error": "already_answered", "detail": "decision is already answered or not pending"},
                "already_answered",
            )
        try:
            stored_value, err = _validate_and_normalize_answer(
                existing, answer, other_value, strict_approve_deny=True
            )
        except TypeError:
            stored_value, err = None, "invalid answer value shape"
        if err is not None:
            return 400, {"error": "invalid_answer", "detail": err}, "invalid_answer"

        updated = await store.answer(
            decision_id,
            stored_value,
            peer["local_user_id"] or "user",
            source="device-link",
            other_value=other_value,
            note=note,
            answered_via="device-link",
            answering_did=peer["peer_did"],
        )
        if updated is None:
            return (
                409,
                {"error": "already_answered", "detail": "decision is already answered or not pending"},
                "already_answered",
            )
        await _finalize_approval(
            request,
            updated,
            stored_value,
            note=note,
            answered_by=peer["local_user_id"] or "user",
            device=peer["peer_did"],
            answering_did=peer["peer_did"],
        )
        return 200, {"ok": True, "decision": updated}, None
    finally:
        _CURRENT_REQUEST.reset(token)


@router.post("/api/decisions/{decision_id}/answer")
async def answer_decision(
    decision_id: str, body: AnswerIn, request: Request, user: CurrentUser = Depends(current_user_or_device)
):
    """Record an answer for a pending decision.

    For ``multi_select`` decisions, an empty list is rejected with 400: an
    answer must contain at least one selected option so that a decision cannot
    silently transition to answered while carrying no choice.
    """
    store = request.app.state.decision_store
    existing = await store.get(decision_id)
    # Authorization check: humans can answer decisions they own or admins; agents are
    # covered by the _AGENT_TOKEN_PATHS allowlist so they never reach this route.
    if existing is None or (not user.is_admin and existing["user_id"] != user.user_id):
        return JSONResponse({"error": "not found"}, status_code=404)

    # A memory store conversion is the owner's explicit act: only a signed-in
    # owner or admin session may answer its card, never a token (the local
    # token, an agent or service token, a device) that could also have asked.
    if (existing.get("metadata") or {}).get("kind") == "memory_store_convert" and not (
        getattr(request.state, "via", None) == "session" and getattr(request.state, "is_admin", False)
    ):
        return JSONResponse(
            {"error": "this card can only be answered from a signed-in owner or admin session"},
            status_code=403,
        )

    # Device bearers must not answer gate-kind decisions: the phone is a
    # notification surface, not an approval channel for privileged grants.
    # INVARIANT (c) in device_auth.py: request.state.user_id is None on this
    # path, so a falsy user_id means the caller authenticated as a device.
    if not getattr(request.state, "user_id", None):
        meta = existing.get("metadata") or {}
        gate_kind = meta.get("kind") if isinstance(meta, dict) else None
        if gate_kind in GATE_DECISION_KINDS:
            return JSONResponse(
                {"error": "gate decisions cannot be answered by a device bearer"},
                status_code=409,
            )

    stored_value, err = _validate_and_normalize_answer(existing, body.value, body.other_value)
    if err is not None:
        return JSONResponse({"error": err}, status_code=400)

    # Source is derived server-side from the authenticated route, never trusted
    # from the request body.  The human path always records in_app; the agent
    # mirror path (answer_decision_as_agent) always records mirrored_from_chat.
    # A caller setting source=mirrored_from_chat on the human path is spoofing
    # the audit trail and must be rejected.
    if body.source == "mirrored_from_chat":
        return JSONResponse(
            {"error": "source must not be mirrored_from_chat on this endpoint"},
            status_code=400,
        )
    source = "in_app"
    answered_by = body.answered_by or user.user_id or "user"
    device = _request_device(request)
    updated = await store.answer(
        decision_id, stored_value, answered_by, source=source,
        other_value=body.other_value, note=body.note,
    )
    if updated is None:
        # First answer wins (D75). A later answer to an answered Decision is
        # kept as a note, never dropped; the response carries the stored one.
        current = await store.get(decision_id)
        if current is not None and current.get("status") == "answered":
            kept = await _keep_later_answer_as_note(
                request, decision_id, stored_value, source,
                user.user_id or answered_by, _answer_text(current, stored_value),
            )
            return JSONResponse(
                {"error": "already answered or not pending", "decision": kept or current},
                status_code=409,
            )
        return JSONResponse({"error": "already answered or not pending"}, status_code=409)
    await _finalize_approval(
        request, updated, stored_value, note=body.note,
        answered_by=answered_by, device=device,
    )
    return updated


async def _apply_memory_store_convert_grant(request: Request, decision: dict, value) -> bool:
    """Side effect for a memory_store_convert Decision: approving it starts the
    optional vector conversion in the background (the same engine the Settings
    button runs); denying it changes nothing. The outcome is written back to the
    card as a note, which the asking agent can read. The answer is already
    persisted, so a failure here is logged and noted, never raised. Returns True
    for this kind so the generic agent reply is skipped."""
    meta = decision.get("metadata") or {}
    if meta.get("kind") != "memory_store_convert":
        return False
    if meta.get(SERVER_RAISED_KEY) is not True:
        logger.warning(
            "gate decision %s refused: missing server provenance (kind=%r)",
            decision.get("id"), meta.get("kind"),
        )
        return False
    store = request.app.state.decision_store
    if value != "approve":
        await store.add_note(decision["id"], "Declined. The memory store was not changed.", "taOS")
        return True
    from tinyagentos.routes.memory_store import run_conversion
    from tinyagentos.task_utils import _create_supervised_task

    async def _convert_and_note() -> None:
        try:
            record = await run_conversion(request.app)
            text = record.get("message") or "The conversion finished."
        except Exception as exc:  # noqa: BLE001 - noted on the card, and logged by run_conversion
            text = f"The conversion stopped unexpectedly ({type(exc).__name__}). Check Settings, Memory."
        await store.add_note(decision["id"], text, "taOS")

    tasks = getattr(request.app.state, "_background_tasks", None)
    if tasks is None:
        asyncio.create_task(_convert_and_note())
    else:
        _create_supervised_task(_convert_and_note(), tasks)
    return True


async def _apply_shell_command_grant(request: Request, decision: dict, value) -> bool:
    """Side effect for a shell_command Decision (the taOS Agent's Claude Code
    shell profile): the decision's metadata carries {kind: "shell_command",
    program, user_id}. Approving it adds an allow rule for that program to the
    user's profile, denying adds a deny rule. Mirrors ``_apply_execution_grant``:
    the answer is already persisted, so a settings-store hiccup must not fail
    the answer. There is no asking agent on the bus to route a reply to."""
    meta = decision.get("metadata") or {}
    if meta.get("kind") != "shell_command":
        return False
    if meta.get(SERVER_RAISED_KEY) is not True:
        logger.warning(
            "gate decision %s refused: missing server provenance (kind=%r)",
            decision.get("id"), meta.get("kind"),
        )
        return False
    store = getattr(request.app.state, "desktop_settings", None)
    program = meta.get("program")
    user_id = meta.get("user_id")
    if store is None or not program or not user_id:
        return True
    from tinyagentos.taos_agent_shell_profile import set_rule
    try:
        await set_rule(store, user_id, program, "allow" if value == "approve" else "deny")
    except Exception:
        logger.warning(
            "shell profile rule write failed for %s (decision %s)",
            program, decision.get("id"), exc_info=True,
        )
    return True


@router.post("/api/decisions/{decision_id}/note")
async def add_note_to_decision(
    decision_id: str,
    body: NoteIn,
    request: Request,
    user: CurrentUser = Depends(current_user_or_device),
):
    """Append a note to a decision without changing its state.

    A note is commentary only -- it carries no grant, so a device bearer may
    post one on ANY decision including gate-kind ones.  The phone is a
    notification surface, not an approval channel, but annotation is safe on
    every decision kind.  Do NOT copy the answer_decision 409 here; the two
    paths have different security properties.
    """
    store = request.app.state.decision_store
    existing = await store.get(decision_id)
    if existing is None or (not user.is_admin and existing["user_id"] != user.user_id):
        return JSONResponse({"error": "not found"}, status_code=404)

    text = body.text.strip()
    if not text:
        return JSONResponse({"error": "text must not be empty"}, status_code=400)

    updated = await store.add_note(decision_id, text, user.user_id or "user", source=body.source)
    if updated is None:
        return JSONResponse({"error": "not found"}, status_code=404)

    await _publish_note_event(request, updated)
    await _route_note_to_agent(updated, text, body.source)
    return updated


async def _publish_withdraw_event(request: Request, decision: dict) -> None:
    """Best-effort: push a ``decision.withdrawn`` event to the owner's channel so
    open Decisions windows drop the card from the pending inbox live."""
    bus = getattr(request.app.state, "event_bus", None)
    if bus is None:
        return
    payload = dict(decision) if isinstance(decision, dict) else {"id": decision.get("id")}
    payload["decision_id"] = payload.get("id")
    owner = str(payload.get("user_id") or "").strip()
    if not owner:
        return
    try:
        await bus.publish_to(f"user:{owner}", SystemEvent(
            kind="decision.withdrawn",
            source="decisions",
            targets=["user"],
            payload=payload,
        ))
    except Exception:
        logger.warning(
            "decision.withdrawn SSE broadcast failed for %s",
            decision.get("id"),
            exc_info=True,
        )


@router.post("/api/decisions/{decision_id}/withdraw")
async def withdraw_decision(
    decision_id: str,
    body: WithdrawIn,
    request: Request,
    agent_cid: str | None = Depends(_authenticate_request),
):
    """Asker-side withdraw of a decision that went moot before it was answered
    (tsk-5dulr5).

    Only the ORIGINAL asker may withdraw: on the agent path (registry JWT with
    decisions_write on the decision's own project) the authenticated canonical
    id must equal ``from_agent``; on the session path the caller must own the
    decision or be an admin. Every refusal collapses to 404 so the route is not
    an existence oracle (same rule as answer/agent). Device bearers are not on
    this route's allowlist and never reach it.

    A non-empty reason is required (400) and stored on the record. Allowed only
    from ``pending``; answered/superseded/withdrawn are terminal (409). The row
    is never deleted: it leaves the pending inbox and stays in history under
    ``status=withdrawn``. Each withdraw leaves a forensic governance audit
    entry, like a driver-token mint.
    """
    store = request.app.state.decision_store
    existing = await store.get(decision_id)
    if existing is None:
        return JSONResponse({"error": "not found"}, status_code=404)

    if agent_cid is not None:
        from tinyagentos.agent_token_auth import (
            PROJECT_SCOPE_MISMATCH_DETAIL,
            check_agent_scope_for_project,
        )
        try:
            cid = await check_agent_scope_for_project(
                request, "decisions_write", existing.get("project_id")
            )
        except HTTPException as exc:
            if exc.status_code == 403 and exc.detail == PROJECT_SCOPE_MISMATCH_DETAIL:
                return JSONResponse({"error": "not found"}, status_code=404)
            raise
        if cid is None or existing.get("from_agent") != cid:
            return JSONResponse({"error": "not found"}, status_code=404)
        actor = cid
        via = "agent"
    else:
        uid = getattr(request.state, "user_id", None)
        if not uid:
            raise HTTPException(status_code=401, detail="authentication required")
        is_admin = bool(getattr(request.state, "is_admin", False))
        if not is_admin and existing.get("user_id") != uid:
            return JSONResponse({"error": "not found"}, status_code=404)
        actor = uid
        via = "session"

    reason = body.reason.strip()
    if not reason:
        return JSONResponse({"error": "reason must not be empty"}, status_code=400)

    updated = await store.withdraw(decision_id, reason, actor)
    if updated is None:
        return JSONResponse({"error": "already answered or not pending"}, status_code=409)

    from tinyagentos.routes.agent_registry import _audit_governance
    await _audit_governance(
        request,
        action="decision-withdraw",
        canonical_id=existing.get("from_agent") or "",
        actor_user_id=actor,
        before_status="pending",
        after_status="withdrawn",
        decision_id=decision_id,
        reason=reason,
        via=via,
    )
    await _publish_withdraw_event(request, updated)
    await _close_decision_notification(request, updated)
    await _fanout_decision_state(request, updated, "dismissed")
    return updated


async def _apply_execution_grant(request: Request, decision: dict, value) -> bool:
    """Side effect for an execution-gate Decision (agent governance #160 slice
    1): the decision's metadata carries {kind: "execution_gate", agent_name,
    action_class, tool}. Approving it writes a short-lived execution grant so
    the agent's retry of that exact action passes the policy gate without
    asking again; either way the agent is notified so it can retry or stop.
    Mirrors ``_apply_app_grant``: the answer is already persisted, so a grant-
    store hiccup must not fail the answer."""
    meta = decision.get("metadata") or {}
    if meta.get(SERVER_RAISED_KEY) is not True:
        logger.warning(
            "gate decision %s refused: missing server provenance (kind=%r)",
            decision.get("id"), meta.get("kind"),
        )
        return False
    if meta.get("kind") != "execution_gate":
        return False
    policies = getattr(request.app.state, "execution_policies", None)
    agent_name = meta.get("agent_name")
    action_class = meta.get("action_class")
    if policies is None or not agent_name or not action_class:
        return False
    approved = value == "approve"
    granted = False
    try:
        if approved:
            await policies.add_grant(agent_name, action_class, decision.get("id"))
            granted = True
    except Exception:
        # Best-effort: the answer is already persisted, so a grant-store write
        # must not fail the request. Log it rather than swallow silently so a
        # broken grant write is diagnosable.
        logger.warning(
            "execution grant write failed for agent %s (decision %s)",
            agent_name, decision.get("id"), exc_info=True,
        )
    # decision["from_agent"] is already agent_name (set when the gate created
    # this decision in skill_exec.py); reuse the existing answer-routing path.
    # Only tell the agent it may retry when the grant actually persisted -- if
    # the write failed, the gate will re-prompt on retry, so say so honestly.
    if not approved:
        reply = "your action was denied"
    elif granted:
        reply = "you may retry the action now"
    else:
        reply = "your action was approved, but saving the grant failed - please retry"
    await _route_answer_to_agent(decision, reply)
    return True


async def _apply_device_pairing_grant(request: Request, decision: dict, value) -> bool:
    """Side effect for a device_pairing Decision (taOS S4e): the decision's
    metadata carries {kind: "device_pairing", pair_request_id}. Approving it
    mints the device via DeviceStore.register (bound to the user the Decision
    was addressed to -- F1) and atomically transitions THAT pair request to
    accepted (F2); denying transitions it to denied. Expiry is enforced here,
    at approve time, not merely hidden from the poll (F6).

    Mirrors ``_apply_app_grant``: the answer is already persisted, so a store
    hiccup must not fail the answer. Returns True when the decision was a
    device_pairing one (there is no asking agent to route a reply to -- the
    requesting device learns the outcome by polling its pair request).

    Double-mint safety (F5): the Decisions store's ``answer`` is itself atomic
    (a second answer 409s before any applier runs), so this applier runs at
    most once per decision, and creation makes exactly one decision per pair
    request. Belt-and-braces on top: if the pair request's conditional
    pending->accepted UPDATE reports the row was already decided, the freshly
    minted device is revoked rather than left dangling."""
    meta = decision.get("metadata") or {}
    if meta.get(SERVER_RAISED_KEY) is not True:
        logger.warning(
            "gate decision %s refused: missing server provenance (kind=%r)",
            decision.get("id"), meta.get("kind"),
        )
        return False
    if meta.get("kind") != "device_pairing":
        return False
    store = getattr(request.app.state, "device_pair_requests", None)
    pair_request_id = meta.get("pair_request_id")
    if store is None or not pair_request_id:
        return False
    decided_by = decision.get("user_id") or "user"
    try:
        record = await store.get(pair_request_id)
        if record is None:
            return True
        if value != "approve":
            await store.set_decision(pair_request_id, "denied", decided_by=decided_by)
            return True
        from tinyagentos.device_pair_requests_store import _live_status
        if _live_status(record) == "expired":
            # F6: an approval of an already-expired request persists the expiry
            # instead of minting.
            await store.set_decision(pair_request_id, "expired", decided_by=decided_by)
            return True
        device_store = getattr(request.app.state, "device_store", None)
        if device_store is None:
            logger.warning(
                "device pairing approve: device_store missing (decision %s)",
                decision.get("id"),
            )
            return True
        # F1: the device is bound to the user the Decision was addressed to,
        # never to anything the unauthenticated creator supplied.
        device = await device_store.register(
            user_id=decided_by,
            platform=record.get("platform") or "",
            display_name=record.get("display_name") or "",
        )
        updated = await store.set_decision(
            pair_request_id, "accepted",
            device_id=device["device_id"], decided_by=decided_by,
        )
        if updated is None:
            # Lost a (should-be-impossible) race: request already decided.
            # Revoke the fresh mint so no orphan credential survives.
            await device_store.revoke(device["device_id"])
    except Exception:
        logger.warning(
            "device pairing grant failed for decision %s", decision.get("id"), exc_info=True,
        )
    return True


async def _apply_delegation_grant(request: Request, decision: dict, value) -> bool:
    """Side effect for a delegation-gate Decision (#161 gated delegation): the
    decision's metadata carries {kind: "delegation_gate", from_agent, to_agent,
    task_id, task_title, note}. Approving it writes a short-lived delegate
    grant (so a future delegation by the same agent doesn't re-ask until the
    grant expires) AND completes THIS delegation (assign the task + notify
    to_agent); denying just routes the answer. Mirrors
    ``_apply_execution_grant``: the answer is already persisted, so a
    grant-store or delegation-completion hiccup must not fail the answer."""
    meta = decision.get("metadata") or {}
    if meta.get(SERVER_RAISED_KEY) is not True:
        logger.warning(
            "gate decision %s refused: missing server provenance (kind=%r)",
            decision.get("id"), meta.get("kind"),
        )
        return False
    if meta.get("kind") != "delegation_gate":
        return False
    policies = getattr(request.app.state, "execution_policies", None)
    from_agent = meta.get("from_agent")
    to_agent = meta.get("to_agent")
    if policies is None or not from_agent or not to_agent:
        return False
    approved = value == "approve"
    completed = False
    if approved:
        try:
            from tinyagentos.routes.delegation import complete_delegation
            await complete_delegation(
                request,
                from_agent=from_agent,
                to_agent=to_agent,
                task_id=meta.get("task_id"),
                task_title=meta.get("task_title"),
                project_id=decision.get("project_id"),
                note=meta.get("note") or "",
            )
            completed = True
        except Exception:
            logger.warning(
                "delegation completion failed for decision %s", decision.get("id"), exc_info=True,
            )
        # Grant the delegate capability only once THIS delegation actually
        # completed. Writing it before completion leaked a grant on failure: a
        # later delegation by the same agent would then skip approval while the
        # original assignment had silently never happened.
        if completed:
            try:
                await policies.add_grant(from_agent, "delegate", decision.get("id"))
            except Exception:
                logger.warning(
                    "delegate grant write failed for agent %s (decision %s)",
                    from_agent, decision.get("id"), exc_info=True,
                )
    # Tell the agent the truth: only claim the task was assigned when the
    # completion actually succeeded, so a failed assign is not reported as done.
    if not approved:
        reply = "delegation denied"
    elif completed:
        reply = "delegation approved - the task has been assigned"
    else:
        reply = "delegation approved, but assigning the task failed - please retry"
    await _route_answer_to_agent(decision, reply)
    return True


async def _deliver_delegation_invite(
    request: Request,
    meta: dict,
    invite_id: str,
) -> None:
    """Best-effort: deliver a minted delegation invite_id to the requester
    over the peer channel so their agent runner can redeem it.

    Never raises — the invite is already minted and persisted on this side,
    so a delivery failure must not roll it back.
    """
    contact_id = meta.get("contact_id", "")
    agent_slug = meta.get("agent_slug", "")
    project_id = meta.get("project_id", "")

    if not contact_id or not invite_id:
        return

    contacts_store = getattr(request.app.state, "contacts_store", None)
    if contacts_store is None:
        return

    try:
        from tinyagentos.peer import send_envelope

        body: dict = {
            "invite_id": invite_id,
            "agent_slug": agent_slug,
            "project_id": project_id,
        }
        delivered, err = await send_envelope(
            contacts_store,
            to_contact_id=contact_id,
            kind="delegation_status",
            body=body,
        )
        if not delivered:
            logger.warning(
                "delegation_status delivery failed for decision invite %s: %s",
                invite_id, err,
            )
    except Exception:
        logger.warning(
            "delegation_status delivery error for invite %s", invite_id, exc_info=True,
        )


async def _apply_collab_delegation_grant(request: Request, decision: dict, value) -> bool:
    """Side effect for a cross-user collab delegation-gate Decision (D1): the
    decision's metadata carries {kind: "collab_delegation_gate", contact_id,
    agent_slug, display_name, granted_scopes, denied_scopes, project_id}.
    Approving it mints the sponsored project invite via
    ``complete_delegation_approval`` — this is the manual approval path that
    previously had NO caller, so a delegation request reached a Decisions card
    but nothing ever happened on approval.  Denying just routes the answer.
    Mirrors ``_apply_delegation_grant``: the answer is already persisted, so a
    mint hiccup must not fail the answer."""
    meta = decision.get("metadata") or {}
    if meta.get(SERVER_RAISED_KEY) is not True:
        logger.warning(
            "gate decision %s refused: missing server provenance (kind=%r)",
            decision.get("id"), meta.get("kind"),
        )
        return False
    if meta.get("kind") != "collab_delegation_gate":
        return False
    approved = value == "approve"
    completed = False
    invite_id = None
    if approved:
        try:
            from tinyagentos.delegation_handler import complete_delegation_approval

            result = await complete_delegation_approval(
                request, decision_metadata=meta
            )
            completed = result.get("status") == "approved"
            if completed:
                invite_id = result.get("invite_id")
        except Exception:
            logger.warning(
                "collab delegation approval failed for decision %s",
                decision.get("id"), exc_info=True,
            )
    # The collab delegation decision's from_agent is a hub contact id (e.g.
    # "hub:sponsor"), not an "@agent" handle, so _route_answer_to_agent is a
    # no-op here; the mint result is delivered over the peer channel.  Keep the
    # reply routing call for symmetry/consistency with the other gate handlers.
    if not approved:
        reply = "delegation denied"
    elif completed:
        reply = "delegation approved - the agent invite has been minted"
    else:
        reply = "delegation approved, but minting the invite failed - please retry"
    await _route_answer_to_agent(decision, reply)
    # Deliver the invite_id to the requester over the peer channel so their
    # agent runner can redeem it.  Best-effort: the invite is already minted
    # and persisted; a delivery failure does not roll back the mint.
    if completed and invite_id:
        await _deliver_delegation_invite(request, meta, invite_id)
    return True


@router.post("/api/decisions/{decision_id}/answer/agent")
async def answer_decision_as_agent(
    decision_id: str,
    request: Request,
    body: AnswerIn,
    caller: str | None = Depends(_authenticate_request),
):
    """Agent mirror: only the asking agent can answer its own decision.

    Verifies the registry JWT holds decisions_write for the decision's project,
    checks from_agent ownership, records the answer with source=mirrored_from_chat
    and the agent's canonical id as the mirroring actor, then pushes to the
    asking agent via A2A.  Consent side effects (app/execution/delegation grants)
    are intentionally NOT run on this path for gate-kind decisions (409).

    The bearer identity is verified by the _authenticate_request dependency
    (which runs before body parsing) so a bad token 401s before a 422 can leak
    and no invalid token can probe decision existence via timing.
    """
    if caller is None:
        return JSONResponse({"error": "not found"}, status_code=404)

    store = request.app.state.decision_store
    existing = await store.get(decision_id)
    # An answered Decision stays reachable here: a repeat of the same answer
    # gets the stored record back (repeat-safe), a different one a conflict.
    if existing is None or existing.get("status") not in ("pending", "answered"):
        return JSONResponse({"error": "not found"}, status_code=404)

    # Project-scoped (least privilege): the agent must hold decisions_write
    # on the decision's OWN project, not just any project.  5d207ec
    # mistakenly swapped this for project-agnostic check_agent_scope,
    # letting any decisions_write grant on ANY project authorize answer
    # on EVERY project.  Restored from 6410e3c.
    # Collapse PROJECT_SCOPE_MISMATCH to 404 so the route is not an
    # existence oracle (never distinguish 403-vs-404 to a caller).
    from tinyagentos.agent_token_auth import (
        PROJECT_SCOPE_MISMATCH_DETAIL,
        check_agent_scope_for_project,
    )
    try:
        canonical_id = await check_agent_scope_for_project(
            request, "decisions_write", existing.get("project_id")
        )
    except HTTPException as exc:
        if exc.status_code == 403 and exc.detail == PROJECT_SCOPE_MISMATCH_DETAIL:
            return JSONResponse({"error": "not found"}, status_code=404)
        raise
    if canonical_id is None:
        return JSONResponse({"error": "not found"}, status_code=404)

    # Verify ownership: only the asking agent can answer its own decision.
    if existing.get("from_agent") != canonical_id:
        return JSONResponse({"error": "not found"}, status_code=404)

    # Gate-kind decisions must NOT be mirror-approvable by an agent.
    # An agent that creates a privileged gate decision (execution_gate,
    # delegation_gate, app_grant) and then mirrors "approve" through its
    # own answer/agent endpoint would be able to dismiss the pending gate
    # card from the owner's inbox without the owner ever seeing it.
    meta = (existing.get("metadata") or {})
    gate_kind = meta.get("kind") if isinstance(meta, dict) else None
    if gate_kind in GATE_DECISION_KINDS:
        return JSONResponse(
            {"error": "gate decisions cannot be answered by the asking agent"},
            status_code=409,
        )

    # Validate select-type answers against declared options (same as human path).
    dtype = existing.get("type")
    if dtype in ("single_select", "multi_select"):
        if body.other_value is not None:
            if dtype == "single_select":
                if body.value is not None and isinstance(body.value, str) and body.value.strip():
                    return JSONResponse(
                        {"error": "cannot combine value with other_value"},
                        status_code=400,
                    )
            else:
                vals = body.value if isinstance(body.value, list) else None
                if vals is None:
                    return JSONResponse({"error": "invalid answer value shape"}, status_code=400)
                valid = {
                    o.get("value")
                    for o in (existing.get("options") or [])
                    if o.get("value") is not None
                }
                if not vals and not (body.other_value or "").strip():
                    return JSONResponse({"error": "answer requires at least one option or other_value"}, status_code=400)
                if valid and any(v not in valid for v in vals):
                    return JSONResponse({"error": "answer must be a subset of the options"}, status_code=400)
        else:
            valid = {
                o.get("value")
                for o in (existing.get("options") or [])
                if o.get("value") is not None
            }
            if valid:
                try:
                    if dtype == "single_select":
                        if body.value not in valid:
                            return JSONResponse({"error": "answer is not one of the options"}, status_code=400)
                    else:
                        vals = body.value if isinstance(body.value, list) else None
                        if not vals or any(v not in valid for v in vals):
                            return JSONResponse({"error": "answer must be a subset of the options"}, status_code=400)
                except TypeError:
                    return JSONResponse({"error": "invalid answer value shape"}, status_code=400)

    # Agent mirrors are always from chat; record the canonical agent id as the
    # mirroring actor (not "user") so the audit trail is complete.
    source = "mirrored_from_chat"
    # The answer is the decider's own words reported by the agent: the owner is
    # the answerer, the asking agent is recorded as the reporter.
    answered_by = existing.get("user_id") or canonical_id
    dtype = existing.get("type")
    if dtype == "single_select" and body.other_value is not None:
        stored_value = body.other_value.strip()
    elif dtype == "multi_select" and body.other_value is not None:
        vals = list(body.value) if isinstance(body.value, list) else []
        stored_value = [*vals, body.other_value.strip()]
    else:
        stored_value = body.value

    async def _already_answered(current: dict):
        if (current.get("answer") or {}).get("value") == stored_value:
            return current  # same answer repeated: the stored record, no error
        kept = await _keep_later_answer_as_note(
            request, decision_id, stored_value, source, canonical_id,
            _answer_text(current, stored_value),
        )
        return JSONResponse(
            {"error": "already answered", "decision": kept or current}, status_code=409
        )

    if existing.get("status") == "answered":
        return await _already_answered(existing)
    updated = await store.answer(
        decision_id, stored_value, answered_by, source=source,
        other_value=body.other_value, note=body.note, reported_by=canonical_id,
    )
    if updated is None:
        current = await store.get(decision_id)
        if current is not None and current.get("status") == "answered":
            return await _already_answered(current)
        return JSONResponse({"error": "already answered or not pending"}, status_code=409)

    # Broadcast live so open surfaces (chat + Decisions app) resolve in place.
    await _publish_answer_event(request, updated)
    await _close_decision_notification(request, updated)

    # Route the answer to the A2A bus so the asking agent can pick it up.
    # Consent side effects (app/execution/delegation grants) are intentionally
    # NOT run on the agent mirror path: an agent must not be able to create a
    # privileged decision and then self-approve the consent via its own mirror
    # endpoint.  Only the human answer path runs consent side effects.
    await _route_answer_to_agent(updated, stored_value, note=body.note)
    return updated


async def _apply_app_grant(request: Request, decision: dict, value) -> bool:
    """Side effect for an app-grant consent Decision: write the per-capability
    grant decisions to the app_grants ledger. The decision's metadata carries
    {kind: "app_grant", app_id, capabilities}; for the multi_select consent card
    the answer is the list of granted capability values, so the rest are denied.
    Best-effort: the answer is already persisted, so a grant-store hiccup must
    not fail the answer. Returns False: app grants do not route an agent reply,
    so the caller sends the generic answer."""
    meta = decision.get("metadata") or {}
    if meta.get(SERVER_RAISED_KEY) is not True:
        logger.warning(
            "gate decision %s refused: missing server provenance (kind=%r)",
            decision.get("id"), meta.get("kind"),
        )
        return False
    if meta.get("kind") != "app_grant":
        return False
    grants = getattr(request.app.state, "app_grants", None)
    app_id = meta.get("app_id")
    caps = meta.get("capabilities") or []
    if grants is None or not app_id:
        return False
    user_id = decision.get("user_id") or ""
    granted = set(value if isinstance(value, list) else [value])
    try:
        for cap in caps:
            await grants.set_decision(
                user_id, app_id, cap,
                decision="granted" if cap in granted else "denied",
            )
    except Exception:
        # Best-effort: the answer is already persisted, so a ledger write must
        # not fail the request. Log it rather than swallow silently so a broken
        # grant write is diagnosable (the user can re-grant via the Permissions
        # app).
        logger.warning(
            "app_grant ledger write failed for app %s (decision %s)",
            app_id, decision.get("id"), exc_info=True,
        )
    return False


async def _apply_project_create_grant(request: Request, decision: dict, value) -> bool:
    """Side effect for a project_create Decision: on approve, create the project
    and make the requester the lead member. On deny, mark the linked auth
    request as refused. Best-effort: the answer is already persisted, so a
    project-store hiccup must not fail the answer. Returns True when the
    decision was a project_create one so the caller skips the generic agent
    reply routing."""
    meta = decision.get("metadata") or {}
    if meta.get(SERVER_RAISED_KEY) is not True:
        logger.warning(
            "project_create decision %s refused: missing server provenance",
            decision.get("id"),
        )
        return False
    if meta.get("kind") != "project_create":
        return False

    auth_request_id = meta.get("auth_request_id")
    if not auth_request_id:
        return False

    auth_store = getattr(request.app.state, "auth_requests", None)
    if auth_store is None:
        return False

    auth_record = await auth_store.get(auth_request_id)
    if auth_record is None or auth_record.get("status") != "pending":
        return False

    approved = value == "approve"

    if approved:
        pstore = getattr(request.app.state, "project_store", None)
        if pstore is None:
            logger.warning("project_create: project_store missing for decision %s", decision.get("id"))
            return False

        requested_name = meta.get("requested_name", "")
        requested_slug = meta.get("requested_slug", "")
        from_agent = meta.get("from_agent", "")

        project = None
        try:
            project = await pstore.create_project_with_lead(
                name=requested_name,
                slug=requested_slug,
                created_by=from_agent,
                member_id=from_agent,
                user_id=decision.get("user_id") or "",
            )
        except Exception:
            logger.warning(
                "project_create project creation failed for decision %s",
                decision.get("id"), exc_info=True,
            )
            try:
                await auth_store.set_decision(
                    auth_request_id,
                    "refused",
                    decided_by=decision.get("user_id") or "",
                )
            except Exception:
                logger.warning(
                    "project_create refusal after project failure failed for decision %s",
                    decision.get("id"), exc_info=True,
                )
            await _route_answer_to_agent(
                decision,
                f"project creation failed - auth request {auth_request_id} refused",
            )
            return True

        granted = False
        try:
            grants_store = getattr(request.app.state, "agent_grants", None)
            if grants_store is not None:
                await grants_store.add_grant(
                    from_agent, "project_tasks", tier="once", project_id=project["id"]
                )
            granted = True
        except Exception:
            logger.warning(
                "project_create grant write failed for decision %s",
                decision.get("id"), exc_info=True,
            )

        if not granted:
            try:
                await pstore.set_status(project["id"], "deleted")
            except Exception:
                logger.warning(
                    "project_create project cleanup failed for decision %s",
                    decision.get("id"), exc_info=True,
                )
            try:
                await auth_store.set_decision(
                    auth_request_id,
                    "refused",
                    decided_by=decision.get("user_id") or "",
                )
            except Exception:
                logger.warning(
                    "project_create refusal after grant failure failed for decision %s",
                    decision.get("id"), exc_info=True,
                )
            await _route_answer_to_agent(
                decision,
                f"project creation approved, but saving the grant failed - auth request {auth_request_id} refused",
            )
            return True

        try:
            accepted = await auth_store.set_decision(
                auth_request_id,
                "accepted",
                canonical_id=from_agent,
                granted_scopes=["project_tasks"],
                decided_by=decision.get("user_id") or "",
            )
        except Exception:
            logger.warning(
                "project_create acceptance failed for decision %s",
                decision.get("id"), exc_info=True,
            )
            accepted = None

        if not accepted:
            try:
                await pstore.set_status(project["id"], "deleted")
            except Exception:
                logger.warning(
                    "project_create project cleanup failed for decision %s",
                    decision.get("id"), exc_info=True,
                )
            grants_store = getattr(request.app.state, "agent_grants", None)
            if grants_store is not None:
                try:
                    await grants_store.revoke_grant(
                        from_agent, "project_tasks", project_id=project["id"]
                    )
                except Exception:
                    logger.warning(
                        "project_create grant revoke failed for decision %s",
                        decision.get("id"), exc_info=True,
                    )
            try:
                await auth_store.set_decision(
                    auth_request_id,
                    "refused",
                    decided_by=decision.get("user_id") or "",
                )
            except Exception:
                logger.warning(
                    "project_create refusal after acceptance failure failed for decision %s",
                    decision.get("id"), exc_info=True,
                )
            await _route_answer_to_agent(
                decision,
                f"project creation approved, but acceptance failed - auth request {auth_request_id} refused",
            )
            return True

        # Project created and accepted: ensure its A2A channel (taOS #2115).
        # Best-effort, like the other creation paths; ensure is idempotent.
        try:
            from tinyagentos.projects.a2a import ensure_a2a_channel

            await ensure_a2a_channel(
                request.app.state.chat_channels,
                pstore,
                project["id"],
                config=getattr(request.app.state, "config", None),
                agent_registry=getattr(request.app.state, "agent_registry", None),
            )
        except Exception:
            logger.warning(
                "a2a ensure failed for project_create decision %s", decision.get("id"), exc_info=True
            )
    else:
        try:
            await auth_store.set_decision(
                auth_request_id,
                "refused",
                decided_by=decision.get("user_id") or "",
            )
        except Exception:
            logger.warning(
                "project_create refusal failed for decision %s",
                decision.get("id"), exc_info=True,
            )

    return True
