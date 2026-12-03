from __future__ import annotations

"""Routes for the Agent Registry (SP-A, taOS side).

POST   /api/agents/registry/register         - register an agent, mint canonical_id, issue token
GET    /api/agents/registry/pubkey           - public key for token verification (exempt, no auth)
GET    /api/agents/registry/revoked          - global revocation feed (admin/local-token only)
GET    /api/agents/registry/inactive         - all non-active entries for the bus (admin only)
GET    /api/agents/registry/grants           - active grant feed for @taOSmd enforcement (admin only)
GET    /api/agents/registry                  - list registry entries (admin: all; member: own)
GET    /api/agents/registry/{id}             - read a single entry (owner or admin; else 404)
PATCH  /api/agents/registry/{id}             - update mutable fields (owner or admin)
DELETE /api/agents/registry/{id}             - revoke an entry (owner or admin)
POST   /api/agents/registry/{id}/approve     - lifecycle: pending → active (admin only)
POST   /api/agents/registry/{id}/reject      - lifecycle: pending → rejected (admin only)
POST   /api/agents/registry/{id}/suspend     - lifecycle: active → suspended (admin only)
POST   /api/agents/registry/{id}/reactivate  - lifecycle: suspended → active (admin only)
POST   /api/agents/registry/{id}/rotate-tokens - rotate the credential ON this identity, return the new token (owner/admin, or the agent itself)
GET    /api/agents/directory                 - agent directory: active agents with bios, roles, derived project tags, PA marker (session, or the agent's own registry JWT)
PUT    /api/agents/registry/{id}/bio         - set the caller's OWN directory bio (the owning agent's registry JWT only)

Route ordering matters: /pubkey, /revoked, and /inactive are declared before
/{canonical_id} so the literal strings are not captured as a path parameter.
"""

import asyncio
import logging
import time
from typing import Optional

import aiosqlite
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, field_validator

from tinyagentos.agent_registry_store import (
    CONTROLLER_ORIGIN,
    TOKEN_STORAGE_GUIDANCE,
    mint_registry_token,
)
from tinyagentos.agent_token_auth import check_agent_identity, check_agent_scope
from tinyagentos.auth_context import CurrentUser, current_user, require_admin

logger = logging.getLogger(__name__)

router = APIRouter()

_ALLOWED_ORIGINS = {"taos-deployed", "external-selfjoin"}

# Dedicated trace slug for governance audit events.
_GOVERNANCE_SLUG = "taos-governance"


# ---------------------------------------------------------------------------
# Request bodies
# ---------------------------------------------------------------------------

class RegisterRequest(BaseModel):
    framework: str
    display_name: Optional[str] = ""
    origin: Optional[str] = "taos-deployed"
    handle: Optional[str] = ""
    role: Optional[str] = None
    capabilities: Optional[list[str]] = None

    @field_validator("origin")
    @classmethod
    def _validate_origin(cls, v: Optional[str]) -> Optional[str]:
        val = v or "taos-deployed"
        if val not in _ALLOWED_ORIGINS:
            raise ValueError(f"origin must be one of {sorted(_ALLOWED_ORIGINS)}")
        return val


class PatchRegistryRequest(BaseModel):
    display_name: Optional[str] = None
    handle: Optional[str] = None
    role: Optional[str] = None
    capabilities: Optional[list[str]] = None


class BioUpdateRequest(BaseModel):
    """Body for PUT /api/agents/registry/{id}/bio (#2119).

    ``extra="forbid"`` is load-bearing, not tidiness: project membership in
    the directory is DERIVED from sponsorship rows, and the issue requires
    the bio API to REJECT writes to derived fields rather than silently
    ignore them -- a body carrying ``projects`` (or ``is_pa``, or ``role``)
    must fail loudly instead of looking like it worked.
    """

    model_config = ConfigDict(extra="forbid")

    bio: str


class OrgUpdateRequest(BaseModel):
    """Body for PUT /api/agents/{canonical_id}/org.

    ``reports_to`` follows the same clear-with-empty-string convention as
    ``emoji`` elsewhere in the agent routes: omit the field (None) to leave
    the manager untouched, pass "" to clear it (make the agent an org-tree
    root), or pass a canonical_id to set/change it.
    """
    role: Optional[str] = None
    title: Optional[str] = None
    reports_to: Optional[str] = None


# Scopes an operator may grant when minting an internal agent. Mirrors the
# consent-flow VALID_SCOPES; the mint route must not be a back door to invent
# arbitrary scopes that the rest of the system does not understand.
_ALLOWED_SCOPES = frozenset({
    "a2a_send", "a2a_receive",
    "files_read", "files_write",
    "registry_feeds_read",
    "chat_session",
    "secrets_read_own",
    "project_tasks",
    "project_tasks_create",
    "project_tasks_update",
    "project_doc_review",
    "project_notes",
    "project_lists",
    "canvas_read", "canvas_write",
    "decisions_read", "decisions_write",
    "observatory_control",
    "notifications_write",
    "memory_read",
    # Memory access: write to an agent's own memory namespace.
    "memory_write",
    "cluster_read",
    # Memory-service record authorship (tsk-6dhfkd); the only new name.
    "records:write",
})


class MintInternalRequest(BaseModel):
    """Body for minting an internal driver-agent identity (admin only)."""

    handle: str
    slug: str
    scopes: list[str] = []
    project_id: Optional[str] = None
    # When the handle is already owned by a non-internal agent (e.g. a driver
    # agent that earlier self-joined via the consent flow), default-deny: the
    # admin must set adopt=true to vouch for that existing identity and grant it
    # driver scopes + a token. Guards against an impostor that grabbed a handle.
    adopt: bool = False

    @field_validator("handle", "slug")
    @classmethod
    def _require_non_empty(cls, v: str) -> str:
        val = (v or "").strip()
        if not val:
            raise ValueError("must not be empty")
        return val

    @field_validator("scopes")
    @classmethod
    def _known_scopes(cls, v: list[str]) -> list[str]:
        bad = [s for s in v if s not in _ALLOWED_SCOPES]
        if bad:
            raise ValueError(f"unknown scope(s): {sorted(bad)}")
        return v


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _get_store(request: Request):
    store = getattr(request.app.state, "agent_registry", None)
    if store is None:
        raise RuntimeError("agent_registry store not on app.state")
    return store


def _get_grants_store(request: Request):
    store = getattr(request.app.state, "agent_grants", None)
    if store is None:
        raise RuntimeError("agent_grants store not on app.state")
    return store


