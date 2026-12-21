"""Tests for the cluster API routes."""
from __future__ import annotations

import hashlib
import hmac
import time
from unittest.mock import AsyncMock, patch

import pytest
from httpx import ASGITransport, AsyncClient


@pytest.fixture
def local_token_client(app) -> AsyncClient:
    """A test client presenting only the host local token (no admin session)."""
    local_token = app.state.auth.get_local_token()
    return AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://test",
        headers={"Authorization": f"Bearer {local_token}"},
    )


# ---------------------------------------------------------------------------
# Pairing helpers (shared with test_routes_cluster_pairing.py)
# ---------------------------------------------------------------------------

def _code_hash(code: str) -> str:
    return hashlib.sha256(code.encode()).hexdigest()


def sign_worker_request(
    key: bytes,
    name: str,
    method: str,
    path: str,
    body: bytes,
) -> dict:
    """Return the three HMAC auth headers for a worker request."""
    ts = str(int(time.time()))
    body_hash = hashlib.sha256(body).hexdigest()
    message = f"{ts}.{method.upper()}.{path}.{body_hash}".encode()
    sig = hmac.new(key, message, hashlib.sha256).hexdigest()
    return {
        "X-TAOS-Worker-Name": name,
        "X-TAOS-Timestamp": ts,
        "X-TAOS-Signature": sig,
    }


async def pair_worker(
    client: AsyncClient,
    app,
    name: str,
    url: str,
    platform: str = "linux",
    code: str = "test-pairing-code",
) -> bytes:
    """Drive announce -> confirm -> claim and return the signing key."""
    await app.state.cluster_pairing.init()
    ch = _code_hash(code)
    resp = await client.post(
        "/api/cluster/pairing/announce",
        json={"name": name, "url": url, "platform": platform, "code_hash": ch},
    )
    assert resp.status_code == 200, resp.text
    resp = await client.post(
        "/api/cluster/pairing/confirm",
        json={"name": name, "code": code},
    )
    assert resp.status_code == 200, resp.text
    resp = await client.post(
        "/api/cluster/pairing/claim",
        json={"name": name, "code": code},
    )
    assert resp.status_code == 200, resp.text
    return bytes.fromhex(resp.json()["signing_key"])


