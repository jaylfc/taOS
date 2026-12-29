"""Cluster-SSO wiring helpers (tsk-fmz7xa).

Small helpers so the size-ratcheted files (``app.py``, ``auth_middleware.py``,
``device_link.py``, ``routes/auth.py``) carry only minimal cluster-SSO call
sites instead of inline wiring (file-size ratchet, PR #4787 round 3). The
store itself (``ClusterSsoStore``) is opened and registered by ``app.py``
through the store registry; this module holds the pure-logic pieces: the
remote-session issuer factory for the desktop SSO socket, the sign-out hook,
the auth-middleware exempt path, and the device-link vouch mixin.
"""
from __future__ import annotations

import logging
import os
from pathlib import Path
from typing import Any, Callable

import httpx

from tinyagentos.cluster.identity import controller_device_id
from tinyagentos.saver_tokens import SaverTokenStore
from tinyagentos.sso_store import ClusterSsoStore

logger = logging.getLogger(__name__)

#: Re-exported so app.py can name ClusterSsoStore for the store-wiring gate's
#: name check without a second import (the device_stores.py pattern).
__all__ = [
    "ClusterSsoStore",
    "CLUSTER_SSO_ISSUE_EXEMPT_PATH",
    "DOMAIN_SSO_ISSUE",
    "install_logout_signout",
    "make_remote_issuer",
    "open_sso_store",
    "start_desktop_sso_socket",
    "vouch_remote_session",
    "wire_cluster_sso",
]

#: Cluster SSO issue (tsk-fmz7xa): a paired node vouches for a linked local
#: account and the home controller mints a normal session for it.
DOMAIN_SSO_ISSUE = "taos-device-link-sso-issue-v1"

#: The issue path is bearer + Ed25519 envelope authenticated (verified in the
#: route handler), so the auth middleware exempts it from CSRF and session auth.
CLUSTER_SSO_ISSUE_EXEMPT_PATH = "/api/cluster/sso/issue"


def open_sso_store(db_path: Path) -> Any:
    """Open the cluster-SSO issue store (tsk-fmz7xa).

    Schema init runs under the store registry in the app lifespan, not here;
    this only constructs the store so the size-ratcheted app.py carries a
    single minimal construction line instead of inline wiring.
    """
    return ClusterSsoStore(db_path)


def make_remote_issuer(device_link_store: Any) -> Callable[[str, str], Any]:
    """Build the ``remote=`` issuer for the desktop SSO socket (tsk-fmz7xa).

    The issuer asks a PAIRED remote controller for a session (cluster SSO): it
    validates the url against the active peers, signs the vouch envelope and
    calls the remote's ``/api/cluster/sso/issue``. An unpaired url or a refusal
    is an error dict, never a session, so the socket can answer with a code
    instead of raising.
    """
    async def _remote_issuer(username: str, remote_url: str) -> dict:
        try:
            return await vouch_remote_session(device_link_store, username, remote_url)
        except Exception as exc:  # noqa: BLE001 - the socket answers with an error dict
            from tinyagentos.device_link import DeviceLinkAuthError
            if isinstance(exc, DeviceLinkAuthError):
                return {"error": exc.code}
            return {"error": "remote_unavailable"}

    return _remote_issuer


def install_logout_signout(app: Any) -> None:
    """Revoke a signing-out person's cluster-SSO vouched sessions (tsk-fmz7xa).

    A small HTTP middleware on ``POST /auth/logout``: when the owner signs
    out, every session a paired cluster node vouched for them ends, so a
    vouched session cannot outlive the person.

    The person is resolved from the session entry BEFORE the route runs (the
    logout handler revokes the local session, after which the token no longer
    resolves), but the revoke itself runs only after the route succeeds
    (response < 400), so a CSRF-refused or otherwise failed logout leaves the
    vouched sessions intact - the same semantics as revoking inside the
    handler.

    Lives here (not in ``routes/auth.py``) so that size-ratcheted file
    carries no cluster-SSO code at all (file-size ratchet, net zero); the
    logout route is byte-identical to before this feature.
    """
    from tinyagentos.routes.cluster_sso import revoke_user_node_sessions

    @app.middleware("http")
    async def _cluster_sso_logout_signout(request, call_next):
        signing_out = request.method == "POST" and request.url.path == "/auth/logout"
        user_id = None
        if signing_out:
            # Resolve the person NOW: the logout handler revokes the local
            # session, after which the token no longer validates. validate_session
            # honours expiry + user-agent binding, so an expired/stolen token
            # resolves to None and nothing is revoked.
            auth_mgr = getattr(request.app.state, "auth", None)
            token = request.cookies.get("taos_session")
            if auth_mgr is not None and token:
                # Pass the request's User-Agent exactly as AuthMiddleware does,
                # so a session bound to a User-Agent (#3120 hardening) resolves
                # here too.  Without it validate_session() reads a stored UA hash
                # against a missing header as a mismatch and returns None, which
                # would both misread a live session as stale AND silently skip
                # revoking the person's vouched cluster sessions on logout.
                user_agent = request.headers.get("user-agent", "")
                user_id = auth_mgr.validate_session(token, user_agent=user_agent)
        response = await call_next(request)
        # Only revoke on a successful logout, so a CSRF-refused or otherwise
        # failed logout leaves the vouched sessions intact.
        if signing_out and user_id and response.status_code < 400:
            await revoke_user_node_sessions(request.app, user_id)
        return response