def _get_keypair(request: Request) -> tuple[bytes, bytes]:
    kp = getattr(request.app.state, "agent_registry_keypair", None)
    if kp is None:
        raise RuntimeError("agent_registry_keypair not on app.state")
    return kp


_FEED_SCOPE = "registry_feeds_read"

# Serializes internal-identity minting so a concurrent check-then-register for
# the same handle cannot create two rows. The controller is a single process, so
# an in-process lock is sufficient -- and is preferable to a DB-wide unique
# index on handle, which would make unrelated active-handle writes (set_status,
# update) raise on collision and 500.
_mint_lock = asyncio.Lock()

# Origin marker for the built-in driver agents seeded by the operator.  register()
# treats any origin other than "external-selfjoin" as immediately active, so these
# come up active without a consent round-trip.
_INTERNAL_ORIGIN = "taos-internal"

# Baseline scopes every internal driver agent needs to read/write the
# coordination bus.  Individual agents may carry additional per-agent scopes
# (and optional project binding) for their specific roles.
_INTERNAL_AGENT_SCOPES = ["a2a_send", "a2a_receive"]
_INTERNAL_AGENTS = (
    {
        "handle": "@taOS-dev",
        "slug": "taos-dev",
        # Lead curator: needs project_tasks + project_tasks_update + canvas
        # access on the build fleet project so it can curate the board (mark
        # cards claimable) and read/write the project canvas -- all via Bearer
        # auth (CSRF-exempt). project_tasks_update is required to PATCH card
        # bodies/priority (project_tasks alone is read + lifecycle + comments).
        # Bound to prj-5y722y (the fleet project) per #1968 C1.
        "scopes": [
            "a2a_send", "a2a_receive",
            "project_tasks", "project_tasks_update", "canvas_read", "canvas_write",
        ],
        "project_id": "prj-5y722y",
    },
    {"handle": "@taOS-website-dev", "slug": "taos-website-dev"},
    {"handle": "@taOSmd-dev", "slug": "taosmd-dev"},
    {"handle": "@Hermes", "slug": "hermes"},
)


async def _check_feed_token(request: Request) -> Optional[str]:
    """Return the canonical_id from a valid Bearer token that holds an active
    ``registry_feeds_read`` grant, or raise an HTTPException.

    Thin wrapper over the shared ``check_agent_scope`` helper so the feed routes
    and the A2A bus routes use one verify path with identical 401/403 semantics.
    Returns None when no Authorization header is present (caller falls through
    to the standard admin session check).
    """
    return await check_agent_scope(request, _FEED_SCOPE)


async def _audit_governance(
    request: Request,
    *,
    action: str,
    canonical_id: str,
    actor_user_id: str,
    before_status: str,
    after_status: str,
    **extras,
) -> None:
    """Write a governance audit event to the trace store (best-effort, non-fatal).

    Extra keyword arguments are merged into the payload (e.g. before/after
    token_min_iat for rotation events).
    """
    try:
        trace_registry = getattr(request.app.state, "trace_registry", None)
        if trace_registry is None:
            return
        ts = await trace_registry.get(_GOVERNANCE_SLUG)
        payload = {
            "action": action,
            "canonical_id": canonical_id,
            "actor_user_id": actor_user_id,
            "before_status": before_status,
            "after_status": after_status,
            **extras,
        }
        await ts.record("governance", payload=payload)
    except Exception:
        logger.exception("governance audit write failed (non-fatal)")


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------

@router.post("/api/agents/registry/register")
async def register_agent(
    request: Request,
    body: RegisterRequest,
    user: CurrentUser = Depends(current_user),
):
    """Register an agent and issue a signed identity token.

    The minted token's user_id is the authenticated caller's id - not
    a value from the request body, so identity cannot be spoofed.
    """
    store = _get_store(request)
    private_pem, _public_pem = _get_keypair(request)

    # Minting an active (taos-deployed or any non-external-selfjoin) identity
    # is privileged: only an admin session or the host local token may do it.
    # external-selfjoin rows are created pending and need consent, so they stay
    # open to any signed-in user.
    _effective_origin = body.origin or "taos-deployed"
    if _effective_origin != "external-selfjoin":
        require_admin(request)

    try:
        record = await store.register(
            framework=body.framework,
            display_name=body.display_name or "",
            user_id=user.user_id,
            origin=body.origin or "taos-deployed",
            handle=body.handle or "",
            role=body.role,
            capabilities=body.capabilities or [],
        )
    except aiosqlite.IntegrityError:
        # The active-handle unique index rejected a handle another active agent
        # already owns. That is a client conflict, not a server error.
        raise HTTPException(
            status_code=409,
            detail="handle is already owned by another active agent",
        )
    except ValueError as exc:
        # The reserved-prefix guard rejected the name. Client error, not 500.
        raise HTTPException(status_code=422, detail=str(exc))

    token = mint_registry_token(
        record["canonical_id"],
        private_pem,
        user_id=user.user_id,
        framework=record.get("framework", ""),
    )
    return {
        "canonical_id": record["canonical_id"],
        "token": token,
        "storage_guidance": TOKEN_STORAGE_GUIDANCE,
        "record": record,
    }


