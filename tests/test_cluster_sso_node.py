"""Pair once, then signed in everywhere (tsk-4j6xcg).

A paired cluster WORKER node (taosdesktop, the phone) vouches for the person
logged in on it, and the controller (the Pi) mints a session for that person's
linked account. The node authenticates with its cluster-pairing HMAC key; the
person is a kernel uid on the node, linked to a controller account by ONE owner
approval (a Decision) that is also that person's opt-in for this node
(tsk-vrdlyg, option A).

Every test drives the real route through the real app, middleware and stores.
"""
from __future__ import annotations

import json
import secrets
import sqlite3

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient

from helpers.device_link_harness import admin_client, init_node_full
from helpers.two_nodes import close_node, node_env
from taos_test_csrf import csrf_event_hooks
from tinyagentos.worker.pairing import sign_request_headers

ISSUE = "/api/cluster/sso/node-issue"
# Pinned as a literal so the RED run is assertion failures, not import errors.
NODE_UA = "taOS-node-sso/1"
UID = 1000


@pytest_asyncio.fixture
async def pi(tmp_path):
    node = await init_node_full("pi", tmp_path / "pi")
    pairing = node.app.state.cluster_pairing
    if getattr(pairing, "_db", None) is None:
        await pairing.init()
    try:
        yield node
    finally:
        await close_node(node)


async def _pair(pi, name: str = "taosdesktop") -> bytes:
    """Pair a worker the real way: admin authorises a code, the worker claims."""
    store = pi.app.state.cluster_pairing
    code = secrets.token_hex(4)
    await store.manual_authorize(f"http://{name}.ts.net:6970", code)
    got = await store.manual_claim(name, code)
    assert got is not None
    return got[0]


def _client(pi) -> AsyncClient:
    return AsyncClient(transport=ASGITransport(app=pi.asgi), base_url="http://pi")


async def _ask(pi, key: bytes, name: str = "taosdesktop", *, uid: int = UID, kind: str = "desktop",
               nonce: str | None = None, raw: tuple[bytes, dict] | None = None):
    if raw is None:
        body = json.dumps({
            "local_uid": uid, "local_user": f"user{uid}", "kind": kind,
            "nonce": nonce or secrets.token_hex(16),
        }).encode()
        headers = sign_request_headers(key, name, "POST", ISSUE, body)
        headers["Content-Type"] = "application/json"
    else:
        body, headers = raw
    async with _client(pi) as c:
        r = await c.post(ISSUE, content=body, headers=headers)
    return r, (body, headers)


async def _link_decisions(pi) -> list[dict]:
    store = pi.app.state.decision_store
    return [d for d in await store.find_by_metadata("kind", "node_signin_link")]


async def _answer(pi, decision_id: str, value: str) -> None:
    async with admin_client(pi) as owner:
        r = await owner.post(f"/api/decisions/{decision_id}/answer", json={"value": value})
        assert r.status_code == 200, r.text


async def _approved(pi, key: bytes, **kw) -> dict:
    """Pending -> owner approves -> issued. Returns the issue body."""
    r, _ = await _ask(pi, key, **kw)
    assert r.status_code == 403 and r.json()["error"] == "pending_approval", r.text
    decs = await _link_decisions(pi)
    await _answer(pi, decs[-1]["id"], "approve")
    r, _ = await _ask(pi, key, **kw)
    assert r.status_code == 200, r.text
    return r.json()


def _valid(pi, token: str) -> str | None:
    return pi.app.state.auth.validate_session(token, user_agent=NODE_UA)


# --------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_an_unpaired_node_is_refused(pi):
    r, _ = await _ask(pi, secrets.token_bytes(32), name="stranger")
    assert r.status_code == 401, r.text


