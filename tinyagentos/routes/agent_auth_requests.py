from __future__ import annotations

"""Routes for the external-agent consent loop (Phase 1).

POST   /api/agents/auth-requests                       — submit an access request (EXEMPT, no auth)
GET    /api/agents/auth-requests/{request_id}          — poll request status (EXEMPT, opaque-id cap)
POST   /api/agents/auth-requests/{request_id}/approve  — approve + mint identity (admin only)
POST   /api/agents/auth-requests/{request_id}/use-existing -- add the held agent (admin, mints nothing)
POST   /api/agents/auth-requests/{request_id}/deny     — deny the request (admin only)
GET    /api/agents/auth-requests                       — list pending requests (admin only)
GET    /api/agents/scope-vocabulary                    — grantable scopes + the project-bound subset
GET    /api/agents/scope-requests                      — list scope requests (admin: all; owner: their agents)

The two public endpoints (create + status poll) are added to auth_middleware.EXEMPT_PATHS
so unauthenticated external agents can reach them.  The opaque UUID request_id acts as a
capability token for the poll endpoint — only the caller who received the id can poll it.

Security notes
--------------
 * The token field is returned ONLY on status == 'accepted'.
* Admin gate on approve / deny / list — checked via current_user + is_admin flag.
* Abuse cap: at most _PENDING_CAP pending requests per (identity_claim, framework) pair;
  further submissions receive 429.
"""

import asyncio
import logging
from datetime import datetime, timezone
from typing import Any, Coroutine, Optional

from aiosqlite import IntegrityError
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, StrictInt

from tinyagentos.agent_grant_guards import (
    apply_scope_grant_request,
    find_expired_project_grants,
    reject_expired_project_grants,
)
from tinyagentos.agent_request_locks import approve_lock, assignment_lock
from tinyagentos.agent_registry_store import (
    TOKEN_STORAGE_GUIDANCE,
    agent_slug_or_fallback,
    mint_registry_token,
)
from tinyagentos.agent_request_duration import (
    MAX_GRANT_DURATION_SECS,
    _expires_at_from_duration as _expires_at_from_duration_impl,
    _human_duration as _human_duration_impl,
)
from tinyagentos.agent_request_lifecycle import (
    mount_agent_request_routes,
    present_auth_requests,
    sweep_auth_requests,
    sweep_scope_requests,
)
from tinyagentos.agent_token_auth import check_agent_identity, check_agent_identity_claims
from tinyagentos.auth_context import CurrentUser, current_user, require_owner_or_admin
from tinyagentos.person_guards import refuse_agent_token, require_project_owner_or_admin
from tinyagentos.base_store import PendingCapExceeded
from tinyagentos.config import slugify_agent_name
from tinyagentos.notification_labels import admin_user_ids, project_label
from tinyagentos.routes.projects import _free_suggestions

logger = logging.getLogger(__name__)

router = APIRouter()

# Maximum number of unresolved pending requests allowed from the same
# identity_claim + framework before new submissions are rate-limited. Handed to
# the store's create(), which compares it inside the INSERT — never counted
# here first (see create_auth_request).
_PENDING_CAP = 5


def _human_duration(duration_secs: object) -> str:
    """Compatibility wrapper; implementation lives in agent_request_duration."""
    return _human_duration_impl(duration_secs)


def _expires_at_from_duration(duration_secs: object) -> str | None:
    """Compatibility wrapper; implementation lives in agent_request_duration."""
    return _expires_at_from_duration_impl(duration_secs)

# Closed vocabulary of grantable scopes — surfaced to the user in the
# desktop consent actions (desktop/src/components/ConsentActions.tsx).
VALID_SCOPES = frozenset({
    "a2a_send",
    "a2a_receive",
    "files_read",
    "files_write",
    "registry_feeds_read",
    # Self-only chat session: drain the agent's OWN chat events and post its
    # OWN replies (/api/agents/self/chat/*). Identity comes from the token.
    "chat_session",
    # Self-only secrets read: read ONLY secrets granted to the agent named by
    # the verified token (/api/agents/self/secrets/{name}). Identity comes from
    # the token; grants no list/write/delete.
    "secrets_read_own",
    # Least-privilege kanban access: task read + lifecycle + comments for the
    # agent's OWN project only (bound by the token's project_id claim). Does NOT
    # grant task create, member management, or project lifecycle.
    "project_tasks",
    # Looking at a project's board and nothing else: the GET task routes. No
    # claim, close, comment or edit, and no project membership.
    "project_tasks_read",
    # Authoring cards, deliberately SEPARATE from project_tasks. project_tasks
    # is documented and tested as read + lifecycle + comments only ("Invariant
    # 2 + 5"), so widening it would retroactively grant authoring to every agent
    # already approved for it, invisibly to whoever approved them. A distinct
    # scope keeps an existing approval meaning exactly what it meant when it was
    # given, and makes authoring an explicit per-agent opt-in.
    "project_tasks_create",
    # Editing a card's own fields (title, body, labels, status, priority).
    # Distinct from project_tasks (read + lifecycle + comments) and
    # project_tasks_create (authoring): an agent may PATCH only its OWN cards or
    # those on a project it leads, and only the whitelisted fields.
    "project_tasks_update",
    # Canvas access: read and write on a specific project's canvas. Like
    # project_tasks, a project_id is required so the token is bound to the
    # operator-validated project rather than whatever the unauthenticated agent
    # named in the request.
    "canvas_read",
    "canvas_write",
    # Raise decisions in the Decisions app: decisions_write (post), decisions_read
    # (list own). A global (null-project) grant authorizes OS-level decisions; a
    # per-project grant authorizes that project only. The route verifies the grant.
    "decisions_read",
    "decisions_write",
    # Agent notifications: post taOS notifications through the store so SSE
    # and web-push fire. A global grant authorizes OS-level posts (to admins);
    # a per-project grant authorizes that project only. The route verifies
    # the grant.
    "notifications_write",
    # Doc-review stamps: read/set review state on a project's docs
    # (project-bound like project_tasks). Reconciled from master at beta.45 -
    # the routes shipped on every install while the scope was missing here.
    "project_doc_review",
    # Project notes: read/write a project's persistent idea notes
    # (title + markdown body) by a session owner/admin or a project-bound
    # project_notes grant holder. Mirrors project_doc_review's single-scope
    # read+write surface for a lightweight persistent notes surface.
    "project_notes",
    "observatory_control",
    # Render jobs on the graphics queue (POST /api/gpu/render-jobs): the agent
    # submits, reads and cancels its OWN renders only. Identity comes from the
    # token; no access to images, the queue or its settings.
    "gpu_render",
    # Project lists: read/write a project's checklist lists (title, description,
    # status) and their entries (text, category, status, done, position) by a
    # session owner/admin or a project-bound project_lists grant holder. Mirrors
    # project_notes' single-scope read+write surface for a lightweight lists
    # surface scoped to a project.
    "project_lists",
    # Memory access: read an agent's own memory index.
    "memory_read",
    # Memory access: write to an agent's own memory namespace.
    "memory_write",
    # Cluster worker list (taOS #3227): read the full-but-not-admin view of
    # GET /api/cluster/workers -- capabilities, backends, resources,
    # free_vram_mb and loaded models, WITHOUT pairing state
    # (revoked/blocked/live_token), host_lan_ip or hardware. A global scope:
    # deliberately not project-bound, so it is not in _PROJECT_SCOPES.
    "cluster_read",
    # Memory service record authorship: the memory service enforces it from the
    # registry grants feed. The controller's service principal holds this one
    # only. records:read and a2a_read are reserved and deliberately absent.
    "records:write",
})


# ---------------------------------------------------------------------------
# Request bodies
# ---------------------------------------------------------------------------

class CreateAuthRequest(BaseModel):
    identity_claim: str
    framework: str
    requested_scopes: list[str] = []
    requested_skills: Optional[list[str]] = None
    reason: str = ""
    # Strict int: JSON true/false and "3600" are refused instead of being
    # coerced (true used to become a 1-second grant). A bound, when given,
    # must be a positive number of seconds up to MAX_GRANT_DURATION_SECS;
    # omit it (None) for an unbounded grant.
    duration_secs: Optional[StrictInt] = Field(
        default=None, gt=0, le=MAX_GRANT_DURATION_SECS
    )
    project_id: Optional[str] = None
    kind: str = "scope_request"
    requested_name: Optional[str] = None
    requested_slug: Optional[str] = None
    purpose: str = ""


class ApproveBody(BaseModel):
    granted_scopes: list[str]
    project_id: Optional[str] = None
    defer_binding: bool = False
    renew: bool = False
    # Make the approved agent the project's lead (membership role + the
    # projects.lead_member_id pointer). Needs an explicit project_id and a
    # membership-creating grant; refused otherwise rather than silently ignored.
    is_lead: bool = False
    # Admin-verified team member agent exception: permits the reserved 'taos-'
    # prefix (e.g. 'taOS-quickfix') while keeping bare 'taos' and 'user-' /
    # 'human-' / 'admin-' strictly reserved.
    verified_team_member: bool = False


class AssignAgentBody(BaseModel):
    canonical_id: str
    scopes: list[str]
    is_lead: bool = False


class RevokeAgentScopesBody(BaseModel):
    """Body for POST /api/projects/{project_id}/members/revoke-agent.

    ``scopes`` omitted or empty means "every grant this agent holds on this
    project" — the common "the review is finished, drop it" case.
    """

    canonical_id: str
    scopes: list[str] = []


class CreateScopeRequest(BaseModel):
    """Body for POST /api/agents/registry/{canonical_id}/scope-requests.

    An ALREADY-REGISTERED agent (or its owner/admin) asks for additional scope
    grants on that same identity. No new identity is minted on approval.
    """
    requested_scopes: list[str]
    project_id: Optional[str] = None
    reason: str = ""


class ApproveScopeBody(BaseModel):
    granted_scopes: list[str]
    project_id: Optional[str] = None
    renew: bool = False


class DenyScopeBody(BaseModel):
    """Optional body for POST .../scope-requests/{req_id}/deny.

    ``reason`` is the approver's explanation, recorded on the row and returned
    as ``deny_reason`` by the read routes so the agent learns why. The body is
    optional so a bare deny (the bell / toast) stays valid.
    """
    reason: str = Field(default="", max_length=2000)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _get_auth_requests_store(request: Request):
    store = getattr(request.app.state, "auth_requests", None)
    if store is None:
        raise RuntimeError("auth_requests store not on app.state")
    return store


def _get_grants_store(request: Request):
    store = getattr(request.app.state, "agent_grants", None)
    if store is None:
        raise RuntimeError("agent_grants store not on app.state")
    return store


def _get_registry_store(request: Request):
    store = getattr(request.app.state, "agent_registry", None)
    if store is None:
        raise RuntimeError("agent_registry store not on app.state")
    return store


def _get_scope_requests_store(request: Request):
    store = getattr(request.app.state, "agent_scope_requests", None)
    if store is None:
        raise RuntimeError("agent_scope_requests store not on app.state")
    return store


def _get_keypair(request: Request) -> tuple[bytes, bytes]:
    kp = getattr(request.app.state, "agent_registry_keypair", None)
    if kp is None:
        raise RuntimeError("agent_registry_keypair not on app.state")
    return kp


def _get_relationships(request: Request):
    rel = getattr(request.app.state, "relationships", None)
    if rel is None:
        raise RuntimeError("relationships manager not on app.state")
    return rel


async def _classify_proof(
    request: Request, *, require_active: bool = True
) -> tuple[str, str | None, int | None]:
    """Return (proof_status, proven_cid, proven_iat) from the request's Authorization header.

    Header absent -> ("none", None, None).
    Header present -> check_agent_identity_claims; truthy -> ("accepted", cid, iat);
    None or HTTPException -> ("rejected", None, None).

    ``require_active=False`` lets the consent flow record a proof token for an
    identity that is not currently active. The token still has to carry a valid
    signature and a non-superseded iat; only the status gate is relaxed (see
    ``check_agent_identity_claims``).
    """
    authorization_header = request.headers.get("authorization")
    has_auth_header = authorization_header is not None
    proof_status = "none" if not has_auth_header else "rejected"
    proven = None
    proven_iat = None
    if has_auth_header:
        try:
            result = await check_agent_identity_claims(
                request, require_active=require_active
            )
            if result is not None:
                proven, proven_iat = result
            if proven:
                proof_status = "accepted"
        except HTTPException:
            proven = None
            proven_iat = None
            proof_status = "rejected"
    return proof_status, proven, proven_iat


async def _retire_request_notification(request: Request, request_id: str) -> None:
    """Archive the bell notification for a now-decided auth request and push a
    live ``request.decided`` SSE event. Best effort: never fails the decision."""
    from tinyagentos.decision_events import publish_request_decided

    notifs = getattr(request.app.state, "notifications", None)
    hit = []
    if notifs is not None:
        try:
            hit = await notifs.archive_by_source_ref("auth_requests", request_id) or []
        except Exception:
            pass
    uids = [h.get("user_id") for h in hit if isinstance(h, dict) and h.get("user_id")]
    if getattr(request.state, "user_id", None):
        uids.append(request.state.user_id)
    await publish_request_decided(request, kind="auth_request", request_id=request_id, outcome="decided", user_ids=uids)


async def _retire_scope_request_notification(request: Request, request_id: str) -> None:
    """Archive the bell notification for a now-decided scope request and push a
    live ``request.decided`` SSE event. Best effort: never fails the decision."""
    from tinyagentos.decision_events import publish_request_decided

    notifs = getattr(request.app.state, "notifications", None)
    hit = []
    if notifs is not None:
        try:
            hit = await notifs.archive_by_source_ref("agent_scope_requests", request_id) or []
        except Exception:
            pass
    uids = [h.get("user_id") for h in hit if isinstance(h, dict) and h.get("user_id")]
    if getattr(request.state, "user_id", None):
        uids.append(request.state.user_id)
    await publish_request_decided(request, kind="scope_request", request_id=request_id, outcome="decided", user_ids=uids)