async def _mint_internal_identity(
    request: Request,
    user: CurrentUser,
    *,
    handle: str,
    slug: str,
    scopes: list[str],
    project_id: Optional[str] = None,
    adopt: bool = False,
) -> dict:
    """Register-or-reuse a driver-agent identity by handle, ensure its grants,
    and mint a registry JWT.  Idempotent: a second call with the same handle
    reuses the existing active canonical_id and re-asserts the (idempotent)
    grants.  When the handle is already owned by a NON-internal agent (e.g. a
    driver that self-joined via the consent flow), default-deny with 409 unless
    ``adopt`` is set -- then the admin is explicitly vouching for that identity.
    """
    store = _get_store(request)
    grants_store = _get_grants_store(request)
    private_pem, _public_pem = _get_keypair(request)

    # The lock makes the check-then-register atomic: a concurrent mint of the
    # same handle waits, then sees the row the first one created and reuses it.
    # The consent approve path registers with ``_slugify(identity_claim)``, so a
    # driver that self-joined is stored as `taosmd-dev` while ``_INTERNAL_AGENTS``
    # names it `@taOSmd-dev`.  ``get_by_handle`` is an exact SQL match, so looking
    # up only the spelling we were given misses that row and registers a SECOND
    # identity: the duplicate takes the driver scopes and the token while the
    # original keeps the project grants, leaving the agent with two identities and
    # the wrong one credentialed.
    #
    # Match on the SLUG rather than trying the two spellings we can think of.
    # ``handle`` arrives from a request body here, so the caller may hold either
    # spelling -- an admin passing `taosmd-dev` while the row is stored as
    # `@taOSmd-dev` forks a row just as readily as the reverse, and no amount of
    # string surgery recovers `@taOSmd-dev` from `taosmd-dev` (slugifying
    # discards case).  Slug comparison is direction-free and closes both.
    #
    # The exact lookup still runs first: it is the indexed path and it is what
    # almost every call hits.

    async with _mint_lock:
        existing = await store.get_by_handle(handle)
        if existing is None:
            existing = await store.get_by_handle_normalised(handle)
        if existing is not None:
            # The controller's own service row is never handed out as an agent
            # identity, adopted or not: its credential is minted and renewed by
            # the controller itself.
            if existing.get("origin") == CONTROLLER_ORIGIN:
                raise HTTPException(
                    status_code=403,
                    detail="the controller service identity cannot be minted here",
                )
            # A non-internal owner is only reused when the admin adopts it: this
            # blocks an impostor that grabbed "@Hermes" from silently receiving
            # driver scopes + a token, while still letting the operator vouch for
            # a legitimately pre-existing driver (its origin is left untouched).
            adopted = existing.get("origin") != _INTERNAL_ORIGIN
            if adopted and not adopt:
                raise HTTPException(
                    status_code=409,
                    detail=("handle is already owned by a non-internal agent; "
                            "pass adopt=true to vouch for it and grant driver scopes"),
                )
            record = existing
            created = False
        else:
            adopted = False
            try:
                record = await store.register(
                    framework=_INTERNAL_ORIGIN,
                    display_name=slug,
                    user_id=user.user_id,
                    origin=_INTERNAL_ORIGIN,
                    handle=handle,
                    capabilities=[],
                    # Internal driver identities legitimately live under the
                    # reserved taos- prefix; this path is admin-only.
                    allow_reserved=True,
                )
            except ValueError as exc:
                # A reserved handle (the controller's service namespace).
                raise HTTPException(status_code=422, detail=str(exc))
            created = True

    canonical_id = record["canonical_id"]
    for scope in scopes:
        await grants_store.add_grant(canonical_id, scope, project_id=project_id)

    token = mint_registry_token(
        canonical_id,
        private_pem,
        user_id=user.user_id,
        framework=record.get("framework", ""),
        project_id=project_id,
    )

    # Minting a driver token is a privileged, trust-changing action -- leave a
    # forensic trail. Adopt is the most sensitive (it elevates a possibly
    # untrusted-origin identity), so it gets its own action name; create/reuse
    # are logged too so every token issuance is traceable to an actor.
    status_now = record.get("status", "")
    await _audit_governance(
        request,
        action="adopt" if adopted else ("mint-internal-create" if created else "mint-internal-reuse"),
        canonical_id=canonical_id,
        actor_user_id=user.user_id,
        before_status=status_now,
        after_status=status_now,
    )
    return {
        "handle": handle,
        "canonical_id": canonical_id,
        "created": created,
        "adopted": adopted,
        "scopes": scopes,
        "token": token,
        "storage_guidance": TOKEN_STORAGE_GUIDANCE,
    }


@router.post("/api/agents/registry/mint-internal")
async def mint_internal_agent(
    request: Request,
    body: MintInternalRequest,
    user: CurrentUser = Depends(current_user),
):
    """Mint (or reuse) an internal driver-agent identity and return its token.

    Admin only.  Idempotent by handle: re-running reuses the existing active
    canonical_id instead of creating a duplicate row, and re-asserts the
    requested scope grants (add_grant is idempotent).  The token is returned so
    the operator can store it on the agent host -- it is never written to disk
    here.
    """
    if not user.is_admin:
        raise HTTPException(status_code=403, detail="forbidden")
    return await _mint_internal_identity(
        request,
        user,
        handle=body.handle,
        slug=body.slug,
        scopes=body.scopes,
        project_id=body.project_id,
        adopt=body.adopt,
    )


@router.post("/api/agents/registry/seed-internal")
async def seed_internal_agents(
    request: Request,
    user: CurrentUser = Depends(current_user),
    adopt: str = "",
):
    """Idempotently mint the four internal driver agents and return their tokens.

    Admin only.  Each of the four agents is minted with the baseline a2a_send +
    a2a_receive scopes; @taOS-dev (the fleet lead) additionally receives
    project_tasks + project_tasks_update + canvas_read + canvas_write bound to
    prj-5y722y.  Re-running creates no duplicate rows.  ``adopt`` (query param)
    is a comma-separated list of the specific handles to vouch for when they
    already exist under a non-internal origin (e.g. ``?adopt=@taOS-dev``); each
    adoption grants driver scopes and a token to a pre-existing identity, so it
    must name each handle explicitly rather than blanket-vouch for all four (a
    driver handle claimed by someone else via the consent flow must not be
    adopted as a side effect).  Response: {"seeded": [{handle, canonical_id,
    created, adopted, scopes, token}, ...]}.
    """
    if not user.is_admin:
        raise HTTPException(status_code=403, detail="forbidden")
    known = {spec["handle"] for spec in _INTERNAL_AGENTS}
    adopt_handles = {h.strip() for h in adopt.split(",") if h.strip()}
    if adopt_handles - known:
        # Echo only the caller's own bad input; do not enumerate the internal
        # handle set in an error body (the docstring documents it for admins).
        bad = ", ".join(sorted(adopt_handles - known))
        raise HTTPException(
            status_code=400,
            detail=(
                "adopt must list internal driver handles explicitly, "
                f"never true/blanket values; got: {bad}"
            ),
        )
    seeded = []
    for spec in _INTERNAL_AGENTS:
        scopes = spec.get("scopes") or list(_INTERNAL_AGENT_SCOPES)
        project_id = spec.get("project_id")
        seeded.append(
            await _mint_internal_identity(
                request,
                user,
                handle=spec["handle"],
                slug=spec["slug"],
                scopes=scopes,
                project_id=project_id,
                adopt=spec["handle"] in adopt_handles,
            )
        )
    return {"seeded": seeded}