@pytest.mark.asyncio
async def test_worker_registration_api(client, app):
    key = await pair_worker(client, app, "test-worker", "http://192.168.1.50:9000")
    import json as _json
    reg_body = _json.dumps({
        "name": "test-worker",
        "url": "http://192.168.1.50:9000",
        "platform": "linux",
        "capabilities": ["chat", "embed"],
        "hardware": {"cpu": "Ryzen 9", "ram_gb": 64},
        "models": ["llama3"],
    }).encode()
    headers = sign_worker_request(key, "test-worker", "POST", "/api/cluster/workers", reg_body)
    resp = await client.post(
        "/api/cluster/workers",
        content=reg_body,
        headers={**headers, "content-type": "application/json"},
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "registered"
    assert data["name"] == "test-worker"

    # Verify it shows up in the list
    resp = await client.get("/api/cluster/workers")
    assert resp.status_code == 200
    workers = resp.json()
    assert len(workers) == 1
    assert workers[0]["name"] == "test-worker"
    assert workers[0]["status"] == "online"
    await app.state.cluster_pairing.close()


@pytest.mark.asyncio
async def test_heartbeat_api(client, app):
    import json as _json
    key = await pair_worker(client, app, "hb-worker", "http://10.0.0.1:9000")
    # Register first
    reg_body = _json.dumps({"name": "hb-worker", "url": "http://10.0.0.1:9000", "capabilities": ["chat"]}).encode()
    await client.post(
        "/api/cluster/workers",
        content=reg_body,
        headers={**sign_worker_request(key, "hb-worker", "POST", "/api/cluster/workers", reg_body), "content-type": "application/json"},
    )

    # Send heartbeat
    hb_body = _json.dumps({"name": "hb-worker", "load": 0.42, "models": ["phi3"]}).encode()
    resp = await client.post(
        "/api/cluster/heartbeat",
        content=hb_body,
        headers={**sign_worker_request(key, "hb-worker", "POST", "/api/cluster/heartbeat", hb_body), "content-type": "application/json"},
    )
    assert resp.status_code == 200
    assert resp.json()["status"] == "ok"

    # Verify updated values
    resp = await client.get("/api/cluster/workers")
    w = resp.json()[0]
    assert w["load"] == 0.42
    assert w["models"] == ["phi3"]
    await app.state.cluster_pairing.close()


@pytest.mark.asyncio
async def test_heartbeat_unknown_worker(client, app):
    import json as _json
    # Pair so the HMAC gate passes, but never register so the heartbeat 404s
    key = await pair_worker(client, app, "ghost", "http://10.0.0.99:9000")
    hb_body = _json.dumps({"name": "ghost"}).encode()
    resp = await client.post(
        "/api/cluster/heartbeat",
        content=hb_body,
        headers={**sign_worker_request(key, "ghost", "POST", "/api/cluster/heartbeat", hb_body), "content-type": "application/json"},
    )
    assert resp.status_code == 404
    await app.state.cluster_pairing.close()


@pytest.mark.asyncio
async def test_unregister_worker(client, app):
    import json as _json
    key = await pair_worker(client, app, "temp-worker", "http://10.0.0.2:9000")
    reg_body = _json.dumps({"name": "temp-worker", "url": "http://10.0.0.2:9000"}).encode()
    await client.post(
        "/api/cluster/workers",
        content=reg_body,
        headers={**sign_worker_request(key, "temp-worker", "POST", "/api/cluster/workers", reg_body), "content-type": "application/json"},
    )
    resp = await client.delete("/api/cluster/workers/temp-worker")
    assert resp.status_code == 200
    assert resp.json()["status"] == "removed"

    # Verify gone
    resp = await client.get("/api/cluster/workers")
    assert len(resp.json()) == 0
    await app.state.cluster_pairing.close()


@pytest.mark.asyncio
async def test_unregister_worker_clears_agent_pin(client, app):
    import json as _json
    key = await pair_worker(client, app, "pin-worker", "http://10.0.0.7:9000")
    reg_body = _json.dumps({"name": "pin-worker", "url": "http://10.0.0.7:9000"}).encode()
    await client.post(
        "/api/cluster/workers",
        content=reg_body,
        headers={**sign_worker_request(key, "pin-worker", "POST", "/api/cluster/workers", reg_body), "content-type": "application/json"},
    )
    # Seed an agent pinned to this worker
    app.state.config.agents.append({
        "name": "pinned-agent",
        "host": "10.0.0.5",
        "qmd_index": "test",
        "remote": "pin-worker",
        "placement_source": "user",
        "status": "running",
    })
    resp = await client.delete("/api/cluster/workers/pin-worker")
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "removed"
    assert data["unpinned_agents"] == ["pinned-agent"]
    agent = next(a for a in app.state.config.agents if a["name"] == "pinned-agent")
    assert "remote" not in agent
    assert "placement_source" not in agent
    assert agent["host"] == ""
    assert agent["status"] == "failed"
    assert "pin-worker" in agent["placement_error"]
    await app.state.cluster_pairing.close()


@pytest.mark.asyncio
async def test_unregister_other_worker_keeps_pin(client, app):
    import json as _json
    key_a = await pair_worker(client, app, "keep-a", "http://10.0.0.7:9000")
    reg_a = _json.dumps({"name": "keep-a", "url": "http://10.0.0.7:9000"}).encode()
    await client.post(
        "/api/cluster/workers",
        content=reg_a,
        headers={**sign_worker_request(key_a, "keep-a", "POST", "/api/cluster/workers", reg_a), "content-type": "application/json"},
    )
    key_b = await pair_worker(client, app, "keep-b", "http://10.0.0.8:9000", code="other-code-a")
    reg_b = _json.dumps({"name": "keep-b", "url": "http://10.0.0.8:9000"}).encode()
    await client.post(
        "/api/cluster/workers",
        content=reg_b,
        headers={**sign_worker_request(key_b, "keep-b", "POST", "/api/cluster/workers", reg_b), "content-type": "application/json"},
    )
    # Seed an agent pinned to keep-a
    app.state.config.agents.append({
        "name": "pinned-agent",
        "host": "10.0.0.5",
        "qmd_index": "test",
        "remote": "keep-a",
        "placement_source": "user",
        "status": "running",
    })
    resp = await client.delete("/api/cluster/workers/keep-b")
    assert resp.status_code == 200
    data = resp.json()
    assert data["unpinned_agents"] == []
    agent = next(a for a in app.state.config.agents if a["name"] == "pinned-agent")
    assert agent["remote"] == "keep-a"
    assert agent["placement_source"] == "user"
    assert agent["host"] == "10.0.0.5"
    await app.state.cluster_pairing.close()


@pytest.mark.asyncio
async def test_offline_worker_keeps_pin(client, app):
    import json as _json
    key = await pair_worker(client, app, "down-worker", "http://10.0.0.9:9000")
    reg_body = _json.dumps({"name": "down-worker", "url": "http://10.0.0.9:9000"}).encode()
    await client.post(
        "/api/cluster/workers",
        content=reg_body,
        headers={**sign_worker_request(key, "down-worker", "POST", "/api/cluster/workers", reg_body), "content-type": "application/json"},
    )
    # Seed an agent pinned to this worker
    app.state.config.agents.append({
        "name": "pinned-agent",
        "host": "10.0.0.5",
        "qmd_index": "test",
        "remote": "down-worker",
        "placement_source": "user",
        "status": "running",
    })
    # Mark the worker offline directly (NOT unregistered) -- agent pin must survive
    cluster = app.state.cluster_manager
    worker = cluster.get_worker("down-worker")
    assert worker is not None
    worker.status = "offline"
    agent = next(a for a in app.state.config.agents if a["name"] == "pinned-agent")
    assert agent["remote"] == "down-worker"
    assert agent["placement_source"] == "user"
    assert agent["host"] == "10.0.0.5"
    await app.state.cluster_pairing.close()


@pytest.mark.asyncio
async def test_unregister_unknown_worker(client, app):
    await app.state.cluster_pairing.init()
    resp = await client.delete("/api/cluster/workers/ghost")
    assert resp.status_code == 404
    await app.state.cluster_pairing.close()


@pytest.mark.asyncio
async def test_unregister_with_local_token_403(local_token_client, client, app):
    """Local token must be rejected for deregister — only admin session is allowed."""
    await app.state.cluster_pairing.init()
    # First pair a worker using the admin client
    key = await pair_worker(client, app, "local-token-worker", "http://10.0.0.2:9000")
    # Now try to deregister with local token only (no admin session)
    resp = await local_token_client.delete(
        "/api/cluster/workers/local-token-worker",
    )
    assert resp.status_code == 403, f"Expected 403, got {resp.status_code}: {resp.text}"
    await app.state.cluster_pairing.close()


@pytest.mark.asyncio
async def test_unregister_with_admin_session_200(client, app):
    """Signed-in admin must be able to deregister."""
    import json as _json
    # Client fixture already has admin session; register then deregister
    key = await pair_worker(client, app, "admin-worker", "http://10.0.0.2:9000")
    reg_body = _json.dumps({"name": "admin-worker", "url": "http://10.0.0.2:9000"}).encode()
    await client.post(
        "/api/cluster/workers",
        content=reg_body,
        headers={**sign_worker_request(key, "admin-worker", "POST", "/api/cluster/workers", reg_body), "content-type": "application/json"},
    )
    # Admin session already set via client fixture, so delete should succeed
    resp = await client.delete("/api/cluster/workers/admin-worker")
    assert resp.status_code == 200, f"Expected 200, got {resp.status_code}: {resp.text}"
    assert resp.json()["status"] == "removed"
    await app.state.cluster_pairing.close()


@pytest.mark.asyncio
async def test_capabilities_api(client, app):
    import json as _json
    key1 = await pair_worker(client, app, "w1", "http://10.0.0.1:9000")
    reg1 = _json.dumps({"name": "w1", "url": "http://10.0.0.1:9000", "capabilities": ["chat", "embed"]}).encode()
    await client.post(
        "/api/cluster/workers", content=reg1,
        headers={**sign_worker_request(key1, "w1", "POST", "/api/cluster/workers", reg1), "content-type": "application/json"},
    )
    key2 = await pair_worker(client, app, "w2", "http://10.0.0.2:9000", code="other-code")
    reg2 = _json.dumps({"name": "w2", "url": "http://10.0.0.2:9000", "capabilities": ["chat", "tts"]}).encode()
    await client.post(
        "/api/cluster/workers", content=reg2,
        headers={**sign_worker_request(key2, "w2", "POST", "/api/cluster/workers", reg2), "content-type": "application/json"},
    )

    resp = await client.get("/api/cluster/capabilities")
    assert resp.status_code == 200
    caps = resp.json()
    assert "chat" in caps
    assert sorted(caps["chat"]) == ["w1", "w2"]
    assert caps["embed"] == ["w1"]
    assert caps["tts"] == ["w2"]
    await app.state.cluster_pairing.close()


@pytest.mark.asyncio
async def test_worker_registration_includes_kv_quant(client, app):
    import json as _json
    key = await pair_worker(client, app, "quant-worker", "http://10.0.0.9:9000")
    reg_body = _json.dumps({
        "name": "quant-worker",
        "url": "http://10.0.0.9:9000",
        "kv_cache_quant_support": ["fp16", "turboquant-k3v2"],
    }).encode()
    resp = await client.post(
        "/api/cluster/workers", content=reg_body,
        headers={**sign_worker_request(key, "quant-worker", "POST", "/api/cluster/workers", reg_body), "content-type": "application/json"},
    )
    assert resp.status_code == 200

    resp = await client.get("/api/cluster/workers")
    workers = resp.json()
    assert len(workers) == 1
    assert workers[0]["kv_cache_quant_support"] == ["fp16", "turboquant-k3v2"]
    await app.state.cluster_pairing.close()


@pytest.mark.asyncio
async def test_worker_registration_kv_quant_defaults_fp16(client, app):
    """A worker that doesn't send kv_cache_quant_support gets ["fp16"] by default."""
    import json as _json
    key = await pair_worker(client, app, "legacy-worker", "http://10.0.0.8:9000")
    reg_body = _json.dumps({
        "name": "legacy-worker",
        "url": "http://10.0.0.8:9000",
        # no kv_cache_quant_support field
    }).encode()
    resp = await client.post(
        "/api/cluster/workers", content=reg_body,
        headers={**sign_worker_request(key, "legacy-worker", "POST", "/api/cluster/workers", reg_body), "content-type": "application/json"},
    )
    assert resp.status_code == 200

    resp = await client.get("/api/cluster/workers")
    workers = resp.json()
    assert workers[0]["kv_cache_quant_support"] == ["fp16"]
    await app.state.cluster_pairing.close()


@pytest.mark.asyncio
async def test_heartbeat_updates_kv_quant(client, app):
    import json as _json
    key = await pair_worker(client, app, "kv-worker", "http://10.0.0.7:9000")
    reg_body = _json.dumps({
        "name": "kv-worker",
        "url": "http://10.0.0.7:9000",
        "kv_cache_quant_support": ["fp16"],
    }).encode()
    await client.post(
        "/api/cluster/workers", content=reg_body,
        headers={**sign_worker_request(key, "kv-worker", "POST", "/api/cluster/workers", reg_body), "content-type": "application/json"},
    )

    hb_body = _json.dumps({
        "name": "kv-worker",
        "load": 0.1,
        "kv_cache_quant_support": ["fp16", "turboquant-k3v2"],
    }).encode()
    resp = await client.post(
        "/api/cluster/heartbeat", content=hb_body,
        headers={**sign_worker_request(key, "kv-worker", "POST", "/api/cluster/heartbeat", hb_body), "content-type": "application/json"},
    )
    assert resp.status_code == 200

    resp = await client.get("/api/cluster/workers")
    w = resp.json()[0]
    assert "turboquant-k3v2" in w["kv_cache_quant_support"]
    await app.state.cluster_pairing.close()


@pytest.mark.asyncio
async def test_kv_quant_options_empty_cluster(client):
    resp = await client.get("/api/cluster/kv-quant-options")
    assert resp.status_code == 200
    data = resp.json()
    assert "options" in data
    assert data["options"] == ["fp16"]


@pytest.mark.asyncio
async def test_kv_quant_options_all_fp16(client, app):
    import json as _json
    for i in range(2):
        name = f"w{i}"
        url = f"http://10.0.1.{i}:9000"
        code = f"code-w{i}"
        key = await pair_worker(client, app, name, url, code=code)
        reg_body = _json.dumps({"name": name, "url": url, "kv_cache_quant_support": ["fp16"]}).encode()
        await client.post(
            "/api/cluster/workers", content=reg_body,
            headers={**sign_worker_request(key, name, "POST", "/api/cluster/workers", reg_body), "content-type": "application/json"},
        )
    resp = await client.get("/api/cluster/kv-quant-options")
    data = resp.json()
    assert data["options"] == ["fp16"]
    await app.state.cluster_pairing.close()


@pytest.mark.asyncio
async def test_kv_quant_options_mixed_cluster(client, app):
    import json as _json
    key_plain = await pair_worker(client, app, "plain", "http://10.0.2.1:9000")
    reg_plain = _json.dumps({"name": "plain", "url": "http://10.0.2.1:9000", "kv_cache_quant_support": ["fp16"]}).encode()
    await client.post(
        "/api/cluster/workers", content=reg_plain,
        headers={**sign_worker_request(key_plain, "plain", "POST", "/api/cluster/workers", reg_plain), "content-type": "application/json"},
    )
    key_tq = await pair_worker(client, app, "turboquant", "http://10.0.2.2:9000", code="tq-code")
    reg_tq = _json.dumps({"name": "turboquant", "url": "http://10.0.2.2:9000", "kv_cache_quant_support": ["fp16", "turboquant-k3v2"]}).encode()
    await client.post(
        "/api/cluster/workers", content=reg_tq,
        headers={**sign_worker_request(key_tq, "turboquant", "POST", "/api/cluster/workers", reg_tq), "content-type": "application/json"},
    )
    resp = await client.get("/api/cluster/kv-quant-options")
    data = resp.json()
    assert "fp16" in data["options"]
    assert "turboquant-k3v2" in data["options"]
    await app.state.cluster_pairing.close()


# ---------------------------------------------------------------------------
# incus-enroll endpoint
# ---------------------------------------------------------------------------

async def _signed_enroll(client, key, name, incus_url, token):
    """POST a HMAC-signed incus-enroll request the way the worker does."""
    import json as _json
    path = f"/api/cluster/workers/{name}/incus-enroll"
    body = _json.dumps({"incus_url": incus_url, "token": token}).encode()
    headers = {
        **sign_worker_request(key, name, "POST", path, body),
        "content-type": "application/json",
    }
    return await client.post(path, content=body, headers=headers)


@pytest.mark.asyncio
async def test_incus_enroll_unsigned_rejected(client):
    """No HMAC headers -> 401 before the worker is even looked up."""
    resp = await client.post(
        "/api/cluster/workers/ghost-worker/incus-enroll",
        json={"incus_url": "https://10.0.0.5:8443", "token": "abc123"},
    )
    assert resp.status_code == 401


@pytest.mark.asyncio
async def test_incus_enroll_worker_not_registered(client, app):
    """404 when the worker is paired (so the request is signable) but never registered."""
    key = await pair_worker(client, app, "ghost-worker", "https://10.0.0.5:9000")
    resp = await _signed_enroll(client, key, "ghost-worker", "https://10.0.0.5:8443", "abc123")
    assert resp.status_code == 404
    assert "not registered" in resp.json()["error"]
    await app.state.cluster_pairing.close()


@pytest.mark.asyncio
async def test_incus_enroll_name_mismatch_rejected(client, app):
    """A worker signing for a different worker's name -> 403."""
    key = await pair_worker(client, app, "worker-a", "https://10.0.0.7:9000")
    # Sign for worker-a but POST to worker-b's enroll path.
    import json as _json
    path = "/api/cluster/workers/worker-b/incus-enroll"
    body = _json.dumps({"incus_url": "https://10.0.0.7:8443", "token": "t"}).encode()
    headers = {
        **sign_worker_request(key, "worker-a", "POST", path, body),
        "content-type": "application/json",
    }
    resp = await client.post(path, content=body, headers=headers)
    assert resp.status_code == 403
    await app.state.cluster_pairing.close()


@pytest.mark.asyncio
async def test_incus_enroll_success(client, app):
    """Happy path: paired + registered worker signs the enroll -> 200."""
    import json as _json
    key = await pair_worker(client, app, "pi-worker", "http://10.0.0.5:9000")
    reg_body = _json.dumps({"name": "pi-worker", "url": "http://10.0.0.5:9000"}).encode()
    await client.post(
        "/api/cluster/workers", content=reg_body,
        headers={**sign_worker_request(key, "pi-worker", "POST", "/api/cluster/workers", reg_body), "content-type": "application/json"},
    )

    mock_remote_add = AsyncMock(return_value={"success": True, "output": ""})
    with patch("tinyagentos.containers.remote_add", mock_remote_add):
        resp = await _signed_enroll(client, key, "pi-worker", "https://10.0.0.5:8443", "tok-xyz")

    assert resp.status_code == 200
    assert resp.json() == {"ok": True}
    mock_remote_add.assert_awaited_once_with(
        "pi-worker", "https://10.0.0.5:8443", token="tok-xyz"
    )
    await app.state.cluster_pairing.close()


@pytest.mark.asyncio
async def test_incus_enroll_passes_project_to_remote_add(client, app):
    """A restricted worker key names its project; the remote defaults to it."""
    import json as _json
    key = await pair_worker(client, app, "pi-worker", "http://10.0.0.5:9000")
    reg_body = _json.dumps({"name": "pi-worker", "url": "http://10.0.0.5:9000"}).encode()
    await client.post(
        "/api/cluster/workers", content=reg_body,
        headers={**sign_worker_request(key, "pi-worker", "POST", "/api/cluster/workers", reg_body), "content-type": "application/json"},
    )
    body = _json.dumps({"incus_url": "https://10.0.0.5:8443", "token": "tok-xyz",
                        "incus_project": "taos"}).encode()
    path = "/api/cluster/workers/pi-worker/incus-enroll"
    mock_remote_add = AsyncMock(return_value={"success": True, "output": ""})
    with patch("tinyagentos.containers.remote_add", mock_remote_add):
        resp = await client.post(path, content=body, headers={
            **sign_worker_request(key, "pi-worker", "POST", path, body),
            "content-type": "application/json"})
    assert resp.status_code == 200
    mock_remote_add.assert_awaited_once_with(
        "pi-worker", "https://10.0.0.5:8443", token="tok-xyz", project="taos"
    )
    await app.state.cluster_pairing.close()


@pytest.mark.asyncio
async def test_incus_enroll_remote_add_failure(client, app):
    """remote_add returns failure -> endpoint returns 500 with error text."""
    import json as _json
    key = await pair_worker(client, app, "flaky-worker", "http://10.0.0.6:9000")
    reg_body = _json.dumps({"name": "flaky-worker", "url": "http://10.0.0.6:9000"}).encode()
    await client.post(
        "/api/cluster/workers", content=reg_body,
        headers={**sign_worker_request(key, "flaky-worker", "POST", "/api/cluster/workers", reg_body), "content-type": "application/json"},
    )

    mock_remote_add = AsyncMock(return_value={
        "success": False,
        "output": "certificate rejected",
    })
    with patch("tinyagentos.containers.remote_add", mock_remote_add):
        resp = await _signed_enroll(client, key, "flaky-worker", "https://10.0.0.6:8443", "bad-tok")

    assert resp.status_code == 500
    data = resp.json()
    assert data["ok"] is False
    assert "certificate rejected" in data["error"]
    await app.state.cluster_pairing.close()


# ---------------------------------------------------------------------------
# install-targets endpoint — tier_id and friendly_name (Task 11)
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_install_targets_includes_controller_with_tier_id(client):
    resp = await client.get("/api/cluster/install-targets")
    assert resp.status_code == 200
    data = resp.json()
    assert isinstance(data, list)
    local = next(t for t in data if t["name"] == "local")
    assert local["type"] == "local"
    assert local["label"] == "This controller"
    assert "tier_id" in local
    # Controller's tier comes from app.state.hardware_profile — accept any
    # non-empty string; specific value depends on the host running tests.
    assert isinstance(local["tier_id"], str) and local["tier_id"]
    assert "friendly_name" in local
    assert local["friendly_name"] == "Controller"


@pytest.mark.asyncio
async def test_install_targets_remote_includes_tier_id(app, client, monkeypatch):
    # Register a fake worker so /api/cluster/workers has something with a
    # tier_id we control.
    # WorkerInfo.hardware is a plain dict (worker agent sends raw hardware data).
    # Use ram_mb + a npu string so worker_tier_id() produces a non-empty arm-npu-*gb id.
    from tinyagentos.cluster.worker_protocol import WorkerInfo
    cluster = app.state.cluster_manager
    fake_worker = WorkerInfo(
        name="orange-pi",
        url="https://192.168.1.10:8443",
        hardware={
            "ram_mb": 16384,
            "npu": {"type": "rk3588"},
            "cpu": {"arch": "aarch64"},
            "gpu": {},
        },
        status="online",
    )
    cluster._workers["orange-pi"] = fake_worker  # noqa: SLF001

    # Pretend an incus remote with the same name is registered.
    async def fake_remote_list():
        return [{"name": "orange-pi", "addr": "https://192.168.1.10:8443",
                 "protocol": "incus"}]
    monkeypatch.setattr(
        "tinyagentos.containers.remote_list", fake_remote_list
    )

    resp = await client.get("/api/cluster/install-targets")
    assert resp.status_code == 200
    data = resp.json()
    pi = next((t for t in data if t["name"] == "orange-pi"), None)
    assert pi is not None
    assert pi["type"] == "remote"
    assert pi["addr"] == "https://192.168.1.10:8443"
    # tier_id should be derived from the worker's hardware via
    # _potential_capabilities — exact value depends on registry, but
    # the key must be present and non-empty.
    assert "tier_id" in pi
    assert isinstance(pi["tier_id"], str) and pi["tier_id"]
    assert pi["friendly_name"] == "orange-pi"


@pytest.mark.asyncio
async def test_install_targets_matches_remote_to_worker_by_url_host(app, client, monkeypatch):
    """When the incus remote name (e.g. 'fedora-worker') doesn't equal the
    cluster worker name (e.g. 'fedora-host'), the install-target lookup
    must still link them via URL hostname so the box doesn't show as
    'unknown hardware'."""
    from tinyagentos.cluster.worker_protocol import WorkerInfo
    cluster = app.state.cluster_manager
    cluster._workers["fedora-host"] = WorkerInfo(  # noqa: SLF001
        name="fedora-host",
        url="https://192.168.6.108:8443",
        hardware={
            "ram_mb": 65536,
            "cpu": {"arch": "x86_64"},
            "gpu": {"type": "nvidia", "vram_mb": 16384, "cuda": True},
        },
        status="online",
    )

    async def fake_remote_list():
        return [{"name": "fedora-worker", "addr": "https://192.168.6.108:8443",
                 "protocol": "incus"}]
    monkeypatch.setattr(
        "tinyagentos.containers.remote_list", fake_remote_list
    )

    resp = await client.get("/api/cluster/install-targets")
    assert resp.status_code == 200
    data = resp.json()
    fedora = next((t for t in data if t["name"] == "fedora-worker"), None)
    assert fedora is not None
    assert fedora["hardware_known"] is True, fedora
    assert fedora["tier_id"] not in ("", "unknown"), fedora


# ---------------------------------------------------------------------------
# Worker auto-update: deploy-connection classification (taOS #1690)
# ---------------------------------------------------------------------------

async def _register_online_worker(app, name="gpu-box", url="http://gpu-box:9000"):
    from tinyagentos.cluster.worker_protocol import WorkerInfo
    await app.state.cluster_manager.register_worker(
        WorkerInfo(name=name, url=url, capabilities=["chat"],
                   load=0.0, status="online", platform="linux")
    )


def _client_raising(exc):
    """An httpx.AsyncClient stand-in whose .post always raises *exc*."""
    class _Raising:
        def __init__(self, *a, **k):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return False

        async def post(self, *a, **k):
            raise exc

    return _Raising


@pytest.mark.asyncio
async def test_update_worker_restart_disconnect_reports_updating(client, app, monkeypatch):
    """The deploy request blocks until update-worker restarts the worker, which
    drops the connection (RemoteProtocolError). That is the happy path: the
    update was accepted, so the route must return 200 status='updating' and
    keep the worker draining, not cancel the drain and return 502."""
    import httpx as _httpx
    await _register_online_worker(app)
    monkeypatch.setattr(
        _httpx, "AsyncClient",
        _client_raising(_httpx.RemoteProtocolError("server disconnected during restart")),
    )

    resp = await client.post("/api/cluster/workers/gpu-box/update")
    assert resp.status_code == 200, resp.text
    assert resp.json()["status"] == "updating"
    # Drain must remain active so the monitor loop completes it on re-register.
    assert app.state.cluster_manager.get_worker("gpu-box").status == "draining"


@pytest.mark.asyncio
async def test_update_worker_connect_error_cancels_drain(client, app, monkeypatch):
    """Connection refused means the worker is unreachable and the update was
    never delivered: the route must cancel the drain (worker keeps serving)
    and return 502, not silently leave it draining."""
    import httpx as _httpx
    await _register_online_worker(app)
    monkeypatch.setattr(
        _httpx, "AsyncClient",
        _client_raising(_httpx.ConnectError("connection refused")),
    )

    resp = await client.post("/api/cluster/workers/gpu-box/update")
    assert resp.status_code == 502, resp.text
    assert resp.json().get("drain_cancelled") is True
    # Drain was cancelled, so the worker is back online and still routable.
    assert app.state.cluster_manager.get_worker("gpu-box").status == "online"


# ---------------------------------------------------------------------------
# Rolling "update all workers" orchestration (taOS #1876)
# ---------------------------------------------------------------------------


async def _register_workers(app, *names):
    """Register multiple online workers for testing update-all.

    Adds workers directly to the cluster manager's internal dict to avoid
    spawning background model-promotion tasks that can accumulate across
    concurrent async tests and cause event-loop deadlocks.
    """
    from tinyagentos.cluster.worker_protocol import WorkerInfo
    cluster = app.state.cluster_manager
    for i, name in enumerate(names):
        cluster._workers[name] = WorkerInfo(  # noqa: SLF001
            name=name, url=f"http://{name}:9000",
            capabilities=["chat"],
            load=0.0, status="online", platform="linux",
        )


async def _fake_sleep(seconds):
    """No-op sleep for tests -- makes re-registration polling instant."""
    pass


async def _poll_job_status(client, job_id: str, timeout: float = 5.0) -> dict:
    """Poll GET /api/cluster/workers/update-all/<job_id> until completed or timeout."""
    import asyncio as _asyncio
    deadline = time.time() + timeout
    while time.time() < deadline:
        resp = await client.get(f"/api/cluster/workers/update-all/{job_id}")
        assert resp.status_code == 200, resp.text
        data = resp.json()
        if data.get("status") in ("completed", "failed"):
            return data
        await _asyncio.sleep(0.05)
    raise AssertionError(f"Job {job_id} did not complete within {timeout}s")


@pytest.mark.asyncio
async def test_update_all_workers_happy_path(client, app, monkeypatch):
    """Two online workers: both succeed via restart-disconnect, re-registration wait passes."""
    import asyncio as _asyncio
    await _register_workers(app, "w1", "w2")

    from tinyagentos.routes.cluster import _do_single_worker_update as _original_do

    call_order: list[str] = []

    async def _mock_do(cluster, worker):
        call_order.append(worker.name)
        worker.status = "draining"
        return {
            "success": True,
            "worker": worker.name,
            "status": "updating",
            "previous_status": "online",
            "drain_cancelled": False,
        }

    original_get_worker = app.state.cluster_manager.get_worker

    def _get_worker(name):
        w = original_get_worker(name)
        if w is not None and w.status == "draining":
            w.status = "online"
        return w

    monkeypatch.setattr(app.state.cluster_manager, "get_worker", _get_worker)
    monkeypatch.setattr(_asyncio, "sleep", _fake_sleep)
    monkeypatch.setattr(
        "tinyagentos.routes.cluster._do_single_worker_update",
        _mock_do,
    )

    resp = await client.post("/api/cluster/workers/update-all")
    assert resp.status_code == 202, resp.text
    data = resp.json()
    assert "job_id" in data
    job_id = data["job_id"]

    final = await _poll_job_status(client, job_id)
    assert sorted(final["updated"]) == ["w1", "w2"]
    assert final["failed"] == []
    assert final["total_targets"] == 2
    assert call_order == ["w1", "w2"]


@pytest.mark.asyncio
async def test_update_all_workers_one_fails_others_continue(client, app, monkeypatch):
    """w1 fails with ConnectError, w2 succeeds -- roll continues."""
    import asyncio as _asyncio
    await _register_workers(app, "w1", "w2")

    call_order: list[str] = []

    async def _mock_do(cluster, worker):
        call_order.append(worker.name)
        if worker.name == "w1":
            return {
                "success": False,
                "worker": "w1",
                "error": "Worker unreachable for update: test",
                "drain_cancelled": False,
            }
        worker.status = "draining"
        return {
            "success": True,
            "worker": worker.name,
            "status": "updating",
            "previous_status": "online",
            "drain_cancelled": False,
        }

    original_get_worker = app.state.cluster_manager.get_worker

    def _get_worker(name):
        w = original_get_worker(name)
        if w is not None and w.status == "draining":
            w.status = "online"
        return w

    monkeypatch.setattr(app.state.cluster_manager, "get_worker", _get_worker)
    monkeypatch.setattr(_asyncio, "sleep", _fake_sleep)
    monkeypatch.setattr(
        "tinyagentos.routes.cluster._do_single_worker_update",
        _mock_do,
    )

    resp = await client.post("/api/cluster/workers/update-all")
    assert resp.status_code == 202, resp.text
    data = resp.json()
    assert "job_id" in data
    job_id = data["job_id"]

    final = await _poll_job_status(client, job_id)
    assert final["updated"] == ["w2"]
    assert len(final["failed"]) == 1
    assert final["failed"][0]["name"] == "w1"
    assert "unreachable" in final["failed"][0]["error"]
    assert final["total_targets"] == 2
    assert call_order == ["w1", "w2"]


@pytest.mark.asyncio
async def test_update_all_workers_skips_local(client, app, monkeypatch):
    """The 'local' worker is never targeted for update."""
    import asyncio as _asyncio
    await _register_workers(app, "r1", "r2")
    from tinyagentos.cluster.worker_protocol import WorkerInfo
    app.state.cluster_manager._workers["local"] = WorkerInfo(  # noqa: SLF001
        name="local", url="http://localhost:9000",
        capabilities=["chat"], load=0.0, status="online", platform="linux",
    )

    async def _mock_do(cluster, worker):
        worker.status = "draining"
        return {"success": True, "worker": worker.name, "drain_cancelled": False}

    original_get_worker = app.state.cluster_manager.get_worker

    def _get_worker(name):
        w = original_get_worker(name)
        if w is not None and w.status == "draining":
            w.status = "online"
        return w

    monkeypatch.setattr(app.state.cluster_manager, "get_worker", _get_worker)
    monkeypatch.setattr(_asyncio, "sleep", _fake_sleep)
    monkeypatch.setattr(
        "tinyagentos.routes.cluster._do_single_worker_update",
        _mock_do,
    )

    resp = await client.post("/api/cluster/workers/update-all")
    assert resp.status_code == 202, resp.text
    data = resp.json()
    assert "job_id" in data
    final = await _poll_job_status(client, data["job_id"])
    assert sorted(final["updated"]) == ["r1", "r2"]
    assert "local" in final["skipped"]
    assert "local" not in final["updated"]


@pytest.mark.asyncio
async def test_update_all_workers_skips_offline(client, app, monkeypatch):
    """Offline workers are skipped, online workers are updated."""
    import asyncio as _asyncio
    await _register_workers(app, "online-1", "online-2")
    app.state.cluster_manager._workers["online-2"].status = "offline"  # noqa: SLF001

    async def _mock_do(cluster, worker):
        worker.status = "draining"
        return {"success": True, "worker": worker.name, "drain_cancelled": False}

    original_get_worker = app.state.cluster_manager.get_worker

    def _get_worker(name):
        w = original_get_worker(name)
        if w is not None and w.status == "draining":
            w.status = "online"
        return w

    monkeypatch.setattr(app.state.cluster_manager, "get_worker", _get_worker)
    monkeypatch.setattr(_asyncio, "sleep", _fake_sleep)
    monkeypatch.setattr(
        "tinyagentos.routes.cluster._do_single_worker_update",
        _mock_do,
    )

    resp = await client.post("/api/cluster/workers/update-all")
    assert resp.status_code == 202, resp.text
    data = resp.json()
    assert "job_id" in data
    final = await _poll_job_status(client, data["job_id"])
    assert final["updated"] == ["online-1"]
    assert "online-2" in final["skipped"]


@pytest.mark.asyncio
async def test_update_all_workers_no_online_workers(client, app):
    """When no online remote workers exist, return empty with a message."""
    resp = await client.post("/api/cluster/workers/update-all")
    assert resp.status_code == 202, resp.text
    data = resp.json()
    assert data["updated"] == []
    assert data["failed"] == []
    assert data["skipped"] == []
    assert data["total_targets"] == 0
    assert "no online" in data.get("message", "").lower()


@pytest.mark.asyncio
async def test_update_all_workers_draining_excluded_from_skipped(client, app, monkeypatch):
    """Draining workers are not counted as skipped -- they are mid-update."""
    import asyncio as _asyncio
    await _register_workers(app, "w1", "w2")
    app.state.cluster_manager._workers["w2"].status = "draining"  # noqa: SLF001

    async def _mock_do(cluster, worker):
        worker.status = "draining"
        return {"success": True, "worker": worker.name, "drain_cancelled": False}

    original_get_worker = app.state.cluster_manager.get_worker

    def _get_worker(name):
        w = original_get_worker(name)
        if w is not None and w.status == "draining" and name != "w2":
            w.status = "online"
        return w

    monkeypatch.setattr(app.state.cluster_manager, "get_worker", _get_worker)
    monkeypatch.setattr(_asyncio, "sleep", _fake_sleep)
    monkeypatch.setattr(
        "tinyagentos.routes.cluster._do_single_worker_update",
        _mock_do,
    )

    resp = await client.post("/api/cluster/workers/update-all")
    assert resp.status_code == 202, resp.text
    data = resp.json()
    assert "job_id" in data
    final = await _poll_job_status(client, data["job_id"])
    assert final["updated"] == ["w1"]
    assert "w2" not in final["skipped"]
    assert final["total_targets"] == 1


@pytest.mark.asyncio
async def test_update_all_workers_helper_exception_isolated(client, app, monkeypatch):
    """If _do_single_worker_update raises unexpectedly, roll continues."""
    import asyncio as _asyncio
    await _register_workers(app, "w1", "w2")

    call_order: list[str] = []

    async def _mock_do(cluster, worker):
        call_order.append(worker.name)
        if worker.name == "w1":
            raise RuntimeError("drain_worker exploded!")
        worker.status = "draining"
        return {
            "success": True,
            "worker": worker.name,
            "status": "updating",
            "previous_status": "online",
            "drain_cancelled": False,
        }

    original_get_worker = app.state.cluster_manager.get_worker

    def _get_worker(name):
        w = original_get_worker(name)
        if w is not None and w.status == "draining":
            w.status = "online"
        return w

    monkeypatch.setattr(app.state.cluster_manager, "get_worker", _get_worker)
    monkeypatch.setattr(_asyncio, "sleep", _fake_sleep)
    monkeypatch.setattr(
        "tinyagentos.routes.cluster._do_single_worker_update",
        _mock_do,
    )

    resp = await client.post("/api/cluster/workers/update-all")
    assert resp.status_code == 202, resp.text
    data = resp.json()
    assert "job_id" in data
    final = await _poll_job_status(client, data["job_id"])
    assert final["updated"] == ["w2"]
    assert len(final["failed"]) == 1
    assert final["failed"][0]["name"] == "w1"
    assert "RuntimeError" in final["failed"][0]["error"]
    assert final["total_targets"] == 2
    assert call_order == ["w1", "w2"]


@pytest.mark.asyncio
async def test_update_all_workers_re_register_timeout(client, app, monkeypatch):
    """When a worker never comes back online, the roll continues after timeout."""
    import asyncio as _asyncio
    await _register_workers(app, "w1", "w2")

    call_order: list[str] = []

    async def _mock_do(cluster, worker):
        call_order.append(worker.name)
        worker.status = "draining"
        return {
            "success": True,
            "worker": worker.name,
            "status": "updating",
            "previous_status": "online",
            "drain_cancelled": False,
        }

    monkeypatch.setattr(_asyncio, "sleep", _fake_sleep)
    monkeypatch.setattr(
        "tinyagentos.routes.cluster._do_single_worker_update",
        _mock_do,
    )

    resp = await client.post("/api/cluster/workers/update-all")
    assert resp.status_code == 202, resp.text
    data = resp.json()
    assert "job_id" in data
    final = await _poll_job_status(client, data["job_id"], timeout=2)
    assert sorted(final["updated"]) == ["w1", "w2"]
    assert final["failed"] == []
    assert final["total_targets"] == 2
    assert call_order == ["w1", "w2"]


@pytest.mark.asyncio
async def test_register_returns_409_when_controller_fenced(client, app):
    """A fenced controller must refuse registration with 409, not claim success."""
    import json as _json
    key = await pair_worker(client, app, "fenced-worker", "http://10.0.0.1:9000")
    app.state.cluster_manager._fenced = True
    reg_body = _json.dumps({
        "name": "fenced-worker",
        "url": "http://10.0.0.1:9000",
        "capabilities": ["chat"],
    }).encode()
    resp = await client.post(
        "/api/cluster/workers",
        content=reg_body,
        headers={**sign_worker_request(key, "fenced-worker", "POST", "/api/cluster/workers", reg_body), "content-type": "application/json"},
    )
    assert resp.status_code == 409, resp.text
    assert "fenced" in resp.json().get("error", "").lower()
    workers = (await client.get("/api/cluster/workers")).json()
    assert not any(w["name"] == "fenced-worker" for w in workers)
    app.state.cluster_manager._fenced = False
    await app.state.cluster_pairing.close()


@pytest.mark.asyncio
async def test_register_returns_409_when_generation_mismatch(client, app):
    """A worker echoing a stale generation must be refused with 409."""
    import json as _json
    key = await pair_worker(client, app, "stale-gen-worker", "http://10.0.0.2:9000")
    app.state.cluster_manager._generation = 999
    reg_body = _json.dumps({
        "name": "stale-gen-worker",
        "url": "http://10.0.0.2:9000",
        "capabilities": ["chat"],
        "generation": 1,
    }).encode()
    resp = await client.post(
        "/api/cluster/workers",
        content=reg_body,
        headers={**sign_worker_request(key, "stale-gen-worker", "POST", "/api/cluster/workers", reg_body), "content-type": "application/json"},
    )
    assert resp.status_code == 409, resp.text
    assert "generation" in resp.json().get("error", "").lower()
    workers = (await client.get("/api/cluster/workers")).json()
    assert not any(w["name"] == "stale-gen-worker" for w in workers)
    await app.state.cluster_pairing.close()


@pytest.mark.asyncio
async def test_update_all_workers_admin_gate_rejected(app, tmp_data_dir):
    """Unauthenticated callers are rejected with 401/403."""
    from httpx import ASGITransport, AsyncClient
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        resp = await client.post(
            "/api/cluster/workers/update-all",
            headers={"content-type": "application/json"},
        )
        assert resp.status_code in (401, 403)


@pytest.mark.asyncio
async def test_generation_echo_and_layer2_protection(client, app):
    """End-to-end: generation echo enables layer-2 split-brain protection.

    Before the fix: generation is absent from register/heartbeat responses,
    so the worker never echoes it, self._generation stays None, and the
    split-brain protection in manager.py:110-115, 294-299 never fires.

    After the fix: the controller echoes the current generation in both
    responses.  The worker can read it and send it back on heartbeats.
    When the controller's generation advances (e.g. via
    increment_generation()), a heartbeat carrying the stale generation
    is rejected by the layer-2 guard.
    """
    import json as _json

    from tinyagentos.cluster.worker_protocol import WorkerInfo

    # Initialise the worker registry store so persistence + generation
    # counter are available (taOS #640).
    await app.state.cluster_manager._registry_store.init()

    # Pair and register a worker
    key = await pair_worker(client, app, "gen-echo-worker", "http://192.168.1.1:9000")

    # ---- Register: verify generation is echoed ----
    reg_body = _json.dumps({"name": "gen-echo-worker", "url": "http://192.168.1.1:9000"}).encode()
    headers = sign_worker_request(key, "gen-echo-worker", "POST", "/api/cluster/workers", reg_body)
    resp = await client.post("/api/cluster/workers", content=reg_body, headers={**headers, "content-type": "application/json"})
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert data["status"] == "registered", data
    assert "generation" in data, f"Generation not echoed in register response: {data}"
    reg_generation = data["generation"]

    # ---- Heartbeat: verify generation is echoed back ----
    hb_body = _json.dumps({"name": "gen-echo-worker", "load": 0.3}).encode()
    headers = sign_worker_request(key, "gen-echo-worker", "POST", "/api/cluster/heartbeat", hb_body)
    resp = await client.post("/api/cluster/heartbeat", content=hb_body, headers={**headers, "content-type": "application/json"})
    assert resp.status_code == 200, resp.text
    hb_data = resp.json()
    assert hb_data["status"] == "ok", hb_data
    assert hb_data.get("generation") == reg_generation, (
        f"Generation not echoed in heartbeat response: got {hb_data.get('generation')}, "
        f"expected {reg_generation}"
    )

    # ---- Layer-2 protection: bump generation, send stale generation, verify rejection ----
    # Advance the controller's generation counter in the store so the previously-
    # valid generation is now stale.
    await app.state.cluster_manager._registry_store.increment_generation()
    await app.state.cluster_manager._registry_store.current_generation()
    # Sync the in-memory generation so the split-brain guard fires.
    app.state.cluster_manager._generation = await app.state.cluster_manager._registry_store.current_generation()

    # Send heartbeat with the old (now-stale) generation - layer-2 guard should reject it.
    stale_hb_body = _json.dumps({"name": "gen-echo-worker", "load": 0.3, "generation": reg_generation}).encode()
    headers = sign_worker_request(key, "gen-echo-worker", "POST", "/api/cluster/heartbeat", stale_hb_body)
    resp = await client.post("/api/cluster/heartbeat", content=stale_hb_body, headers={**headers, "content-type": "application/json"})
    # manager.heartbeat returns False when generation mismatch; route returns 404.
    assert resp.status_code == 404, f"Expected 404 (generation mismatch rejection), got {resp.status_code}: {resp.text}"
    assert "not registered" in resp.json().get("error", ""), f"Unexpected error message: {resp.json()}"
    await app.state.cluster_pairing.close()


@pytest.mark.asyncio
async def test_register_worker_null_ram_mb_does_not_crash_list_workers(client, app):
    """A registration payload with ram_mb=null must not cause list_workers
    to 500 via worker_tier_id doing None // 1024."""
    import json as _json

    key = await pair_worker(client, app, "null-ram-worker", "http://10.0.0.1:9000")
    reg_body = _json.dumps({
        "name": "null-ram-worker",
        "url": "http://10.0.0.1:9000",
        "hardware": {"ram_mb": None, "cpu": {"arch": "x86_64"}},
    }).encode()
    resp = await client.post(
        "/api/cluster/workers",
        content=reg_body,
        headers={**sign_worker_request(key, "null-ram-worker", "POST", "/api/cluster/workers", reg_body), "content-type": "application/json"},
    )
    assert resp.status_code == 200, resp.text

    resp = await client.get("/api/cluster/workers")
    assert resp.status_code == 200, resp.text
    data = resp.json()
    w = next((w for w in data if w["name"] == "null-ram-worker"), None)
    assert w is not None
    assert w["tier_id"] not in ("", "unknown"), f"tier_id should be derived, got {w['tier_id']!r}"
    await app.state.cluster_pairing.close()


@pytest.mark.asyncio
async def test_update_all_workers_returns_202_with_job_id_and_completes_in_background(client, app, monkeypatch):
    """Two fake workers whose update takes 2s each: POST returns <1s with a job
    id and the status route reports completion afterwards (R2-24)."""
    import asyncio as _asyncio

    await _register_workers(app, "w1", "w2")

    async def _mock_do(cluster, worker):
        await _asyncio.sleep(2)
        worker.status = "draining"
        return {
            "success": True,
            "worker": worker.name,
            "status": "updating",
            "previous_status": "online",
            "drain_cancelled": False,
        }

    # Make re-registration instant so the background job can finish quickly.
    original_get_worker = app.state.cluster_manager.get_worker

    def _get_worker(name):
        w = original_get_worker(name)
        if w is not None and w.status == "draining":
            w.status = "online"
        return w

    monkeypatch.setattr(app.state.cluster_manager, "get_worker", _get_worker)
    monkeypatch.setattr(
        "tinyagentos.routes.cluster._do_single_worker_update",
        _mock_do,
    )

    start = time.time()
    resp = await client.post("/api/cluster/workers/update-all")
    elapsed = time.time() - start

    assert resp.status_code == 202, resp.text
    data = resp.json()
    assert "job_id" in data, f"Expected job_id in response, got: {data}"
    job_id = data["job_id"]

    assert elapsed < 1.0, (
        f"POST /api/cluster/workers/update-all took {elapsed:.2f}s, expected <1s"
    )

    deadline = time.time() + 15
    final_status = None
    while time.time() < deadline:
        status_resp = await client.get(f"/api/cluster/workers/update-all/{job_id}")
        assert status_resp.status_code == 200, status_resp.text
        final_status = status_resp.json()
        if final_status.get("status") in ("completed", "failed"):
            break
        await _asyncio.sleep(0.2)

    assert final_status is not None
    assert final_status["status"] == "completed", final_status
    assert sorted(final_status["updated"]) == ["w1", "w2"]
    assert final_status["failed"] == []
    assert final_status["total_targets"] == 2


@pytest.mark.asyncio
async def test_update_all_workers_status_unknown_job_returns_404(client, app):
    """GET /api/cluster/workers/update-all/<unknown> returns 404."""
    resp = await client.get("/api/cluster/workers/update-all/does-not-exist")
    assert resp.status_code == 404, resp.text


@pytest.mark.asyncio
async def test_unauthenticated_get_workers_returns_minimal_projection(client, app):
    """Unauthenticated GET /api/cluster/workers must not expose sensitive fields.

    Red-test for S2-15: an unauthenticated caller must not receive url,
    worker_url, host_lan_ip, hardware, models, backends, kernel, version,
    live_token, or any other identifying/hardware detail.
    """
    import json as _json

    # Register a worker with full sensitive data via the admin client.
    key = await pair_worker(client, app, "secret-worker", "http://10.0.0.1:9000")
    reg_body = _json.dumps({
        "name": "secret-worker",
        "url": "http://10.0.0.1:9000",
        "platform": "linux",
        "capabilities": ["chat", "embed"],
        "hardware": {
            "cpu": {"model": "Ryzen 9", "arch": "x86_64"},
            "ram_gb": 64,
            "os": {"kernel": "6.1.0", "distro": "ubuntu", "version": "24.04"},
        },
        "models": ["llama3"],
        "host_lan_ip": "192.168.1.50",
        "worker_url": "http://secret-worker:9000",
        "backends": [{"name": "llama-cpp", "models": [{"name": "llama3"}]}],
        "live_token": True,
    }).encode()
    resp = await client.post(
        "/api/cluster/workers",
        content=reg_body,
        headers={**sign_worker_request(key, "secret-worker", "POST", "/api/cluster/workers", reg_body), "content-type": "application/json"},
    )
    assert resp.status_code == 200, resp.text

    # Hit the endpoint with a completely unauthenticated client (no cookies).
    async with AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://test",
    ) as anon_client:
        resp = await anon_client.get("/api/cluster/workers")
        assert resp.status_code == 200, resp.text
        workers = resp.json()
        assert len(workers) == 1
        w = workers[0]

        # Minimal projection must be present.
        assert w["name"] == "secret-worker"
        assert w["status"] == "online"
        assert "tier_id" in w

        # Sensitive fields must NOT be present.
        sensitive_fields = [
            "url",
            "worker_url",
            "host_lan_ip",
            "hardware",
            "models",
            "backends",
            "capabilities",
            "kernel",
            "version",
            "live_token",
            "revoked",
            "blocked",
            "last_heartbeat",
            "load",
            "platform",
            "potential_capabilities",
            "kv_cache_quant_support",
            "kv_cache_quant_k_support",
            "kv_cache_quant_v_support",
            "kv_cache_quant_boundary_layer_protect",
            "storage_cap_bytes",
            "storage_used_bytes",
            "bytes_deduped_total",
            "worker_lxc_image_version",
            "degraded",
            "degraded_reason",
            "free_vram_mb",
            "used_vram_mb",
            "available_models",
            "resources",
            "registered_at",
            "generation",
            "tls_cert_provider",
            "signing_key",
        ]
        for field in sensitive_fields:
            assert field not in w, f"sensitive field {field} leaked in unauthenticated response"

    await app.state.cluster_pairing.close()