# Single source of truth for which scopes are meaningless without a project
# binding. This lived in three places (two function-local copies plus a module
# one), and fixing only one of them left the auth-request approval path -- the
# path an invite actually takes -- still granting files_* and
# project_tasks_create globally. One definition, referenced everywhere.
_CANVAS_SCOPES = {"canvas_read", "canvas_write"}
_FILES_SCOPES = {"files_read", "files_write"}
_PROJECT_SCOPES = {"project_tasks", "project_tasks_read", "project_tasks_create", "project_tasks_update", "project_lists", "project_notes", "project_doc_review"} | _CANVAS_SCOPES | _FILES_SCOPES


def _get_approve_lock(request: Request, request_id: str) -> asyncio.Lock:
    """Compatibility accessor; production code uses the ref-counted approve_lock()."""
    from tinyagentos.agent_request_locks import get_request_lock

    return get_request_lock(request, request_id)


async def _await_cleanup(coro: Coroutine[Any, Any, None]) -> None:
    """Run an approval-undo coroutine to completion, even if the current
    task is cancelled again while waiting.

    ``asyncio.shield`` alone does not give this: a second cancellation
    interrupts the shielded await and returns control to the caller
    while the cleanup keeps running detached — and the approve route
    releases the per-request lock as soon as the handler returns, so a
    retry could commit an approval in the window before the detached
    cleanup revokes its grants. Keep a strong reference to the cleanup
    task and keep waiting through repeated cancellations; the caller
    re-raises its own CancelledError once this returns, so cancellation
    is still propagated — just after the cleanup has finished, while
    the lock is still held. A cleanup failure is dropped here: the undo
    logs its own steps and must never mask the caller's cancellation.
    """
    task = asyncio.ensure_future(coro)
    while not task.done():
        try:
            await asyncio.shield(task)
        except asyncio.CancelledError:
            continue
        except Exception:  # noqa: BLE001 - cleanup is best-effort
            break
    if task.done() and not task.cancelled():
        # Retrieve any cleanup exception so it is not reported as an
        # un-retrieved task exception; the undo has already logged it.
        task.exception()


async def _resolve_agent_identity(request: Request, identity_claim: str, *, strict: bool = False) -> str:
    """Resolve the agent's canonical_id from a Bearer token if present, otherwise
    look it up in the registry by the slugified identity_claim, falling back to
    the raw claim only when no matching registry row exists.

    When ``strict`` is True (project_create path), an HTTPException from
    ``check_agent_identity`` is propagated, and a missing or unresolved identity
    raises 401 instead of returning the caller-supplied string.
    """

    try:
        cid = await check_agent_identity(request)
    except HTTPException:
        if strict:
            raise
        cid = None
    if cid:
        if strict and identity_claim:
            registry = getattr(request.app.state, "agent_registry", None)
            if registry is not None:
                record = await registry.get(cid)
                if record:
                    expected_handle = agent_slug_or_fallback(
                        identity_claim.strip().removeprefix("@").strip() or identity_claim
                    )
                    token_handle = agent_slug_or_fallback(
                        record.get("handle", "").strip().removeprefix("@").strip() or record.get("handle", "")
                    )
                    if token_handle != expected_handle:
                        raise HTTPException(status_code=403, detail="identity_claim does not match registry handle")
        return cid

    if strict:
        raise HTTPException(
            status_code=401,
            detail="unauthenticated: provide a valid registry token or a registered identity_claim",
        )

    registry = getattr(request.app.state, "agent_registry", None)
    if registry is not None:
        handle = agent_slug_or_fallback(
            identity_claim.strip().removeprefix("@").strip() or identity_claim
        )
        existing = await registry.get_by_handle(handle, status=None)
        if existing is not None:
            return existing["canonical_id"]
    return identity_claim


async def _handle_project_create_request(
    request: Request, body: CreateAuthRequest, store
) -> JSONResponse:
    """Process a kind=project_create auth request.

    Checks name/slug uniqueness synchronously. A collision returns 409 with
    suggestions and creates no auth-request row or Decision. A free slug
    creates an auth-request record and a pending approve/deny Decision.
    """
    if not body.requested_slug or not body.requested_name:
        raise HTTPException(
            status_code=400,
            detail="requested_name and requested_slug are required for project_create",
        )

    pstore = getattr(request.app.state, "project_store", None)
    if pstore is None:
        raise HTTPException(status_code=500, detail="project store unavailable")

    # Check slug collision first (the primary identifier).
    existing_slug = await pstore.get_project_by_slug(body.requested_slug)
    if existing_slug is not None:
        suggestions = await _free_suggestions(pstore, "slug", body.requested_slug)
        return JSONResponse(
            {
                "error": f"slug already used: {body.requested_slug}",
                "field": "slug",
                "taken": body.requested_slug,
                "suggestions": suggestions,
            },
            status_code=409,
        )

    # Check name collision.
    existing_name = await pstore.get_project_by_name(body.requested_name)
    if existing_name is not None:
        suggestions = await _free_suggestions(pstore, "name", body.requested_name)
        return JSONResponse(
            {
                "error": f"name already used: {body.requested_name}",
                "field": "name",
                "taken": body.requested_name,
                "suggestions": suggestions,
            },
            status_code=409,
        )

    from_agent = await _resolve_agent_identity(request, body.identity_claim, strict=True)

    proof_status, proven = "accepted", from_agent

    admins = [u for u in request.app.state.auth.list_users() if u.get("is_admin")]
    if not admins:
        raise HTTPException(status_code=409, detail="no admin to receive the decision")
    decider = admins[0]["id"]

    decision_store = request.app.state.decision_store

    # proof_status is fixed above; only the token iat is needed for rotation detection.
    _, _, proven_iat = await _classify_proof(request)

    record = None
    try:
        record = await store.create(
            identity_claim=from_agent,
            framework="project_create",
            requested_scopes=[],
            requested_skills=[],
            reason=body.purpose or body.reason,
            duration_secs=None,
            project_id=None,
            pending_cap=_PENDING_CAP,
            kind="project_create",
            requested_project_name=body.requested_name,
            requested_project_slug=body.requested_slug,
            purpose=body.purpose or body.reason,
            cap_identity=from_agent,
            cap_framework="project_create",
            proven_canonical_id=proven,
            proven_token_iat=proven_iat,
        )
    except PendingCapExceeded as exc:
        raise HTTPException(
            status_code=429,
            detail=(
                f"too many pending requests from identity {from_agent!r} "
                f"({exc.pending} pending; resolve existing requests first)"
            ),
        ) from None

    try:
        decision = await decision_store.create(
            from_agent=from_agent,
            question=(
                f"Agent {from_agent} requests to create project "
                f"'{body.requested_name}' ({body.requested_slug})"
            ),
            type="approve_deny",
            options=[
                {"label": "Approve", "value": "approve"},
                {"label": "Deny", "value": "deny"},
            ],
            context=body.purpose or body.reason,
            priority="normal",
            project_id=None,
            user_id=decider,
            metadata={
                "kind": "project_create",
                "_server_raised": True,
                "auth_request_id": record["id"],
                "requested_name": body.requested_name,
                "requested_slug": body.requested_slug,
                "purpose": body.purpose or body.reason,
                "from_agent": from_agent,
            },
        )
    except Exception:
        await store._db.execute(
            "DELETE FROM auth_requests WHERE id = ?",
            (record["id"],),
        )
        await store._db.commit()
        raise

    # The row names the requested project, and only an admin can decide it,
    # so address it to each admin instead of broadcasting it to every user.
    notifs = getattr(request.app.state, "notifications", None)
    if notifs is not None:
        webhook_sent = False
        # Reuse the admins resolved for the Decision above: a second listing
        # that failed would leave the request with no alert at all.
        for admin_id in [u["id"] for u in admins if u.get("id")]:
            try:
                await notifs.add(
                    title="Project creation request",
                    message=(
                        f"{from_agent} requests to create project "
                        f"'{body.requested_name}' ({body.requested_slug})"
                    ),
                    level="info",
                    source="auth_requests",
                    data={
                        "request_id": record["id"],
                        "identity_claim": from_agent,
                        "framework": body.framework,
                        "requested_name": body.requested_name,
                        "requested_slug": body.requested_slug,
                        "purpose": body.purpose or body.reason,
                    },
                    user_id=admin_id,
                    webhook=not webhook_sent,
                )
                webhook_sent = True
            except Exception:
                logger.warning(
                    "project create notification for %s failed", admin_id,
                    exc_info=True,
                )

    return JSONResponse(
        {"request_id": record["id"], "status": "pending", "decision_id": decision["id"], "proof_status": proof_status}
    )


# ---------------------------------------------------------------------------
# Routes — scope vocabulary (authenticated)
# ---------------------------------------------------------------------------

@router.get("/api/agents/scope-vocabulary")
# The dependency is the point: it is what makes this route authenticated. The
# handler needs nothing from the user -- the vocabulary is the same for all.
async def get_scope_vocabulary(_user: CurrentUser = Depends(current_user)):
    """Publish the grantable scope vocabulary and the project-bound subset.

    The consent surface (desktop/src/components/ConsentActions.tsx) has to know
    which scopes cannot be granted without a project_id, because that is what
    decides whether it renders the project picker at all. It used to know by
    keeping its own copy of `_PROJECT_SCOPES`, which fell six scopes behind:
    approving `files_write` rendered no picker, POSTed no project_id, and the
    approve handler answered 400 with nothing on screen the operator could act
    on. Every scope added below would have re-broken it the same silent way.

    So the list is written down once, here, and the client reads it. Note this
    route must stay ahead of `/api/agents/{name}` (routes/agents.py) in the
    include order in routes/__init__.py, or that path parameter swallows it —
    tests/test_consent_actions_scopes.py pins that.
    """
    return {
        "valid_scopes": sorted(VALID_SCOPES),
        "project_scopes": sorted(_PROJECT_SCOPES),
    }


# ---------------------------------------------------------------------------
# Routes — public (EXEMPT)
# ---------------------------------------------------------------------------

@router.post("/api/agents/auth-requests")
async def create_auth_request(request: Request, body: CreateAuthRequest):
    """Submit an access request from an external agent.

    No authentication required -- the agent has no credentials yet.
    Returns {request_id, status: 'pending'}.

    For kind='project_create', carries requested_name, requested_slug, and
    purpose. Slug (and name) uniqueness is checked synchronously against the
    project store; a collision returns 409 with suggestions and creates no
    auth-request row or Decision. A free slug creates an auth-request record
    and a pending approve/deny Decision attributed to the requester.
    """
    await sweep_auth_requests(request)
    store = _get_auth_requests_store(request)

    if body.kind == "project_create":
        return await _handle_project_create_request(request, body, store)

    if body.kind != "scope_request":
        raise HTTPException(
            status_code=400,
            detail=f"unknown kind: {body.kind!r}; valid: scope_request, project_create",
        )

    if not body.requested_scopes:
        raise HTTPException(
            status_code=400,
            detail="requested_scopes must not be empty for scope_request",
        )

    # Only known scopes may be requested -- reject unknown ones up front so
    # the admin is never shown (and can never approve) a scope the system
    # does not actually enforce.
    unknown = sorted(set(body.requested_scopes) - VALID_SCOPES)
    if unknown:
        raise HTTPException(
            status_code=400,
            detail=f"unknown scopes: {unknown}; valid: {sorted(VALID_SCOPES)}",
        )

    # Abuse cap: reject if too many pending requests from the same identity.
    # The cap is passed INTO create() and compared inside its INSERT rather
    # than counted here first: this route takes no credentials, so a burst of
    # concurrent posts is free, and a count-then-insert check hands every
    # request in that burst the same pre-insert count.
    
    # The consent flow may be filed by an identity that is not active yet
    # (pending) or was previously active and is now suspended. The proof token
    # establishes identity continuity; whether that identity may be reused is
    # decided at approve time, not here.
    proof_status, proven, proven_iat = await _classify_proof(
        request, require_active=False
    )

    try:
        record = await store.create(
            identity_claim=body.identity_claim,
            framework=body.framework,
            requested_scopes=body.requested_scopes,
            requested_skills=body.requested_skills,
            reason=body.reason,
            duration_secs=body.duration_secs,
            project_id=body.project_id,
            pending_cap=_PENDING_CAP,
            proven_canonical_id=proven,
            proven_token_iat=proven_iat,
        )
    except PendingCapExceeded as exc:
        raise HTTPException(
            status_code=429,
            detail=(
                f"too many pending requests from identity {body.identity_claim!r} "
                f"({exc.pending} pending; resolve existing requests first)"
            ),
        ) from None

    # Surface the request as a non-blocking bell + toast notification. The
    # data payload carries everything the inline consent actions need to
    # approve/deny without re-fetching. Best effort: a notification failure
    # must not fail the created request (mirrors decisions.py).
    notifs = getattr(request.app.state, "notifications", None)
    if notifs is not None:
        try:
            scopes = record["requested_scopes"] or []
            # Name the requested project so the approver is not left decoding
            # a prj- id (tsk-i7ghpa); the id still rides in data below.
            on_project = (
                f" on {await project_label(request.app.state, record['project_id'])}"
                if record.get("project_id")
                else ""
            )
            # Only an admin may approve, and the text names the project, so it
            # goes to each admin rather than to every user (tsk-g7w4yu). One
            # failed write must not skip the remaining admins, and only the
            # first row posts to webhooks so a webhook sees the request once.
            for i, admin_id in enumerate(admin_user_ids(request.app.state)):
                try:
                    await notifs.add(
                        title="Access request",
                        message=f"{record['identity_claim']} is requesting {', '.join(scopes)}{on_project}{' ' + _human_duration(record.get('duration_secs')) if record.get('duration_secs') else ''}",
                        level="info",
                        source="auth_requests",
                        user_id=admin_id,
                        webhook=i == 0,
                        data={
                            "request_id": record["id"],
                            "identity_claim": record["identity_claim"],
                            "framework": record["framework"],
                            "requested_scopes": list(scopes),
                            # Carry the requested project_id to the consent UI so the
                            # approve screen can preselect and label it. The id is NOT
                            # trusted as a binding here -- the operator still picks from
                            # the projects they can see -- but without it the dropdown is
                            # blank and the approver cannot tell what they are consenting
                            # to (#tsk-flc5sp).
                            "project_id": record.get("project_id"),
                            "duration_secs": record.get("duration_secs"),
                            "human_duration": _human_duration(record.get("duration_secs")),
                        },
                    )
                except Exception:
                    logger.warning("access-request notification to %s failed", admin_id, exc_info=True)
        except Exception:
            pass

    return {"request_id": record["id"], "status": "pending", "proof_status": proof_status}


