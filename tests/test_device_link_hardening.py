"""Device-link hardening: caller rules, link bundles, URL policy, replay scope.

Each test names a refusal the controller must make. They drive the real
routes and middleware through the shared three-controller harness.
"""
from __future__ import annotations

import os
import secrets
import time

import httpx
import pytest
import pytest_asyncio
from helpers.device_link_harness import (
    admin_client,
    agent_token,
    bearer_client,
    close_mesh,
    link,
    make_mesh,
    url_of,
)

SETTINGS = "/api/settings/device-link"


@pytest_asyncio.fixture
async def mesh3(tmp_path):
    nodes, mesh, http_client = await make_mesh(tmp_path)
    try:
        yield (*nodes, mesh)
    finally:
        await close_mesh(nodes, http_client)


def _sign(dl, *, domain, payload, recipient_did, **kw):
    try:
        return dl.sign_envelope(domain=domain, payload=payload, recipient_did=recipient_did, **kw)
    except TypeError:  # RED-PHASE-ONLY: pre-hardening signature
        return dl.sign_envelope(domain=domain, payload=payload, **kw)


async def _outbound_token(sender, peer_did) -> str:
    row = await sender.app.state.device_link._get_peer_raw(peer_did)
    return row["outbound_token"]


async def _wire_post(sender, receiver, path, *, domain, payload, recipient_did, token, **kw):
    env = _sign(sender.app.state.device_link, domain=domain, payload=payload, recipient_did=recipient_did, **kw)
    async with bearer_client(receiver, token) as c:
        return await c.post(f"/api/device-link/v1/{path}", json=env)


# --------------------------------------------------------------------------
# Caller rules: only a signed-in owner session may manage links
# --------------------------------------------------------------------------

_ROUTES = [
    ("GET", "/identity", None),
    ("GET", "/peers", None),
    ("POST", "/peers", {
        "peer_did": "dl-aaaaaaaaaaaaaaaa", "base_url": "https://peer.example.com",
        "pubkey_pem": "-----BEGIN PUBLIC KEY-----\nMCowBQYDK2VwAyEAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=\n-----END PUBLIC KEY-----",
        "inbound_token": "x" * 40, "outbound_token": "y" * 40,
        "bundle": {}, "my_base_url": "https://me.example.com",
    }),
    ("POST", "/bundles", {"base_url": "https://me.example.com"}),
    ("PATCH", "/peers/dl-aaaaaaaaaaaaaaaa", {"send_enabled": True}),
    ("DELETE", "/peers/dl-aaaaaaaaaaaaaaaa", None),
    ("POST", "/flush", None),
]


@pytest.mark.asyncio
async def test_agent_token_is_refused_on_every_link_route(mesh3):
    a, *_ = mesh3
    tok = await agent_token(a)
    async with bearer_client(a, tok) as c:
        for method, path, body in _ROUTES:
            r = await c.request(method, SETTINGS + path, json=body)
            assert r.status_code == 403, (method, path, r.status_code, r.text)


@pytest.mark.asyncio
async def test_host_local_token_is_refused_on_every_link_route(mesh3):
    a, *_ = mesh3
    tok = a.app.state.auth.get_local_token()
    async with bearer_client(a, tok) as c:
        for method, path, body in _ROUTES:
            r = await c.request(method, SETTINGS + path, json=body)
            assert r.status_code == 403, (method, path, r.status_code, r.text)


@pytest.mark.asyncio
async def test_agent_cannot_enable_mirroring_for_an_existing_link(mesh3):
    a, b, _c, _m = mesh3
    _a_did, b_did = await link(a, b, send=False, receive=False)
    tok = await agent_token(a)
    async with bearer_client(a, tok) as c:
        r = await c.patch(f"{SETTINGS}/peers/{b_did}", json={"send_enabled": True})
    assert r.status_code == 403, r.text
    peer = await a.app.state.device_link.get_peer(b_did)
    assert peer["send_enabled"] is False


# --------------------------------------------------------------------------
# Link bundle: key bound to device id, single-use bootstrap, no typed tokens
# --------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_typed_tokens_and_keys_are_not_accepted_for_a_link(mesh3):
    a, b, _c, _m = mesh3
    idb = b.app.state.device_link.identity()
    async with admin_client(a) as c:
        r = await c.post(f"{SETTINGS}/peers", json={
            "peer_did": idb["device_id"], "name": "b", "base_url": url_of(b),
            "pubkey_pem": idb["pubkey_pem"], "inbound_token": "typed-token-0001",
            "outbound_token": "typed-token-0002",
        })
    assert r.status_code == 422, r.text
    assert await a.app.state.device_link.list_peers() == []


