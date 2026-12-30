"""Signed-in devices of the controller (job web-signed-in-devices)."""
from __future__ import annotations

import secrets

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient

from helpers.device_link_harness import admin_client, init_node_full
from helpers.two_nodes import close_node
from taos_test_csrf import csrf_event_hooks
from tinyagentos.cluster.identity import node_did_for


async def _setup_pi(tmp_path):
    node = await init_node_full("pi", tmp_path / "pi")
    pairing = node.app.state.cluster_pairing
    if getattr(pairing, "_db", None) is None:
        await pairing.init()
    from tinyagentos.cluster.worker_registry_store import WorkerRegistryStore
    wr = WorkerRegistryStore(node.data_dir / "cluster_workers.db")
    await wr.init()
    node.app.state.worker_registry = wr
    sso = node.app.state.sso
    if getattr(sso, "_db", None) is None:
        await sso.init()
    return node


async def _teardown(node):
    for attr in ("sso", "cluster_pairing", "worker_registry"):
        st = getattr(node.app.state, attr, None)
        if st is not None and getattr(st, "_db", None) is not None:
            await st.close()
    await close_node(node)


async def _pair(pi, name, *, paired_by=""):
    store = pi.app.state.cluster_pairing
    code = secrets.token_hex(4)
    await store.manual_authorize(f"http://{name}.ts.net:6970", code, paired_by=paired_by)
    got = await store.manual_claim(name, code)
    assert got is not None
    return got[0]


async def _make_member(pi):
    auth = pi.app.state.auth
    code = auth.add_user_invite("member", "admin")
    rec = auth.complete_invite("member", code, "Member", "", "testpass1234")
    return rec["id"]


def _member_client(pi, member_id):
    auth = pi.app.state.auth
    cookie = auth.create_session(user_id=member_id, long_lived=True)
    return AsyncClient(
        transport=ASGITransport(app=pi.asgi),
        base_url="http://pi",
        cookies={"taos_session": cookie},
        event_hooks=csrf_event_hooks(),
    )


@pytest_asyncio.fixture
async def pi(tmp_path):
    node = await _setup_pi(tmp_path)
    try:
        yield node
    finally:
        await _teardown(node)


@pytest.mark.asyncio
async def test_only_own_rows(pi):
    admin_id = pi.owner_user_id
    key = await _pair(pi, "phone-a")
    did_a = node_did_for("phone-a", key)
    sso = pi.app.state.sso
    await sso.approve_device(user_id=admin_id, node_did=did_a)
    await sso.set_node_link(node_did=did_a, local_uid=1000, user_id=admin_id)

    member_id = await _make_member(pi)
    key2 = await _pair(pi, "phone-b")
    did_b = node_did_for("phone-b", key2)
    await sso.approve_device(user_id=member_id, node_did=did_b)
    await sso.set_node_link(node_did=did_b, local_uid=1000, user_id=member_id)

    async with admin_client(pi) as c:
        r = await c.get("/api/settings/signed-in-devices")
    assert r.status_code == 200
    ids = [d["id"] for d in r.json()["devices"]]
    assert did_a in ids
    assert did_b not in ids


@pytest.mark.asyncio
async def test_paired_phone_never_registered_appears(pi):
    admin_id = pi.owner_user_id
    key = await _pair(pi, "phone")
    did = node_did_for("phone", key)
    sso = pi.app.state.sso
    await sso.approve_device(user_id=admin_id, node_did=did)
    await sso.set_node_link(node_did=did, local_uid=1000, user_id=admin_id)
    async with admin_client(pi) as c:
        r = await c.get("/api/settings/signed-in-devices")
    dev = [d for d in r.json()["devices"] if d["id"] == did][0]
    assert dev["kind"] == "device"
    assert dev["online"] is None
    assert set(dev.keys()) == {"id", "name", "kind", "signed_in_since", "last_sign_in", "active", "online"}