@router.get("/api/agents/auth-requests/{request_id}")
async def get_auth_request_status(request: Request, request_id: str):
    """Poll the status of a consent request.

    No authentication required — the opaque request_id acts as a capability.
    Returns {status} on pending/refused, and additionally {canonical_id, token}
    once the request is accepted. The token is handed over on the FIRST
    successful poll only: it is cleared from the store as it is returned, so
    every later poll gets status + canonical_id and no token.
    """
    await sweep_auth_requests(request)
    store = _get_auth_requests_store(request)
    record = await store.get(request_id)
    if record is None:
        raise HTTPException(status_code=404, detail="request not found")

    result: dict = {"status": record["status"]}
    # Add duration and human-readable duration to the response
    result["duration_secs"] = record.get("duration_secs")
    result["human_duration"] = _human_duration(record.get("duration_secs"))
    if record["status"] == "accepted":
        result["canonical_id"] = record["canonical_id"]
        token = await store.claim_token(request_id)
        if token is not None:
            result["token"] = token
            # The token is handed over here, so the storage rule travels with
            # it -- this is the last moment the holder can be told, and the
            # token is not retrievable afterwards.
            result["storage_guidance"] = TOKEN_STORAGE_GUIDANCE
    return result


# ---------------------------------------------------------------------------
# Routes — authenticated (admin only)
# ---------------------------------------------------------------------------

@router.post("/api/agents/auth-requests/{request_id}/approve")
async def approve_auth_request(
    request: Request,
    request_id: str,
    body: ApproveBody,
    user: CurrentUser = Depends(current_user),
):
    """Approve a pending consent request and mint an agent identity.

    Flow:
    1. Load the pending request (404/409 guard).
    2. Register the agent in the registry → canonical_id.
    3. Issue a signed EdDSA JWT token.
    4. Write per-scope grants (RelationshipManager edge + AgentGrantsStore).
    5. Atomically mark the request accepted with canonical_id + token.

    Returns {status: 'accepted', canonical_id}.
    """
    if not user.is_admin:
        raise HTTPException(status_code=403, detail="forbidden")

    # Sweep before acquiring the per-request lock: sweep takes that lock for
    # each stale row, so calling it while holding this one could invert lock
    # order with a concurrent approval of another stale request.
    await sweep_auth_requests(request)

    # Serialise concurrent approvals for the same request; the context manager
    # keeps the registry entry alive while any holder or waiter remains.
    async with approve_lock(request, request_id):
        return await _do_approve(request, request_id, body, user)


