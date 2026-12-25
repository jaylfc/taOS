"""POST /api/cluster/sso/node-saver (tsk-ygd2aw): a paired worker computer gets
a screensaver key for the person its account is linked to, and in every other
case nothing. It never asks the owner anything and never links anybody."""
from __future__ import annotations

import logging
import secrets

import pytest
import pytest_asyncio

from helpers import saver as h


@pytest_asyncio.fixture
async def hub(tmp_path):
    node = await h.make_hub(tmp_path)
    try:
        yield node
    finally:
        await h.close_hub(node)


@pytest.fixture
def no_decisions(hub, monkeypatch):
    """Any touch of the Decision store fails the request and the test."""
    touched: list[str] = []
    store = hub.app.state.decision_store
    for name in ("create", "get", "list", "answer", "withdraw", "find_by_metadata"):
        async def boom(*a, _name=name, **kw):
            touched.append(_name)
            raise AssertionError(f"decision store used: {_name}")

        monkeypatch.setattr(store, name, boom)
    return touched


async def _rows(hub, table):
    cur = await hub.app.state.sso._db.execute(f"SELECT * FROM {table}")
    return [dict(r) for r in await cur.fetchall()]


async def _audit(hub):
    return [(a["outcome"], a["refusal_code"]) for a in await hub.app.state.sso.list_audit()]


async def _refused(hub, r, status, code):
    assert r.status_code == status, r.text
    assert r.json()["error"] == code, r.text
    assert "tsaver_" not in r.text
    assert not hub.app.state.saver_tokens._by_hash


@pytest.mark.asyncio
async def test_a_linked_account_gets_a_key_at_once(hub, no_decisions, caplog):
    caplog.set_level(logging.DEBUG)
    key = await h.pair(hub)
    did = await h.link(hub, key, hub.owner_user_id)
    r = await h.ask_key(hub, key)
    assert r.status_code == 200, r.text
    body = r.json()
    assert set(body) == {"key", "expires_in", "path", "user_id"}
    assert (body["expires_in"], body["path"], body["user_id"]) == (3600, "/api/saver/v1/activity", hub.owner_user_id)
    grant = hub.app.state.saver_tokens.resolve(body["key"])
    assert (grant.user_id, grant.node_did, grant.local_uid) == (hub.owner_user_id, did, h.UID)
    [row] = await _rows(hub, "sso_node_savers")
    assert (row["user_id"], row["open_level"], row["locked_level"]) == (hub.owner_user_id, "all", "none")
    assert ("saver_issued", None) in await _audit(hub)
    secret = body["key"][len("tsaver_"):]
    assert secret not in caplog.text
    assert secret not in repr(await hub.app.state.sso.list_audit())
    assert secret not in repr(await _rows(hub, "sso_node_savers"))
    # never a session
    assert hub.app.state.auth.validate_session(body["key"]) is None
    assert not await _rows(hub, "sso_sessions")


@pytest.mark.asyncio
@pytest.mark.parametrize("case", ["unlinked", "waiting", "denied", "system uid", "uid too high",
                                  "person gone", "person pending", "not opted in", "switched off"])
async def test_what_gets_no_key_links_nobody_and_asks_nobody(hub, no_decisions, case):
    key = await h.pair(hub)
    sso = hub.app.state.sso
    did, user, uid = h.node_did(key), hub.owner_user_id, h.UID
    status, code = 403, "unlinked"
    if case in ("waiting", "denied"):
        await sso.add_link_request(node_did=did, local_uid=uid, local_user="u", user_id=user, decision_id="d1")
        if case == "waiting":
            code = "pending_approval"
        else:
            await sso.set_link_request_status(node_did=did, local_uid=uid, status="denied")
    elif case in ("system uid", "uid too high"):
        uid = 0 if case == "system uid" else 60000
        await h.link(hub, key, user, uid=uid)
    elif case == "person gone":
        await h.link(hub, key, "nobody-by-this-id")
    elif case == "person pending":
        hub.app.state.auth.add_user_invite("carol", "admin")
        await h.link(hub, key, hub.app.state.auth.find_user("carol")["id"])
    elif case == "not opted in":
        await h.link(hub, key, user, opted_in=False)
        code = "not_opted_in"
    elif case == "switched off":
        await h.link(hub, key, user)
        await sso.saver_seen(node_did=did, local_uid=uid, user_id=user)
        await sso.set_saver(node_did=did, local_uid=uid, user_id=user, shown=False)
        code = "switched_off"
    before = (await _rows(hub, "sso_node_links"), await _rows(hub, "sso_device_approvals"),
              await _rows(hub, "sso_node_link_requests"))
    r = await h.ask_key(hub, key, uid=uid)
    await _refused(hub, r, status, code)
    assert before == (await _rows(hub, "sso_node_links"), await _rows(hub, "sso_device_approvals"),
                      await _rows(hub, "sso_node_link_requests"))
    assert ("saver_refused", code) in await _audit(hub)
    assert no_decisions == []