@pytest.mark.asyncio
async def test_remove_phone_signs_out_unpairs_next_issue_refused(pi):
    admin_id = pi.owner_user_id
    key = await _pair(pi, "phone", paired_by=admin_id)
    did = node_did_for("phone", key)
    sso = pi.app.state.sso
    await sso.approve_device(user_id=admin_id, node_did=did)
    await sso.set_node_link(node_did=did, local_uid=1000, user_id=admin_id)
    # issue a session through it
    token = pi.app.state.auth.create_session(user_id=admin_id, long_lived=False, user_agent="taOS-node-sso/1")
    await sso.record_issue(token=token, node_did=did, user_id=admin_id, username="admin", kind="desktop")
    assert pi.app.state.auth.validate_session(token, user_agent="taOS-node-sso/1") == admin_id

    async with admin_client(pi) as c:
        r = await c.delete(f"/api/settings/signed-in-devices/{did}")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body == {"removed": True, "unpaired": True, "still_worker": False, "key_kept": False}
    assert pi.app.state.auth.validate_session(token, user_agent="taOS-node-sso/1") is None

    # next node-issue refused (pairing key revoked)
    import json as _json
    import secrets as _secrets
    from tinyagentos.worker.pairing import sign_request_headers
    body_bytes = _json.dumps({"local_uid": 1000, "local_user": "user1000", "kind": "desktop", "nonce": _secrets.token_hex(16)}).encode()
    headers = sign_request_headers(key, "phone", "POST", "/api/cluster/sso/node-issue", body_bytes)
    headers["Content-Type"] = "application/json"
    async with AsyncClient(transport=ASGITransport(app=pi.asgi), base_url="http://pi") as c:
        resp = await c.post("/api/cluster/sso/node-issue", content=body_bytes, headers=headers)
    assert resp.status_code == 401


@pytest.mark.asyncio
async def test_worker_signed_out_stays_worker(pi):
    admin_id = pi.owner_user_id
    key = await _pair(pi, "worker1", paired_by=admin_id)
    did = node_did_for("worker1", key)
    # register as worker
    wr = pi.app.state.worker_registry
    await wr.upsert_worker({
        "name": "worker1",
        "url": "http://x",
        "hardware": "{}",
        "backends": "[]",
        "models": "[]",
        "available_models": "[]",
        "capabilities": "[]",
        "status": "online",
        "last_heartbeat": 0,
        "registered_at": 0,
        "load": 0.0,
        "platform": "linux",
        "tier_id": "",
        "potential_capabilities": "[]",
        "kv_cache_quant_support": '["fp16"]',
        "kv_cache_quant_k_support": '["fp16"]',
        "kv_cache_quant_v_support": '["fp16"]',
        "kv_cache_quant_boundary_layer_protect": 0,
        "worker_url": None,
        "signing_key": None,
        "tls_cert_provider": None,
        "host_lan_ip": None,
        "storage_cap_bytes": 0,
        "storage_used_bytes": 0,
        "bytes_deduped_total": 0,
        "worker_lxc_image_version": None,
        "degraded": 0,
        "degraded_reason": None,
        "free_vram_mb": None,
        "used_vram_mb": None,
    })
    sso = pi.app.state.sso
    await sso.approve_device(user_id=admin_id, node_did=did)
    await sso.set_node_link(node_did=did, local_uid=1000, user_id=admin_id)

    async with admin_client(pi) as c:
        r = await c.delete(f"/api/settings/signed-in-devices/{did}")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["removed"] is True
    assert body["still_worker"] is True
    assert body["unpaired"] is False
    # worker registry row remains
    rows = await wr.load_all()
    assert any(row.get("name") == "worker1" for row in rows)


@pytest.mark.asyncio
async def test_other_person_link_survives_and_key_stays(pi):
    admin_id = pi.owner_user_id
    member_id = await _make_member(pi)
    key = await _pair(pi, "phone", paired_by=admin_id)
    did = node_did_for("phone", key)
    sso = pi.app.state.sso
    # both linked
    await sso.approve_device(user_id=admin_id, node_did=did)
    await sso.set_node_link(node_did=did, local_uid=1000, user_id=admin_id)
    await sso.approve_device(user_id=member_id, node_did=did)
    await sso.set_node_link(node_did=did, local_uid=1001, user_id=member_id)

    async with admin_client(pi) as c:
        r = await c.delete(f"/api/settings/signed-in-devices/{did}")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["unpaired"] is False
    assert body["key_kept"] is True
    # member link remains
    assert await sso.has_node_link_for_user(node_did=did, user_id=member_id)
    # key still present
    assert await pi.app.state.cluster_pairing.get_signing_key("phone") is not None


