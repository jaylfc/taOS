"""Reserved names are refused at pairing: they already mean the controller, or the computer itself."""
from __future__ import annotations

import pytest

from test_routes_cluster_pairing import _code_hash, pair_worker

_RESERVED = ["local", "controller", "localhost", "Local", "  CONTROLLER ", "\tLocalHost\n"]


@pytest.mark.asyncio
@pytest.mark.parametrize("name", _RESERVED)
async def test_announce_refuses_a_reserved_name(client, app, name):
    await app.state.cluster_pairing.init()
    resp = await client.post(
        "/api/cluster/pairing/announce",
        json={"name": name, "url": "http://w:1", "code_hash": _code_hash("c-1")},
    )
    assert resp.status_code == 400, resp.text
    assert "reserved" in resp.json()["error"]
    assert await app.state.cluster_pairing.pairing_state(name) is None


@pytest.mark.asyncio
@pytest.mark.parametrize("name", _RESERVED)
async def test_confirm_refuses_a_reserved_name_already_waiting(client, app, name):
    await app.state.cluster_pairing.init()
    await app.state.cluster_pairing.announce(name, "http://w:1", "linux", _code_hash("c-1"))
    resp = await client.post("/api/cluster/pairing/confirm", json={"name": name, "code": "c-1"})
    assert resp.status_code == 400, resp.text
    assert "reserved" in resp.json()["error"]
    assert await app.state.cluster_pairing.get_signing_key(name) is None


@pytest.mark.asyncio
@pytest.mark.parametrize("name", _RESERVED)
async def test_manual_claim_refuses_a_reserved_name(client, app, name):
    await app.state.cluster_pairing.init()
    await app.state.cluster_pairing.manual_authorize("http://w:1", "c-1", "admin")
    resp = await client.post("/api/cluster/pairing/manual-claim", json={"name": name, "code": "c-1"})
    assert resp.status_code == 400, resp.text
    assert "reserved" in resp.json()["error"]
    assert await app.state.cluster_pairing.get_signing_key(name) is None


@pytest.mark.asyncio
async def test_a_worker_already_paired_under_a_reserved_name_stays_paired(client, app):
    await app.state.cluster_pairing.init()
    store = app.state.cluster_pairing
    await store.announce("local", "http://w:1", "linux", _code_hash("c-1"))
    assert await store.confirm("local", "c-1", "admin")
    key = await store.claim("local", "c-1")
    assert key
    resp = await client.post("/api/cluster/pairing/announce",
                             json={"name": "local", "url": "http://w:1", "code_hash": _code_hash("c-2")})
    assert resp.status_code == 400
    assert await store.get_signing_key("local") == key


@pytest.mark.asyncio
async def test_a_name_that_only_contains_a_reserved_word_pairs(client, app):
    await app.state.cluster_pairing.init()
    assert await pair_worker(client, app, "localbox", "http://w:1")