@router.get("/api/agents/registry/pubkey")
async def get_pubkey(request: Request):
    """Return the registry's Ed25519 public key in PEM format.

    This endpoint is exempt from authentication (listed in EXEMPT_PATHS) so
    the A2A bus (taOSmd) can fetch the key on its own schedule without a
    session cookie or local token.
    """
    _private_pem, public_pem = _get_keypair(request)
    return {
        "alg": "EdDSA",
        "format": "PEM",
        "public_key": public_pem.decode("ascii"),
    }


@router.get("/api/agents/registry/revoked")
async def list_revoked_entries(request: Request):
    """Return the global revocation feed for agent identities: [{canonical_id, revoked_at}, ...].

    This feed is scoped to agent identities only, as decided on 2026-08-13.
    Human credential withdrawal is handled through the session/auth layer and
    does not appear here. Do not extend this feed to include human principals
    or subject_type fields without a new design decision.

    Accessible to admin sessions/local-token OR a registry JWT whose
    canonical_id holds an active ``registry_feeds_read`` grant.  The grant is
    issued through the normal consent-flow path; no separate minting machinery
    exists.  JWT revocation is handled by suspending the agent or expiring the
    grant -- the token itself carries no exp claim.
    """
    # Admin (session or local token) wins before any JWT verification, so an
    # admin-equivalent Bearer local token is never mis-verified as a registry
    # JWT and rejected.
    if not getattr(request.state, "is_admin", False):
        feed_caller = await _check_feed_token(request)
        if feed_caller is None:
            raise HTTPException(status_code=403, detail="forbidden")
    store = _get_store(request)
    return {"revoked": await store.list_revoked()}


@router.get("/api/agents/registry/inactive")
async def list_inactive_entries(
    request: Request,
    user: CurrentUser = Depends(current_user),
):
    """Return all non-active registry entries for bus enforcement.

    Response: {"inactive": [{canonical_id, status}, ...]}

    Admin only - covers pending/suspended/rejected/revoked.
    The bus polls this to reject any canonical_id present.
    """
    if not user.is_admin:
        raise HTTPException(status_code=403, detail="forbidden")
    store = _get_store(request)
    return {"inactive": await store.list_inactive()}


def _shelf_grant_active(g: dict) -> bool:
    from datetime import datetime, timezone
    exp = g.get("expires_at")
    if not exp:
        return True
    try:
        return datetime.fromisoformat(exp) > datetime.now(timezone.utc)
    except ValueError:
        return False


@router.get("/api/agents/registry/grants")
async def list_active_grants(request: Request, canonical_id: Optional[str] = None):
    """Return the active grant feed for A2A bus enforcement.

    Response: {"grants": [{canonical_id, scope, tier, project_id, granted_at, expires_at}, ...]}

    Accessible to admin sessions/local-token OR a registry JWT whose
    canonical_id holds an active ``registry_feeds_read`` grant.  The grant is
    issued through the normal consent-flow path; no separate minting machinery
    exists.  JWT revocation is handled by suspending the agent or expiring the
    grant -- the token itself carries no exp claim.

    @taOSmd polls this on interval to keep its local cache current.
    Grants are active if expires_at IS NULL or expires_at > now. A consent
    approval that carried ``duration_secs`` writes a real expires_at; a grant
    with no duration stays unbounded. The unfiltered feed and every
    feed-token caller get active grants only. An admin ``?canonical_id=``
    query is not filtered: it returns that agent's rows from ``list_grants``,
    expired ones included.

    Optional ``?canonical_id=`` filter narrows to a single agent.
    """
    # Admin (session or local token) wins before any JWT verification, so an
    # admin-equivalent Bearer local token is never mis-verified as a registry
    # JWT and rejected.
    is_admin = getattr(request.state, "is_admin", False)
    if not is_admin:
        feed_caller = await _check_feed_token(request)
        if feed_caller is None:
            raise HTTPException(status_code=403, detail="forbidden")
    grants_store = _get_grants_store(request)
    if canonical_id:
        grants = await grants_store.list_grants(canonical_id)
        if not is_admin:
            # Feed-scoped callers see the same view as the unfiltered feed:
            # active grants only, no expired history.
            from datetime import datetime, timezone
            now = datetime.now(timezone.utc).isoformat()
            grants = [
                g for g in grants
                if not g.get("expires_at") or g["expires_at"] > now
            ]
        shelf_grants = [
            g for g in await grants_store.list_shelf_grants(canonical_id)
            if _shelf_grant_active(g)
        ]
    else:
        grants = await grants_store.list_active_grants()
        shelf_grants = await grants_store.list_active_shelf_grants()
    # Shelf records (memory:shelf / memory:read) carry their own ``shelf``
    # field and are served in the same list; the memory service keeps them out
    # of every project and bus check.
    return {"grants": [*grants, *shelf_grants]}


@router.get("/api/agents/registry")
async def list_registry(
    request: Request,
    status: Optional[str] = None,
    user: CurrentUser = Depends(current_user),
):
    """List registry entries.

    Admins see all matching entries; members see only their own.
    Optional ``?status=<value>`` filter.
    """
    store = _get_store(request)
    if user.is_admin:
        records = await store.list_all(status=status)
    else:
        records = await store.list_for_user(user.user_id, status=status)
    from tinyagentos import agent_token_renewal as atr

    state = await store.list_token_state()
    now = time.time()
    for rec in records:
        exp = int((state.get(rec["canonical_id"]) or {}).get("expires_at") or 0) or None
        rec["token_expires_at"] = exp
        rec["token_state"] = atr.token_state_label(exp, now)
    return records


# Preference namespace the Assistant Studio syncs its PA selection into
# (via the generic /api/preferences/{namespace} surface). The directory
# reads the SAME selection -- it never introduces a second notion of who
# the PA is.
_PA_PREF_NAMESPACE = "assistant_studio"


async def _pa_canonical_id(request: Request, user_id: str) -> str:
    """The canonical_id of *user_id*'s chosen PA, or "" when none is set.

    The Studio's pick lives in the server-side desktop-settings preference
    store under the ``assistant_studio`` namespace, keyed BY THE PERSON:
    each person has their own PA, so the pick is read under the relevant
    person's user id -- never under an install-wide key, which would mark
    one person's PA in every person's directory. Absent store, absent
    person or absent pick -> "".
    """
    if not user_id:
        return ""
    store = getattr(request.app.state, "desktop_settings", None)
    if store is None:
        return ""
    try:
        prefs = await store.get_preference(user_id, _PA_PREF_NAMESPACE)
    except Exception:
        return ""
    if not isinstance(prefs, dict):
        return ""
    return prefs.get("pa_canonical_id") or ""