@pytest.mark.asyncio
async def test_other_person_approval_keeps_key(pi):
    admin_id = pi.owner_user_id
    member_id = await _make_member(pi)
    key = await _pair(pi, "phone", paired_by=admin_id)
    did = node_did_for("phone", key)
    sso = pi.app.state.sso
    await sso.approve_device(user_id=admin_id, node_did=did)
    await sso.set_node_link(node_did=did, local_uid=1000, user_id=admin_id)
    # member approved but not linked
    await sso.approve_device(user_id=member_id, node_did=did)

    async with admin_client(pi) as c:
        r = await c.delete(f"/api/settings/signed-in-devices/{did}")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["key_kept"] is True
    assert body["unpaired"] is False
    assert await pi.app.state.cluster_pairing.get_signing_key("phone") is not None


@pytest.mark.asyncio
async def test_other_person_device_404(pi):
    member_id = await _make_member(pi)
    key = await _pair(pi, "phone-m")
    did = node_did_for("phone-m", key)
    sso = pi.app.state.sso
    await sso.approve_device(user_id=member_id, node_did=did)
    await sso.set_node_link(node_did=did, local_uid=1000, user_id=member_id)

    async with admin_client(pi) as c:
        rget = await c.get("/api/settings/signed-in-devices")
        ids = [d["id"] for d in rget.json()["devices"]]
        assert did not in ids
        rdel = await c.delete(f"/api/settings/signed-in-devices/{did}")
    assert rdel.status_code == 404


@pytest.mark.asyncio
async def test_not_pairer_key_kept(pi):
    member_id = await _make_member(pi)
    # paired by admin (paired_by=""), caller is member (non-admin)
    key = await _pair(pi, "phone", paired_by=pi.owner_user_id)
    did = node_did_for("phone", key)
    sso = pi.app.state.sso
    await sso.approve_device(user_id=member_id, node_did=did)
    await sso.set_node_link(node_did=did, local_uid=1000, user_id=member_id)

    async with _member_client(pi, member_id) as c:
        r = await c.delete(f"/api/settings/signed-in-devices/{did}")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["key_kept"] is True
    assert body["unpaired"] is False


@pytest.mark.asyncio
async def test_agent_and_host_token_403(pi):
    admin_id = pi.owner_user_id
    key = await _pair(pi, "phone")
    did = node_did_for("phone", key)
    sso = pi.app.state.sso
    await sso.approve_device(user_id=admin_id, node_did=did)
    await sso.set_node_link(node_did=did, local_uid=1000, user_id=admin_id)

    from helpers.device_link_harness import agent_token
    atok = await agent_token(pi, "gate-agent")
    # host token
    host_token = pi.app.state.auth.get_local_token()

    for token in (atok, host_token):
        headers = {"Authorization": f"Bearer {token}"}
        async with AsyncClient(transport=ASGITransport(app=pi.asgi), base_url="http://pi", headers=headers) as c:
            rg = await c.get("/api/settings/signed-in-devices")
            rd = await c.delete(f"/api/settings/signed-in-devices/{did}")
        assert rg.status_code == 403
        assert rd.status_code == 403


@pytest.mark.asyncio
async def test_no_secret_in_answers(pi):
    admin_id = pi.owner_user_id
    key = await _pair(pi, "phone")
    did = node_did_for("phone", key)
    sso = pi.app.state.sso
    await sso.approve_device(user_id=admin_id, node_did=did)
    await sso.set_node_link(node_did=did, local_uid=1000, user_id=admin_id)
    token = pi.app.state.auth.create_session(user_id=admin_id, long_lived=False, user_agent="taOS-node-sso/1")
    await sso.record_issue(token=token, node_did=did, user_id=admin_id, username="admin", kind="desktop")

    async with admin_client(pi) as c:
        r = await c.get("/api/settings/signed-in-devices")
        assert r.status_code == 200
        for d in r.json()["devices"]:
            assert set(d.keys()) == {"id", "name", "kind", "signed_in_since", "last_sign_in", "active", "online"}
            # no secret-like values
            for v in d.values():
                if isinstance(v, str):
                    assert "token" not in v.lower()
        r2 = await c.delete(f"/api/settings/signed-in-devices/{did}")
        assert set(r2.json().keys()) == {"removed", "unpaired", "still_worker", "key_kept"}


async def _signed_in(pi, name, *, user_id=None, paired_by=None):
    """A paired device that is approved by and linked to a person: (key, its id)."""
    user_id = user_id or pi.owner_user_id
    key = await _pair(pi, name, paired_by=user_id if paired_by is None else paired_by)
    did = node_did_for(name, key)
    await pi.app.state.sso.approve_device(user_id=user_id, node_did=did)
    await pi.app.state.sso.set_node_link(node_did=did, local_uid=1000, user_id=user_id)
    return key, did