async def approve_request_record(
    request: Request,
    *,
    record: dict,
    granted_scopes: list[str],
    effective_project: str | None,
    decided_by: str,
    project_id: str | None = None,
    display_name: str | None = None,
    defer_binding: bool = False,
    sponsor_contact_id: str | None = None,
    renew: bool = False,
    is_lead: bool = False,
    allow_taos_team_prefix: bool = False,
) -> dict:
    """Register an agent, mint its token, write grants + relationships +
    membership + a2a sync, and record the decision.

    This is the single mint machinery shared by the consent approve route
    (``_do_approve``, which resolves ``granted_scopes``/``effective_project``
    from the admin's ``ApproveBody``) and the project-invite redeem path
    (``project_invites.redeem``), which already has the scopes + bound project
    from the invite. ``decided_by`` is the actor recorded on the decision; for
    the consent route it is the approving admin's user_id, for invite auto-mode
    it is the invite's ``created_by``.

    When ``defer_binding`` is true the token and grants are minted UNBOUND
    (``project_id=None``): the project_id-required 400 guard is skipped, no
    membership row or a2a channel is created, and project-scoped calls 403
    until the agent is later bound to a project via
    ``POST /api/projects/{id}/members/assign-agent``. This complements the
    create-new path (which binds to the picked project at mint time).

    ``sponsor_contact_id`` is set for delegated agents (cross-user collab D1)
    — the contact_id of the human who sponsored this agent.  Omitted (None) for
    normal consent and invite flows.

    Returns ``{"status": "accepted", "canonical_id": ...}``.

    Raises ``HTTPException`` for the same guard failures as the consent route:
    a project-scoped grant without a project_id (400, unless deferred), or an
    active-handle collision (409).
    """
    auth_store = _get_auth_requests_store(request)

    # When this approval began, in the same ISO format set_decision
    # records in decided_ts. The undo's winner lookup counts only
    # requests accepted after this instant: a request accepted before
    # this approval began (the earlier approval that left a reused
    # identity active, say) is not the race winner and must not spare
    # this approval's writes.
    approval_started_ts = datetime.now(timezone.utc).isoformat()

    # The admin can narrow the requested scopes but never widen them, and
    # every granted scope must be in the closed vocabulary (defence in depth
    # for pending records created before scope validation existed).
    requested = set(record["requested_scopes"] or [])
    granted = set(granted_scopes)
    invalid = sorted((granted - requested) | (granted - VALID_SCOPES))
    if invalid:
        raise HTTPException(
            status_code=400,
            detail=(
                f"granted scopes must be a subset of the requested scopes; "
                f"not grantable: {invalid}"
            ),
        )


    # project_tasks and the canvas scopes bind the token to a specific project
    # and add a membership row, so require a real project_id for these grants.
    # The check uses ``project_id`` — the EXPLICIT picker value the human (or
    # the invite) supplied — NOT the agent-supplied fallback that produced
    # ``effective_project``. Never fall back to the agent-supplied project_id for
    # these grants: POST /api/agents/auth-requests is unauthenticated, so the
    # request could name any existing project the operator never validated. A
    # blank/None project_id is not a real binding and must fail closed exactly
    # like a missing one; the redeem path passes the invite's project (always
    # non-empty for a project invite), so it passes this guard.
    #
    # When ``defer_binding`` is set the operator has explicitly chosen to mint
    # the token unbound: the project-scoped grants are written with
    # project_id=None and the operator will bind them to a project later via
    # POST /api/projects/{id}/members/assign-agent. Skip the 400 in that path.
    needs_project = bool(set(granted_scopes) & _PROJECT_SCOPES)
    if needs_project and not defer_binding and not (project_id and project_id.strip()):
        missing = sorted(set(granted_scopes) & _PROJECT_SCOPES)
        raise HTTPException(
            status_code=400,
            detail=f"project_id is required when granting {missing}",
        )

    # When deferring, the token and grants are minted unbound (project_id=None)
    # regardless of effective_project; project-scoped calls 403 until the agent
    # is bound to a project later via assign-agent.
    binding_project = None if defer_binding else effective_project

    # Compute expires_at from the request's duration_secs so time-boxed grants
    # actually expire. When duration_secs is None or <= 0, leave it unset so
    # unbounded grants stay permanent.
    expires_at = _expires_at_from_duration(record.get("duration_secs"))

    registry = _get_registry_store(request)
    private_pem, _public_pem = _get_keypair(request)
    grants_store = _get_grants_store(request)
    rel_mgr = _get_relationships(request)

    # Mint canonical identity in the registry.
    # Strip whitespace first, then remove the leading "@" sigil (bus-addressing
    # syntax only), then strip again.  If that leaves nothing (claim was "@" or
    # whitespace-only) fall back to the framework name -- never the raw claim,
    # which could still carry the "@", so display_name is always a clean,
    # non-empty value.
    _claim = record["identity_claim"].strip().removeprefix("@").strip()
    # An explicit display_name (e.g. the OS-level invite alias) wins so the human
    # label is preserved even when the handle is slugified/deduped; otherwise fall
    # back to the cleaned claim, then the framework name.
    display_name = (display_name or "").strip() or _claim or record["framework"]

    # The handle is an identity key, so it must never be empty and never be a
    # constant shared with every other unslugifiable claim: fall back to the
    # framework name first, then to the per-name digest.
    handle = agent_slug_or_fallback(_claim or record["framework"])
    # The handle column is NOT uniformly slugified: internal driver agents are
    # seeded with their RAW sigilled spelling (@taOSmd-dev, @Hermes, ...) while
    # this path registers the slugified claim (`taosmd-dev`). An exact lookup on
    # the slug therefore MISSES an active internal row holding the same logical
    # handle, and without the normalised fallback below the guard would fall
    # through and mint a SECOND active identity under one handle. The
    # ux_agent_active_handle index cannot catch that either: it is keyed on the
    # raw column and the two spellings (@taOSmd-dev vs taosmd-dev) genuinely
    # differ. The slug comparison is direction-free -- slugifying either
    # spelling lands on the same key -- and the exact lookup still runs first as
    # the indexed common case (see get_by_handle_normalised).
    existing_active = await registry.get_by_handle(handle, status="active")
    if existing_active is None:
        existing_active = await registry.get_by_handle_normalised(
            handle, status="active"
        )
    # taOS #2114: if no ACTIVE agent owns the handle, check for an existing
    # agent in ANY status. Reusing the canonical identity (instead of minting
    # a fresh one) keeps the documented model where an agent's canonical id
    # is minted once. The proof-token check below still applies.
    existing_any = None
    if existing_active is None:
        # ``get_by_handle(..., status=None)`` returns only the OLDEST row for a
        # handle, so one ineligible row can mask an eligible one with the same
        # handle (CodeRabbit, taOS #2114). Look the reuse-eligible status up
        # directly instead of picking an arbitrary row.
        #
        # Reuse is limited to ``pending``. A pending external-selfjoin row is a
        # half-finished earlier approval: pending -> active is the transition
        # the approve makes anyway, so reusing it does not overturn anything.
        # A SUSPENDED identity is different: suspension is a deliberate owner
        # action and whether the consent flow may reverse it is an open
        # maintainer ruling (jaylfc, 2026-10-16). Until that is decided we do
        # NOT reactivate a suspended identity; we fall through to the pre-#2114
        # behaviour of minting a fresh external-selfjoin identity, so approval
        # is never stuck at 409. Revoked is terminal and is likewise not reused.
        #
        # A holder of a FOREIGN origin is never reused: reactivating it would
        # hand an internal identity to the consent flow.
        #
        # Two pending rows can share a normalised handle and the lookups return
        # only one of them, so the identity the proof names is tried first. A
        # valid token for the other row would otherwise 409 on the canonical-id
        # check below with no way to resubmit past it.
        candidate = None
        proven_cid = record.get("proven_canonical_id")
        if proven_cid:
            proven = await registry.get(proven_cid)
            if (
                proven is not None
                and proven.get("status") == "pending"
                and slugify_agent_name(proven.get("handle") or "") == slugify_agent_name(handle)
            ):
                candidate = proven
        if candidate is None:
            candidate = await registry.get_by_handle(handle, status="pending")
        if candidate is None:
            candidate = await registry.get_by_handle_normalised(
                handle, status="pending"
            )
        if candidate is not None and candidate.get("origin") in (
            None,
            "external-selfjoin",
        ):
            existing_any = candidate
    if existing_active is not None:
        # The consent approve flow is the only origin that registers here
        # (external-selfjoin). A normalised match whose origin is anything else
        # (taos-internal driver agents, taos-deployed, ...) is a foreign
        # identity the external requester is trying to claim. Taking the reuse
        # arm below would mint a registry JWT for THAT canonical_id -- a straight
        # impersonation of an internal identity. Fail closed instead; the
        # requester must pick a different identity_claim. This mirrors the
        # default-deny in agent_registry._mint_internal_identity, where a
        # non-internal owner is only reused with adopt=true. Exact-match reuse
        # for a genuine same-origin (external-selfjoin) re-approval is
        # unaffected -- it never reaches this branch because its handle matches
        # exactly and collision_via_normalised stays False.
        if existing_active.get("origin") not in (None, "external-selfjoin"):
            raise HTTPException(
                status_code=409,
                detail=(
                    f"handle '{handle}' collides with an active identity of a "
                    f"different origin ({existing_active.get('origin')!r}); "
                    f"pick a different identity_claim"
                ),
            )
        # The handle already maps to an ACTIVE identity. In the multi-project
        # model (taOS #1862) this is NOT a hard collision when the approval is
        # for a project-scoped grant: instead of 409ing, ADD the existing agent
        # to the new project (reuse its identity + token, do not re-register).
        # A non-project approval colliding on a handle is still a genuine
        # identity collision and stays a 409.
        # Bind the multi-project ADD strictly to the EXPLICIT validated
        # project_id, never to effective_project. The guard above already
        # rejected a project-scoped grant with an absent project_id, so for
        # project scopes project_id is the operator/invite-validated value;
        # binding to effective_project (which can carry the agent-supplied
        # fallback for global scopes) would be safe only by invariant. Gate and
        # bind on project_id so cross-project escalation is impossible by
        # construction (kilo review, taOS #1862).
        if defer_binding:
            raise HTTPException(
                status_code=409,
                detail=(
                    f"handle '{handle}' is already in use by active agent "
                    f"{existing_active['canonical_id']}; use POST /api/projects/{{id}}/members/assign-agent "
                    f"to bind the existing identity to a project"
                ),
            )
        if project_id and set(granted_scopes) & _PROJECT_SCOPES:
            # PROOF REQUIRED: the requester must have proven they are the agent
            # the existing active agent owns, by presenting a valid registry token.
            if record.get("proven_canonical_id") != existing_active["canonical_id"]:
                raise HTTPException(
                    status_code=409,
                    detail=(
                        f"handle '{handle}' belongs to active agent "
                        f"{existing_active['canonical_id']}; resubmit the request with that agent's registry token as a Bearer header"
                    ),
                )
            # Also reject if the proof token was superseded by a rotation since
            # the request was filed. The stored token iat must be >= the
            # identity's current token_min_iat.
            if (record.get("proven_token_iat") or 0) < (existing_active.get("token_min_iat") or 0):
                raise HTTPException(
                    status_code=409,
                    detail=(
                        f"handle '{handle}' belongs to active agent "
                        f"{existing_active['canonical_id']}; the proof token was superseded by a rotation and the request must be resubmitted with a current token"
                    ),
                )
            existing_cid = existing_active["canonical_id"]
            token = mint_registry_token(
                existing_cid,
                private_pem,
                user_id=decided_by,
                framework=record["framework"],
                project_id=project_id,
            )
            # For sponsored agents (cross-user collab D1), record the
            # sponsorship as a per-(identity, project) association, not a
            # stamp on the reused identity — so each project's contact finds
            # exactly what they sponsored.
            if sponsor_contact_id:
                await registry.set_sponsorship(
                    existing_cid, project_id, sponsor_contact_id
                )
            # Snapshot what the identity already holds BEFORE
            # add_agent_to_project writes, so a lost decision race below
            # can undo exactly this approval's writes — the same
            # treatment the activation arm gives its own writes. The
            # identity itself was already active: this approval never
            # activated it, so the undo leaves its status alone.
            _snapshot = await grants_store.list_grants(existing_cid)
            prior_grants = {
                (g["scope"], g.get("project_id")) for g in _snapshot
            }
            prior_grant_expiry = {
                (g["scope"], g.get("project_id")): g.get("expires_at")
                for g in _snapshot
            }
            prior_grant_tier = {
                (g["scope"], g.get("project_id")): g.get("tier") or "once"
                for g in _snapshot
            }
            added_member = False
            prior_lead: Optional[str] = None
            lead_overwritten = False
            _pstore = getattr(request.app.state, "project_store", None)
            if _pstore is not None and (
                "project_tasks" in granted_scopes
                or set(granted_scopes) & _CANVAS_SCOPES
            ):
                added_member = (
                    await _pstore.get_member(project_id, existing_cid) is None
                )
                if is_lead:
                    _proj = await _pstore.get_project(project_id)
                    prior_lead = _proj.get("lead_member_id") if _proj else None
                    lead_overwritten = True

            async def _undo_reuse_writes() -> None:
                await _undo_lost_approval(
                    request,
                    record_id=record["id"],
                    canonical_id=existing_cid,
                    created_here=False,
                    granted_scopes=granted_scopes,
                    binding_project=project_id,
                    prior_grants=prior_grants,
                    prior_grants_known=True,
                    prior_grant_expiry=prior_grant_expiry,
                    prior_grant_tier=prior_grant_tier,
                    renew=renew,
                    added_member=added_member,
                    prior_lead=prior_lead,
                    lead_overwritten=lead_overwritten,
                    revert_identity=False,
                    approval_started_ts=approval_started_ts,
                )

            try:
                await add_agent_to_project(
                    request,
                    canonical_id=existing_cid,
                    project_id=project_id,
                    granted_scopes=granted_scopes,
                    decided_by=decided_by,
                    is_lead=is_lead,
                    expires_at=expires_at,
                    renew=renew,
                )
                result = await auth_store.set_decision(
                    record["id"],
                    "accepted",
                    canonical_id=existing_cid,
                    token=token,
                    granted_scopes=granted_scopes,
                    decided_by=decided_by,
                )
                if result is None:
                    # Another decision beat us — 409. What this approval
                    # already wrote (grants, membership, the lead
                    # pointer) would otherwise stay as usable
                    # authorization on a refused request.
                    await _undo_reuse_writes()
                    raise HTTPException(
                        status_code=409,
                        detail="request was decided concurrently; check current status",
                    )
            except HTTPException:
                # The lost-race path already undid its own writes via
                # _undo_reuse_writes before raising its 409.
                raise
            except asyncio.CancelledError:
                # CancelledError is a BaseException, so the except
                # Exception below would never see it: a cancellation
                # landing mid-writes would leave the half-applied
                # approval behind. Run the same undo and wait for it to
                # complete — a further cancellation must not release
                # the request lock while the cleanup is still running —
                # then re-raise.
                await _await_cleanup(_undo_reuse_writes())
                raise
            except Exception:
                # A failure part-way through the writes must not leave a
                # half-applied approval behind: undo what this approval
                # wrote, then surface the original error.
                await _undo_reuse_writes()
                raise
            await _retire_request_notification(request, record["id"])
            return {"status": "accepted", "canonical_id": existing_cid}
        raise HTTPException(
            status_code=409,
            detail=(
                f"handle '{handle}' is already in use by active agent "
                f"{existing_active['canonical_id']}; pick a different identity_claim"
            ),
        )

    # Register with the handle SET at birth. external-selfjoin agents are born
    # 'pending' (governance lifecycle), so the partial unique index
    # ux_agent_active_handle (active + non-empty handle) does not fire at INSERT
    # time; it fires only when we flip the row to 'active' below.  That removes
    # the old window (register handle='' -> set active -> update handle) in which
    # an agent could sit ACTIVE with an empty handle, and lets SQLite reject a
    # duplicate active handle the instant a concurrent approve tries to take it.
    # taOS #2114: reuse an existing non-active identity instead of minting
    # a fresh one. If the handle already maps to an agent (any status), reuse
    # its canonical_id. The requester must still prove ownership via the
    # registry token.
    canonical_id = None
    # Distinguishes a row this approval registered (safe to delete on failed
    # activation) from a pre-existing identity that was reused (must never be
    # deleted by this flow's rollback).
    created_here = False
    if existing_any is not None:
        if record.get("proven_canonical_id") != existing_any["canonical_id"]:
            raise HTTPException(
                status_code=409,
                detail=(
                    f"handle '{handle}' belongs to existing agent "
                    f"{existing_any['canonical_id']} (status={existing_any.get('status')}); "
                    f"resubmit the request with that agent's registry token as a Bearer <redacted>"
                ),
            )
        if (record.get("proven_token_iat") or 0) < (existing_any.get("token_min_iat") or 0):
            raise HTTPException(
                status_code=409,
                detail=(
                    f"handle '{handle}' belongs to existing agent "
                    f"{existing_any['canonical_id']}; the proof token was superseded by a "
                    f"rotation and the request must be resubmitted with a current token"
                ),
            )
        canonical_id = existing_any["canonical_id"]
    try:
        if canonical_id is None:
            reg_record = await registry.register(
                framework=record["framework"],
                display_name=display_name,
                user_id=decided_by,
                # external-selfjoin is the only origin that births the agent
                # 'pending' (governance lifecycle) so the pending -> active
                # transition below is the activation. The provenance of WHO
                # approved (admin consent vs project invite) lives on the
                # auth-request record / invite, not the registry origin column.
                origin="external-selfjoin",
                handle=handle,
                allow_taos_team_prefix=allow_taos_team_prefix,
            )
            canonical_id = reg_record["canonical_id"]
            created_here = True

        # Re-read the identity at activation time: the reuse checks above ran
        # against a registry snapshot taken earlier in this handler, and a
        # token rotation that landed in between supersedes the proof token
        # without the snapshot ever seeing it.
        if not created_here:
            fresh = await registry.get(canonical_id)
            if fresh is not None and (record.get("proven_token_iat") or 0) < (
                fresh.get("token_min_iat") or 0
            ):
                raise HTTPException(
                    status_code=409,
                    detail=(
                        f"handle '{handle}' belongs to existing agent "
                        f"{canonical_id}; the proof token was superseded by a "
                        f"rotation and the request must be resubmitted with a current token"
                    ),
                )

        # Consent approval IS the activation. external-selfjoin agents are born
        # 'pending' (governance lifecycle); approving the auth-request transitions
        # them to 'active' so they are NOT in the bus inactive/revocation feed and
        # @taOSmd's identity-AND-grant gate accepts them.
        await registry.set_status(canonical_id, "active", actor=decided_by)

        # Record sponsorship as a per-(identity, project) association (D1
        # rework): the delegation was for THIS project, so the association is
        # keyed to it rather than stamped on the identity.  project_id is always
        # set for a delegated agent (the delegation flow requires it).
        if sponsor_contact_id and project_id:
            await registry.set_sponsorship(
                canonical_id, project_id, sponsor_contact_id
            )
    except ValueError as exc:
        # A lifecycle-transition error from set_status means a concurrent
        # approve picked the same pending row and activated it first. That
        # approval owns the identity now, so nothing is rolled back or
        # deleted, and the caller gets the concurrent-decision 409. Any
        # other ValueError (register() rejecting a reserved name, say) is a
        # real error in its own right: re-raise it rather than misreporting
        # it as a concurrent decision.
        msg = str(exc)
        if "reserved prefix" in msg or "reserved for the OS" in msg:
            raise HTTPException(status_code=422, detail=msg)
        if "invalid lifecycle transition" not in msg and "unknown status" not in msg:
            raise
        raise HTTPException(
            status_code=409,
            detail="request was decided concurrently; check current status",
        )
    except IntegrityError:
        # A concurrent approve already took this active handle (the partial
        # unique index fired). Roll back the failed write and remove the
        # half-registered pending row so we never leave an active-without-handle
        # agent or a stale pending row. Return the same friendly 409.
        try:
            await registry.rollback()
        except Exception:  # noqa: BLE001 - never mask the 409 below
            pass
        if canonical_id is not None and created_here:
            try:
                await registry.delete(canonical_id)
            except Exception:  # noqa: BLE001 - never mask the 409 below
                pass
        raise HTTPException(
            status_code=409,
            detail=(
                f"handle '{handle}' is already in use by active agent; "
                f"pick a different identity_claim"
            ),
        )
    except HTTPException:
        # The rotation re-check above raises its 409 before this span has
        # written anything (it precedes set_status), so there is nothing
        # to undo.
        raise
    except asyncio.CancelledError:
        # CancelledError is a BaseException, so the except Exception
        # below would never see it: a cancellation landing after
        # set_status would leave the identity active with no undo. Run
        # the same undo as a failure and wait for it to complete — a
        # further cancellation must not release the request lock while
        # the cleanup is still running — then re-raise.
        if canonical_id is not None:
            await _await_cleanup(
                _undo_lost_approval(
                    request,
                    record_id=record["id"],
                    canonical_id=canonical_id,
                    approval_started_ts=approval_started_ts,
                    created_here=created_here,
                    granted_scopes=granted_scopes,
                    binding_project=binding_project,
                    prior_grants=set(),
                    prior_grants_known=False,
                    added_member=False,
                )
            )
        raise
    except Exception:
        # Any other failure in this span — e.g. a non-ValueError from
        # set_sponsorship — can land AFTER set_status activated the
        # identity, and without this handler it escaped with the
        # identity left active and no undo. Run the same undo as a lost
        # race, then surface the original error. This widens only the
        # undo trigger: the ValueError mapping above (a lifecycle error
        # becomes the concurrent-decision 409, anything else re-raises
        # as itself) is unchanged. No grants snapshot exists yet at
        # this point, so the undo is told the snapshot is unknown and
        # leaves grants alone — none were written in this span anyway.
        if canonical_id is not None:
            await _undo_lost_approval(
                request,
                record_id=record["id"],
                canonical_id=canonical_id,
                approval_started_ts=approval_started_ts,
                created_here=created_here,
                granted_scopes=granted_scopes,
                binding_project=binding_project,
                prior_grants=set(),
                prior_grants_known=False,
                added_member=False,
            )
        raise

    # State the failure handler below needs even when the failure happens
    # before the writes it describes (e.g. the token mint itself throws).
    prior_grants: set[tuple[str, Optional[str]]] = set()
    prior_grants_known = False
    prior_grant_expiry: dict[tuple[str, Optional[str]], Optional[str]] = {}
    prior_grant_tier: dict[tuple[str, Optional[str]], str] = {}
    added_member = False
    prior_lead: Optional[str] = None
    lead_overwritten = False
    try:
        # Issue the identity token. When deferring, binding_project is None so the
        # token carries no project_id claim and is valid for identity/global calls
        # only; project-scoped calls 403 until assign-agent binds it.
        token = mint_registry_token(
            canonical_id,
            private_pem,
            user_id=decided_by,
            framework=record["framework"],
            project_id=binding_project,
        )

        # What this identity already held, so losing the decision race below undoes
        # only what this approval wrote. If this snapshot read fails the approval
        # aborts (the undo is told the snapshot is unknown and leaves grants
        # alone): an empty-because-failed snapshot must never read as "held
        # nothing", or the undo would revoke grants that pre-date this approval.
        _snapshot = await grants_store.list_grants(canonical_id)
        prior_grants = {(g["scope"], g.get("project_id")) for g in _snapshot}
        prior_grant_expiry = {
            (g["scope"], g.get("project_id")): g.get("expires_at") for g in _snapshot
        }
        prior_grant_tier = {
            (g["scope"], g.get("project_id")): g.get("tier") or "once"
            for g in _snapshot
        }
        prior_grants_known = True
        added_member = False

        # Record grants for each approved scope. When deferring, grants are written
        # unbound (project_id=None); assign-agent later writes the project-bound
        # grant that makes project-scoped calls succeed.
        for scope in granted_scopes:
            await grants_store.add_grant(
                canonical_id, scope, tier="once", project_id=binding_project, expires_at=expires_at, renew=renew
            )
            # Also write a RelationshipManager permission edge so the existing
            # permission-check path (can_communicate etc.) is aware of the agent.
            await rel_mgr.set_permission(canonical_id, "taos-instance", scope)

        # If the agent was granted project_tasks and bound to a project, add it as a
        # member of that project so it shows up in the project's Members and joins the
        # project a2a channel (membership is synced into the channel). Best-effort: a
        # membership failure never blocks the approval, which the token + grant already
        # authorize. Skipped entirely when deferring (binding_project is None).
        if binding_project and set(granted_scopes) & _PROJECT_SCOPES:
            try:
                pstore = getattr(request.app.state, "project_store", None)
                if pstore is not None:
                    granted_canvas = set(granted_scopes) & _CANVAS_SCOPES
                    # project_tasks and canvas scopes both bind the token to a
                    # project and require a membership row. The project_tasks path
                    # adds plain membership; canvas scopes additionally flip the
                    # per-member can_read_canvas / can_edit_canvas flags so the
                    # approved token is actually authorized for canvas calls
                    # (an inert member row with all canvas flags 0 would 403).
                    # Only flags that were explicitly granted are set, mirroring
                    # how the consent card scopes are narrowed.
                    if "project_tasks" in granted_scopes or granted_canvas:
                        added_member = (
                            await pstore.get_member(binding_project, canonical_id) is None
                        )
                        await pstore.add_member(
                            project_id=binding_project,
                            member_id=canonical_id,
                            member_kind="native",
                            role="lead" if is_lead else "member",
                        )
                        # The role is only a label; set_lead writes the
                        # lead_member_id pointer the lead-gated checks read
                        # (same split as add_agent_to_project, taOS #2113).
                        if is_lead:
                            _proj = await pstore.get_project(binding_project)
                            prior_lead = _proj.get("lead_member_id") if _proj else None
                            lead_overwritten = True
                            await pstore.set_lead(binding_project, canonical_id)
                        if granted_canvas:
                            await pstore.set_member_canvas(
                                project_id=binding_project,
                                member_id=canonical_id,
                                can_read=("canvas_read" in granted_canvas),
                                can_write=("canvas_write" in granted_canvas),
                            )
                        # Membership was just written above, so sync the a2a
                        # channel for every grant shape that adds a member,
                        # not only project_tasks (taOS #2115: canvas-only
                        # grants used to skip this, leaving the project with
                        # members but no channel). Ensure is idempotent.
                        from tinyagentos.projects.a2a import ensure_a2a_channel

                        await ensure_a2a_channel(
                            request.app.state.chat_channels,
                            pstore,
                            binding_project,
                            config=getattr(request.app.state, "config", None),
                            agent_registry=getattr(request.app.state, "agent_registry", None),
                        )
            except Exception:  # noqa: BLE001 - membership is best-effort, never blocks approval
                logger.warning(
                    "auth-approve: could not sync %s membership/a2a channel for project %s",
                    canonical_id,
                    binding_project,
                    exc_info=True,
                )

        # Atomically commit the decision.
        result = await auth_store.set_decision(
            record["id"],
            "accepted",
            canonical_id=canonical_id,
            token=token,
            granted_scopes=granted_scopes,
            decided_by=decided_by,
        )
        if result is None:
            # Another decision beat us — 409. If it was a deny, what this approval
            # already wrote would otherwise stay as usable authorization on a
            # refused request.
            await _undo_lost_approval(
                request,
                record_id=record["id"],
                canonical_id=canonical_id,
                created_here=created_here,
                granted_scopes=granted_scopes,
                binding_project=binding_project,
                prior_grants=prior_grants,
                prior_grants_known=prior_grants_known,
                prior_grant_expiry=prior_grant_expiry,
                prior_grant_tier=prior_grant_tier,
                renew=renew,
                added_member=added_member,
                prior_lead=prior_lead,
                lead_overwritten=lead_overwritten,
                approval_started_ts=approval_started_ts,
            )
            raise HTTPException(
                status_code=409,
                detail="request was decided concurrently; check current status",
            )

    except HTTPException:
        # The lost-decision-race path already undid its own writes via
        # _undo_lost_approval before raising its 409; nothing more to undo.
        raise
    except asyncio.CancelledError:
        # CancelledError is a BaseException, so the except Exception
        # below would never see it: a cancellation landing mid-writes
        # — on the a2a channel sync after the membership write, say —
        # would leave the half-applied approval behind (identity
        # active, grants and membership written, request undecided).
        # Run the same undo and wait for it to complete — a further
        # cancellation must not release the request lock while the
        # cleanup is still running — then re-raise.
        await _await_cleanup(
            _undo_lost_approval(
                request,
                record_id=record["id"],
                canonical_id=canonical_id,
                created_here=created_here,
                granted_scopes=granted_scopes,
                binding_project=binding_project,
                prior_grants=prior_grants,
                prior_grants_known=prior_grants_known,
                prior_grant_expiry=prior_grant_expiry,
                prior_grant_tier=prior_grant_tier,
                renew=renew,
                added_member=added_member,
                prior_lead=prior_lead,
                lead_overwritten=lead_overwritten,
                approval_started_ts=approval_started_ts,
            )
        )
        raise
    except Exception:
        # A failure part-way (token mint, a grant write, the decision
        # update itself) must not leave a half-applied approval behind:
        # undo what this approval wrote, exactly as for a lost race, then
        # surface the original error.
        await _undo_lost_approval(
            request,
            record_id=record["id"],
            canonical_id=canonical_id,
            created_here=created_here,
            granted_scopes=granted_scopes,
            binding_project=binding_project,
            prior_grants=prior_grants,
            prior_grants_known=prior_grants_known,
            prior_grant_expiry=prior_grant_expiry,
            prior_grant_tier=prior_grant_tier,
            renew=renew,
            added_member=added_member,
            prior_lead=prior_lead,
            lead_overwritten=lead_overwritten,
            approval_started_ts=approval_started_ts,
        )
        raise
    await _retire_request_notification(request, record["id"])
    return {"status": "accepted", "canonical_id": canonical_id}


