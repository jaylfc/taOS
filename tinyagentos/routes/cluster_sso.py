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
from pydantic import BaseModel

from tinyagentos.cluster_sso_wiring import DOMAIN_SSO_ISSUE
from tinyagentos.device_link import DeviceLinkAuthError
from tinyagentos.device_link_policy import require_owner_session

logger = logging.getLogger(__name__)

router = APIRouter(tags=["cluster-sso"])
# Owner-session + CSRF approval routes (device list / approve / remove) live on
# their own router so they mount WITH the _csrf dependency, while the issue
# route above stays on `router` (mounted without CSRF; it carries a bearer peer
# token and is exempt by exact path). Splitting keeps the CSRF posture of each
# surface explicit instead of one router with mixed dependencies.
approvals_router = APIRouter(tags=["cluster-sso"])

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
    # Device approval (Jay 2026-12-09 ruling, PR #4787): a paired node may only
    # vouch for a person who has APPROVED that node on this controller, per
    # person (Apple-ID style). Approval is created by an owner-session approval
    # route on this controller (the person is signed in on a trusted device).
    # The ruling's second source, "signing in on the node once", is NOT wired
    # here: the vouch envelope carries only a username, so this controller
    # cannot verify a sign-in the node claims happened on it, and trusting a
    # node's self-declaration would let any paired node vouch for any linked
    # user -- the exact hole this card closes. Until a verifiable sign-in
    # bootstrap lands (a follow-up, coordinate tsk-edrlfa), approval via the
    # owner route is the only path. Fail closed: with no approval row the vouch
    # is refused. Same rule for every account, admins included.
    if not await sso.is_device_approved(user_id=user_id, node_did=node_did):
        await _audit(
            sso, node_did, user_id=user_id, username=username,
            outcome="refused", refusal_code="not_approved",
        )
        return JSONResponse(
            {"error": "not_approved", "detail": "this person has not approved the device"},
            status_code=403,
        )

    # One live session per (node, user): a renewal revokes the previous token.
    previous = await sso.live_tokens(node_did=node_did, user_id=user_id)
    for token in previous:
        auth.revoke_session(token)

    token = auth.create_session(user_id=user_id, long_lived=False, user_agent=SSO_USER_AGENT)
    await sso.record_issue(token=token, node_did=node_did, user_id=user_id, username=username)
    # The approval may have been taken back while this session was being made.
    if not await sso.is_device_approved(user_id=user_id, node_did=node_did):
        auth.revoke_session(token)
        await sso.mark_revoked([token])
        await _audit(sso, node_did, user_id=user_id, username=username, outcome="refused", refusal_code="removed")
        return JSONResponse({"error": "removed", "detail": "this device was removed"}, status_code=403)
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
    # An uninitialized store (no cluster_sso.db opened yet - e.g. a bare
    # create_app in tests) has no live tokens to revoke; the codebase's
    # lenient-store idiom (getattr(store, "_db", None)) keeps the hook from
    # asserting on those apps instead of no-op'ing.
    if sso is None or auth is None or getattr(sso, "_db", None) is None:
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
    if sso is None or auth is None or not user_id or getattr(sso, "_db", None) is None:
        return
    tokens = await sso.live_tokens(user_id=user_id)
    for token in tokens:
        auth.revoke_session(token)
    await sso.mark_revoked(tokens)


# ---------------------------------------------------------------------------
# Device approval (Jay 2026-12-09 ruling, PR #4787): a per-person record of
# which paired nodes a person has approved on the home controller. Apple-ID
# style: a node may only vouch for someone who approved it, until removed.
# These routes are owner-session + CSRF (a person at a signed-in screen),
# mounted with the _csrf dependency like the device-link settings router.
# ---------------------------------------------------------------------------

APPROVALS_PATH = "/api/settings/cluster-sso/approvals"


class _ApproveIn(BaseModel):
    peer_did: str


