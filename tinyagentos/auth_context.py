from __future__ import annotations

from dataclasses import dataclass

from fastapi import HTTPException, Request


@dataclass(frozen=True)
class CurrentUser:
    user_id: str
    is_admin: bool


def current_user(request: Request) -> CurrentUser:
    """FastAPI dependency. 401 if no authenticated user on request.state."""
    uid = getattr(request.state, "user_id", None)
    if not uid:
        raise HTTPException(status_code=401, detail="authentication required")
    return CurrentUser(
        user_id=uid,
        is_admin=bool(getattr(request.state, "is_admin", False)),
    )


def require_owner_or_admin(user: CurrentUser, resource_user_id: str) -> None:
    """403 unless the caller owns the resource or is an admin."""
    if user.is_admin or user.user_id == resource_user_id:
        return
    raise HTTPException(status_code=403, detail="forbidden")


def require_admin(request: Request) -> None:
    """FastAPI dependency: 403 unless the caller is an admin or holds the host local token.

    For routers that operate on SYSTEM-GLOBAL state (the secrets keystore, the
    controller process, LLM provider config, MCP integrations): there is no
    owner to scope to, so a plain non-admin member session must never reach
    the handler. ``AuthMiddleware`` (tinyagentos/auth_middleware.py) stamps both
    accepted signals on ``request.state``:

    - ``is_admin`` -- True for an admin session AND for the host local token
      when it maps to the primary user (``taosctl`` and scripts present it). A
      per-agent token (``via == "agent_token"``) is NEVER admin and is refused
      here: agents get explicit per-agent checks on the routes they need;
    - ``via == "local_token"`` -- set for a valid HOST local token even in the
      pre-onboarding edge case where there is no primary user yet, so
      ``is_admin`` is False there. Checking both keeps agent tool-calls
      working in every state the middleware allows without ever accepting a
      bare non-admin user session.

    Single-user installs are unaffected: the sole user created at setup IS the
    admin. Use as ``APIRouter(dependencies=[Depends(require_admin)])`` for a
    router that is admin-only end to end, or ``Depends(require_admin)`` on the
    individual handlers of a router that mixes gated writes with open reads.
    Mirrors ``routes/settings.py::_require_admin_or_local_token`` and
    ``routes/skill_exec.py::_is_admin_or_local_token``.
    """
    if getattr(request.state, "is_admin", False):
        return
    if getattr(request.state, "via", None) == "local_token":
        return
    raise HTTPException(status_code=403, detail="forbidden")


def trusted_forwarded_hosts(request: Request) -> frozenset[str]:
    """Public host names the owner has declared for a front proxy.

    Empty unless configured (``server.trusted_forwarded_hosts`` in
    config.yaml, or ``TAOS_TRUSTED_FORWARDED_HOSTS``, comma separated), so
    ``X-Forwarded-Host`` is never trusted by default.
    """
    import os

    names: list[str] = []
    config = getattr(request.app.state, "config", None)
    server = getattr(config, "server", None) or {}
    configured = server.get("trusted_forwarded_hosts") if isinstance(server, dict) else None
    if isinstance(configured, str):
        names.extend(configured.split(","))
    elif isinstance(configured, (list, tuple)):
        names.extend(str(n) for n in configured)
    names.extend(os.environ.get("TAOS_TRUSTED_FORWARDED_HOSTS", "").split(","))
    return frozenset(n.strip().lower() for n in names if n.strip())


def is_cross_site_post(request: Request) -> bool:
    """True when a browser says this request came from another site.

    Looks at ``Sec-Fetch-Site: cross-site`` and at an ``Origin`` whose host is
    not the host the request was sent to. Requests with neither header (curl,
    scripts, the kiosk) are not judged here.

    ``Origin: null`` is normally refused, but a same-origin form POST carries
    it when the page's referrer policy (or a browser privacy setting) is
    no-referrer. ``Sec-Fetch-Site: same-origin`` is a forbidden header the
    browser sets itself, so it safely distinguishes that case from a
    sandboxed cross-site form (which sends ``cross-site`` or no signal).

    Behind a front proxy that rewrites ``Host``, the browser's Origin names the
    public host, which the proxy passes in ``X-Forwarded-Host``. That header is
    honoured only when its value is one of :func:`trusted_forwarded_hosts`.
    """
    sec_fetch_site = request.headers.get("sec-fetch-site", "").lower()
    if sec_fetch_site == "cross-site":
        return True
    origin = request.headers.get("origin")
    if origin:
        from urllib.parse import urlparse

        if origin == "null":
            return sec_fetch_site != "same-origin"
        origin_host = urlparse(origin).netloc.lower()
        if origin_host == request.headers.get("host", "").lower():
            return False
        forwarded = request.headers.get("x-forwarded-host", "").split(",")[0].strip().lower()
        if forwarded and origin_host == forwarded and forwarded in trusted_forwarded_hosts(request):
            return False
        return True
    return False


