"""Pair once, then signed in everywhere: node sign-in routes (tsk-4j6xcg).

A paired cluster WORKER node (taosdesktop, the phone) asks the controller for a
session for the person logged in on it. Workers hold no device-link key, only
their cluster-pairing HMAC key, so these routes are HMAC gated exactly like the
heartbeat (``require_worker_hmac``) and exempt from session auth by exact path.

Who the person is comes from the node's kernel (SO_PEERCRED uid); which
controller account that uid is, is decided HERE: ``sso_node_links`` maps
(node, uid) -> person. An unlinked uid raises ONE server-raised Decision to the
owner; approving it links the uid to the owner and is the owner's own opt-in
for this node (tsk-vrdlyg). Only the addressee can approve: the Decision kind
is session-only, and an answer by anyone else is refused (approver_mismatch).

Node identity is ``worker:<name>:<fp>``, fp = sha256(pairing key)[:16], so a
re-paired name inherits nothing. Revoking, blocking or unregistering a worker
ends every session issued through it (``install_node_revoke_hook``).
"""
from __future__ import annotations

import json
import logging
import re

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from tinyagentos.auth_sessions import end_sessions
from tinyagentos.cluster.identity import node_did_for
from tinyagentos.routes.auth import _require_admin
from tinyagentos.cluster.worker_auth import _HMACError, require_worker_hmac
from tinyagentos.coding_live.containers import end_worker
from tinyagentos.device_link_policy import require_owner_session

logger = logging.getLogger(__name__)

router = APIRouter(tags=["cluster-sso"])
# Owner-session + CSRF routes; included into cluster_sso.approvals_router so
# they mount with the CSRF dependency.
settings_router = APIRouter(tags=["cluster-sso"])

NODE_ISSUE_PATH = "/api/cluster/sso/node-issue"
NODE_RELEASE_PATH = "/api/cluster/sso/node-release"
#: Every node-issued session is bound to this User-Agent; the node returns it to
#: the client, which must send it back.
NODE_USER_AGENT = "taOS-node-sso/1"
#: The Decision kind; listed in routes/decisions.py GATE_DECISION_KINDS and
#: SESSION_ONLY_KINDS so no device bearer or token can answer it.
LINK_DECISION_KIND = "node_signin_link"
#: Human uids only: below 1000 are system accounts; 60000 and up covers nobody
#: (65534) and unprivileged container ranges (100000+).
UID_MIN, UID_MAX = 1000, 60000
_KIND = re.compile(r"^[a-z0-9-]{1,16}$")
_NONCE = re.compile(r"^[0-9a-f]{16,128}$")


def _err(code: str, status: int, detail: str = "") -> JSONResponse:
    return JSONResponse({"error": code, "detail": detail}, status_code=status)


async def _audit(sso, node_did: str, outcome: str, *, user_id: str = "", code: str | None = None) -> None:
    try:
        await sso.record_audit(node_did=node_did, user_id=user_id, outcome=outcome, refusal_code=code)
    except Exception:  # noqa: BLE001 - audit must not mask the outcome
        logger.exception("node sign-in: could not audit %s", outcome)


async def _authenticate(request: Request):
    """HMAC + worker kind + body shape + single-use nonce.

    Returns (node_did, name, key_fp, body) or a JSONResponse refusal.
    """
    try:
        await require_worker_hmac(request)
    except _HMACError as exc:
        return exc.response
    sso = getattr(request.app.state, "sso", None)
    pairing = getattr(request.app.state, "cluster_pairing", None)
    if sso is None or pairing is None:
        return _err("unavailable", 503)
    name = request.state.hmac_worker_name
    if await pairing.get_kind(name) != "worker":
        return _err("not_a_worker", 403, "only a paired worker node can sign people in")
    key = await pairing.get_signing_key(name)
    if key is None:  # revoked between the HMAC check and here
        return _err("worker_not_paired", 401)
    node_did = node_did_for(name, key)
    try:
        body = json.loads(await request.body())
    except ValueError:
        return _err("bad_request", 400, "body is not JSON")
    if not isinstance(body, dict):
        return _err("bad_request", 400)
    uid, kind, nonce = body.get("local_uid"), body.get("kind", "desktop"), body.get("nonce")
    if not isinstance(uid, int) or isinstance(uid, bool) or not isinstance(kind, str) or not _KIND.match(kind):
        return _err("bad_request", 400, "local_uid and kind are required")
    if not isinstance(nonce, str) or not _NONCE.match(nonce):
        return _err("bad_request", 400, "nonce must be 16-128 lowercase hex")
    if not await sso.use_nonce(node_did=node_did, nonce=nonce):
        await _audit(sso, node_did, "refused", code="replayed")
        return _err("replayed", 409, "this request was already used")
    return node_did, name, node_did.rsplit(":", 1)[1], body