async def _undo_lost_approval(
    request: Request,
    *,
    record_id: str,
    canonical_id: str,
    created_here: bool,
    granted_scopes: list[str],
    binding_project: Optional[str],
    prior_grants: set[tuple[str, Optional[str]]],
    added_member: bool,
    prior_lead: Optional[str] = None,
    lead_overwritten: bool = False,
    prior_grants_known: bool = True,
    prior_grant_expiry: Optional[
        dict[tuple[str, Optional[str]], Optional[str]]
    ] = None,
    prior_grant_tier: Optional[dict[tuple[str, Optional[str]], str]] = None,
    renew: bool = False,
    revert_identity: bool = True,
    approval_started_ts: Optional[str] = None,
) -> None:
    """Undo an approve's writes after it lost the decision race.

    When a different approval won this same identity, only the identity
    revert is skipped — the winner is live on it — and grants the winner
    also holds are left in place; everything else this approval wrote is
    still undone. One further exception: a winner on the same project
    holding project_tasks (or a canvas scope) keeps the membership and
    the lead pointer too, since both name the shared identity it is
    live on. Every step is independent and best-effort so one failing
    store neither skips the rest of the cleanup nor masks the caller's 409.

    ``revert_identity=False`` is for a caller that never activated the
    identity itself (the already-active reuse arm): there is no
    activation to revert, though the winner-sparing above still governs
    its grants, membership and lead cleanup.

    ``approval_started_ts`` bounds the winner lookup to requests
    accepted after this approval began. An approval accepted before
    that — the one that left a reused identity active, say — merely
    predates this approval: treating it as the winner would spare
    writes this approval made on top of state that approval no longer
    stands behind (its membership may since have been removed).
    """
    auth_store = _get_auth_requests_store(request)
    # The winner check must not itself be able to kill the cleanup: if the
    # decision store is what failed, this read raises and no cleanup would
    # run at all. An unreadable record is treated as "not accepted by us"
    # and the undo proceeds.
    try:
        final = await auth_store.get(record_id)
    except Exception:  # noqa: BLE001 - an unreadable record is not an acceptance
        logger.warning(
            "auth-approve: could not re-read request %s during undo",
            record_id,
            exc_info=True,
        )
        final = None
    if (
        final is not None
        and final.get("status") == "accepted"
        and final.get("canonical_id") == canonical_id
    ):
        return
    # Shared identity: a DIFFERENT request for this same identity may have
    # been accepted — it reused the identity this approval activated, and
    # its approval is live on it. Reverting the activation would pull the
    # identity out from under that winner, so the identity revert below is
    # skipped — but only that step: this approval's own writes (grants the
    # winner does not also hold, membership, the lead pointer) are still
    # undone.
    try:
        winner = await auth_store.find_accepted_for_canonical(
            canonical_id,
            exclude_id=record_id,
            decided_after=approval_started_ts,
        )
    except Exception:  # noqa: BLE001 - unreadable means no winner found; proceed
        logger.warning(
            "auth-approve: could not check for another accepted request for %s during undo",
            canonical_id,
            exc_info=True,
        )
        winner = None
    # Grants the winner also holds, keyed the way the grants store keys
    # them: the winner's record carries its granted scopes and the project
    # its request bound them to. Those rows are the winner's writes, not
    # this approval's, and the grant cleanup below leaves them alone.
    # A winner that deferred binding wrote its grants UNBOUND even though
    # its record still names a project, so the unbound key is recognised
    # as the winner's too — keying only on the record's project_id would
    # let this undo revoke the very rows the winner holds.
    winner_keys: set[tuple[str, Optional[str]]] = set()
    winner_scopes: set[str] = set()
    if winner is not None:
        winner_scopes = set(winner.get("granted_scopes") or [])
        winner_keys = {
            (scope, winner.get("project_id")) for scope in winner_scopes
        } | {(scope, None) for scope in winner_scopes}
    # A winner on the SAME project holding project_tasks (or a canvas
    # scope) is a live member of the project this approval wrote to:
    # removing the membership below would leave it holding project_tasks
    # with no member row, and the lead pointer names the shared identity,
    # so the still-ours guard cannot tell this approval's lead write from
    # the winner's — putting the prior lead back could strip the lead
    # from the winner. (A winner that took the lead necessarily holds
    # project_tasks or a canvas scope on this project — is_lead requires
    # one — so this one condition covers that case too.) The membership
    # removal and the lead restore are both skipped for such a winner.
    winner_on_same_project = (
        winner is not None
        and binding_project is not None
        and winner.get("project_id") == binding_project
        and bool(winner_scopes & ({"project_tasks"} | _CANVAS_SCOPES))
    )

    registry = _get_registry_store(request)
    grants_store = _get_grants_store(request)
    rel_mgr = _get_relationships(request)
    prior_grant_expiry = prior_grant_expiry or {}
    prior_grant_tier = prior_grant_tier or {}

    if prior_grants_known:
        try:
            prior_scopes = {scope for scope, _project in prior_grants}
            for scope in granted_scopes:
                key = (scope, binding_project)
                if key in winner_keys:
                    # The winning approval holds this grant too: its
                    # write governs the row, so leave it exactly as it
                    # stands — no revoke and no expiry restore.
                    continue
                if key not in prior_grants:
                    await grants_store.revoke_grant(
                        canonical_id, scope, project_id=binding_project
                    )
                elif key in prior_grant_expiry:
                    # This approval's add_grant rewrote the pre-existing
                    # grant's expiry and tier whether renew was set or
                    # not: renew=False still bounds a permanent grant and
                    # replaces an expired one with the new bound. Put the
                    # snapshotted expiry and tier back.
                    await grants_store.add_grant(
                        canonical_id,
                        scope,
                        tier=prior_grant_tier.get(key, "once"),
                        project_id=binding_project,
                        expires_at=prior_grant_expiry[key],
                        renew=True,
                    )
                if scope not in prior_scopes and scope not in winner_scopes:
                    await rel_mgr.revoke_permission(
                        canonical_id, "taos-instance", scope
                    )
        except Exception:  # noqa: BLE001 - never mask the caller's 409
            logger.warning(
                "auth-approve: could not undo grants for %s",
                canonical_id,
                exc_info=True,
            )
    else:
        # The pre-approval snapshot failed, so there is no way to tell this
        # approval's grants from ones the identity already held. Revoking
        # blind would remove pre-existing authorization; leave grants and
        # permission edges untouched.
        logger.warning(
            "auth-approve: prior-grants snapshot unavailable for %s; "
            "leaving grants untouched during undo",
            canonical_id,
        )

    pstore = getattr(request.app.state, "project_store", None)
    if (
        lead_overwritten
        and binding_project
        and pstore is not None
        and not winner_on_same_project
    ):
        try:
            # set_lead overwrote the project's previous lead pointer; put
            # it back (prior_lead may be None, which clears the pointer) —
            # but only when the pointer still names the identity this
            # approval set. Another approval may have since installed its
            # own lead, and that newer decision is not ours to overwrite.
            _proj = await pstore.get_project(binding_project)
            if _proj is not None and _proj.get("lead_member_id") == canonical_id:
                await pstore.set_lead(binding_project, prior_lead)
        except Exception:  # noqa: BLE001 - never mask the caller's 409
            logger.warning(
                "auth-approve: could not restore lead for project %s",
                binding_project,
                exc_info=True,
            )
    if (
        added_member
        and binding_project
        and pstore is not None
        and not winner_on_same_project
    ):
        try:
            await pstore.remove_member(binding_project, canonical_id)
            from tinyagentos.projects.a2a import ensure_a2a_channel

            await ensure_a2a_channel(
                request.app.state.chat_channels,
                pstore,
                binding_project,
                config=getattr(request.app.state, "config", None),
                agent_registry=getattr(request.app.state, "agent_registry", None),
            )
        except Exception:  # noqa: BLE001 - never mask the caller's 409
            logger.warning(
                "auth-approve: could not remove %s from project %s during undo",
                canonical_id,
                binding_project,
                exc_info=True,
            )
    try:
        if not revert_identity:
            # The caller found the identity already active and never
            # activated it itself, so there is no activation to revert —
            # whether or not another approval also holds the identity.
            pass
        elif winner is not None:
            # Another approval won this identity and is live on it; its
            # activation stands.
            pass
        elif created_here:
            await registry.delete(canonical_id)
        else:
            await registry.revert_activation(canonical_id)
    except Exception:  # noqa: BLE001 - never mask the caller's 409
        logger.warning(
            "auth-approve: could not revert identity %s during undo",
            canonical_id,
            exc_info=True,
        )


async def add_agent_to_project(
    request: Request,
    *,
    canonical_id: str,
    **kwargs,
) -> dict:
    """Serialise assignment writes for *canonical_id*; see _add_agent_to_project_impl."""
    async with assignment_lock(request, canonical_id):
        return await _add_agent_to_project_impl(
            request, canonical_id=canonical_id, **kwargs
        )