@pytest.mark.asyncio
async def test_an_unlinked_uid_gets_pending_approval_and_exactly_one_decision(pi):
    key = await _pair(pi)
    r1, _ = await _ask(pi, key)
    r2, _ = await _ask(pi, key)
    assert r1.status_code == 403 and r1.json()["error"] == "pending_approval", r1.text
    assert r2.status_code == 403 and r2.json()["error"] == "pending_approval", r2.text
    decs = await _link_decisions(pi)
    assert len(decs) == 1
    assert decs[0]["user_id"] == pi.owner_user_id
    assert decs[0]["status"] == "pending"
    assert "session" not in r1.json()


@pytest.mark.asyncio
async def test_owner_approval_signs_the_person_in_with_no_form(pi):
    key = await _pair(pi)
    body = await _approved(pi, key)
    assert body["username"] == "admin"
    assert body["user_agent"] == NODE_UA
    assert body["expires_in"] > 0
    assert _valid(pi, body["session"]) == pi.owner_user_id
    # The approval is also the owner's own opt-in for this node (tsk-vrdlyg).
    approvals = await pi.app.state.sso.list_device_approvals(user_id=pi.owner_user_id)
    assert any(a["node_did"].startswith("worker:taosdesktop:") for a in approvals)


@pytest.mark.asyncio
async def test_a_denied_link_is_refused_and_not_asked_again(pi):
    key = await _pair(pi)
    await _ask(pi, key)
    decs = await _link_decisions(pi)
    await _answer(pi, decs[0]["id"], "deny")
    r, _ = await _ask(pi, key)
    assert r.status_code == 403 and r.json()["error"] == "approval_denied", r.text
    assert len(await _link_decisions(pi)) == 1


@pytest.mark.asyncio
async def test_a_different_uid_on_the_same_node_gets_no_session(pi):
    key = await _pair(pi)
    await _approved(pi, key, uid=UID)
    r, _ = await _ask(pi, key, uid=UID + 1)
    assert r.status_code == 403, r.text
    assert r.json()["error"] == "pending_approval"
    assert "session" not in r.json()


@pytest.mark.asyncio
async def test_a_linked_person_without_their_own_opt_in_is_refused(pi):
    key = await _pair(pi)
    body = await _approved(pi, key)
    node_did = next(
        a["node_did"] for a in await pi.app.state.sso.list_device_approvals(user_id=pi.owner_user_id)
    )
    # The person turns "sign me in from this machine" off: the existing route.
    async with admin_client(pi) as owner:
        d = await owner.delete(f"/api/settings/cluster-sso/approvals/{node_did}")
        assert d.status_code == 200, d.text
    assert _valid(pi, body["session"]) is None
    r, _ = await _ask(pi, key)
    assert r.status_code == 403 and r.json()["error"] == "not_opted_in", r.text


@pytest.mark.asyncio
async def test_revoking_the_node_refuses_it_and_ends_its_sessions(pi):
    key = await _pair(pi)
    body = await _approved(pi, key)
    assert _valid(pi, body["session"]) == pi.owner_user_id
    async with admin_client(pi) as owner:
        rv = await owner.post("/api/cluster/workers/taosdesktop/revoke")
        assert rv.status_code == 200, rv.text
    assert _valid(pi, body["session"]) is None
    r, _ = await _ask(pi, key)
    assert r.status_code == 401, r.text


@pytest.mark.asyncio
async def test_a_re_paired_key_inherits_no_link(pi):
    key = await _pair(pi)
    await _approved(pi, key)
    async with admin_client(pi) as owner:
        await owner.post("/api/cluster/workers/taosdesktop/revoke")
    new_key = await _pair(pi)
    assert new_key != key
    r, _ = await _ask(pi, new_key)
    assert r.status_code == 403 and r.json()["error"] == "pending_approval", r.text