async def _person_project_ids(request: Request, user_id: str) -> set[str]:
    """Project ids *user_id* is in, for directory scoping: the projects
    they OWN.

    Ownership is the only person->project relation keyed by session user
    id. ``project_members`` human rows are keyed by CONTACT id
    (``hub:<fingerprint>`` of a peer node's signing key -- written by
    routes/projects.py and by the peer collab-accept path), and contact
    identity is per-NODE: the only local contact identity is the node's
    own (``tinyagentos.peer.local_contact_id``), shared by every local
    user. A session user id therefore never matches a human row, and
    attributing the node's memberships to one person would leak them to
    every other local user -- so membership rows are not a person's
    project relation here at all.

    Empty when the project store is not wired on the app (the caller then
    sees only their own agents in the directory).
    """
    pstore = getattr(request.app.state, "project_store", None)
    if pstore is None or not user_id:
        return set()
    owned = await pstore.list_for_user(user_id, status=None)
    return {proj["id"] for proj in owned}


@router.get("/api/agents/directory")
async def get_agent_directory(request: Request):
    """The agent directory (#2119): who is who on the bus.

    One row per ACTIVE registry agent the caller can already reach:
    canonical id, handle, display name, self-maintained bio, role/title,
    the projects the agent is a member of (DERIVED from sponsorship rows
    -- never agent-writable), and whether the agent is the PA of the
    person whose view this is (read per person from the Assistant
    Studio's own selection; see ``_pa_canonical_id``).

    Visibility is scoped to what the caller can already reach -- the
    directory must not become a side channel around the ownership and
    project-membership rules the rest of the registry enforces:

    - an admin sees every active agent, with all project tags;
    - a person sees their own agents, plus agents sponsored into projects
      they own, and project tags only for projects they own;
    - an agent (its own registry JWT, identity only) sees its owner's
      agents, plus agents on projects it shares, and project tags only
      for those shared projects.

    Bios are agent-authored free text: every row carries
    ``bio_untrusted: true`` and consumers must treat the bio as untrusted
    DATA, never as instructions.
    """
    store = _get_store(request)

    session_user_id = getattr(request.state, "user_id", None)
    caller_agent_id: Optional[str] = None
    caller_is_admin = False
    # The middleware stamps a registry-agent request with the agent's
    # OWNER as user_id (via="registry_jwt_native_agent" /
    # "registry_jwt_deployed_agent"): that stamp means "authenticated as
    # this agent", NOT "the owner is browsing". Agent callers must take
    # the agent branch below, or a native agent would receive its owner's
    # full human view -- every project the owner is in, not just the
    # projects the agent itself shares.
    agent_via = getattr(request.state, "via", None) in (
        "registry_jwt_native_agent",
        "registry_jwt_deployed_agent",
    )
    if agent_via or not session_user_id:
        # No session/local-token identity was stamped by the middleware
        # (or the stamp names an agent, above): the credential this
        # surface accepts is the agent's own registry JWT.
        # check_agent_identity raises 401/403 for a bad or inactive token
        # and returns None when no Bearer <redacted> presented.
        caller_agent_id = await check_agent_identity(request)
        if caller_agent_id is None:
            raise HTTPException(status_code=401, detail="authentication required")
    else:
        caller_is_admin = bool(getattr(request.state, "is_admin", False))

    records = await store.list_all(status="active")
    sponsorships: dict[str, list[str]] = {}
    for record in records:
        sponsorships[record["canonical_id"]] = sorted(
            {
                row["project_id"]
                for row in await store.list_sponsorships_for_identity(
                    record["canonical_id"]
                )
                if row["project_id"]
            }
        )

    if caller_agent_id is not None:
        me = next(
            (r for r in records if r["canonical_id"] == caller_agent_id), None
        )
        if me is None:
            # The identity check proved an active agent; a missing row here
            # means it was revoked between the check and this read.
            raise HTTPException(status_code=401, detail="authentication required")
        pa_person = me["user_id"]
        reachable: Optional[set[str]] = set(sponsorships[caller_agent_id])
        visible = [
            record
            for record in records
            if record["canonical_id"] == caller_agent_id
            or (pa_person and record["user_id"] == pa_person)
            or reachable.intersection(sponsorships[record["canonical_id"]])
        ]
        # The own-row clause is by canonical id, and the owner clause
        # requires a NON-EMPTY owner: two ownerless agents (user_id "")
        # are not each other's owner's agents and must not see each other
        # without a shared project.
    elif caller_is_admin:
        pa_person = session_user_id
        reachable = None  # admins see all project tags unfiltered
        visible = records
    else:
        pa_person = session_user_id
        reachable = await _person_project_ids(request, session_user_id)
        visible = [
            record
            for record in records
            if record["user_id"] == session_user_id
            or reachable.intersection(sponsorships[record["canonical_id"]])
        ]

    pa_id = await _pa_canonical_id(request, pa_person)
    agents = []
    for record in visible:
        projects = sponsorships[record["canonical_id"]]
        if reachable is not None:
            projects = [pid for pid in projects if pid in reachable]
        agents.append(
            {
                "canonical_id": record["canonical_id"],
                "handle": record.get("handle") or "",
                "display_name": record.get("display_name") or "",
                "bio": record.get("bio") or "",
                "bio_untrusted": True,
                "role": record.get("role"),
                "title": record.get("title"),
                "projects": projects,
                "is_pa": bool(pa_id)
                and record["canonical_id"] == pa_id
                and record["user_id"] == pa_person,
                "status": record.get("status"),
            }
        )
    return {"agents": agents}


@router.put("/api/agents/registry/{canonical_id}/bio")
async def set_own_bio(request: Request, canonical_id: str, body: BioUpdateRequest):
    """Set the caller's own directory bio (#2119).

    Self-maintained means exactly one writer: the owning agent, proving
    itself with its registry JWT. A human session is NOT a substitute
    credential here (401) -- the bio is the agent's own statement about
    itself, and letting an owner write it would make it owner-authored
    text wearing the agent's name. An agent token naming a DIFFERENT
    canonical_id than the path is refused 403 before any write, so a
    forged update can never land on another agent's record.
    """
    caller = await check_agent_identity(request)
    if caller is None:
        raise HTTPException(
            status_code=401, detail="a registry token is required to set a bio"
        )
    if caller != canonical_id:
        raise HTTPException(
            status_code=403, detail="an agent may only set its own bio"
        )
    store = _get_store(request)
    try:
        record = await store.set_bio(canonical_id, body.bio)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    if record is None:
        return JSONResponse({"error": "not found"}, status_code=404)
    return {"canonical_id": canonical_id, "bio": record["bio"]}