async def _add_agent_to_project_impl(
    request: Request,
    *,
    canonical_id: str,
    project_id: str,
    granted_scopes: list[str],
    decided_by: str,
    is_lead: bool = False,
    reconcile: bool = False,
    expires_at: str | None = None,
    renew: bool = False,
) -> dict:
    """Add an ALREADY-REGISTERED agent to ANOTHER project (taOS #1862).

    This is the shared primitive for the multi-project identity model: it
    writes the per-scope grants bound to *project_id*, adds the idempotent
    project_members row, ensures the a2a channel membership, and records the
    relationship permission edge. It does NOT mint a new token or re-register
    the agent: the identity is reused so one registry JWT spans every project
    the agent holds a grant for.

    ``reconcile=False`` (the default) is ADDITIVE: grants the agent already
    holds on the project stay, which is what the consent, invite and
    scope-request approve paths need (each approves ADDITIONAL scopes and must
    never drop one already granted). ``reconcile=True`` makes *granted_scopes*
    the project's exact grant set for this agent: a grant bound to this project
    that the caller did not name is REVOKED (taOS #2148). Only a caller whose
    scope list is the operator's complete intent may ask for that — with the
    additive default a reduced list reports success while the dropped scope
    stays live.

    ``expires_at`` is written onto every grant this call adds: a
    timezone-aware ISO timestamp for a time-boxed grant (the consent approve
    path passes ``now + duration_secs``), or ``None`` for an unbounded grant.

    When adding an agent to a project, this function checks for existing
    deferred PROJECT grants (project_id=None, scope in _PROJECT_SCOPES) with an
    expires_at. If found:
    - It inherits that expires_at for the new project-bound grant
    - It refuses the binding if the deferred grant has expired (4xx, no grant row written)
    - Never lengthens: if both a stored bound and a request bound exist, keeps the earlier one

    Returns ``{"canonical_id": ..., "project_id": ..., "granted_scopes": ...}``
    plus, when reconciling, ``revoked_scopes`` and ``active_scopes`` (read back
    from the store, so the response cannot claim a revocation that did not
    land).
    """
    grants_store = _get_grants_store(request)
    rel_mgr = _get_relationships(request)

    # Check for existing deferred grants (project_id=None) with expires_at
    deferred_grants = await grants_store.list_grants(canonical_id)
    now = datetime.now(timezone.utc).isoformat()
    now_dt = datetime.fromisoformat(now)

    candidates = [
        g for g in deferred_grants
        if g.get("project_id") is None and g.get("expires_at") and g.get("scope") in _PROJECT_SCOPES
    ]
    live = [g for g in candidates if datetime.fromisoformat(g["expires_at"]) > now_dt]
    deferred_grant_with_expiry = None
    if candidates and not live:
        latest_expired = max(
            candidates, key=lambda g: datetime.fromisoformat(g["expires_at"])
        )["expires_at"]
        raise HTTPException(
            status_code=400,
            detail=f"cannot bind agent {canonical_id} to project {project_id}: "
                   f"the agent's deferred grant expired at {latest_expired}",
        )
    if live:
        deferred_grant_with_expiry = min(
            live, key=lambda g: datetime.fromisoformat(g["expires_at"])
        )

    # Determine the expires_at to use:
    # 1. Use the deferred grant's expiry if it exists and is not expired
    # 2. Otherwise, use the expires_at parameter passed to this function
    # 3. Never lengthen: if both deferred and request expiry exist, use the earlier one
    target_expires_at = expires_at
    
    if deferred_grant_with_expiry:
        deferred_expires_at = deferred_grant_with_expiry["expires_at"]
        deferred_dt = datetime.fromisoformat(deferred_expires_at)
        if renew:
            pass
        elif target_expires_at is None:
            target_expires_at = deferred_expires_at
        else:
            target_dt = datetime.fromisoformat(target_expires_at)
            if target_dt < deferred_dt:
                pass
            else:
                target_expires_at = deferred_expires_at

    # Expired project-bound grants: without a duration and renew=False,
    # add_grant would keep the dead bound; require an explicit renewal.
    if target_expires_at is None and not renew:
        reject_expired_project_grants(
            project_id,
            find_expired_project_grants(deferred_grants, project_id, granted_scopes),
        )

    # Revoke BEFORE adding: the project's grant set becomes exactly
    # ``granted_scopes``. A grant this call does not name is one the operator
    # asked to remove, and leaving it live while answering "done" is precisely
    # the #2148 bug (the response read as a revocation and was not one).
    revoked_scopes: list[str] = []
    if reconcile:
        existing_scopes = {
            g["scope"]
            for g in await grants_store.list_grants(canonical_id)
            if g.get("project_id") == project_id
        }
        revoked_scopes = sorted(existing_scopes - set(granted_scopes))
        for scope in revoked_scopes:
            await grants_store.revoke_grant(canonical_id, scope, project_id=project_id)
        if revoked_scopes:
            # Drop the relationship permission edge too — but only when no
            # grant for that scope survives on another project (or globally).
            # The edge is NOT project-scoped, so revoking it unconditionally
            # would strip a scope the agent still legitimately holds elsewhere.
            remaining_scopes = {
                g["scope"] for g in await grants_store.list_grants(canonical_id)
            }
            for scope in revoked_scopes:
                if scope not in remaining_scopes:
                    await rel_mgr.revoke_permission(
                        canonical_id, "taos-instance", scope
                    )
            try:
                pstore = getattr(request.app.state, "project_store", None)
                if pstore is not None:
                    await pstore.log_activity(
                        project_id,
                        decided_by,
                        "member.grants_revoked",
                        {"canonical_id": canonical_id, "scopes": revoked_scopes},
                    )
            except Exception:  # noqa: BLE001 - the revoke already happened
                logger.warning(
                    "add_agent_to_project: could not audit-log the revoke of %s on %s",
                    revoked_scopes,
                    project_id,
                    exc_info=True,
                )

    # Write the grants bound to this project and the relationship edge.
    for scope in granted_scopes:
        await grants_store.add_grant(
            canonical_id, scope, tier="once", project_id=project_id, expires_at=target_expires_at, renew=renew
        )
        await rel_mgr.set_permission(canonical_id, "taos-instance", scope)

    # Read the project's grant set back and refuse to report a reconcile that did
    # not land. A success response that leaves the old scope live is the lie
    # #2148 is about; failing here is the honest alternative.
    active_scopes = sorted(
        g["scope"]
        for g in await grants_store.list_grants(canonical_id)
        if g.get("project_id") == project_id
    )
    if reconcile and set(active_scopes) != set(granted_scopes):
        raise HTTPException(
            status_code=500,
            detail=(
                "scope reconciliation did not take effect: expected "
                f"{sorted(set(granted_scopes))}, store holds {active_scopes}"
            ),
        )

    result: dict = {
        "canonical_id": canonical_id,
        "project_id": project_id,
        "granted_scopes": list(granted_scopes),
        "is_lead": bool(is_lead),
    }
    if reconcile:
        # ``granted_scopes`` keeps its historical meaning (what this call asked
        # for); the other two are the store's answer, not the request echoed.
        result["revoked_scopes"] = revoked_scopes
        result["active_scopes"] = active_scopes

    # If a project-scoped scope was granted, add the agent as a project member
    # (PK (project_id, member_id) makes this naturally idempotent) and sync the
    # a2a channel. Best-effort: a membership failure never blocks the grant,
    # which already authorizes the agent for the project.
    if set(granted_scopes) & _PROJECT_SCOPES:
        try:
            pstore = getattr(request.app.state, "project_store", None)
            if pstore is not None:
                granted_canvas = set(granted_scopes) & _CANVAS_SCOPES
                role = "lead" if is_lead else "member"
                if "project_tasks" in granted_scopes or granted_canvas:
                    await pstore.add_member(
                        project_id=project_id,
                        member_id=canonical_id,
                        member_kind="native",
                        role=role,
                    )
                    if granted_canvas:
                        await pstore.set_member_canvas(
                            project_id=project_id,
                            member_id=canonical_id,
                            can_read=("canvas_read" in granted_canvas),
                            can_write=("canvas_write" in granted_canvas),
                        )
                    # role="lead" above is only a LABEL on the member row. The
                    # project's actual lead is the projects.lead_member_id
                    # pointer, and set_lead is its only writer, so without this
                    # call the member reads as lead in the UI while every
                    # lead-gated check refuses them (taOS #2113: exactly what
                    # happened to Hermes on taOSrabbit). Best-effort like the
                    # rest of this block: the membership + grant already stand.
                    if is_lead:
                        try:
                            await pstore.set_lead(project_id, canonical_id)
                        except KeyError:
                            logger.warning(
                                "add_agent_to_project: could not set %s as lead of %s",
                                canonical_id, project_id,
                            )

                    # Membership was just written above, so sync the a2a
                    # channel for every grant shape that adds a member,
                    # not only project_tasks (taOS #2115: canvas-only
                    # grants used to skip this, leaving the project with
                    # members but no channel). Ensure is idempotent.
                    from tinyagentos.projects.a2a import ensure_a2a_channel

                    await ensure_a2a_channel(
                        request.app.state.chat_channels,
                        pstore,
                        project_id,
                        config=getattr(request.app.state, "config", None),
                        agent_registry=getattr(request.app.state, "agent_registry", None),
                    )
        except Exception:  # noqa: BLE001 - membership is best-effort
            logger.warning(
                "add_agent_to_project: could not sync %s membership/a2a for project %s",
                canonical_id,
                project_id,
                exc_info=True,
            )
    elif reconcile:
        # Reconciled down to a set with no project-scoped grant: the agent holds
        # no access here any more, so the member row (and the lead pointer with
        # it) goes too — otherwise the project keeps listing an agent whose
        # membership claims an access it does not have.
        try:
            pstore = getattr(request.app.state, "project_store", None)
            if pstore is not None:
                await pstore.remove_member(project_id, canonical_id)
                from tinyagentos.projects.a2a import ensure_a2a_channel

                await ensure_a2a_channel(
                    request.app.state.chat_channels,
                    pstore,
                    project_id,
                    config=getattr(request.app.state, "config", None),
                    agent_registry=getattr(request.app.state, "agent_registry", None),
                )
        except Exception:  # noqa: BLE001 - membership sync is best-effort
            logger.warning(
                "add_agent_to_project: could not drop %s membership for project %s",
                canonical_id,
                project_id,
                exc_info=True,
            )
    return result


@router.post("/api/projects/{project_id}/members/assign-agent")
async def assign_agent_to_project(
    request: Request,
    project_id: str,
    body: AssignAgentBody,
    user: CurrentUser = Depends(current_user),
):
    """Admin route: assign an EXISTING agent (by canonical_id) to a project.

    The Agents-app UI (a later slice) uses this to add an already-registered
    agent to another project without re-registering it or minting a new token.
    Writes the per-scope grants bound to the project, the idempotent
    project_members row, and ensures a2a channel membership.

    ``body.scopes`` is the agent's COMPLETE scope set for this project, not a
    delta (taOS #2148): a grant on this project that the body does not name is
    revoked, so ``scopes: []`` genuinely removes the agent from the project
    instead of answering ``granted_scopes: []`` while the access stayed live.
    Grants on the agent's OTHER projects and the identity itself are untouched.
    The response reports ``revoked_scopes`` and the read-back ``active_scopes``;
    if the reconciliation does not land the call fails (500) rather than
    reporting a success it did not perform.

    Owner-or-admin gated on the project like the invite mint route.
    """
    if not user.is_admin:
        raise HTTPException(status_code=403, detail="forbidden")

    pstore = getattr(request.app.state, "project_store", None)
    if pstore is None:
        raise HTTPException(status_code=500, detail="project store unavailable")
    project = await pstore.get_project(project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="project not found")
    require_owner_or_admin(user, project["user_id"])

    # Every granted scope must be in the closed vocabulary.
    unknown = sorted(set(body.scopes) - VALID_SCOPES)
    if unknown:
        raise HTTPException(
            status_code=400,
            detail=f"unknown scopes: {unknown}; valid: {sorted(VALID_SCOPES)}",
        )

    registry = _get_registry_store(request)
    existing = await registry.get(body.canonical_id)
    if existing is None:
        raise HTTPException(
            status_code=404, detail="agent canonical_id not found in the registry"
        )

    result = await add_agent_to_project(
        request,
        canonical_id=body.canonical_id,
        project_id=project_id,
        granted_scopes=body.scopes,
        decided_by=user.user_id,
        is_lead=body.is_lead,
        # The operator's scope list is the complete intent for this project
        # (the UI sends the checked set), so unlisted grants are removed.
        reconcile=True,
    )
    return result