async def _raise_link_decision(request: Request, sso, node_did: str, name: str, fp: str,
                               uid: int, local_user: str) -> JSONResponse:
    from tinyagentos.routes.decisions import SERVER_RAISED_KEY

    owner = request.app.state.auth.get_primary_user()
    store = getattr(request.app.state, "decision_store", None)
    if not owner or store is None:
        return _err("unlinked", 403, "no owner to approve this account")
    dec = await store.create(
        from_agent="taOS sign-in",
        question=(
            f"Sign in Linux account {local_user!r} (uid {uid}) on {name!r} as you, with no password? "
            f"Node key {fp[:8]}."
        ),
        type="approve_deny",
        priority="blocking",
        user_id=owner["id"],
        metadata={SERVER_RAISED_KEY: True, "kind": LINK_DECISION_KIND, "node_did": node_did, "local_uid": uid},
        context=(
            f"The computer {name!r} (key {fp[:8]}) is paired with this hub. Approving links its account "
            f"{local_user!r} (uid {uid}) to you and turns on sign-in from that computer for you only."
        ),
    )
    await sso.add_link_request(node_did=node_did, local_uid=uid, local_user=local_user,
                               user_id=owner["id"], decision_id=dec["id"])
    await _audit(sso, node_did, "link_requested", user_id=owner["id"])
    return _err("pending_approval", 403, "waiting for the owner to approve this computer")


async def _resolve_link(request: Request, sso, node_did: str, name: str, fp: str, body: dict):
    """The linked person's id, or a refusal. Reads the owner Decision lazily."""
    uid = body["local_uid"]
    user_id = await sso.get_node_link(node_did=node_did, local_uid=uid)
    if user_id is not None:
        return user_id
    req = await sso.get_link_request(node_did=node_did, local_uid=uid)
    local_user = str(body.get("local_user") or "")[:64] or f"uid {uid}"
    if req is None:
        return await _raise_link_decision(request, sso, node_did, name, fp, uid, local_user)
    if req["status"] == "denied":
        return _err("approval_denied", 403, "the owner said no; clear it on the hub to ask again")
    store = request.app.state.decision_store
    dec = await store.get(req["decision_id"])
    if dec is not None and dec.get("status") == "pending":
        return _err("pending_approval", 403, "waiting for the owner to approve this computer")
    if dec is None or dec.get("status") != "answered":  # withdrawn or gone: ask again
        await sso.drop_link_request(node_did=node_did, local_uid=uid)
        return await _raise_link_decision(request, sso, node_did, name, fp, uid, local_user)
    answer = dec.get("answer") or {}
    if answer.get("answered_by") != req["user_id"] or dec.get("user_id") != req["user_id"]:
        # Approving mints sessions AS the addressee: nobody else may approve it.
        await sso.drop_link_request(node_did=node_did, local_uid=uid)
        await _audit(sso, node_did, "refused", user_id=req["user_id"], code="approver_mismatch")
        return _err("approver_mismatch", 403, "only the person it was addressed to can approve this")
    if answer.get("value") != "approve":
        await sso.set_link_request_status(node_did=node_did, local_uid=uid, status="denied")
        await _audit(sso, node_did, "refused", user_id=req["user_id"], code="approval_denied")
        return _err("approval_denied", 403, "the owner said no")
    # The addressee's own opt-in, and the link.
    if not await sso.accept_link_request(node_did=node_did, local_uid=uid, user_id=req["user_id"],
                                         decision_id=req["decision_id"]):
        # Another sign-in of the same account accepted it first, or it was removed.
        if await sso.get_node_link(node_did=node_did, local_uid=uid) == req["user_id"]:
            return req["user_id"]
        await _audit(sso, node_did, "refused", user_id=req["user_id"], code="removed")
        return _err("removed", 403, "this device was removed")
    await _audit(sso, node_did, "linked", user_id=req["user_id"])
    return req["user_id"]


@router.post(NODE_ISSUE_PATH)
async def node_issue(request: Request):
    """Mint a session for the person a paired worker node vouches for."""
    got = await _authenticate(request)
    if isinstance(got, JSONResponse):
        return got
    node_did, name, fp, body = got
    sso, auth = request.app.state.sso, request.app.state.auth
    uid, kind = body["local_uid"], body.get("kind", "desktop")
    if not (UID_MIN <= uid < UID_MAX):
        await _audit(sso, node_did, "refused", code="unlinked")
        return _err("unlinked", 403, "not a person's account")
    user_id = await _resolve_link(request, sso, node_did, name, fp, body)
    if isinstance(user_id, JSONResponse):
        return user_id
    user = auth.get_user_by_id(user_id)
    if not user or user.get("pending_invite"):
        await _audit(sso, node_did, "refused", user_id=user_id, code="unlinked")
        return _err("unlinked", 403, "the linked account no longer exists")
    if not await sso.is_device_approved(user_id=user_id, node_did=node_did):
        await _audit(sso, node_did, "refused", user_id=user_id, code="not_opted_in")
        return _err("not_opted_in", 403, "sign-in from this computer is off for this person")
    async with sso.issue_lock:
        await end_sessions(auth, await sso.live_tokens(node_did=node_did, user_id=user_id, kind=kind))
        token = auth.create_session(user_id=user_id, long_lived=False, user_agent=NODE_USER_AGENT)
        await sso.record_issue(token=token, node_did=node_did, user_id=user_id,
                               username=user["username"], kind=kind)
    # A removal that landed while we were issuing must end this session too:
    # approval and link are gone, so node-issue refuses.
    if not await sso.is_device_approved(user_id=user_id, node_did=node_did):
        await end_sessions(auth, [token])
        await sso.mark_revoked([token])
        await _audit(sso, node_did, "refused", user_id=user_id, code="removed")
        return _err("removed", 403, "this device was removed")
    await _audit(sso, node_did, "issued", user_id=user_id)
    return {
        "session": token,
        "username": user["username"],
        "expires_in": auth.session_ttl_for(False),
        "user_agent": NODE_USER_AGENT,
    }


