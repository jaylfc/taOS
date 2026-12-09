"""Cluster SSO issue route (tsk-fmz7xa).

A logged-in desktop is signed in to the main controller too: a paired cluster
node (the node that just verified a person's uid over its own local SSO socket)
vouches for that person's LINKED local account, and this route mints a normal
session for them on the home controller. No second sign-in form, ever.

Authentication is the device-link signed envelope, not a session: the request
carries ``Authorization: Bearer <peer inbound token>`` plus an Ed25519-signed
envelope in the ``taos-device-link-sso-issue-v1`` domain. The envelope is
verified by ``DeviceLinkStore.verify_inbound`` exactly like the notification
and decision wire routes, so a revoked peer is refused with 403 before this
handler ever runs.

The route lives at the card's literal path ``/api/cluster/sso/issue`` and is
therefore exempt from the session-auth middleware (added there by exact path)
and from CSRF (it carries a bearer token). It is mounted WITHOUT the
``_csrf`` dependency, like the device-link wire router.

Owner rule (Jay 2026-12-07): "if the user can see the app, they are signed
in." Every issue is audited (node, user, time); every refusal is audited too.
"""
from __future__ import annotations

import logging

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from tinyagentos.device_link import DeviceLinkAuthError
from tinyagentos.device_link_sso import DOMAIN_SSO_ISSUE

logger = logging.getLogger(__name__)

router = APIRouter(tags=["cluster-sso"])

# The session-auth middleware bypass for this route (tsk-fmz7xa). The route
# authenticates with the device-link bearer peer token plus an Ed25519-signed
# envelope, verified in-handler by DeviceLinkStore.verify_inbound, so it must
# skip the session gate; auth_middleware._is_exempt imports this path by name
# (kept here so the cluster-SSO surface lives in one module, not inline in the
# middleware's device-link tuple).
SSO_ISSUE_EXEMPT_PATH = "/api/cluster/sso/issue"

# User-Agent the issued session is bound to, so a stolen session token is only
# replayable from the same client class. Distinct from the local socket's
# DESKTOP_USER_AGENT so a node-issued session is identifiable in the record.
SSO_USER_AGENT = "taOS-cluster-sso/1"


@router.post("/api/cluster/sso/issue")
async def issue_cluster_sso_session(request: Request):
    """Mint a session for a linked local account vouched by a paired node."""
    dl = getattr(request.app.state, "device_link", None)
    if dl is None:
        return JSONResponse({"error": "unavailable", "detail": "device-link unavailable"}, status_code=503)
    sso = getattr(request.app.state, "sso", None)
    if sso is None:
        return JSONResponse({"error": "unavailable", "detail": "cluster sso store unavailable"}, status_code=503)

    try:
        envelope = await request.json()
    except Exception:
        return JSONResponse({"error": "malformed_json", "detail": "body is not JSON"}, status_code=400)

    try:
        peer = await dl.verify_inbound(
            auth_header=request.headers.get("authorization", ""),
            envelope=envelope,
            expected_domain=DOMAIN_SSO_ISSUE,
            require_receive_opt_in=False,
        )
    except DeviceLinkAuthError as exc:
        if sso is not None:
            try:
                await sso.record_audit(
                    node_did=getattr(exc, "peer_did", "") or "unknown",
                    outcome="refused",
                    refusal_code=exc.code,
                )
            except Exception:  # noqa: BLE001 - audit must not mask the refusal
                logger.exception("cluster-sso: could not audit a refused issue")
        return JSONResponse({"error": exc.code, "detail": exc.detail}, status_code=exc.status_code)

    node_did = peer["peer_did"]
    payload = envelope.get("payload") if isinstance(envelope, dict) else {}
    payload = payload if isinstance(payload, dict) else {}
    username = payload.get("username")
    if not isinstance(username, str) or not username:
        await _audit(sso, node_did, outcome="refused", refusal_code="invalid_payload")
        return JSONResponse({"error": "invalid_payload", "detail": "username is required"}, status_code=400)

    # The linked-account check: the vouched username must resolve to a real,
    # non-pending account on THIS controller. Every local account of the
    # owner's controller is linked to that owner (the local SSO socket maps a
    # kernel uid to exactly one such account), so a paired node vouching for a
    # username the home controller cannot resolve is refused -- it is not an
    # account this controller will issue a session for.
    auth = request.app.state.auth
    user = auth.find_user(username)
    if user is None or user.get("pending_invite") or not user.get("id"):
        await _audit(sso, node_did, username=username, outcome="refused", refusal_code="unlinked_user")
        return JSONResponse({"error": "unlinked_user", "detail": "no linked account for that user"}, status_code=403)

    user_id = user["id"]
    # One live session per (node, user): a renewal revokes the previous token.
    previous = await sso.live_tokens(node_did=node_did, user_id=user_id)
    for token in previous:
        auth.revoke_session(token)

    token = auth.create_session(user_id=user_id, long_lived=False, user_agent=SSO_USER_AGENT)
    await sso.record_issue(token=token, node_did=node_did, user_id=user_id, username=username)
    await _audit(sso, node_did, user_id=user_id, username=username, outcome="issued")
    return {
        "session": token,
        "username": username,
        "expires_in": auth.session_ttl_for(False),
        # The session is bound to this User-Agent; clients must send it back
        # (same contract as the local SSO socket's response).
        "user_agent": SSO_USER_AGENT,
    }


async def _audit(sso, node_did: str, *, user_id: str = "", username: str = "", outcome: str, refusal_code: str | None = None) -> None:
    if sso is None:
        return
    try:
        await sso.record_audit(
            node_did=node_did, user_id=user_id, username=username,
            outcome=outcome, refusal_code=refusal_code,
        )
    except Exception:  # noqa: BLE001 - audit must not mask the outcome
        logger.exception("cluster-sso: could not audit a %s issue", outcome)


async def revoke_node_sessions(app, node_did: str) -> None:
    """End every live session issued through *node_did* (the unpair hook)."""
    sso = getattr(app.state, "sso", None)
    auth = getattr(app.state, "auth", None)
    if sso is None or auth is None:
        return
    tokens = await sso.live_tokens(node_did=node_did)
    for token in tokens:
        auth.revoke_session(token)
    await sso.mark_revoked(tokens)


async def revoke_user_node_sessions(app, user_id: str) -> None:
    """End every node-issued session for *user_id* (the sign-out hook).

    The card's revocation rule is "the owner signing out on the home controller
    revokes sessions issued through that node". Scoped to the signing-out user
    so a member's sign-out cannot end another person's vouched session; when
    the owner signs out, every session vouched for the owner through any paired
    node ends, which is the rule's intent.
    """
    sso = getattr(app.state, "sso", None)
    auth = getattr(app.state, "auth", None)
    if sso is None or auth is None or not user_id:
        return
    tokens = await sso.live_tokens(user_id=user_id)
    for token in tokens:
        auth.revoke_session(token)
    await sso.mark_revoked(tokens)


async def signout(request, auth_mgr, token: str | None) -> None:
    """Cluster-SSO sign-out hook (tsk-fmz7xa), called by the logout route.

    Resolves the signing-out person and ends every session a paired cluster
    node vouched for them, so a vouched session cannot outlive the person. The
    session token is still LIVE here (the caller resolves before revoking the
    local session), which is what ``validate_session`` needs. Kept in this
    module so the logout route carries one call instead of the resolve-and-revoke
    block inline (file-size ratchet).
    """
    user = auth_mgr.validate_session(token) if token else None
    if user:
        await revoke_user_node_sessions(request.app, user)