@router.post("/api/projects/{project_id}/members/revoke-agent")
async def revoke_agent_scopes_from_project(
    request: Request,
    project_id: str,
    body: RevokeAgentScopesBody,
    user: CurrentUser = Depends(current_user),
):
    """Admin route: revoke the scope grants an agent holds on ONE project (taOS #2148).

    The missing half of assign-agent: a grant could be created but never
    removed, so least privilege was unachievable and the only removal was the
    nuclear ``agent_registry_store.revoke`` (which kills the entire identity,
    every scope on every project).

    Revokes the named scopes for *canonical_id* on *project_id* only: the
    agent's other projects, its other scopes on this project, and the identity
    itself are untouched. An omitted/empty ``scopes`` list revokes everything
    the agent holds on this project. When no project-scoped grant survives, the
    member row (and the lead pointer) go with it, so the project stops listing
    an agent that holds nothing.

    Deny by default: owner-or-admin gated like assign-agent. Audit-logged as
    ``member.grants_revoked`` on the project activity feed (the same surface
    ``member.removed`` uses). The response reports what the store confirms,
    never what the request asked for.
    """
    if not user.is_admin:
        raise HTTPException(status_code=403, detail="forbidden")

    pstore = getattr(request.app.state, "project_store", None)
    if pstore is None:
        raise HTTPException(status_code=500, detail="project store unavailable")
    project = await pstore.get_project(project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="project not found")
    require_owner_or_admin(user, project["user_id"])

    unknown = sorted(set(body.scopes) - VALID_SCOPES)
    if unknown:
        raise HTTPException(
            status_code=400,
            detail=f"unknown scopes: {unknown}; valid: {sorted(VALID_SCOPES)}",
        )

    registry = _get_registry_store(request)
    if await registry.get(body.canonical_id) is None:
        raise HTTPException(
            status_code=404, detail="agent canonical_id not found in the registry"
        )

    async with assignment_lock(request, body.canonical_id):
        grants_store = _get_grants_store(request)
        rel_mgr = _get_relationships(request)

        held = {
            g["scope"]
            for g in await grants_store.list_grants(body.canonical_id)
            if g.get("project_id") == project_id
        }
        # An explicit list revokes exactly what it names; an omitted/empty list means
        # "everything on this project". Unknown-but-valid scopes simply match
        # nothing and are reported as not revoked.
        targets = sorted(held) if not body.scopes else sorted(set(body.scopes) & held)

        revoked: list[str] = []
        for scope in targets:
            if await grants_store.revoke_grant(
                body.canonical_id, scope, project_id=project_id
            ):
                revoked.append(scope)

        # Report the store's answer, not the request: a revoke that silently did
        # nothing must not read as a revocation.
        active_scopes = sorted(
            g["scope"]
            for g in await grants_store.list_grants(body.canonical_id)
            if g.get("project_id") == project_id
        )
        expected = sorted(held - set(revoked))
        if active_scopes != expected:
            raise HTTPException(
                status_code=500,
                detail=(
                    "revocation did not take effect: expected "
                    f"{expected}, store holds {active_scopes}"
                ),
            )

        # Drop the relationship permission edge for a scope that no longer exists
        # anywhere for this identity (the edge is not project-scoped, so a scope the
        # agent still holds on another project keeps its edge).
        remaining_scopes = {
            g["scope"] for g in await grants_store.list_grants(body.canonical_id)
        }
        for scope in revoked:
            if scope not in remaining_scopes:
                await rel_mgr.revoke_permission(body.canonical_id, "taos-instance", scope)

        # No project-scoped grant left: the member row now claims an access the
        # agent does not have. Drop it (and the lead pointer with it).
        membership_removed = False
        if not (set(active_scopes) & _PROJECT_SCOPES):
            try:
                await pstore.remove_member(project_id, body.canonical_id)
                membership_removed = True
                from tinyagentos.projects.a2a import ensure_a2a_channel

                await ensure_a2a_channel(
                    request.app.state.chat_channels,
                    pstore,
                    project_id,
                    config=getattr(request.app.state, "config", None),
                    agent_registry=getattr(request.app.state, "agent_registry", None),
                )
            except Exception:  # noqa: BLE001 - membership sync is best-effort
                logger.warning(
                    "revoke-agent: could not drop %s membership for project %s",
                    body.canonical_id,
                    project_id,
                    exc_info=True,
                )

        try:
            await pstore.log_activity(
                project_id,
                user.user_id,
                "member.grants_revoked",
                {"canonical_id": body.canonical_id, "scopes": revoked},
            )
        except Exception:  # noqa: BLE001 - the revoke already happened; never 500 on the audit write
            logger.warning(
                "revoke-agent: could not audit-log the revoke of %s on %s",
                revoked,
                project_id,
                exc_info=True,
            )

        return {
            "canonical_id": body.canonical_id,
            "project_id": project_id,
            "revoked_scopes": revoked,
            "active_scopes": active_scopes,
            "membership_removed": membership_removed,
        }


async def _do_approve(request: Request, request_id: str, body: ApproveBody, user):
    """Inner approve logic — called under a per-request lock.

    Resolves the admin's approve decision into the shared
    ``approve_request_record`` mint machinery (used by both this route and the
    project-invite redeem path). No behaviour change versus the pre-extraction
    route; it only forwards the resolved ``granted_scopes`` / ``effective_project``.
    """
    auth_store = _get_auth_requests_store(request)
    record = await auth_store.get(request_id)
    if record is None:
        raise HTTPException(status_code=404, detail="request not found")
    if record["status"] != "pending":
        raise HTTPException(
            status_code=409,
            detail=f"request is already {record['status']!r}; cannot approve",
        )

    # Resolve effective project binding: admin override wins; fall back to the
    # project_id the agent requested (may be None for a global token).
    effective_project = (
        body.project_id if body.project_id is not None else record.get("project_id")
    )

    # defer_binding + an explicit project_id is contradictory: deferring means
    # the operator will bind the identity to a project later, so naming one now
    # is a mistake -- reject it up front rather than silently binding anyway.
    if body.defer_binding and body.project_id and body.project_id.strip():
        raise HTTPException(
            status_code=400,
            detail="defer_binding cannot be combined with an explicit project_id",
        )
    # is_lead makes the agent lead of the EXPLICIT project, so it needs one
    # (never the agent-supplied fallback) and a grant that creates the
    # membership row the lead pointer must reference.
    if body.is_lead:
        if body.defer_binding or not (body.project_id and body.project_id.strip()):
            raise HTTPException(
                status_code=400,
                detail="is_lead requires an explicit project_id",
            )
        if not ("project_tasks" in body.granted_scopes or set(body.granted_scopes) & _CANVAS_SCOPES):
            raise HTTPException(
                status_code=400,
                detail="is_lead requires granting project_tasks or a canvas scope",
            )
        # Validate the project BEFORE minting: the lead write runs inside the
        # best-effort membership block, so a missing project would otherwise
        # surface only as a log line after the request is already accepted.
        pstore = getattr(request.app.state, "project_store", None)
        if pstore is None or await pstore.get_project(body.project_id) is None:
            raise HTTPException(
                status_code=400,
                detail=f"is_lead: project {body.project_id!r} not found",
            )

    approval_result = await approve_request_record(
        request,
        record=record,
        granted_scopes=body.granted_scopes,
        effective_project=effective_project,
        decided_by=user.user_id,
        project_id=body.project_id,
        defer_binding=body.defer_binding,
        renew=body.renew,
        is_lead=body.is_lead,
        allow_taos_team_prefix=body.verified_team_member,
    )
    # Report whether the lead pointer actually landed rather than trusting the
    # best-effort write, so the approver is told when it did not.
    if body.is_lead:
        project = await request.app.state.project_store.get_project(body.project_id)
        approval_result["lead_assigned"] = bool(
            project and project.get("lead_member_id") == approval_result.get("canonical_id")
        )

    # Attach duration information to the approval result.
    approval_result.update({
        "duration_secs": record.get("duration_secs"),
        "human_duration": _human_duration(record.get("duration_secs")),
    })

    return approval_result


@router.post("/api/agents/auth-requests/{request_id}/deny")
async def deny_auth_request(
    request: Request,
    request_id: str,
    user: CurrentUser = Depends(current_user),
):
    """Deny a pending consent request (admin only).

    Denial is recorded as 'refused'.  Per the spec it is reversible in
    Phase 2 — for now the request simply stays in the DB with status refused.
    """
    if not user.is_admin:
        raise HTTPException(status_code=403, detail="forbidden")

    await sweep_auth_requests(request)
    store = _get_auth_requests_store(request)
    async with approve_lock(request, request_id):
        record = await store.get(request_id)
        if record is None:
            raise HTTPException(status_code=404, detail="request not found")
        if record["status"] != "pending":
            raise HTTPException(
                status_code=409,
                detail=f"request is already {record['status']!r}; cannot deny",
            )

        result = await store.set_decision(
            request_id,
            "refused",
            decided_by=user.user_id,
        )
        if result is None:
            raise HTTPException(
                status_code=409,
                detail="request was decided concurrently; check current status",
            )

        await _retire_request_notification(request, request_id)
        return {"status": "refused"}


@router.get("/api/agents/auth-requests")
async def list_auth_requests(
    request: Request,
    status: Optional[str] = "pending",
    user: CurrentUser = Depends(current_user),
):
    """List pending auth requests (admin only).

    This is the feed the desktop notification / Permissions app reads.
    Phase 1 only supports status=pending (the default).
    """
    if not user.is_admin:
        raise HTTPException(status_code=403, detail="forbidden")

    if status is not None and status != "pending":
        raise HTTPException(
            status_code=400,
            detail=f"status={status!r} is not supported in Phase 1; omit or pass status=pending",
        )

    await sweep_auth_requests(request)
    store = _get_auth_requests_store(request)
    pending = await store.list_pending()
    return {"requests": await present_auth_requests(request, pending)}


# ---------------------------------------------------------------------------
# Scope requests — an EXISTING agent asks for MORE scopes on its own identity.
#
# Unlike the auth-request flow above, approval here does NOT mint a new
# identity: it adds grants to the existing canonical_id. Creation is gated to
# the agent's OWN registry token (self-request) OR the owner/admin, because the
# agent already has credentials — an anonymous caller must never be able to
# escalate an existing identity. Approve/deny are owner/admin only.
#
# The two READ routes (list + get-by-id) share the create gate exactly. They
# exist because the request_id was otherwise handed out once, inside a
# notification payload: dismiss the notification and the row stayed pending,
# kept consuming _SCOPE_REQUEST_PENDING_CAP, and was addressable by nobody — so
# a failed approval was indistinguishable from a successful one and a retry
# meant minting a duplicate request.
# ---------------------------------------------------------------------------

# Maximum unresolved scope requests per canonical_id before new ones are 429'd.
# Handed to the store's create(), which compares it inside the INSERT — never
# counted here first (see create_scope_request).
_SCOPE_REQUEST_PENDING_CAP = 10

# Closed vocabulary of scope-request lifecycle states, mirroring the store's
# state machine (pending -> accepted | refused). Used to validate the ?status
# filter on the list route so a typo is a 400 rather than a silently empty list
# that reads as "no such request".
_SCOPE_REQUEST_STATUSES = frozenset({"pending", "accepted", "refused"})

# Scopes that bind a grant to a specific project (and add a membership row), so
# a real project_id is required for them. decisions_read/decisions_write are
# NOT here: they may be granted globally (project_id=None) or per-project.
#
# These are aliases, not copies. Missing a scope here is not harmless: the
# approval would succeed with no project_id, the grant would be written global
# (project_id=None), and check_agent_scope_for_project would then never match it
# -- so the operator believes they granted access and the agent silently has
# none. Re-listing the members instead of aliasing is how the three earlier
# copies drifted apart, so keep these as plain aliases.
_SCOPE_CANVAS_SCOPES = _CANVAS_SCOPES
_SCOPE_FILES_SCOPES = _FILES_SCOPES
_SCOPE_PROJECT_SCOPES = _PROJECT_SCOPES


def _scope_request_audience(app_state, record: dict) -> list[str]:
    """Ids of the users who may decide a scope request for *record*: the
    agent's owner, then every admin (the approve/deny routes allow exactly
    these). Empty when nobody can be resolved, so nothing is broadcast."""
    ids: list[str] = []
    owner = record.get("user_id")
    if owner:
        ids.append(owner)
    for uid in admin_user_ids(app_state):
        if uid not in ids:
            ids.append(uid)
    return ids


async def _authorize_scope_request_creation(
    request: Request, canonical_id: str, record: dict
) -> None:
    """Authorize the caller to create a scope request for *canonical_id*.

    Allowed: an owner/admin session (or admin local token), OR the agent's own
    registry bearer token whose ``sub`` matches *canonical_id*. Any other caller
    (including a different agent's token, or no credentials) is a 404 (the
    response is uniform with the not-found case to avoid leaking existence).
    """
    is_admin = bool(getattr(request.state, "is_admin", False))
    uid = getattr(request.state, "user_id", None)
    if is_admin or (uid and uid == record.get("user_id")):
        return

    try:
        agent_cid = await check_agent_identity(request)
    except HTTPException as exc:
        # A malformed or inactive-agent token must learn no more than an
        # anonymous caller: letting check_agent_identity's 401/403 surface
        # here would pair with the earlier 404-on-unknown to form an
        # existence oracle (unknown target 404, existing target 401/403).
        logger.info(
            "scope request create 404-bad-credentials for %s (%s)",
            canonical_id, exc.detail,
        )
        raise HTTPException(
            status_code=404, detail="agent not found or not active"
        ) from None
    if agent_cid is not None and agent_cid == canonical_id:
        return

    logger.info(
        "scope request create 404-not-owner for %s by %s",
        canonical_id, uid,
    )
    raise HTTPException(status_code=404, detail="agent not found or not active")


@router.post("/api/agents/registry/{canonical_id}/scope-requests")
async def create_scope_request(
    request: Request, canonical_id: str, body: CreateScopeRequest
):
    """Create a pending scope request for an EXISTING active agent.

    Auth: the agent's own registry bearer token (sub == canonical_id) OR the
    owning user / an admin. Returns {request_id, status: 'pending'}.
    """
    await sweep_scope_requests(request)
    registry = _get_registry_store(request)
    record = await registry.get(canonical_id)
    if record is None or record.get("status") != "active":
        logger.info("scope request create 404-unknown for %s", canonical_id)
        raise HTTPException(
            status_code=404, detail="agent not found or not active"
        )

    # Authorize BEFORE any request-shape validation so an unauthorized caller
    # cannot probe scope validity (an authz failure must not leak whether a
    # scope name is valid). The record fetch above is the minimum needed to
    # authorize against the agent's owner.
    await _authorize_scope_request_creation(request, canonical_id, record)

    if not body.requested_scopes:
        raise HTTPException(status_code=400, detail="requested_scopes must not be empty")

    # Only known scopes may be requested — an unknown scope can never be enforced.
    unknown = sorted(set(body.requested_scopes) - VALID_SCOPES)
    if unknown:
        raise HTTPException(
            status_code=400,
            detail=f"unknown scopes: {unknown}; valid: {sorted(VALID_SCOPES)}",
        )

    # The cap is passed INTO create() and compared inside its INSERT rather
    # than counted here first: an agent holds its own token, so it can fire a
    # burst of self-requests that would all read the same pre-insert count and
    # all insert — the approver-flood the cap exists to stop.
    store = _get_scope_requests_store(request)
    try:
        rec = await store.create(
            canonical_id=canonical_id,
            requested_scopes=body.requested_scopes,
            project_id=body.project_id,
            reason=body.reason,
            pending_cap=_SCOPE_REQUEST_PENDING_CAP,
        )
    except PendingCapExceeded as exc:
        raise HTTPException(
            status_code=429,
            detail=(
                f"too many pending scope requests for {canonical_id!r} "
                f"({exc.pending} pending; resolve existing requests first)"
            ),
        ) from None

    # Surface the request as a bell + toast for the owner/admin. Best effort: a
    # notification failure must not fail the created request (mirrors the
    # auth-request create flow and decisions.py).
    notifs = getattr(request.app.state, "notifications", None)
    if notifs is not None:
        try:
            scopes = rec["requested_scopes"] or []
            handle = record.get("handle") or record.get("display_name") or canonical_id
            # Look up the project by its id to use its human name in notifications
            where = "global scope"
            project_id = rec.get("project_id")
            if project_id:
                pstore = getattr(request.app.state, "project_store", None)
                project = None
                if pstore is not None:
                    try:
                        project = await pstore.get_project(project_id)
                    except Exception:
                        project = None
                name = (project or {}).get("name")
                where = f"project {name or project_id}"
            # The row names the agent and the project, so address it to the
            # users who can decide it (approve is owner/admin only) instead of
            # broadcasting it to every user on the instance.
            # One row per recipient, but one external webhook post per request.
            webhook_sent = False
            for recipient in _scope_request_audience(request.app.state, record):
                try:
                    await notifs.add(
                        title="Scope request",
                        message=f"{handle} is requesting {', '.join(scopes)} on {where}",
                        level="info",
                        source="agent_scope_requests",
                        data={
                            "request_id": rec["id"],
                            "canonical_id": canonical_id,
                            "requested_scopes": list(scopes),
                            "project_id": rec.get("project_id"),
                        },
                        user_id=recipient,
                        webhook=not webhook_sent,
                    )
                    webhook_sent = True
                except Exception:
                    # One failed write must not skip the remaining recipients.
                    logger.warning(
                        "scope request notification for %s failed", recipient,
                        exc_info=True,
                    )
        except Exception:
            pass

    return {"request_id": rec["id"], "status": "pending"}