@router.post(NODE_RELEASE_PATH)
async def node_release(request: Request):
    """End the session of one uid and kind on this node (the node's op release)."""
    got = await _authenticate(request)
    if isinstance(got, JSONResponse):
        return got
    node_did, _name, _fp, body = got
    sso, auth = request.app.state.sso, request.app.state.auth
    user_id = await sso.get_node_link(node_did=node_did, local_uid=body["local_uid"])
    if user_id is None:
        return {"ok": True, "released": 0}
    tokens = await sso.live_tokens(node_did=node_did, user_id=user_id, kind=body.get("kind", "desktop"))
    await end_sessions(auth, tokens)
    await sso.mark_revoked(tokens)
    return {"ok": True, "released": len(tokens)}


_WORKER_ACTION = re.compile(r"^/api/cluster/workers/([^/]+)(?:/(revoke|block))?$")


def install_node_revoke_hook(app) -> None:
    """End a worker's node-issued sessions when it is revoked, blocked or
    unregistered, and forget its links and opt-ins.

    An HTTP middleware (the logout sign-out pattern) so the size-ratcheted
    routes/cluster.py does not grow. Matches by name prefix
    ``worker:<name>:`` so it works even after the key row is gone. Decided by
    state, not status code: after the call, if the name no longer holds a live
    pairing key the sessions end (unregister revokes the key and may still
    answer 404 for a worker that never registered). Only for an admin's call
    that was not refused: this runs outside the sign-in check.
    """

    @app.middleware("http")
    async def _node_sso_revoke(request, call_next):
        m = _WORKER_ACTION.match(request.url.path)
        hit = m and (
            (request.method == "POST" and m.group(2)) or (request.method == "DELETE" and not m.group(2))
        )
        response = await call_next(request)
        if hit and response.status_code not in (401, 403) and _require_admin(request)[0]:
            pairing = getattr(request.app.state, "cluster_pairing", None)
            if pairing is not None and getattr(pairing, "_db", None) is not None \
                    and await pairing.get_signing_key(m.group(1)) is None:
                await revoke_worker_sessions(request.app, m.group(1))
                await end_worker(request.app.state, m.group(1), forget=request.method == "DELETE")
        return response


async def revoke_worker_sessions(app, name: str) -> None:
    sso = getattr(app.state, "sso", None)
    auth = getattr(app.state, "auth", None)
    if sso is None or auth is None or getattr(sso, "_db", None) is None:
        return
    prefix = f"worker:{name}:"
    # Before and after the links go: a sign-in under way may add one in between.
    for forget in (True, False):
        tokens = await sso.live_tokens_by_node_prefix(prefix)
        await end_sessions(auth, tokens)
        await sso.mark_revoked(tokens)
        if forget:
            await sso.forget_node_prefix(prefix)


async def worker_node_is_linked_to(app, node_did: str, user_id: str) -> bool:
    """True when *node_did* is a live worker node key with an account linked to
    *user_id*: the check behind re-approving (opting back in to) a worker node."""
    sso = getattr(app.state, "sso", None)
    pairing = getattr(app.state, "cluster_pairing", None)
    parts = node_did.split(":")
    if sso is None or pairing is None or len(parts) != 3 or parts[0] != "worker":
        return False
    key = await pairing.get_signing_key(parts[1])
    if key is None or node_did_for(parts[1], key) != node_did:
        return False
    return await sso.has_node_link_for_user(node_did=node_did, user_id=user_id)


@settings_router.delete("/api/settings/cluster-sso/node-requests/{node_did}/{local_uid}")
async def clear_node_link_request(request: Request, node_did: str, local_uid: int):
    """Clear a denied (or pending) link request so the node asks again.

    Only the person the request was addressed to, at a signed-in session.
    """
    user_id = await require_owner_session(request)
    sso = getattr(request.app.state, "sso", None)
    if sso is None:
        return _err("unavailable", 503)
    req = await sso.get_link_request(node_did=node_did, local_uid=local_uid)
    if req is None or req["user_id"] != user_id:
        return _err("not_found", 404, "no such request addressed to you")
    await sso.drop_link_request(node_did=node_did, local_uid=local_uid)
    await _audit(sso, node_did, "request_cleared", user_id=user_id)
    return {"cleared": True}