@approvals_router.get(APPROVALS_PATH)
async def list_cluster_sso_approvals(request: Request) -> dict:
    """The signed-in person's approved-node list (their device list)."""
    user_id = await require_owner_session(request)
    sso = getattr(request.app.state, "sso", None)
    if sso is None:
        return {"approvals": []}
    return {"approvals": await sso.list_device_approvals(user_id=user_id)}


@approvals_router.post(APPROVALS_PATH, status_code=201)
async def approve_cluster_sso_device(request: Request, body: _ApproveIn) -> dict:
    """Approve a paired node for the signed-in person (Apple-ID style).

    The node must be a real peer of THIS person on this controller; approving
    is per person, so it never authorises the node to vouch for anyone else.
    """
    user_id = await require_owner_session(request)
    sso = getattr(request.app.state, "sso", None)
    dl = getattr(request.app.state, "device_link", None)
    if sso is None or dl is None:
        return JSONResponse({"error": "unavailable"}, status_code=503)
    if body.peer_did.startswith("worker:"):  # a paired worker node (tsk-4j6xcg)
        from tinyagentos.routes.cluster_sso_node import worker_node_is_linked_to

        linked = await worker_node_is_linked_to(request.app, body.peer_did, user_id)
        peer = {"local_user_id": user_id} if linked else None
    else:
        peer = await dl.get_peer(body.peer_did)
    if peer is None or peer.get("local_user_id") != user_id:
        return JSONResponse(
            {"error": "not_your_peer", "detail": "no such node paired to you"},
            status_code=404,
        )
    await sso.approve_device(user_id=user_id, node_did=body.peer_did)
    await sso.record_audit(node_did=body.peer_did, user_id=user_id, outcome="approved")
    return {"approved": True, "node_did": body.peer_did}


@approvals_router.delete(f"{APPROVALS_PATH}/{{peer_did}}")
async def remove_cluster_sso_device(request: Request, peer_did: str) -> dict:
    """Remove the person's approval of a node; ends that node's sessions for them."""
    user_id = await require_owner_session(request)
    sso = getattr(request.app.state, "sso", None)
    if sso is None:
        return JSONResponse({"error": "unavailable"}, status_code=503)
    removed = await sso.remove_device_approval(user_id=user_id, node_did=peer_did)
    if not removed:
        return JSONResponse({"error": "not_approved", "detail": "no approval to remove"}, status_code=404)
    # Revocation ends the sessions this node vouched for THIS person.
    await _revoke_node_sessions_for_user(request.app, sso, peer_did, user_id)
    await sso.record_audit(node_did=peer_did, user_id=user_id, outcome="approval_removed")
    return {"removed": True, "node_did": peer_did}


async def _revoke_node_sessions_for_user(app, sso, node_did: str, user_id: str) -> None:
    """End the live sessions issued through *node_did* for *user_id* only."""
    auth = getattr(app.state, "auth", None)
    if auth is None:
        return
    tokens = await sso.live_tokens(node_did=node_did, user_id=user_id)
    for token in tokens:
        auth.revoke_session(token)
    await sso.mark_revoked(tokens)

# Node sign-in (tsk-4j6xcg): paired worker nodes vouch for their logged-in
# person. Mounted on this router so it shares the no-CSRF, HMAC-gated posture.
from tinyagentos.routes.cluster_sso_node import router as _node_router  # noqa: E402
from tinyagentos.routes.cluster_sso_node import settings_router as _node_settings_router  # noqa: E402

router.include_router(_node_router)

from tinyagentos.routes.cluster_sso_saver import router as _node_saver_router  # noqa: E402

router.include_router(_node_saver_router)

from tinyagentos.routes.saver_activity import router as _saver_activity_router  # noqa: E402

router.include_router(_saver_activity_router)
approvals_router.include_router(_node_settings_router)

from tinyagentos.routes.saver_settings import router as _saver_settings_router  # noqa: E402

approvals_router.include_router(_saver_settings_router)

from tinyagentos.routes.signed_in_devices import router as _signed_in_devices_router  # noqa: E402

approvals_router.include_router(_signed_in_devices_router)