@pytest.mark.asyncio
async def test_bundle_binds_device_id_to_key_and_pairs_both_ends(mesh3):
    a, b, _c, _m = mesh3
    a_did, b_did = await link(a, b, send=False, receive=False)
    pa = await a.app.state.device_link.get_peer(b_did)
    pb = await b.app.state.device_link.get_peer(a_did)
    assert pa["pubkey_pem"].strip() == b.app.state.device_link.pubkey_pem.strip()
    assert pb["pubkey_pem"].strip() == a.app.state.device_link.pubkey_pem.strip()
    assert pa["send_enabled"] is False and pa["receive_enabled"] is False


@pytest.mark.asyncio
async def test_bootstrap_token_redeems_once(mesh3):
    a, b, c, _m = mesh3
    async with admin_client(a) as ca, admin_client(b) as cb, admin_client(c) as cc:
        bundle = (await ca.post(f"{SETTINGS}/bundles", json={"base_url": url_of(a)})).json()["bundle"]
        first = await cb.post(f"{SETTINGS}/peers", json={"bundle": bundle, "my_base_url": url_of(b)})
        assert first.status_code == 201, first.text
        second = await cc.post(f"{SETTINGS}/peers", json={"bundle": bundle, "my_base_url": url_of(c)})
    assert second.status_code in (400, 403, 409), second.text
    assert len(await a.app.state.device_link.list_peers()) == 1


@pytest.mark.asyncio
async def test_expired_bootstrap_token_is_refused(mesh3):
    a, b, _c, _m = mesh3
    async with admin_client(a) as ca, admin_client(b) as cb:
        bundle = (await ca.post(f"{SETTINGS}/bundles", json={"base_url": url_of(a)})).json()["bundle"]
        dl = a.app.state.device_link
        await dl._db.execute("UPDATE device_link_bootstraps SET expires_at = ?", (int(time.time()) - 5,))
        await dl._db.commit()
        r = await cb.post(f"{SETTINGS}/peers", json={"bundle": bundle, "my_base_url": url_of(b)})
    assert r.status_code in (400, 403, 409), r.text
    assert await dl.list_peers() == []


@pytest.mark.asyncio
async def test_tampered_bundle_is_refused(mesh3):
    a, b, _c, _m = mesh3
    async with admin_client(a) as ca, admin_client(b) as cb:
        bundle = (await ca.post(f"{SETTINGS}/bundles", json={"base_url": url_of(a)})).json()["bundle"]
        bundle["payload"]["base_url"] = "https://elsewhere.example.com"
        r = await cb.post(f"{SETTINGS}/peers", json={"bundle": bundle, "my_base_url": url_of(b)})
    assert r.status_code in (400, 403, 422), r.text
    assert await b.app.state.device_link.list_peers() == []


@pytest.mark.asyncio
async def test_redeem_refuses_a_device_id_that_does_not_match_its_key(mesh3):
    a, b, _c, _m = mesh3
    async with admin_client(a) as ca:
        bundle = (await ca.post(f"{SETTINGS}/bundles", json={"base_url": url_of(a)})).json()["bundle"]
    dl_b = b.app.state.device_link
    env = _sign(
        dl_b, domain="taos-device-link-link-redeem-v1", recipient_did=a.app.state.device_link.device_id,
        payload={"bootstrap_token": bundle["payload"]["bootstrap_token"], "pubkey_pem": dl_b.pubkey_pem,
                 "base_url": url_of(b), "name": "b", "inbound_token": secrets.token_urlsafe(32)},
    )
    env["sender_did"] = "dl-0000000000000000"
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=a.asgi), base_url="http://node-a") as c:
        r = await c.post("/api/device-link/v1/link/redeem", json=env)
    assert r.status_code in (400, 401, 403), r.text
    assert await a.app.state.device_link.list_peers() == []


@pytest.mark.asyncio
async def test_a_controller_cannot_link_to_itself(mesh3):
    a, *_ = mesh3
    async with admin_client(a) as ca:
        bundle = (await ca.post(f"{SETTINGS}/bundles", json={"base_url": url_of(a)})).json()["bundle"]
        r = await ca.post(f"{SETTINGS}/peers", json={"bundle": bundle, "my_base_url": url_of(a)})
    assert r.status_code in (400, 403, 409, 422), r.text
    assert await a.app.state.device_link.list_peers() == []


@pytest.mark.asyncio
async def test_relink_never_swaps_the_stored_key_or_tokens(mesh3):
    a, b, _c, _m = mesh3
    a_did, b_did = await link(a, b, send=False, receive=False)
    before = await a.app.state.device_link._get_peer_raw(b_did)
    async with admin_client(a) as ca, admin_client(b) as cb:
        bundle = (await ca.post(f"{SETTINGS}/bundles", json={"base_url": url_of(a)})).json()["bundle"]
        r = await cb.post(f"{SETTINGS}/peers", json={"bundle": bundle, "my_base_url": url_of(b)})
    assert r.status_code == 409, r.text
    after = await a.app.state.device_link._get_peer_raw(b_did)
    assert after["pubkey_pem"] == before["pubkey_pem"]
    assert after["inbound_token_hash"] == before["inbound_token_hash"]
    assert after["outbound_token"] == before["outbound_token"]