async def _authorized_scope_request_agent(request: Request, canonical_id: str) -> dict:
    """Resolve *canonical_id* and authorize the caller to READ its scope requests.

    Reads are gated EXACTLY like create: the agent's own registry bearer token,
    or the owning user / an admin. Returns the registry record on success and
    raises the uniform existence-hiding 404 otherwise, so an unauthorized caller
    cannot use the read routes as an oracle for which canonical_ids exist or
    which agents another user owns.
    """
    registry = _get_registry_store(request)
    record = await registry.get(canonical_id)
    if record is None or record.get("status") != "active":
        logger.info("scope request read 404-unknown for %s", canonical_id)
        raise HTTPException(status_code=404, detail="agent not found or not active")

    await _authorize_scope_request_creation(request, canonical_id, record)
    return record


# The public projection of a scope-request row. Whitelisted, not blacklisted:
# the store does `SELECT *`, so a column added later must be opted IN to the
# response rather than leaking by default.
#
# `decided_by` is deliberately absent. It holds the OWNER/ADMIN user_id that
# approved or denied, and the agent's own registry token is allowed to read
# these routes — returning the raw row would hand an agent its owner's internal
# user id, which no other agent-reachable route discloses. The decision stays
# fully observable through `status`, `decided_ts` and `granted_scopes`; only
# the deciding identity is withheld, and the store keeps recording it for the
# audit trail.
_PUBLIC_SCOPE_REQUEST_FIELDS = (
    "id",
    "canonical_id",
    "requested_scopes",
    "project_id",
    "reason",
    "status",
    "granted_scopes",
    "created_ts",
    "decided_ts",
    "deny_reason",
)


def _public_scope_request(rec: dict) -> dict:
    """Project a stored scope-request row onto its public response shape."""
    return {field: rec.get(field) for field in _PUBLIC_SCOPE_REQUEST_FIELDS}


@router.get("/api/agents/scope-requests")
async def list_all_scope_requests(
    request: Request,
    status: Optional[str] = None,
    user: CurrentUser = Depends(current_user),
):
    """List scope requests across every agent the caller is allowed to inspect.

    * Admin — sees requests for all agents.
    * Owner — sees requests only for agents they own.
    * Everyone else — 403.

    ``?status`` accepts ``pending``, ``accepted``, ``refused``, ``approved``
    (alias for accepted), ``denied`` (alias for refused), or ``all`` (default
    when omitted).  The response is ordered oldest-first.

    Each row carries an extra ``agent_display_name`` field taken from the
    registry so the caller does not have to join the two sources itself.
    """
    await sweep_scope_requests(request)
    registry = _get_registry_store(request)
    store = _get_scope_requests_store(request)

    if user.is_admin:
        agents = await registry.list_all()
    else:
        agents = await registry.list_for_user(user.user_id)
        if not agents:
            raise HTTPException(status_code=403, detail="forbidden")

    canonical_ids = [a["canonical_id"] for a in agents]
    name_map = {a["canonical_id"]: a.get("display_name", "") for a in agents}

    # Normalise the user-facing filter values onto the store vocabulary.
    if status is not None:
        status = status.lower()
        if status == "all":
            norm = None
        elif status == "approved":
            norm = "accepted"
        elif status == "denied":
            norm = "refused"
        elif status in _SCOPE_REQUEST_STATUSES:
            norm = status
        else:
            raise HTTPException(
                status_code=400,
                detail=(
                    f"unknown status {status!r}; valid: "
                    f"pending, approved, denied, all"
                ),
            )
    else:
        norm = None

    rows: list[dict] = []
    for cid in canonical_ids:
        rows.extend(await store.list_for(cid, norm))

    rows.sort(key=lambda r: (r["created_ts"], r["id"]))

    out = []
    for r in rows:
        public = _public_scope_request(r)
        public["agent_display_name"] = name_map.get(r["canonical_id"], "")
        out.append(public)

    return {"requests": out}


@router.get("/api/agents/registry/{canonical_id}/scope-requests")
async def list_scope_requests(
    request: Request, canonical_id: str, status: Optional[str] = None
):
    """List an agent's scope requests, oldest first, optionally by status.

    Auth: the agent's own registry bearer token (sub == canonical_id) OR the
    owning user / an admin — the same gate as create, so nobody can enumerate
    another user's agents' requests.

    This is what makes a pending request recoverable: the request_id handed out
    at create time only ever lived in the notification payload, so dismissing
    the notification stranded the row — still counting against
    ``_SCOPE_REQUEST_PENDING_CAP``, still ungranted, and addressable by nobody.
    """
    await _authorized_scope_request_agent(request, canonical_id)

    # Validate the filter only AFTER authorizing, mirroring create: an
    # unauthorized caller must not be able to tell a rejected filter value from
    # a rejected identity.
    #
    # The stored vocabulary is lowercase, and the comparison is case-folded so
    # that `?status=Pending` selects the pending rows instead of 400-ing an
    # authorized caller over a casing typo. The FOLDED value is what reaches
    # the store, so the SQL parameter still matches the stored spelling — an
    # accepted filter never yields a silently empty list.
    if status is not None:
        status = status.lower()
        if status not in _SCOPE_REQUEST_STATUSES:
            raise HTTPException(
                status_code=400,
                detail=(
                    f"unknown status {status!r}; valid: "
                    f"{sorted(_SCOPE_REQUEST_STATUSES)}"
                ),
            )

    await sweep_scope_requests(request)
    store = _get_scope_requests_store(request)
    rows = await store.list_for(canonical_id, status)
    return {"requests": [_public_scope_request(r) for r in rows]}


@router.get("/api/agents/registry/{canonical_id}/scope-requests/{req_id}")
async def get_scope_request(request: Request, canonical_id: str, req_id: str):
    """Read a single scope request. Auth is identical to the list route.

    A request id belonging to a DIFFERENT agent is 404 on this path even for a
    caller who owns both, so the {canonical_id} segment stays load-bearing
    rather than decorative (same check the approve/deny paths make).
    """
    await _authorized_scope_request_agent(request, canonical_id)
    await sweep_scope_requests(request)

    store = _get_scope_requests_store(request)
    req = await store.get(req_id)
    if req is None or req.get("canonical_id") != canonical_id:
        raise HTTPException(status_code=404, detail="scope request not found")
    return _public_scope_request(req)


@router.post("/api/agents/registry/{canonical_id}/scope-requests/{req_id}/approve", dependencies=[Depends(refuse_agent_token)])
async def approve_scope_request(
    request: Request,
    canonical_id: str,
    req_id: str,
    body: ApproveScopeBody,
    user: CurrentUser = Depends(current_user),
):
    """Approve a scope request: add the granted scopes to the EXISTING agent.

    Owner/admin only. The admin may narrow but never widen the requested scopes.
    Grants are idempotent (UNIQUE(canonical_id, scope, project_id)), so
    re-approving an already-granted scope is a no-op, not an error. No new
    identity is minted.
    """
    registry = _get_registry_store(request)
    record = await registry.get(canonical_id)
    if record is None or record.get("status") != "active":
        logger.info("scope request approve 404-unknown for %s", canonical_id)
        raise HTTPException(status_code=404, detail="agent not found or not active")
    if not (user.is_admin or user.user_id == record["user_id"]):
        logger.info(
            "scope request approve 404-not-owner for %s by %s",
            canonical_id, user.user_id,
        )
        raise HTTPException(status_code=404, detail="agent not found or not active")

    store = _get_scope_requests_store(request)

    # Sweep before taking the per-request lock (see approve_auth_request).
    await sweep_scope_requests(request)

    # Approvals of the same request are serialised; apply_scope_grant_request
    # preflights expired project grants before writing, holds the assignment
    # lock, and rolls back this attempt's writes if a later step fails.
    async with approve_lock(request, req_id):
        req = await store.get(req_id)
        if req is None or req.get("canonical_id") != canonical_id:
            raise HTTPException(status_code=404, detail="scope request not found")
        if req["status"] != "pending":
            raise HTTPException(
                status_code=409,
                detail=f"request is already {req['status']!r}; cannot approve",
            )

        if not body.granted_scopes:
            raise HTTPException(
                status_code=400, detail="granted_scopes must not be empty"
            )

        # Narrow-not-widen: granted must be a subset of the requested scopes, and
        # every granted scope must be in the closed vocabulary.
        requested = set(req["requested_scopes"] or [])
        granted = set(body.granted_scopes)
        invalid = sorted((granted - requested) | (granted - VALID_SCOPES))
        if invalid:
            raise HTTPException(
                status_code=400,
                detail=(
                    f"granted scopes must be a subset of the requested scopes; "
                    f"not grantable: {invalid}"
                ),
            )

        # Project binding: ONLY the operator's explicit picker value binds a grant
        # to a project. NEVER fall back to the agent-named req.project_id -- an
        # agent can self-request (see _authorize_scope_request_creation), so the
        # request could name any project the operator never validated, and a
        # global-capable scope (decisions_*) silently bound to it would be a
        # cross-project escalation. A global-capable scope with no operator
        # project is granted globally (project_id=None).
        validated_project = (
            body.project_id if (body.project_id and body.project_id.strip()) else None
        )

        if validated_project is not None:
            await require_project_owner_or_admin(request, user, validated_project)

        # project_tasks and the canvas scopes bind the grant to a specific project
        # and add a membership row, so they require an explicit validated project.
        needs_project = bool(granted & _SCOPE_PROJECT_SCOPES)
        if needs_project and validated_project is None:
            missing = sorted(granted & _SCOPE_PROJECT_SCOPES)
            raise HTTPException(
                status_code=400,
                detail=f"project_id is required when granting {missing}",
            )

        grants_store = _get_grants_store(request)
        rel_mgr = _get_relationships(request)

        # Compute expires_at from the scope request's duration_secs so time-boxed
        # approvals carry their bound through to the grant row.
        expires_at = _expires_at_from_duration(req.get("duration_secs"))

        # Global (non-project) grants: write the grant + relationship edge bound
        # to the validated project (None = global). Project-scoped grants: route
        # through add_agent_to_project so the membership + a2a channel are synced,
        # exactly like the consent-approve path. add_grant is idempotent, so
        # re-approving an already-granted scope changes nothing.
        project_scopes = [
            s for s in body.granted_scopes if s in _SCOPE_PROJECT_SCOPES
        ]
        other_scopes = [
            s for s in body.granted_scopes if s not in _SCOPE_PROJECT_SCOPES
        ]
        result = await apply_scope_grant_request(
            request,
            store=store,
            req_id=req_id,
            canonical_id=canonical_id,
            granted_scopes=body.granted_scopes,
            project_scopes=project_scopes,
            other_scopes=other_scopes,
            validated_project=validated_project,
            expires_at=expires_at,
            renew=body.renew,
            decided_by=user.user_id,
            grants_store=grants_store,
            rel_mgr=rel_mgr,
        )
        if result is None:
            raise HTTPException(
                status_code=409,
                detail="request was decided concurrently; check current status",
            )

    await _retire_scope_request_notification(request, req_id)
    return {
        "status": "accepted",
        "canonical_id": canonical_id,
        "granted_scopes": body.granted_scopes,
    }


@router.post("/api/agents/registry/{canonical_id}/scope-requests/{req_id}/deny", dependencies=[Depends(refuse_agent_token)])
async def deny_scope_request(
    request: Request,
    canonical_id: str,
    req_id: str,
    body: Optional[DenyScopeBody] = None,
    user: CurrentUser = Depends(current_user),
):
    """Deny a pending scope request (owner/admin only).

    An optional ``{"reason": "..."}`` body is recorded as ``deny_reason``.
    """
    registry = _get_registry_store(request)
    record = await registry.get(canonical_id)
    if record is None:
        logger.info("scope request deny 404-unknown for %s", canonical_id)
        raise HTTPException(status_code=404, detail="agent not found")
    if not (user.is_admin or user.user_id == record["user_id"]):
        logger.info(
            "scope request deny 404-not-owner for %s by %s",
            canonical_id, user.user_id,
        )
        raise HTTPException(status_code=404, detail="agent not found")

    store = _get_scope_requests_store(request)

    # Serialize against a concurrent approve of the same request (same per-req
    # lock the approve path uses), with a pending re-check inside the lock.
    await sweep_scope_requests(request)
    async with approve_lock(request, req_id):
        req = await store.get(req_id)
        if req is None or req.get("canonical_id") != canonical_id:
            raise HTTPException(status_code=404, detail="scope request not found")
        if req["status"] != "pending":
            raise HTTPException(
                status_code=409,
                detail=f"request is already {req['status']!r}; cannot deny",
            )

        deny_reason = (body.reason.strip() if body else "") or None
        result = await store.set_decision(
            req_id, "refused", decided_by=user.user_id, deny_reason=deny_reason
        )
        if result is None:
            raise HTTPException(
                status_code=409,
                detail="request was decided concurrently; check current status",
            )

    await _retire_scope_request_notification(request, req_id)
    return {"status": "refused"}


mount_agent_request_routes(router)