def is_agent_token(request: Request) -> bool:
    """True for a per-agent local token (``via == "agent_token"``).

    AuthMiddleware authenticates such a token AS THE AGENT, acting for the
    agent's registry owner, never admin: ``require_admin`` refuses it because
    ``is_admin`` is False and ``via`` is not ``"local_token"``.
    """
    return getattr(request.state, "via", None) == "agent_token"


def is_agent_caller(request: Request) -> bool:
    """True for any credential that is an agent's: its local token or a registry JWT."""
    via = str(getattr(request.state, "via", None) or "")
    return is_agent_token(request) or bool(agent_bound_name(request)) or via.startswith("registry_jwt")


def is_local_token_caller(request: Request) -> bool:
    """True for either local-token credential: the host token or an agent token.

    For the routes that serve agents (memory, broker, photos): they branch on
    ``agent_name`` to fence an agent to its own resources.
    """
    return getattr(request.state, "via", None) in ("local_token", "agent_token")


async def resolve_agent_record(
    request: Request, agent_id: str, *, exact: bool = False, canonical_first: bool = False
) -> dict | None:
    """Return the registry RECORD that *agent_id* resolves to, or ``None``.

    The shared, safe identity resolver the agent-list routes use (the record
    ``resolve_agent_owner`` already computes, returned whole so a caller can read
    the owner ``user_id`` and the canonical id from one lookup).

    *agent_id* may be a configured agent's name, a canonical id
    (``slug-YYYYMMDD-HHMMSS``), a bare slug, or a handle -- the spellings routes
    accept for an agent. ``None`` means the registry cannot attribute the agent
    (unknown id, registry not wired, or not initialised); callers must treat that
    as NOT the caller's, never as free-for-all.

    Identity is compared on UNIQUE keys only. A configured agent is attributed
    through its ``registry_canonical_id`` and nothing else: its name is a slug
    any user can also mint as a registry display name or handle, so resolving the
    name by slug or handle would authorise that user against somebody else's
    agent. A configured agent with no ``registry_canonical_id``, or whose
    identity is not active, is nobody's. A name that is not a configured agent
    resolves by canonical id, then by handle (unique among active rows), then by
    slug only when exactly one active row carries it; an ambiguous slug
    attributes nobody.

    With *exact*, *agent_id* is a canonical id and only the registry row with
    that id counts: no configured name, slug or handle may stand in for it
    (an archive's canonical id can equal another agent's configured name).

    With *canonical_first*, a registry row with the id *agent_id* wins over a
    configured agent of that name; any other spelling resolves as usual. Only
    for routes that act on the returned RECORD. A route that goes on to use
    *agent_id* as the configured name must keep the default: it would check
    the owner of one agent and act on another.
    """
    if not agent_id:
        # get_by_handle("") matches every agent registered without a handle,
        # so an empty id would resolve to whichever of them is oldest.
        return None
    # A configured agent's name is its unique config slug (``helper-2``), while
    # the registry slug comes from the display name (``helper``) and another
    # agent may hold ``helper-2``; the canonical id deploy saved is the owner.
    # An entry without one (imported, created without deploy, or deployed with
    # the registry down) has no registry row of its own, so its name could only
    # match someone else's slug: nobody owns it.
    config = getattr(request.app.state, "config", None)
    configured = False
    if canonical_first and not exact:
        record = await resolve_agent_record(request, agent_id, exact=True)
        if record is not None:
            return record
    for agent in [] if exact else getattr(config, "agents", None) or []:
        if agent.get("name") == agent_id:
            agent_id = agent.get("registry_canonical_id") or ""
            if not agent_id:
                return None
            # Only that row owns it: with the row gone, a slug or handle
            # spelled like the saved id is someone else's.
            exact = True
            configured = True
            break
    registry = getattr(request.app.state, "agent_registry", None)
    if registry is None:
        return None
    try:
        record = await registry.get(agent_id)
        # A suspended or revoked identity keeps its config entry and its
        # secrets; its owner must not keep access through them.
        if configured and record is not None and record.get("status") != "active":
            record = None
        if record is None and not exact:
            record = await registry.get_by_handle(agent_id)
        if record is None and not exact and await registry.count_by_slug(agent_id) == 1:
            record = await registry.get_by_slug(agent_id)
    except RuntimeError:  # store not initialised
        return None
    return record