# --------------------------------------------------------------------------
# Peer URL policy
# --------------------------------------------------------------------------


_BAD_URLS = [
    "http://127.0.0.1:6969",
    "http://localhost:6969",
    "http://[::1]:6969",
    "http://node-a.ts.net/some/path",
    "http://node-a.ts.net/?q=1",
    "http://node-a.ts.net/#frag",
    "https://user:pw@peer.example.com",
    "http://peer.local",
    "http://intranet",
    "http://thing.internal",
    "http://thing.test",
    "http://192.168.1.20:6969",
    "http://[fe80::1]:6969",
    "http://169.254.169.254",
    "https://127.0.0.1",
    "https://[::1]",
    "ftp://peer.example.com",
]


@pytest.mark.asyncio
async def test_base_url_policy_refuses_unsafe_targets(mesh3):
    a, *_ = mesh3
    async with admin_client(a) as c:
        for bad in _BAD_URLS:
            r = await c.post(f"{SETTINGS}/bundles", json={"base_url": bad})
            assert r.status_code == 422, (bad, r.status_code, r.text)


_GOOD_URLS = [
    "http://node-a.ts.net",
    "http://node-a.ts.net:6969/",
    "http://100.64.1.2:6969",
    "http://[fd7a:115c:a1e0::1]:6969",
    "https://peer.example.com",
    "https://10.0.0.5:6969",
]


@pytest.mark.asyncio
async def test_base_url_policy_accepts_tailnet_and_https(mesh3):
    a, *_ = mesh3
    async with admin_client(a) as c:
        for good in _GOOD_URLS:
            r = await c.post(f"{SETTINGS}/bundles", json={"base_url": good})
            assert r.status_code == 200, (good, r.status_code, r.text)


# --------------------------------------------------------------------------
# Envelopes name their recipient
# --------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_envelope_for_another_controller_is_refused_as_wrong_recipient(mesh3):
    a, b, c, _m = mesh3
    a_did, b_did = await link(a, b)
    _a2, c_did = await link(a, c)
    b_c = await link(b, c)  # b <-> c link so b holds a token for c
    _ = b_c
    tok_b_to_c = await _outbound_token(b, c.app.state.device_link.device_id)
    r = await _wire_post(
        b, c, "notifications", domain="taos-device-link-notifications-v1",
        payload={"origin_did": b.app.state.device_link.device_id, "items": []},
        recipient_did=a_did, token=tok_b_to_c,
    )
    assert r.status_code == 403 and r.json()["error"] == "wrong_recipient", r.text


# --------------------------------------------------------------------------
# Wire routes: one signed-request gate, public paths enumerated
# --------------------------------------------------------------------------


def test_every_wire_route_is_declared_and_exempt_paths_match():
    from tinyagentos.auth_middleware import _is_exempt
    from tinyagentos.device_link_wire import PUBLIC_WIRE_PATHS, SIGNED_WIRE_DOMAINS
    from tinyagentos.routes.device_link import wire_router

    declared = set(SIGNED_WIRE_DOMAINS) | set(PUBLIC_WIRE_PATHS)
    routes = {r.path for r in wire_router.routes}
    assert routes == declared
    for path in routes:
        assert _is_exempt("POST", path)
    assert not _is_exempt("POST", "/api/device-link/v1/unlisted")
    assert not _is_exempt("POST", "/api/device-link/v1/")


@pytest.mark.asyncio
async def test_bad_bearer_flood_from_one_client_is_rate_limited(mesh3):
    a, *_ = mesh3
    codes = []
    async with bearer_client(a, "not-a-real-token") as c:
        for _ in range(45):
            r = await c.post("/api/device-link/v1/notifications", json={})
            codes.append(r.status_code)
    assert 429 in codes
    assert codes[0] == 401


# --------------------------------------------------------------------------
# Inbound content limits and storage
# --------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_mirrored_timestamp_and_sizes_are_clamped(mesh3):
    a, b, _c, _m = mesh3
    a_did, b_did = await link(a, b)
    tok = await _outbound_token(a, b_did)
    far = int(time.time()) + 10 * 86400
    r = await _wire_post(
        a, b, "notifications", domain="taos-device-link-notifications-v1",
        payload={"origin_did": a_did, "items": [
            {"origin_id": "1", "title": "t" * 5000, "message": "m" * 100000, "timestamp": far},
        ]}, recipient_did=b.app.state.device_link.device_id, token=tok,
    )
    assert r.status_code == 200, r.text
    rows = await b.app.state.notifications.list(user_id=b.owner_user_id)
    assert len(rows) == 1
    assert rows[0]["timestamp"] <= time.time() + 120
    assert len(rows[0]["title"]) <= 300
    assert len(rows[0]["message"]) <= 4000


@pytest.mark.asyncio
async def test_link_database_is_private_to_the_service_user(mesh3):
    a, *_ = mesh3
    mode = os.stat(a.app.state.device_link.db_path).st_mode & 0o777
    assert mode & 0o077 == 0, oct(mode)
