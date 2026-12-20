from __future__ import annotations

"""Shared registry-JWT scope check for agent-authenticated routes.

A registered agent authenticates to taOS with its OWN Ed25519 registry JWT
(minted by ``mint_registry_token`` / verified by ``verify_registry_token``),
never the owner password.  ``check_agent_scope`` is the single verify path used
by every route that accepts an agent token:

  - routes/agent_registry.py  -> required_scope "registry_feeds_read"
  - routes/a2a_bus.py         -> required_scope "a2a_receive"

Semantics (fail closed):
  - No Authorization Bearer header -> return None (the caller decides what to do,
    typically reject; the admin session/local-token path is handled before this).
  - Bearer present but malformed / bad signature / missing sub -> 401.
  - Valid signature but the agent is not active in the registry, the sub is
    unknown, or the required scope grant is missing/expired -> 403.

The registry JWT itself carries no exp claim; per-identity token rotation is
achieved by bumping ``token_min_iat`` on the registry record — any token whose
``iat`` is strictly less than the cutoff is rejected as superseded.  Per-agent
revocation (suspending the agent or expiring the grant) remains available.
"""

from datetime import datetime, timezone
from typing import Optional

from fastapi import HTTPException, Request

from tinyagentos.agent_registry_store import CONTROLLER_ORIGIN, verify_registry_token
from tinyagentos.human_assertion import configured_bus_id, user_id_from_claims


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


def _grant_unexpired(expires_at, now: datetime) -> bool:
    """True if a grant's expiry is in the future (or it never expires).

    Parses ``expires_at`` to a datetime instead of comparing ISO strings
    lexicographically: a string compare is only correct when every stored value
    uses the exact same UTC offset + precision, and silently mis-ranks a naive
    or differently-formatted timestamp -- which could read an expired grant as
    live (access after revocation). Fail closed: an unparseable value is treated
    as expired. A naive timestamp is assumed UTC.
    """
    if expires_at is None:
        return True
    try:
        exp = datetime.fromisoformat(str(expires_at))
    except (ValueError, TypeError):
        return False
    if exp.tzinfo is None:
        exp = exp.replace(tzinfo=timezone.utc)
    return exp > now


async def active_project_grants(
    registry,
    grants_store,
    canonical_id: str,
    scope: str,
    now: datetime | None = None,
) -> set[str]:
    """Return the set of project_ids for which *canonical_id* holds an active
    grant of *scope*.

    This predicate is usable outside an HTTP request (no Request, no fastapi
    exceptions). It returns an empty set for a missing or non-active registry
    record. The same ``_grant_unexpired`` logic and fail-closed parsing are used
    as the HTTP-layer checks.

    Args:
        registry: An object with an async ``get(canonical_id) -> dict | None``
            method (e.g. AgentRegistryStore).
        grants_store: An object with an async ``list_grants(canonical_id) ->
            list[dict]`` method (e.g. AgentGrantsStore).
        canonical_id: The agent's canonical registry id.
        scope: The grant scope to filter on (e.g. "project_tasks").
        now: Optional reference time for expiry checks. Defaults to
            ``datetime.now(timezone.utc)``.

    Returns:
        Set of project_id strings for active, unexpired grants of the given
        scope. Empty if the agent is not active, has no grants, or all matching
        grants are expired/unparseable.
    """
    by_project = await _active_project_grants_by_project(
        registry, grants_store, canonical_id, scope, now
    )
    return set(by_project.keys())


async def _active_project_grants_by_project(
    registry,
    grants_store,
    canonical_id: str,
    scope: str | tuple[str, ...],
    now: datetime | None = None,
) -> dict[str, dict]:
    """Internal helper returning active grants keyed by project_id.

    ``scope`` may be a tuple: a grant of ANY of them counts.

    Same logic as ``active_project_grants`` but preserves the full grant dict
    for each project. Used by ``check_agent_project_grants`` to avoid
    re-fetching grants.
    """
    record = await registry.get(canonical_id)
    if record is None or record.get("status") != "active":
        return {}

    if now is None:
        now = datetime.now(timezone.utc)

    wanted = (scope,) if isinstance(scope, str) else scope
    grants = await grants_store.list_grants(canonical_id)
    by_project: dict[str, dict] = {}
    for g in grants:
        if g.get("scope") not in wanted:
            continue
        pid = g.get("project_id")
        if not pid:
            continue
        if not _grant_unexpired(g.get("expires_at"), now):
            continue
        by_project[pid] = g
    return by_project