async def resolve_agent_owner(request: Request, agent_id: str, *, exact: bool = False) -> str | None:
    """Return the ``user_id`` that owns *agent_id* per the agent registry, or ``None``.

    A thin wrapper over :func:`resolve_agent_record`: the safe identity rule
    (a configured agent is attributed through its ``registry_canonical_id`` and
    nothing else) lives there, in one place. ``None`` means the registry cannot
    attribute the agent to anyone; callers must treat that as NOT owned by the
    caller, never as free-for-all.
    """
    record = await resolve_agent_record(request, agent_id, exact=exact)
    if record is None:
        return None
    return record.get("user_id") or None


async def require_agent_owner_or_admin(
    request: Request, user: CurrentUser, agent_id: str, *, exact: bool = False
) -> None:
    """403 unless *user* is an admin or the registry says it owns *agent_id*.

    Fail-closed for non-admins: an agent the registry cannot attribute (unknown
    id, or a config-only agent with no registry row) is nobody's to expose, so
    only an admin may act on it.
    """
    if user.is_admin:
        return
    owner = await resolve_agent_owner(request, agent_id, exact=exact)
    if owner is None:
        raise HTTPException(status_code=403, detail="forbidden")
    require_owner_or_admin(user, owner)


def agent_bound_name(request: Request) -> str | None:
    """The agent a per-agent local token is bound to, or None."""
    return getattr(request.state, "agent_name", None) or None


def is_host_caller(request: Request) -> bool:
    """True for the unbound host local token (no agent binding)."""
    return (
        getattr(request.state, "via", None) == "local_token"
        and not agent_bound_name(request)
    )


def is_legacy_owner(request: Request) -> bool:
    """True for a session on a legacy single-password install.

    Such an install has no user records, so its session carries an empty
    ``user_id`` and ``is_admin`` False; the one person who knows the password is
    the install owner. Only honoured while the store really has no users, so a
    stale empty-id session can never act as an owner once accounts exist.
    """
    if getattr(request.state, "via", None) != "session":
        return False
    if getattr(request.state, "user_id", None) != "":
        return False
    auth = getattr(request.app.state, "auth", None)
    try:
        return auth is not None and auth.is_legacy_single_password() is True
    except Exception:
        return False


def is_human_admin(request: Request) -> bool:
    """True for an admin session or the unbound host token, never an agent token.

    A per-agent local token maps to the admin user, so ``is_admin`` alone cannot
    tell a person from an agent holding its own credential.
    """
    if agent_bound_name(request):
        return False
    return (
        bool(getattr(request.state, "is_admin", False))
        or is_host_caller(request)
        or is_legacy_owner(request)
    )


async def require_agent_access(
    request: Request, agent_id: str | None, *, allow_bound: bool = True, exact: bool = False
) -> None:
    """403 unless the caller may act on *agent_id*.

    - agent-bound local token: only its own agent (and only when *allow_bound*);
      it maps to the admin user, so an owner check alone would let agent A touch
      agent B;
    - the unbound host token: allowed;
    - a session: the agent's registry owner or an admin, via
      ``require_agent_owner_or_admin`` on the stripped identifier.

    Call it BEFORE any lookup, write or directory creation for the agent.
    """
    name = (agent_id or "").strip()
    bound = agent_bound_name(request)
    if bound:
        if not allow_bound or name != bound:
            raise HTTPException(status_code=403, detail="forbidden")
        return
    if is_host_caller(request) or is_legacy_owner(request):
        return
    await require_agent_owner_or_admin(request, current_user(request), name, exact=exact)


async def can_access_agent(request: Request, agent_id: str | None, *, exact: bool = False) -> bool:
    """Boolean form of :func:`require_agent_access`, for filtering lists."""
    try:
        await require_agent_access(request, agent_id, exact=exact)
    except HTTPException:
        return False
    return True