async def _issue(pi, key, name):
    import json

    from tinyagentos.worker.pairing import sign_request_headers
    body = json.dumps({"local_uid": 1000, "local_user": "u", "kind": "desktop",
                       "nonce": secrets.token_hex(16)}).encode()
    headers = sign_request_headers(key, name, "POST", "/api/cluster/sso/node-issue", body)
    headers["Content-Type"] = "application/json"
    async with AsyncClient(transport=ASGITransport(app=pi.asgi), base_url="http://pi") as c:
        return await c.post("/api/cluster/sso/node-issue", content=body, headers=headers)


@pytest.mark.asyncio
async def test_a_failed_registry_read_keeps_the_key(pi, monkeypatch):
    key, did = await _signed_in(pi, "phone")

    async def broken():
        raise RuntimeError("disk")
    monkeypatch.setattr(pi.app.state.worker_registry, "load_all", broken)
    async with admin_client(pi) as c:
        listed = (await c.get("/api/settings/signed-in-devices")).json()["devices"]
        r = await c.delete(f"/api/settings/signed-in-devices/{did}")
    assert [d["kind"] for d in listed] == ["device"]
    assert (r.json()["unpaired"], r.json()["key_kept"]) == (False, True)
    assert await pi.app.state.cluster_pairing.get_signing_key("phone") == key


@pytest.mark.asyncio
async def test_a_failed_look_at_others_keeps_the_key_but_signs_out(pi, monkeypatch):
    key, did = await _signed_in(pi, "phone")
    assert (await _issue(pi, key, "phone")).status_code == 200

    async def broken(**_kw):
        raise RuntimeError("disk")
    monkeypatch.setattr(pi.app.state.sso, "others_use_node", broken)
    async with admin_client(pi) as c:
        r = await c.delete(f"/api/settings/signed-in-devices/{did}")
    assert (r.status_code, r.json()["key_kept"]) == (200, True)
    assert await pi.app.state.sso.live_tokens(node_did=did, user_id=pi.owner_user_id) == []
    assert await pi.app.state.cluster_pairing.get_signing_key("phone") == key


@pytest.mark.asyncio
async def test_removing_the_old_id_leaves_a_newer_pairing_alone(pi):
    _old, old_did = await _signed_in(pi, "phone")
    await pi.app.state.cluster_pairing.revoke("phone")
    new_key, new_did = await _signed_in(pi, "phone")
    assert new_did != old_did
    async with admin_client(pi) as c:
        r = await c.delete(f"/api/settings/signed-in-devices/{old_did}")
        left = [d["id"] for d in (await c.get("/api/settings/signed-in-devices")).json()["devices"]]
    assert (r.json()["unpaired"], r.json()["key_kept"]) == (True, True)
    assert left == [new_did]
    assert await pi.app.state.cluster_pairing.get_signing_key("phone") == new_key


@pytest.mark.asyncio
async def test_a_session_issued_during_the_removal_is_dead(pi, monkeypatch):
    key, did = await _signed_in(pi, "phone")
    sso, auth = pi.app.state.sso, pi.app.state.auth
    record, tokens = sso.record_issue, []

    async def removed_meanwhile(**kw):
        # The whole removal lands between the check of the approval and the record.
        tokens.append(kw["token"])
        async with admin_client(pi) as c:
            gone = await c.delete(f"/api/settings/signed-in-devices/{did}")
            assert gone.status_code == 200
        await record(**kw)
    monkeypatch.setattr(sso, "record_issue", removed_meanwhile)
    r = await _issue(pi, key, "phone")
    assert (r.status_code, r.json()["error"]) == (403, "removed")
    assert auth.validate_session(tokens[0], user_agent="taOS-node-sso/1") is None


async def _asked_and_approved(pi, name):
    """A paired device whose first sign-in the owner has just approved: (key, id)."""
    key = await _pair(pi, name, paired_by=pi.owner_user_id)
    assert (await _issue(pi, key, name)).json()["error"] == "pending_approval"
    did = node_did_for(name, key)
    req = await pi.app.state.sso.get_link_request(node_did=did, local_uid=1000)
    async with admin_client(pi) as c:
        r = await c.post(f"/api/decisions/{req['decision_id']}/answer", json={"value": "approve"})
        assert r.status_code == 200, r.text
    return key, did