@pytest.mark.asyncio
async def test_renewal_replaces_the_session_per_kind(pi):
    key = await _pair(pi)
    first = await _approved(pi, key)
    second, _ = await _ask(pi, key)
    assert second.status_code == 200, second.text
    assert _valid(pi, first["session"]) is None
    assert _valid(pi, second.json()["session"]) == pi.owner_user_id
    cli, _ = await _ask(pi, key, kind="cli")
    assert cli.status_code == 200, cli.text
    # A by-hand "cli" acquire never ends the desktop's session.
    assert _valid(pi, second.json()["session"]) == pi.owner_user_id
    assert _valid(pi, cli.json()["session"]) == pi.owner_user_id


@pytest.mark.asyncio
async def test_a_replayed_request_is_refused(pi):
    key = await _pair(pi)
    await _approved(pi, key)
    r1, raw = await _ask(pi, key)
    assert r1.status_code == 200, r1.text
    r2, _ = await _ask(pi, key, raw=raw)
    assert r2.status_code == 409 and r2.json()["error"] == "replayed", r2.text


@pytest.mark.asyncio
async def test_a_device_kind_key_cannot_vouch(pi):
    key = await pi.app.state.cluster_pairing.register_device_key("usbstick")
    r, _ = await _ask(pi, key, name="usbstick")
    assert r.status_code == 403 and r.json()["error"] == "not_a_worker", r.text


@pytest.mark.asyncio
async def test_root_and_system_uids_are_refused(pi):
    key = await _pair(pi)
    # Neon catch 2: nobody (65534) and container uids (100000+) are >= 1000 too.
    for uid in (0, 999, 60000, 65534, 100000):
        r, _ = await _ask(pi, key, uid=uid)
        assert r.status_code == 403 and r.json()["error"] == "unlinked", r.text
    assert await _link_decisions(pi) == []


@pytest.mark.asyncio
async def test_a_token_or_agent_cannot_answer_the_link_decision(pi):
    """Only a signed-in session answers it: an agent token on the person route
    and on the agent mirror route both fail, and nothing is linked or issued."""
    from helpers.device_link_harness import agent_token, bearer_client

    key = await _pair(pi)
    await _ask(pi, key)
    dec = (await _link_decisions(pi))[0]
    tok = await agent_token(pi)
    async with bearer_client(pi, tok) as agent:
        r1 = await agent.post(f"/api/decisions/{dec['id']}/answer",
                              json={"value": "approve", "answered_by": pi.owner_user_id})
        r2 = await agent.post(f"/api/decisions/{dec['id']}/answer/agent", json={"value": "approve"})
    assert r1.status_code >= 400 and r2.status_code >= 400, (r1.text, r2.text)
    assert (await pi.app.state.decision_store.get(dec["id"]))["status"] == "pending"
    r, _ = await _ask(pi, key)
    assert r.status_code == 403 and r.json()["error"] == "pending_approval", r.text
    assert await pi.app.state.sso.get_node_link(node_did=dec["metadata"]["node_did"], local_uid=UID) is None


@pytest.mark.asyncio
async def test_an_existing_cluster_sso_db_upgrades_and_keeps_its_sessions(tmp_path):
    """A cluster_sso.db written before this change (no kind column, no node
    tables) opens, keeps its live session rows, and gains the new shape."""
    db = tmp_path / "cluster_sso.db"
    con = sqlite3.connect(db)
    con.executescript(
        """
        CREATE TABLE sso_sessions (token TEXT PRIMARY KEY, node_did TEXT NOT NULL,
            user_id TEXT NOT NULL, username TEXT NOT NULL DEFAULT '', issued_ts REAL NOT NULL,
            revoked_ts REAL);
        CREATE TABLE sso_device_approvals (user_id TEXT NOT NULL, node_did TEXT NOT NULL,
            approved_ts REAL NOT NULL, PRIMARY KEY (user_id, node_did));
        INSERT INTO sso_sessions VALUES ('tok-old', 'did:peer', 'u1', 'admin', 1.0, NULL);
        INSERT INTO sso_device_approvals VALUES ('u1', 'did:peer', 1.0);
        """
    )
    con.commit()
    con.close()
    from tinyagentos.sso_store import ClusterSsoStore

    store = ClusterSsoStore(db)
    await store.init()
    try:
        assert await store.live_tokens(node_did="did:peer") == ["tok-old"]
        assert await store.is_device_approved(user_id="u1", node_did="did:peer")
        await store.record_issue(token="tok-new", node_did="did:peer", user_id="u1", username="admin")
        assert await store.live_tokens(node_did="did:peer") == ["tok-new"]
        cols = {r[1] for r in await (await store._db.execute("PRAGMA table_info(sso_sessions)")).fetchall()}
        assert "kind" in cols
        assert await store.get_node_link(node_did="worker:x:00", local_uid=UID) is None
    finally:
        await store.close()