@pytest.mark.asyncio
@pytest.mark.parametrize("case", ["stranger", "revoked", "blocked", "not a worker", "replayed"])
async def test_only_a_live_paired_worker_is_heard(hub, no_decisions, case):
    key = await h.pair(hub)
    await h.link(hub, key, hub.owner_user_id)
    pairing = hub.app.state.cluster_pairing
    name, nonce = "taosdesktop", None
    if case == "stranger":
        key, name = secrets.token_bytes(32), "stranger"
    elif case == "revoked":
        await pairing.revoke(name)
    elif case == "blocked":
        await pairing.block(name)
    elif case == "not a worker":
        await pairing._db.execute("UPDATE cluster_pairings SET kind = 'device' WHERE name = ?", (name,))
        await pairing._db.commit()
    else:
        nonce = "ab" * 16
        assert (await h.ask_key(hub, key, nonce=nonce)).status_code == 200
    r = await h.ask_key(hub, key, name=name, nonce=nonce)
    assert r.status_code in (401, 403, 409), r.text
    assert "tsaver_" not in r.text
    assert len(hub.app.state.saver_tokens._by_hash) == (1 if case == "replayed" else 0)
    assert no_decisions == []


@pytest.mark.asyncio
@pytest.mark.parametrize("read", ["get_node_link", "is_device_approved", "get_saver", "saver_seen"])
async def test_a_check_that_cannot_be_made_counts_as_no(hub, monkeypatch, read):
    key = await h.pair(hub)
    await h.link(hub, key, hub.owner_user_id)

    async def broken(**kw):
        raise RuntimeError("disk")

    monkeypatch.setattr(hub.app.state.sso, read, broken)
    r = await h.ask_key(hub, key)
    assert r.status_code == 503, r.text
    assert "tsaver_" not in r.text and "disk" not in r.text
    assert not hub.app.state.saver_tokens._by_hash


@pytest.mark.asyncio
async def test_no_sign_in_of_any_kind_stands_in_for_the_computer(hub):
    await h.link(hub, await h.pair(hub), hub.owner_user_id)
    if hub.app.state.device_store._db is None:
        await hub.app.state.device_store.init()
    device = await hub.app.state.device_store.register(user_id=hub.owner_user_id, platform="ios")
    body = {"local_uid": h.UID, "nonce": secrets.token_hex(16)}
    async with h.admin_client(hub) as c:
        assert (await c.post(h.NODE_SAVER, json=body)).status_code == 401
    for token in (hub.app.state.auth.get_local_token(), device["scoped_token"], "tsaver_" + "a" * 43):
        async with h.bare_client(hub) as c:
            r = await c.post(h.NODE_SAVER, json=body, headers={"Authorization": f"Bearer {token}"})
            assert r.status_code == 401, r.text
    assert not hub.app.state.saver_tokens._by_hash


# ---- the audit is not flooded by a computer that keeps asking ---------------
# (the audit keeps the newest rows only and is shared with the real sign-ins)


async def _saver_audit(hub):
    return [(a["outcome"], a["refusal_code"]) for a in reversed(await hub.app.state.sso.list_audit(limit=500))
            if a["outcome"].startswith("saver_")]


async def _switch(hub, did, on, uid=h.UID):
    assert await hub.app.state.sso.set_saver(node_did=did, local_uid=uid, user_id=hub.owner_user_id, shown=on)