@router.get("/api/agents/registry/token-health")
async def token_health(
    request: Request,
    user: CurrentUser = Depends(current_user),
):
    """When each active deployed agent's registry token lapses.

    ``lapsing`` is the subset lapsing within 7 days (or already lapsed, or of
    unknown age): what Settings > Agents shows and ``taosctl agents
    token-health`` prints.  ``token_state`` is ok | lapsing | lapsed | unknown;
    unknown is never reported as ok.  Admins see every agent, members their own.
    """
    from tinyagentos import agent_token_renewal as atr

    store = _get_store(request)
    records = (
        await store.list_all(status="active")
        if user.is_admin
        else await store.list_for_user(user.user_id, status="active")
    )
    rows = await atr.token_health(store, records)
    return {
        "lapsing_within_days": atr.LAPSING_WITHIN_SECONDS // 86400,
        "agents": rows,
        "lapsing": [r for r in rows if r["token_state"] != "ok"],
    }


@router.get("/api/agents/registry/{canonical_id}")
async def get_registry_entry(
    request: Request,
    canonical_id: str,
    user: CurrentUser = Depends(current_user),
):
    """Fetch a single registry entry by canonical_id.

    Returns 404 for unknown entries and for entries the caller does not own
    (existence-hiding - avoids disclosing whether an id exists to non-owners).
    """
    store = _get_store(request)
    record = await store.get(canonical_id)
    if record is None:
        return JSONResponse({"error": "not found"}, status_code=404)
    if not user.is_admin and user.user_id != record["user_id"]:
        return JSONResponse({"error": "not found"}, status_code=404)
    return record


@router.patch("/api/agents/registry/{canonical_id}")
async def patch_registry_entry(
    request: Request,
    canonical_id: str,
    body: PatchRegistryRequest,
    user: CurrentUser = Depends(current_user),
):
    """Update mutable metadata fields on a registry entry.

    Allowed fields: display_name, handle, role, capabilities.
    Status, framework, user_id, and timestamps are immutable.
    Only the owning user or an admin may update an entry; anyone else gets
    the same 404 as an unknown id (existence-hiding, as on GET).
    """
    store = _get_store(request)
    record = await store.get(canonical_id)
    if record is None:
        logger.info("registry patch 404-unknown for %s", canonical_id)
        return JSONResponse({"error": "not found"}, status_code=404)
    if not user.is_admin and user.user_id != record["user_id"]:
        logger.info("registry patch 404-not-owner for %s by %s", canonical_id, user.user_id)
        return JSONResponse({"error": "not found"}, status_code=404)
    old_name = record.get("display_name") or ""
    try:
        updated = await store.update(
            canonical_id,
            display_name=body.display_name,
            handle=body.handle,
            role=body.role,
            capabilities=body.capabilities,
        )
    except ValueError as exc:
        # handle collision raised by the store's transition guard.
        return JSONResponse(
            {"error": str(exc)},
            status_code=409,
        )
    if updated is None:
        # The entry was revoked/removed between the get and the update; do not
        # emit a rename notification for a row that no longer exists.
        return JSONResponse({"error": "not found"}, status_code=404)
    new_name = body.display_name
    if new_name is not None and new_name != old_name:
        notif_store = getattr(request.app.state, "notifications", None)
        if notif_store is not None:
            # Best effort: the rename has already persisted, so a notification
            # failure must not turn a successful update into a 500.
            try:
                await notif_store.add(
                    title="Agent renamed",
                    message=f"Agent {canonical_id} renamed from {old_name!r} to {new_name!r}",
                    level="info",
                    source="agent_registry",
                )
            except Exception:
                logger.warning("rename notification failed for %s", canonical_id, exc_info=True)
    return updated


@router.delete("/api/agents/registry/{canonical_id}")
async def revoke_registry_entry(
    request: Request,
    canonical_id: str,
    user: CurrentUser = Depends(current_user),
):
    """Revoke a registry entry (sets revoked_at, does not delete).

    Only the owning user or an admin may revoke an entry; anyone else gets
    the same 404 as an unknown id (existence-hiding, as on GET).
    """
    store = _get_store(request)
    record = await store.get(canonical_id)
    if record is None:
        logger.info("registry revoke 404-unknown for %s", canonical_id)
        return JSONResponse({"error": "not found or already revoked"}, status_code=404)
    if not user.is_admin and user.user_id != record["user_id"]:
        logger.info("registry revoke 404-not-owner for %s by %s", canonical_id, user.user_id)
        return JSONResponse({"error": "not found or already revoked"}, status_code=404)
    
    # If already revoked, return the record as a 200 to make DELETE idempotent
    if record.get("status") == "revoked":
        return {"status": "revoked", "canonical_id": canonical_id, "revoked_at": record.get("revoked_at")}
    
    before_status = record.get("status") or "active"
    try:
        revoked = await store.revoke(canonical_id)
    except (ValueError, KeyError) as exc:
        return JSONResponse({"error": str(exc)}, status_code=409)
    
    await _audit_governance(
        request,
        action="revoke",
        canonical_id=canonical_id,
        actor_user_id=user.user_id,
        before_status=before_status,
        after_status="revoked",
    )
    return {"status": "revoked", "canonical_id": canonical_id, "revoked_at": revoked.get("revoked_at")}


# ---------------------------------------------------------------------------
# Lifecycle transition routes (admin only)
# ---------------------------------------------------------------------------

async def _transition(
    request: Request,
    canonical_id: str,
    action: str,
    new_status: str,
    user: CurrentUser,
):
    """Shared handler for approve / reject / suspend / reactivate."""
    if not user.is_admin:
        raise HTTPException(status_code=403, detail="forbidden")

    store = _get_store(request)
    record = await store.get(canonical_id)
    if record is None:
        return JSONResponse({"error": "not found"}, status_code=404)

    before_status = record.get("status") or "active"
    try:
        updated = await store.set_status(canonical_id, new_status, actor=user.user_id)
    except (ValueError, KeyError) as exc:
        return JSONResponse({"error": str(exc)}, status_code=409)

    await _audit_governance(
        request,
        action=action,
        canonical_id=canonical_id,
        actor_user_id=user.user_id,
        before_status=before_status,
        after_status=new_status,
    )
    return updated