# --------------------------------------------------------------------------
# Neon review (bus 11373) catches, each RED first
# --------------------------------------------------------------------------


def _second_admin(pi) -> tuple[str, str]:
    """A second admin on the Pi. Returns (user_id, session cookie)."""
    auth = pi.app.state.auth
    with node_env(pi.data_dir):
        code = auth.add_user_invite("bob", "admin")
        auth.complete_invite("bob", code, "Bob", "", "bobpass123")
        data = auth._read_users()
        for u in data["users"]:
            if u["username"] == "bob":
                u["is_admin"] = True
        auth._write_users(data)
        bob = auth.find_user("bob")
        return bob["id"], auth.create_session(user_id=bob["id"], long_lived=True)


@pytest.mark.asyncio
async def test_another_admin_cannot_approve_the_owners_link(pi):
    """Catch 1: approving mints sessions AS the addressee, so only the
    addressee may approve, even if the answering admin claims to be them."""
    key = await _pair(pi)
    await _ask(pi, key)
    dec = (await _link_decisions(pi))[0]
    _bob_id, bob_cookie = _second_admin(pi)
    async with AsyncClient(
        transport=ASGITransport(app=pi.asgi), base_url="http://pi",
        cookies={"taos_session": bob_cookie}, event_hooks=csrf_event_hooks(),
    ) as bob:
        r = await bob.post(
            f"/api/decisions/{dec['id']}/answer",
            json={"value": "approve", "answered_by": pi.owner_user_id},
        )
        assert r.status_code in (200, 403), r.text
    r, _ = await _ask(pi, key)
    assert r.status_code == 403, r.text
    assert r.json()["error"] in ("approver_mismatch", "pending_approval")
    assert "session" not in r.json()
    audit = await pi.app.state.sso.list_audit()
    assert any(a["refusal_code"] == "approver_mismatch" for a in audit) or r.json()["error"] == "pending_approval"


@pytest.mark.asyncio
async def test_the_decision_names_node_user_uid_and_key_fingerprint(pi):
    """Catch 2: the owner sees the exact machine and Linux account."""
    key = await _pair(pi)
    await _ask(pi, key)
    dec = (await _link_decisions(pi))[0]
    import hashlib

    fp = hashlib.sha256(key).hexdigest()[:8]
    text = dec["question"] + " " + (dec.get("context") or "")
    for needle in ("taosdesktop", f"user{UID}", str(UID), fp):
        assert needle in text, (needle, text)


@pytest.mark.asyncio
async def test_old_nonces_are_pruned(pi):
    """Catch 5: the replay table stays bounded to the skew window."""
    key = await _pair(pi)
    await _approved(pi, key)
    sso = pi.app.state.sso
    await sso._db.execute("UPDATE sso_node_nonces SET ts = ts - 1000")
    await sso._db.commit()
    await _ask(pi, key)
    rows = await (await sso._db.execute("SELECT COUNT(*) FROM sso_node_nonces")).fetchone()
    assert rows[0] == 1


RELEASE = "/api/cluster/sso/node-release"