def _enforce_rotation_cutoff(record: dict, payload: dict) -> None:
    """Reject a token issued before the identity's ``token_min_iat`` cutoff.

    Shared by ``_verify_agent_scope``, ``check_agent_identity``, and
    ``check_agent_project_grants`` (previously copy-pasted into all three,
    which let the cutoff semantics silently drift between call sites).

    Both ``token_min_iat`` (absent until an identity has ever been rotated)
    and ``iat`` default to 0 when missing -- NOT rejected outright. This is a
    deliberate safe-by-default choice: an identity that was never rotated has
    ``token_min_iat`` unset, and a token missing ``iat`` is treated as
    infinitely old rather than exempt, so it is accepted only until the first
    rotation and superseded by any cutoff set thereafter.  ``mint_registry_token``
    always sets ``iat``; a missing claim only occurs on a hand-crafted token.

    Raises:
      401 -- ``iat`` is strictly before ``token_min_iat`` (superseded by rotation).
    """
    token_min_iat = record.get("token_min_iat") or 0
    token_iat = payload.get("iat") or 0
    if token_iat < token_min_iat:
        raise HTTPException(status_code=401, detail="token superseded")


# Principal kinds.  "agent" (or a legacy token with no claim, which has always
# been treated as an agent), "human" and "service" are distinct: no kind is
# accepted where another is required.
SERVICE_TOKEN_REFUSED_DETAIL = "service token not accepted here"


def _refuse_service_token() -> None:
    """The controller's service token is for the memory service, not for any
    taOS route that expects an agent or a person.  Refuse it plainly."""
    raise HTTPException(status_code=401, detail=SERVICE_TOKEN_REFUSED_DETAIL)


def _enforce_row_kind(record: dict) -> None:
    """A controller-origin row is a service row: a token of any OTHER kind that
    names it (an agent token minted for it by a rotation, say) must not pass
    as an agent.  Call only on tokens already known not to be service tokens."""
    if record.get("origin") == CONTROLLER_ORIGIN:
        raise HTTPException(status_code=403, detail="agent is not active in the registry")


def _get_keypair(request: Request) -> tuple[bytes, bytes]:
    kp = getattr(request.app.state, "agent_registry_keypair", None)
    if kp is None:
        raise RuntimeError("agent_registry_keypair not on app.state")
    return kp


# Detail string for a token whose project_id claim does not match the requested
# project.  Shared with the project task routes so they can recognise this exact
# rejection and collapse it into an existence-hiding 404 (a token bound to
# another project must be indistinguishable from a non-owner session).
PROJECT_SCOPE_MISMATCH_DETAIL = "token not scoped to this project"


async def _verify_agent_scope(
    request: Request, required_scope: str
) -> Optional[tuple[str, dict]]:
    """Shared verifier for the agent-token checks.

    Return ``(canonical_id, payload)`` for a valid Bearer registry JWT that holds
    an active *required_scope* grant, or ``None`` when no Authorization header is
    present.  Raises the same 401/403 documented on ``check_agent_scope``.
    """
    auth_header = request.headers.get("Authorization", "")
    if not auth_header.lower().startswith("bearer "):
        return None

    raw_token = auth_header[7:].strip()

    # Verify the EdDSA signature using the registry public key.
    _private_pem, public_pem = _get_keypair(request)
    try:
        payload = verify_registry_token(raw_token, public_pem)
    except ValueError:
        raise HTTPException(status_code=401, detail="invalid or malformed registry token")

    canonical_id: str = payload.get("sub", "")
    if not canonical_id:
        raise HTTPException(status_code=401, detail="token missing sub claim")

    principal_type = payload.get("principal_type", "")
    if principal_type == "human":
        return None
    if principal_type == "service":
        _refuse_service_token()

    # Agent must be active in the registry.
    registry = _get_store(request)
    record = await registry.get(canonical_id)
    if record is None or record.get("status") != "active":
        raise HTTPException(status_code=403, detail="agent is not active in the registry")
    _enforce_row_kind(record)

    # Reject tokens issued before the identity's token_min_iat cutoff (rotation).
    _enforce_rotation_cutoff(record, payload)

    # Must hold an active grant for the required scope.
    grants_store = _get_grants_store(request)
    grants = await grants_store.list_grants(canonical_id)

    now = datetime.now(timezone.utc)
    has_scope = any(
        g["scope"] == required_scope and _grant_unexpired(g.get("expires_at"), now)
        for g in grants
    )
    if not has_scope:
        raise HTTPException(
            status_code=403,
            detail=f"token does not hold an active {required_scope!r} grant",
        )

    # For decisions_write, the route-level guard (check_agent_scope_for_project)
    # verifies the agent's GRANT project_id matches the decision's project_id.
    # The token's own project_id claim is advisory only and is not checked
    # (taOS #1862) -- see check_agent_scope_for_project below.
    return canonical_id, payload