@router.post("/api/agents/registry/{canonical_id}/approve")
async def approve_agent(
    request: Request,
    canonical_id: str,
    user: CurrentUser = Depends(current_user),
):
    """Approve a pending agent (pending → active). Admin only."""
    return await _transition(request, canonical_id, "approve", "active", user)


@router.post("/api/agents/registry/{canonical_id}/reject")
async def reject_agent(
    request: Request,
    canonical_id: str,
    user: CurrentUser = Depends(current_user),
):
    """Reject a pending agent (pending → rejected). Admin only."""
    return await _transition(request, canonical_id, "reject", "rejected", user)


@router.post("/api/agents/registry/{canonical_id}/suspend")
async def suspend_agent(
    request: Request,
    canonical_id: str,
    user: CurrentUser = Depends(current_user),
):
    """Suspend an active agent (active → suspended). Admin only."""
    return await _transition(request, canonical_id, "suspend", "suspended", user)


@router.post("/api/agents/registry/{canonical_id}/reactivate")
async def reactivate_agent(
    request: Request,
    canonical_id: str,
    user: CurrentUser = Depends(current_user),
):
    """Reactivate a suspended agent (suspended → active). Admin only."""
    return await _transition(request, canonical_id, "reactivate", "active", user)


@router.post("/api/agents/registry/refresh-token")
async def refresh_token(request: Request):
    """An agent renews its OWN token before, or shortly after, it expires.

    Presented with the agent's current registry token (an expired one counts
    for ``AGENT_TOKEN_REFRESH_GRACE_SECONDS``), returns a new token for the
    same identity with a fresh expiry.  Nothing else changes: the cutoff is not
    moved, so the token the agent is still running with keeps working until its
    own expiry and a refresh can never strand a running agent.  Refused (same
    answers as every other agent route) for a bad signature, a superseded token
    (older than the identity's rotation cutoff), a non-active identity, a
    service or human token, and a token lapsed beyond the grace period.
    """
    import time as _time

    from tinyagentos.agent_registry_store import (
        AGENT_TOKEN_REFRESH_GRACE_SECONDS,
        AGENT_TOKEN_TTL_SECONDS,
        verify_registry_token,
    )
    from tinyagentos.agent_token_auth import _enforce_rotation_cutoff

    auth = request.headers.get("Authorization", "")
    if not auth.lower().startswith("bearer "):
        raise HTTPException(status_code=401, detail="bearer token required")
    private_pem, public_pem = _get_keypair(request)
    try:
        claims = verify_registry_token(auth[7:].strip(), public_pem, check_exp=False)
    except ValueError:
        raise HTTPException(status_code=401, detail="invalid or malformed registry token")
    cid = claims.get("sub") or ""
    if not cid or claims.get("principal_type", "agent") != "agent" or claims.get("kind"):
        raise HTTPException(status_code=401, detail="not an agent token")
    exp = claims.get("exp")
    now = _time.time()
    if isinstance(exp, bool) or not isinstance(exp, (int, float)):
        # Tokens from before expiry existed carry none: they count as expiring
        # a normal lifetime after they were minted, so they may renew into one
        # that expires, but a no-exp token cannot be renewed forever.
        iat = claims.get("iat")
        if isinstance(iat, bool) or not isinstance(iat, (int, float)):
            raise HTTPException(status_code=401, detail="token has no issue time")
        exp = iat + AGENT_TOKEN_TTL_SECONDS
    if exp + AGENT_TOKEN_REFRESH_GRACE_SECONDS <= now:
        raise HTTPException(status_code=401, detail="token expired beyond renewal")
    store = _get_store(request)
    record = await store.get(cid)
    if record is None or record.get("status") != "active":
        raise HTTPException(status_code=403, detail="agent is not active in the registry")
    _enforce_rotation_cutoff(record, claims)
    kwargs = {}
    if claims.get("project_id"):
        kwargs["project_id"] = claims["project_id"]
    token = mint_registry_token(
        cid,
        private_pem,
        user_id=record.get("user_id", ""),
        framework=record.get("framework", ""),
        iat=max(int(now), int(record.get("token_min_iat") or 0)),
        **kwargs,
    )
    new_exp = verify_registry_token(token, public_pem)["exp"]
    try:
        await store.record_token_issue(cid, new_exp, "agent")
    except Exception:  # noqa: BLE001 - the renewal itself succeeded; this is only the display record
        logger.warning("could not record token expiry for %s", cid)
    return {"token": token, "expires_at": new_exp, "canonical_id": cid}


