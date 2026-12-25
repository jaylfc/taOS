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