async def check_agent_scope(request: Request, required_scope: str) -> Optional[str]:
    """Return the canonical_id from a valid Bearer registry JWT that holds an
    active *required_scope* grant, or raise an HTTPException.

    Returns None when no Authorization header is present (the caller falls
    through to its own admin/session handling), or when a valid human-principal
    token is presented (``principal_type == "human"`` short-circuits here so a
    human token never reaches the agent-registry check). A service-principal
    token (``principal_type == "service"``) is refused with 401: it is never
    accepted as an agent, and an agent-kind token naming the controller's
    service row is refused with 403.

    Raises:
      401 -- Authorization header present but the token is malformed, has a bad
            signature, is missing the sub claim, or is a service token.
      403 -- Token is valid but the agent is not active in the registry, the
            sub is unknown, or the grant is missing/expired.
    """
    result = await _verify_agent_scope(request, required_scope)
    if result is None:
        return None
    canonical_id, _payload = result
    return canonical_id


async def registry_agent_caller(request: Request, required_scope: str) -> Optional[str]:
    """Resolve a session-or-agent caller the way ``_authorize_task_actor``
    (routes/projects.py) does, for routes that are NOT project-bound.

    Resolution order:
      1. An authenticated session (or local token) already set
         ``request.state.user_id`` -> return None; the caller takes its
         existing human path unchanged.
      2. No Bearer, or a device bearer (``taosdev_`` prefix) -> return None;
         the caller's own session/device handling decides.
      3. Any other Bearer is treated as a registry JWT and verified exactly as
         ``check_agent_scope`` (401 bad token, 403 inactive agent or missing
         *required_scope* grant).  Returns the agent's canonical_id.

    A human-principal registry token returns None (as ``check_agent_scope``
    does) and so falls through to the caller's human path, which 401s it. A
    service-principal token is not accepted as an agent either: it is refused
    with 401.
    """
    if getattr(request.state, "user_id", None):
        return None
    auth_header = request.headers.get("Authorization", "")
    if not auth_header.lower().startswith("bearer "):
        return None
    from tinyagentos.device_store import DEVICE_TOKEN_PREFIX

    if auth_header[7:].strip().startswith(DEVICE_TOKEN_PREFIX):
        return None
    return await check_agent_scope(request, required_scope)


async def check_human_identity(request: Request) -> Optional[str]:
    """Return the user_id from a valid Bearer registry JWT for a HUMAN principal.

    Uses the SAME Ed25519 verification chain as agent tokens (``verify_registry_token``)
    but accepts only tokens with ``principal_type == "human"``.  The ``sub`` claim
    is ``human:<user_id>`` (see human_assertion.py); a human cannot post as anyone else because ``from`` is derived
    from the credential, never self-asserted.

    Returns None when no Authorization header is present (the caller falls
    through to its own admin/session handling).

    Raises:
      401 -- Authorization header present but the token is malformed, has a bad
             signature, is missing the sub claim, or carries the wrong principal_type.
      403 -- Token is well-formed but the user_id does not resolve to an existing
             human account.
    """
    auth_header = request.headers.get("Authorization", "")
    if not auth_header.lower().startswith("bearer "):
        return None

    raw_token = auth_header[7:].strip()

    _private_pem, public_pem = _get_keypair(request)
    try:
        payload = verify_registry_token(raw_token, public_pem)
    except ValueError:
        raise HTTPException(status_code=401, detail="invalid or malformed registry token")

    principal_type = payload.get("principal_type", "")
    if principal_type != "human":
        raise HTTPException(status_code=401, detail="not a human-principal token")

    if not payload.get("sub"):
        raise HTTPException(status_code=401, detail="token missing sub claim")
    # Fail closed on the assertion shape: ``human:<uid>`` sub, short integer
    # exp, aud == the configured bus id. Legacy never-expiring assertions are
    # refused here.
    user_id = user_id_from_claims(
        payload, configured_bus_id(getattr(request.app.state, "config", None))
    )
    if not user_id:
        raise HTTPException(status_code=401, detail="invalid human assertion")

    auth = getattr(request.app.state, "auth", None)
    if auth is None:
        raise RuntimeError("auth store not on app.state")
    user = auth.get_user_by_id(user_id)
    if user is None:
        raise HTTPException(status_code=403, detail="human principal not found")

    return user_id