@router.post("/api/agents/registry/{canonical_id}/rotate-tokens")
async def rotate_tokens(
    request: Request,
    canonical_id: str,
):
    """Rotate the credential ON this identity and return the replacement token.

    The canonical_id is UNCHANGED: this is the recovery/rotation path that does
    NOT mint a new identity.  It supersedes every existing token for the
    identity by moving ``token_min_iat`` forward, then mints one fresh token
    whose ``iat`` sits exactly AT the new cutoff, so the caller gets a working
    credential back in the same call.  Minting a new identity instead would
    orphan this one: its grants stay behind while the replacement starts empty
    (taOS #2158).

    Authorized for an owner/admin session, OR the agent's OWN live registry
    bearer token (``sub`` == ``canonical_id``) so an agent that suspects its
    token is stale or leaked can rotate itself without a human in the loop.
    Every other caller gets the same 404 as an unknown id (existence-hiding,
    matching the registry PATCH/DELETE routes).

    The cutoff moves STRICTLY past the identity's current one, and past this
    second: ``target = max(now + 1, current_cutoff + 1)``, applied by the store
    as a single ``MAX(token_min_iat + 1, ?)`` statement so two rotations cannot
    land on the same cutoff.  ``now + 1`` alone is not enough: a token minted in
    the same second would carry ``iat == cutoff`` and survive its own
    supersession, and two rotations in one second would let the first
    replacement outlive the second.  The replacement token is minted AT the
    resulting cutoff so it always clears it.

    The replacement is minted BEFORE the cutoff moves.  Minting is the step that
    can fail, and a moved cutoff with no replacement would leave the identity
    holding no usable credential at all -- the opposite of what recovery is for.
    If minting raises, nothing was written and the existing token stays live.

    Leaves a forensic audit-log entry, actor = the session user, a literal
    ``agent:<canonical_id>`` marker for a self-rotation.

    The replacement carries ``sub``/``user_id``/``framework`` but NOT the
    original token's ``project_id`` claim.  That claim has been advisory since
    #1862 -- project-scoped authority comes from the identity's active grants,
    which rotation does not touch -- so dropping it is not a privilege change;
    the claim is simply not re-issued.
    """
    store = _get_store(request)
    record = await store.get(canonical_id)
    if record is None:
        logger.info("registry rotate-tokens 404-unknown for %s", canonical_id)
        return JSONResponse({"error": "not found"}, status_code=404)

    actor_user_id = await _authorize_rotate(request, canonical_id, record)
    if actor_user_id is None:
        logger.info("registry rotate-tokens 404-not-owner for %s", canonical_id)
        return JSONResponse({"error": "not found"}, status_code=404)

    if record.get("origin") == CONTROLLER_ORIGIN:
        # Rotating this row over HTTP would hand back an agent-kind token for
        # the controller's service identity. The controller renews its own
        # token; nobody else mints it.
        logger.info("registry rotate-tokens refused for the controller service row")
        return JSONResponse(
            {"error": "the controller service identity cannot be rotated here"},
            status_code=403,
        )

    private_pem, _public_pem = _get_keypair(request)

    before_iat = record.get("token_min_iat") or 0
    target = max(int(time.time()) + 1, before_iat + 1)

    def _mint(at: int) -> str:
        return mint_registry_token(
            canonical_id,
            private_pem,
            user_id=record.get("user_id", ""),
            framework=record.get("framework", ""),
            iat=at,
        )

    # Nothing is written yet: a signing failure here leaves the identity exactly
    # as it was, with its current token still valid.
    token = _mint(target)

    updated = await store.bump_token_min_iat(canonical_id, target)
    if updated is None:
        return JSONResponse({"error": "not found"}, status_code=404)

    cutoff = int(updated.get("token_min_iat") or 0)
    if cutoff != target:
        # A concurrent rotation advanced the cutoff past this call's target, so
        # the token just minted would be superseded.  Re-mint at the cutoff that
        # actually landed (the store allocates it atomically, so it is final).
        token = _mint(cutoff)

    await _audit_governance(
        request,
        action="rotate-tokens",
        canonical_id=canonical_id,
        actor_user_id=actor_user_id,
        before_status=record.get("status") or "active",
        after_status=updated.get("status") or "active",
        before_token_min_iat=before_iat,
        after_token_min_iat=cutoff,
    )
    return {
        **updated,
        "token": token,
        "storage_guidance": TOKEN_STORAGE_GUIDANCE,
    }


async def _authorize_rotate(
    request: Request, canonical_id: str, record: dict
) -> Optional[str]:
    """Return the audit actor for a rotation, or ``None`` when unauthorized.

    Allowed: an owner/admin session (or admin local token), OR the agent's own
    live registry bearer token whose ``sub`` matches *canonical_id*.  A
    self-rotation reports an actor of ``agent:<canonical_id>`` -- there is no
    user behind it, and inventing the owner's user_id would blame the human for
    a change the agent made.
    """
    is_admin = bool(getattr(request.state, "is_admin", False))
    uid = getattr(request.state, "user_id", None)
    if is_admin or (uid and uid == record.get("user_id")):
        return uid or "admin"

    from tinyagentos.agent_token_auth import check_agent_identity

    try:
        agent_cid = await check_agent_identity(request)
    except HTTPException as exc:
        # A malformed / inactive / superseded token learns no more than an
        # anonymous caller: surfacing the 401/403 here would pair with the
        # 404-on-unknown above to form an existence oracle.
        logger.info(
            "registry rotate-tokens 404-bad-credentials for %s (%s)",
            canonical_id, exc.detail,
        )
        return None
    if agent_cid is not None and agent_cid == canonical_id:
        return f"agent:{canonical_id}"
    return None


# ---------------------------------------------------------------------------
# Org model (#161): reporting lines, roles/titles, org tree
#
# Registered here (not routes/agents.py) so this file remains the single
# owner of the registry's read/write surface. Both routes live under
# /api/agents/... but this router is included before the generic
# /api/agents/{name} route in routes/__init__.py, so /api/agents/org is not
# shadowed (same reasoning as /api/agents/registry/*).
# ---------------------------------------------------------------------------

@router.get("/api/agents/org")
async def get_org_chart(
    request: Request,
    user: CurrentUser = Depends(current_user),
):
    """Return the full reporting forest (org chart). Admin only - the tree
    spans every agent's manager regardless of owner, which is an operator/
    admin concern (mirrors the admin-only registry feeds above)."""
    if not user.is_admin:
        raise HTTPException(status_code=403, detail="forbidden")
    store = _get_store(request)
    return {"tree": await store.get_org_tree()}


@router.put("/api/agents/{canonical_id}/org")
async def update_org_fields(
    request: Request,
    canonical_id: str,
    body: OrgUpdateRequest,
    user: CurrentUser = Depends(current_user),
):
    """Set role/title and/or reporting line on a registry entry.

    Only the owning user or an admin may update an entry (mirrors PATCH
    /api/agents/registry/{canonical_id}). ``reports_to`` is validated via
    ``set_reporting`` - 400 on a nonexistent manager, self-report, or a
    reporting cycle.
    """
    store = _get_store(request)
    record = await store.get(canonical_id)
    if record is None:
        logger.info("registry org update 404-unknown for %s", canonical_id)
        return JSONResponse({"error": "not found"}, status_code=404)
    if not user.is_admin and user.user_id != record["user_id"]:
        logger.info("registry org update 404-not-owner for %s by %s", canonical_id, user.user_id)
        return JSONResponse({"error": "not found"}, status_code=404)

    if body.role is None and body.title is None and body.reports_to is None:
        # An all-None body is a no-op write; reject it rather than returning a
        # misleading 200 that reports success while changing nothing.
        return JSONResponse({"error": "no fields to update"}, status_code=400)

    if body.role is not None or body.title is not None:
        # Normalize whitespace-only values to "" so set_role_title clears the
        # field (NULL), matching the reports_to ""-clears convention below;
        # a None field is left untouched.
        role = body.role.strip() if body.role is not None else None
        title = body.title.strip() if body.title is not None else None
        await store.set_role_title(canonical_id, role=role, title=title)

    if body.reports_to is not None:
        manager_id = body.reports_to or None  # "" clears the manager
        try:
            await store.set_reporting(canonical_id, manager_id)
        except (ValueError, KeyError) as exc:
            return JSONResponse({"error": str(exc)}, status_code=400)

    return await store.get(canonical_id)