@pytest.mark.asyncio
async def test_the_same_refusal_is_written_once(hub):
    key = await h.pair(hub)
    answers = [await h.ask_key(hub, key) for _ in range(5)]
    assert [(r.status_code, r.json()["error"]) for r in answers] == [(403, "unlinked")] * 5
    assert await _saver_audit(hub) == [("saver_refused", "unlinked")]


@pytest.mark.asyncio
async def test_a_changed_code_is_written_and_a_key_clears_the_memory(hub):
    key = await h.pair(hub)
    await h.ask_key(hub, key)
    did = await h.link(hub, key, hub.owner_user_id, opted_in=False)
    await h.ask_key(hub, key)
    await h.ask_key(hub, key)
    assert await _saver_audit(hub) == [("saver_refused", "unlinked"), ("saver_refused", "not_opted_in")]
    await hub.app.state.sso.approve_device(user_id=hub.owner_user_id, node_did=did)
    assert (await h.ask_key(hub, key)).status_code == 200
    assert (await h.ask_key(hub, key)).status_code == 200
    await _switch(hub, did, False)
    await h.ask_key(hub, key)
    await _switch(hub, did, True)
    await h.ask_key(hub, key)
    await _switch(hub, did, False)
    await h.ask_key(hub, key)
    await h.ask_key(hub, key)
    assert (await _saver_audit(hub))[2:] == [
        ("saver_issued", None), ("saver_issued", None), ("saver_refused", "switched_off"),
        ("saver_issued", None), ("saver_refused", "switched_off")]


@pytest.mark.asyncio
async def test_two_accounts_on_one_computer_do_not_hide_each_other(hub):
    key = await h.pair(hub)
    for uid in (h.UID, 1001, h.UID, 1001):
        await h.ask_key(hub, key, uid=uid)
    assert await _saver_audit(hub) == [("saver_refused", "unlinked")] * 2


def test_the_memory_of_refusals_has_an_upper_limit(monkeypatch):
    from tinyagentos.routes import cluster_sso_saver as route

    monkeypatch.setattr(route, "_REMEMBERED", 3)
    memory: dict = {}
    assert all(route._is_news(memory, ("n", uid), "unlinked") for uid in range(10))
    assert len(memory) == 3
    assert not route._is_news(memory, ("n", 9), "unlinked")


@pytest.mark.asyncio
async def test_what_a_hub_without_the_route_answers(hub):
    """The node service reads exactly this body as "cannot", not "unpaired"."""
    key = await h.pair(hub)
    raw, headers = h.signed(key, "/api/cluster/sso/node-not-there", {"local_uid": h.UID, "nonce": "ab" * 16})
    async with h.bare_client(hub) as c:
        r = await c.post("/api/cluster/sso/node-not-there", content=raw, headers=headers)
    assert (r.status_code, r.json()) == (401, {"error": "Authentication required"})


async def _through_the_service(hub, tmp_path, key):
    """``op saver`` of the real node service against this hub."""
    from tinyagentos.worker.node_signin import NodeSigninService
    from tinyagentos.worker.pairing import save_signing_key

    save_signing_key(tmp_path / "node", key)
    async with h.bare_client(hub) as c:
        svc = NodeSigninService("https://pi", "taosdesktop", tmp_path / "node", tmp_path / "s.sock",
                                account_fn=lambda uid: "ann", http_client=c)
        return await svc._reply_for(h.UID, {"op": "saver"})


@pytest.mark.asyncio
async def test_a_refused_pairing_still_reads_unpaired(hub, tmp_path):
    await h.pair(hub)
    assert await _through_the_service(hub, tmp_path, secrets.token_bytes(32)) == {"error": "unpaired"}


@pytest.mark.asyncio
async def test_a_hub_without_the_route_reads_unavailable(hub, tmp_path, monkeypatch):
    from tinyagentos.worker import node_signin

    monkeypatch.setattr(node_signin, "SAVER_PATH", "/api/cluster/sso/node-not-there")
    key = await h.pair(hub)
    assert await _through_the_service(hub, tmp_path, key) == {"error": "remote_unavailable"}