async def check_agent_identity_claims(
    request: Request, *, require_active: bool = True
) -> Optional[tuple[str, int]]:
    """Return (canonical_id, iat) from a valid Bearer registry JWT for an ACTIVE
    agent, without requiring any scope grant.

    This proves only *who* the caller is and *when* the token was issued. The
    caller is responsible for the authorization decision. Used by the auth-request
    create flow to store the token's iat so a later token rotation can be detected
    at approve time.

    ``require_active=False`` still verifies the signature, the registry row and
    the rotation cutoff, but accepts a token for a non-active identity. The
    consent flow needs that: an identity that is pending or suspended may hold a
    token minted while it was active, and the approve route compares its
    canonical_id against the holder's to decide whether the requester owns the
    identity. Proof of *identity* is not proof of *authority*, so the active
    gate belongs to the caller's authorization decision, not to this verifier.

    Returns None when no Authorization header is present (the caller falls
    through to its own admin/session handling).

    Raises:
      401 -- Authorization header present but the token is malformed, has a bad
             signature, is missing the sub claim, or was superseded by a token
             rotation on the identity.
      403 -- Token is valid but the agent is not active in the registry (only
             when ``require_active`` is true), or the identity is unknown.
    """
    auth_header = request.headers.get("Authorization", "")
    if not auth_header.lower().startswith("bearer "):
        return None

    raw_token = auth_header[7:].strip()

    _private_pem, public_pem = _get_keypair(request)
    try:
        payload = verify_registry_token(raw_token, public_pem)
    except ValueError:
        raise HTTPException(status_code=401, detail="invalid or malformed registry token")

    canonical_id: str = payload.get("sub", "")
    if not canonical_id:
        raise HTTPException(status_code=401, detail="token missing sub claim")

    if payload.get("principal_type", "") == "service":
        _refuse_service_token()

    registry = _get_store(request)
    record = await registry.get(canonical_id)
    if record is None or (
        require_active and record.get("status") != "active"
    ):
        raise HTTPException(status_code=403, detail="agent is not active in the registry")
    _enforce_row_kind(record)

    # Reject tokens issued before the identity's token_min_iat cutoff (rotation),
    # exactly as check_agent_scope and check_agent_scope_for_project do.
    _enforce_rotation_cutoff(record, payload)

    iat = payload.get("iat") or 0
    return canonical_id, iat


async def check_agent_identity(request: Request) -> Optional[str]:
    """Return the canonical_id from a valid Bearer registry JWT for an ACTIVE
    agent, without requiring any scope grant.

    This proves only *who* the caller is, not *what* it may do — the caller is
    responsible for the authorization decision (e.g. only allowing an agent to
    act on its OWN canonical_id).  It is used by the scope-request create flow,
    where an already-registered agent asks for MORE scopes: it must not need a
    scope it does not yet hold in order to request one.

    Returns None when no Authorization header is present (the caller falls
    through to its own admin/session handling).

    Raises:
      401 -- Authorization header present but the token is malformed, has a bad
             signature, is missing the sub claim, or was superseded by a token
             rotation on the identity.
      403 -- Token is valid but the agent is not active in the registry.
    """
    result = await check_agent_identity_claims(request)
    if result is None:
        return None
    canonical_id, _iat = result
    return canonical_id