@pytest.mark.asyncio
async def test_admin_get_workers_returns_full_record(client, app):
    """Authenticated admin GET /api/cluster/workers returns the full record."""
    import json as _json

    key = await pair_worker(client, app, "admin-worker", "http://10.0.0.2:9000")
    reg_body = _json.dumps({
        "name": "admin-worker",
        "url": "http://10.0.0.2:9000",
        "platform": "linux",
        "capabilities": ["chat"],
        "hardware": {
            "cpu": {"model": "Ryzen 9", "arch": "x86_64"},
            "ram_gb": 64,
            "os": {"kernel": "6.1.0", "distro": "ubuntu", "version": "24.04"},
        },
        "models": ["llama3"],
        "host_lan_ip": "192.168.1.51",
        "worker_url": "http://admin-worker:9000",
        "backends": [{"name": "llama-cpp", "models": [{"name": "llama3"}]}],
        "live_token": True,
    }).encode()
    resp = await client.post(
        "/api/cluster/workers",
        content=reg_body,
        headers={**sign_worker_request(key, "admin-worker", "POST", "/api/cluster/workers", reg_body), "content-type": "application/json"},
    )
    assert resp.status_code == 200, resp.text

    # The admin client has a session cookie, so it must receive the full record.
    resp = await client.get("/api/cluster/workers")
    assert resp.status_code == 200, resp.text
    workers = resp.json()
    assert len(workers) == 1
    w = workers[0]
    assert w["name"] == "admin-worker"
    assert w["url"] == "http://10.0.0.2:9000"
    assert w["host_lan_ip"] == "192.168.1.51"
    assert w["hardware"] is not None
    assert w["models"] == ["llama3"]
    assert w["backends"] is not None
    assert w["live_token"] is True
    assert w["status"] == "online"

    await app.state.cluster_pairing.close()