async def vouch_remote_session(store: Any, username: str, remote_url: str) -> dict[str, Any]:
    """The local (origin) half of cluster SSO for a device-link store (tsk-fmz7xa).

    A paired remote controller asks THIS controller to vouch for a linked local
    account, and this controller signs a ``taos-device-link-sso-issue-v1``
    envelope and POSTs it to the remote's ``/api/cluster/sso/issue`` so the
    remote mints a normal session for that account.

    Fail-closed by construction: only an ACTIVE paired peer whose ``base_url``
    matches the requested remote url is vouched to; anything else (unknown
    peer, revoked peer, malformed url) raises ``DeviceLinkAuthError``. The
    envelope is signed with the peer's own key through ``sign_envelope``
    exactly like the decision and notification envelopes, so the remote
    verifies it with the same device-link signature path.

    Reads the host store's ``_db``, ``sign_envelope`` and ``_http_client``
    through ``store``, the same contract ``DecisionLinkMixin`` relies on.
    Kept out of ``device_link.py`` (a size-ratcheted file) so that file carries
    no cluster-SSO code at all (file-size ratchet).
    """
    from tinyagentos.device_link import DeviceLinkAuthError

    assert store._db is not None
    if not remote_url or not isinstance(remote_url, str):
        raise DeviceLinkAuthError(400, "invalid_remote", "remote url must be a string")
    cleaned = remote_url.rstrip("/")
    async with store._db.execute(
        "SELECT peer_did, base_url, outbound_token FROM device_link_peers WHERE status = 'active'"
    ) as cur:
        peers = await cur.fetchall()
    match = None
    for row in peers:
        base = (row["base_url"] or "").rstrip("/")
        if base and (base == cleaned or base == cleaned.rstrip("/")):
            match = row
            break
    if match is None:
        raise DeviceLinkAuthError(403, "unknown_remote", "remote controller is not a paired peer")
    env = store.sign_envelope(
        domain=DOMAIN_SSO_ISSUE,
        payload={"username": username},
        recipient_did=match["peer_did"],
    )
    client = store._http_client or httpx.AsyncClient(timeout=10.0)
    own_client = store._http_client is None
    try:
        resp = await client.post(
            f"{cleaned}/api/cluster/sso/issue",
            headers={"Authorization": f"Bearer {match['outbound_token']}"},
            json=env,
        )
    finally:
        if own_client:
            await client.aclose()
    try:
        body = resp.json()
    except Exception:
        body = {}
    if resp.status_code >= 400:
        code = body.get("error") if isinstance(body, dict) else None
        raise DeviceLinkAuthError(resp.status_code, str(code or "remote_refused"), str(body.get("detail", "") if isinstance(body, dict) else ""))
    if not isinstance(body, dict) or not body.get("session"):
        raise DeviceLinkAuthError(502, "remote_bad_response", "remote controller returned no session")
    return body


def wire_cluster_sso(app: Any, data_dir: Path) -> Any:
    """Own the cluster-SSO app wiring so app.py stays size-ratchet-neutral.

    Creates the issue store, attaches it as ``app.state.sso`` (the only way
    routes reach a store) and installs the logout sign-out middleware. Returns
    the store so the caller can hand it to the store registry for schema init.
    The store-wiring gate names ``ClusterSsoStore`` on app.py's import line;
    this helper is where the construction actually lives (file-size ratchet).
    """
    store = ClusterSsoStore(data_dir / "cluster_sso.db")
    app.state.sso = store
    app.state.saver_tokens = SaverTokenStore()
    install_logout_signout(app)
    from tinyagentos.routes.cluster_sso_node import install_node_revoke_hook

    install_node_revoke_hook(app)
    # Made now so that no request has to write it.
    controller_device_id(data_dir)
    return store


async def start_desktop_sso_socket(app: Any, auth_mgr: Any) -> Any:
    """Start the desktop single sign-on socket service (tsk-fmz7xa). Never fatal.

    Owns the desktop-SSO startup that was inlined in app.py's lifespan so the
    size-ratcheted file carries no issuer wiring: the cluster-SSO ``remote=``
    issuer is built here from the device-link store (``app.state.device_link``)
    and injected into the service. Returns the running service, or None when
    there is no socket directory (not a systemd install) or startup failed;
    sign-in by password keeps working either way.
    """
    _sso = None
    try:
        from tinyagentos import desktop_sso

        # Always listening: the link file is read on every request, so it may
        # appear later (an install or update links the owner) with no controller
        # restart; an unlinked uid is simply refused.
        _sso = desktop_sso.DesktopSessionService(
            auth_mgr,
            os.environ.get("TAOS_ACCOUNT_LINKS", desktop_sso.DEFAULT_LINKS),
            os.environ.get("TAOS_DESKTOP_SSO_SOCKET", desktop_sso.DEFAULT_SOCKET),
            owner_file=os.environ.get("TAOS_OWNER_LINUX_FILE", desktop_sso.DEFAULT_OWNER_FILE),
            device_link_store=getattr(app.state, "device_link", None),
        )
        if _sso.socket_path.parent.is_dir():
            await _sso.start()
        else:
            _sso = None
    except Exception:
        _sso = None
        logger.exception("desktop sso socket not started (sign-in by password still works)")
    return _sso