async def check_agent_scope_for_project(
    request: Request, required_scope: str, project_id: str
) -> Optional[str]:
    """Project-scoped sibling of ``check_agent_scope`` (least privilege).

    The token is the identity (project-agnostic); per-project GRANTS are the
    sole authorization.  This function verifies the same EdDSA JWT + active
    scope-grant chain as ``check_agent_scope`` and then authorizes ONLY when
    the agent holds an active grant for *required_scope* bound to *project_id*.

    NOTE (taOS #1862): the hard token-project pin was removed.  The registry
    JWT's ``project_id`` claim (set by ``mint_registry_token``) is now ADVISORY
    ONLY - it is not used to gate access.  An agent holding matching active
    grants can use ONE project-agnostic token to authorize any project it has
    been granted, and is rejected for any project it lacks a grant for.  See
    the grant-gated model in docs/agent-coordination.md.

    Returns None when no Authorization header is present, or when a valid
    human-principal token is presented (``principal_type == "human"``
    short-circuits via ``_verify_agent_scope``).

    Raises:
      401/403 -- exactly as ``check_agent_scope`` (bad token / inactive agent /
                 missing scope grant).
      403 -- token is valid and active but holds no active *required_scope*
                  grant bound to *project_id* (grant-gated, not claim-gated).
    """
    result = await _verify_agent_scope(request, required_scope)
    if result is None:
        return None
    canonical_id, _payload = result
    # Grant-gated authorization: a project is reachable only if the agent holds
    # an active grant for the required scope bound to that project. The token's
    # project_id claim is advisory and is intentionally NOT checked here (taOS #1862).
    grants_store = _get_grants_store(request)
    now = datetime.now(timezone.utc)
    grants = await grants_store.list_grants(canonical_id)
    grant_ok = any(
        g["scope"] == required_scope
        and g.get("project_id") == project_id
        and _grant_unexpired(g.get("expires_at"), now)
        for g in grants
    )
    if not grant_ok:
        raise HTTPException(status_code=403, detail=PROJECT_SCOPE_MISMATCH_DETAIL)
    return canonical_id


async def check_agent_any_scope_for_project(
    request: Request, scopes: tuple[str, ...], project_id: str
) -> Optional[str]:
    """``check_agent_scope_for_project`` where ANY ONE of *scopes* is enough.

    Each scope is checked in full against *project_id*, so a grant of one scope
    on project A never combines with a grant of another on project B. When none
    passes, the project-mismatch refusal wins over "missing scope", so a caller
    that hides other projects behind a 404 keeps doing so.
    """
    refusal: Optional[HTTPException] = None
    for scope in scopes:
        try:
            return await check_agent_scope_for_project(request, scope, project_id)
        except HTTPException as exc:
            if exc.status_code != 403:
                raise
            if refusal is None or exc.detail == PROJECT_SCOPE_MISMATCH_DETAIL:
                refusal = exc
    if refusal is None:
        raise ValueError("scopes must not be empty")
    raise refusal


async def check_agent_project_grants(
    request: Request, required_scope: str | tuple[str, ...]
) -> tuple[Optional[str], dict[str, dict]]:
    """Resolve an agent's project-bound grants with ONE grant-store read.

    This is the cross-project sibling of ``check_agent_scope_for_project``: it
    performs the SAME full identity chain (EdDSA signature, active registry
    record, rotation cutoff) exactly once, then returns every ACTIVE grant of
    ``required_scope`` (any one of them, for a tuple) keyed by ``project_id`` so a caller can authorize many
    projects in O(1) per project instead of re-fetching ``list_grants`` and
    re-verifying the token for each one (the N+1 that a multi-project aggregate
    would otherwise pay).

    Returns ``(canonical_id, {project_id: grant})``, or ``(None, {})`` when no
    Authorization header is present (the caller falls through to its own
    session/admin handling).

    Raises:
      401/403 -- exactly as ``check_agent_scope`` (bad/inactive/superseded token),
                 or 403 when a valid human-principal token is presented.
    """
    auth_header = request.headers.get("Authorization", "")
    if not auth_header.lower().startswith("bearer "):
        return None, {}

    raw_token = auth_header[7:].strip()
    _private_pem, public_pem = _get_keypair(request)
    try:
        payload = verify_registry_token(raw_token, public_pem)
    except ValueError:
        raise HTTPException(status_code=401, detail="invalid or malformed registry token")

    canonical_id: str = payload.get("sub", "")
    if not canonical_id:
        raise HTTPException(status_code=401, detail="token missing sub claim")

    principal_type = payload.get("principal_type", "")
    if principal_type == "human":
        raise HTTPException(
            status_code=403,
            detail="human-principal token cannot enumerate agent project grants",
        )
    if principal_type == "service":
        raise HTTPException(
            status_code=403,
            detail="service token cannot enumerate agent project grants",
        )

    registry = _get_store(request)
    record = await registry.get(canonical_id)
    if record is None or record.get("status") != "active":
        raise HTTPException(status_code=403, detail="agent is not active in the registry")
    _enforce_row_kind(record)

    _enforce_rotation_cutoff(record, payload)

    grants_store = _get_grants_store(request)
    by_project = await _active_project_grants_by_project(
        registry, grants_store, canonical_id, required_scope, now=datetime.now(timezone.utc)
    )
    return canonical_id, by_project