async def _release(pi, key: bytes, *, uid: int = UID, kind: str = "desktop"):
    body = json.dumps({"local_uid": uid, "kind": kind, "nonce": secrets.token_hex(16)}).encode()
    headers = sign_request_headers(key, "taosdesktop", "POST", RELEASE, body)
    headers["Content-Type"] = "application/json"
    async with _client(pi) as c:
        return await c.post(RELEASE, content=body, headers=headers)


@pytest.mark.asyncio
async def test_release_ends_only_that_uids_session_of_that_kind(pi):
    """Catch 5: op release on the node is forwarded to the Pi and ends only the
    caller's own uid session of that kind."""
    key = await _pair(pi)
    desk = await _approved(pi, key)
    cli, _ = await _ask(pi, key, kind="cli")
    r = await _release(pi, key, kind="desktop")
    assert r.status_code == 200, r.text
    assert _valid(pi, desk["session"]) is None
    assert _valid(pi, cli.json()["session"]) == pi.owner_user_id
    other = await _release(pi, key, uid=UID + 5)
    assert other.status_code == 200, other.text
    assert _valid(pi, cli.json()["session"]) == pi.owner_user_id


@pytest.mark.asyncio
async def test_unregistering_the_worker_ends_its_sessions(pi):
    """Catch 4: revocation finds the sessions by name prefix, even when the key
    row is gone by the time the hook runs."""
    key = await _pair(pi)
    body = await _approved(pi, key)
    async with admin_client(pi) as owner:
        await owner.delete("/api/cluster/workers/taosdesktop")
    assert _valid(pi, body["session"]) is None


@pytest.mark.asyncio
async def test_blocking_the_worker_ends_its_sessions(pi):
    """Block keeps the pairing row but kills the key (get_signing_key -> None),
    so the state-checked hook ends the sessions too (local review nit)."""
    key = await _pair(pi)
    body = await _approved(pi, key)
    async with admin_client(pi) as owner:
        rv = await owner.post("/api/cluster/workers/taosdesktop/block")
        assert rv.status_code == 200, rv.text
    assert _valid(pi, body["session"]) is None
    r, _ = await _ask(pi, key)
    assert r.status_code == 401, r.text


@pytest.mark.asyncio
async def test_a_person_can_turn_sign_in_back_on_for_a_worker_node(pi):
    """Opt-out is not one-way: the approvals route accepts a worker node the
    person is linked on, and refuses one they are not."""
    key = await _pair(pi)
    await _approved(pi, key)
    node_did = (await _link_decisions(pi))[0]["metadata"]["node_did"]
    async with admin_client(pi) as owner:
        assert (await owner.delete(f"/api/settings/cluster-sso/approvals/{node_did}")).status_code == 200
        r, _ = await _ask(pi, key)
        assert r.json()["error"] == "not_opted_in"
        on = await owner.post("/api/settings/cluster-sso/approvals", json={"peer_did": node_did})
        assert on.status_code == 201, on.text
        stranger = await owner.post("/api/settings/cluster-sso/approvals",
                                    json={"peer_did": "worker:other:0000000000000000"})
        assert stranger.status_code == 404, stranger.text
    r, _ = await _ask(pi, key)
    assert r.status_code == 200, r.text


@pytest.mark.asyncio
async def test_the_addressee_can_clear_a_denial_to_be_asked_again(pi):
    """Deny is final until the addressee clears it on the hub (a mis-tap at
    pairing must not mean re-pairing)."""
    key = await _pair(pi)
    await _ask(pi, key)
    dec = (await _link_decisions(pi))[0]
    await _answer(pi, dec["id"], "deny")
    node_did = dec["metadata"]["node_did"]
    async with admin_client(pi) as owner:
        c = await owner.delete(f"/api/settings/cluster-sso/node-requests/{node_did}/{UID}")
        assert c.status_code == 200, c.text
    r, _ = await _ask(pi, key)
    assert r.json()["error"] == "pending_approval", r.text
    assert len(await _link_decisions(pi)) == 2