@pytest.mark.asyncio
async def test_a_removal_is_not_undone_by_a_sign_in_that_had_read_the_request(pi, monkeypatch):
    key, did = await _asked_and_approved(pi, "phone")
    sso, store = pi.app.state.sso, pi.app.state.decision_store
    get = store.get

    async def removed_meanwhile(decision_id):
        answer = await get(decision_id)
        await sso.remove_device_approval(user_id=pi.owner_user_id, node_did=did)
        await sso.remove_node_links_for_user(node_did=did, user_id=pi.owner_user_id)
        return answer
    monkeypatch.setattr(store, "get", removed_meanwhile)
    r = await _issue(pi, key, "phone")
    assert (r.status_code, r.json()["error"]) == (403, "removed")
    assert await sso.get_node_link(node_did=did, local_uid=1000) is None
    assert not await sso.is_device_approved(user_id=pi.owner_user_id, node_did=did)
    assert await sso.live_tokens(node_did=did) == []


@pytest.mark.asyncio
async def test_two_first_sign_ins_at_once_both_work(pi):
    import asyncio
    key, did = await _asked_and_approved(pi, "phone")
    answers = await asyncio.gather(_issue(pi, key, "phone"), _issue(pi, key, "phone"))
    assert [a.status_code for a in answers] == [200, 200], [a.text for a in answers]
    assert await pi.app.state.sso.get_node_link(node_did=did, local_uid=1000) == pi.owner_user_id


@pytest.mark.asyncio
async def test_a_removal_that_was_cut_short_can_be_done_again(pi, monkeypatch):
    key, did = await _signed_in(pi, "phone")
    token = (await _issue(pi, key, "phone")).json()["session"]
    sso, auth = pi.app.state.sso, pi.app.state.auth
    look = sso.live_tokens

    async def broken(**_kw):
        raise RuntimeError("disk")
    monkeypatch.setattr(sso, "live_tokens", broken)
    async with admin_client(pi) as c:
        with pytest.raises(RuntimeError):
            await c.delete(f"/api/settings/signed-in-devices/{did}")
        monkeypatch.setattr(sso, "live_tokens", look)
        assert auth.validate_session(token, user_agent="taOS-node-sso/1") == pi.owner_user_id
        listed = (await c.get("/api/settings/signed-in-devices")).json()["devices"]
        assert [(d["id"], d["active"]) for d in listed] == [(did, True)]
        assert (await c.delete(f"/api/settings/signed-in-devices/{did}")).status_code == 200
        assert (await c.get("/api/settings/signed-in-devices")).json()["devices"] == []
    assert auth.validate_session(token, user_agent="taOS-node-sso/1") is None


@pytest.mark.asyncio
async def test_a_device_whose_session_ran_out_is_not_signed_in_now(pi):
    key, _did = await _signed_in(pi, "phone")
    token = (await _issue(pi, key, "phone")).json()["session"]
    auth = pi.app.state.auth
    async with admin_client(pi) as c:
        assert (await c.get("/api/settings/signed-in-devices")).json()["devices"][0]["active"] is True
        auth._sessions[token] = {**auth._sessions[token], "expires_at": 1.0}
        assert (await c.get("/api/settings/signed-in-devices")).json()["devices"][0]["active"] is False


@pytest.mark.asyncio
async def test_a_name_of_the_longest_length_is_removed_completely(pi):
    name = "a" * 105
    key, did = await _signed_in(pi, name)
    assert len(did) == 129
    member = await _make_member(pi)
    sso = pi.app.state.sso
    await sso.set_node_link(node_did=did, local_uid=1001, user_id=member)
    assert (await _issue(pi, key, name)).status_code == 200
    assert await sso.others_use_node(node_did=did, user_id=pi.owner_user_id)
    async with admin_client(pi) as c:
        listed = (await c.get("/api/settings/signed-in-devices")).json()["devices"]
        assert [d["id"] for d in listed] == [did] and listed[0]["last_sign_in"]
        r = await c.delete(f"/api/settings/signed-in-devices/{did}")
        assert (await c.get("/api/settings/signed-in-devices")).json()["devices"] == []
    assert r.json()["key_kept"] is True
    assert await sso.get_node_link(node_did=did, local_uid=1000) is None
    assert await sso.get_node_link(node_did=did, local_uid=1001) == member
