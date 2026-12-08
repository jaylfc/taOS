"""Tests for cluster redundancy API routes."""
from __future__ import annotations

import hashlib
import hmac
import json
import time

import pytest
from httpx import ASGITransport, AsyncClient


@pytest.fixture
def local_token_client(app, client) -> AsyncClient:
    """A test client presenting only the host local token (no admin session).
    
    Depends on `client` fixture to ensure stores are initialized.
    """
    local_token = app.state.auth.get_local_token()
    return AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://test",
        headers={"Authorization": f"Bearer {local_token}"},
    )


@pytest.fixture
def no_auth_client(app, client) -> AsyncClient:
    """A test client with no authentication.
    
    Depends on `client` fixture to ensure stores are initialized.
    """
    return AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://test",
    )


# The `client` fixture from conftest.py already provides a signed-in owner session


# ---------------------------------------------------------------------------
# RED tests: owner-session-only gate (must FAIL before fix)
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_owner_session_only_get_policy(local_token_client, no_auth_client):
    """Agent tokens, registry tokens, and device bearers MUST get 403 on GET /policy."""
    # Local token (valid but not a session) gets 403
    resp = await local_token_client.get("/api/cluster/redundancy/policy")
    assert resp.status_code == 403, f"Expected 403 for local_token, got {resp.status_code}: {resp.text}"
    # No auth gets 401
    resp = await no_auth_client.get("/api/cluster/redundancy/policy")
    assert resp.status_code == 401, f"Expected 401 for no_auth, got {resp.status_code}: {resp.text}"


@pytest.mark.asyncio
async def test_owner_session_only_put_policy(local_token_client, no_auth_client):
    """Agent tokens, registry tokens, and device bearers MUST get 403 on PUT /policy."""
    body = {"home_priority": ["node-1"], "bus_priority": ["node-2"]}
    resp = await local_token_client.put("/api/cluster/redundancy/policy", json=body)
    assert resp.status_code == 403, f"Expected 403 for local_token, got {resp.status_code}: {resp.text}"
    resp = await no_auth_client.put("/api/cluster/redundancy/policy", json=body)
    assert resp.status_code == 401, f"Expected 401 for no_auth, got {resp.status_code}: {resp.text}"


@pytest.mark.asyncio
async def test_owner_session_only_get_status(local_token_client, no_auth_client):
    """Agent tokens, registry tokens, and device bearers MUST get 403 on GET /status."""
    resp = await local_token_client.get("/api/cluster/redundancy/status")
    assert resp.status_code == 403, f"Expected 403 for local_token, got {resp.status_code}: {resp.text}"
    resp = await no_auth_client.get("/api/cluster/redundancy/status")
    assert resp.status_code == 401, f"Expected 401 for no_auth, got {resp.status_code}: {resp.text}"


@pytest.mark.asyncio
async def test_owner_session_only_post_targets(local_token_client, no_auth_client):
    """Agent tokens, registry tokens, and device bearers MUST get 403 on POST /targets."""
    body = {
        "name": "Test Target",
        "kind": "local_mount",
        "location_ref": "/mnt/backup",
    }
    resp = await local_token_client.post("/api/cluster/redundancy/targets", json=body)
    assert resp.status_code == 403, f"Expected 403 for local_token, got {resp.status_code}: {resp.text}"
    resp = await no_auth_client.post("/api/cluster/redundancy/targets", json=body)
    assert resp.status_code == 401, f"Expected 401 for no_auth, got {resp.status_code}: {resp.text}"


@pytest.mark.asyncio
async def test_owner_session_only_patch_target(local_token_client, no_auth_client):
    """Agent tokens, registry tokens, and device bearers MUST get 403 on PATCH /targets/{id}."""
    body = {"name": "Updated"}
    resp = await local_token_client.patch("/api/cluster/redundancy/targets/some-id", json=body)
    assert resp.status_code == 403, f"Expected 403 for local_token, got {resp.status_code}: {resp.text}"
    resp = await no_auth_client.patch("/api/cluster/redundancy/targets/some-id", json=body)
    assert resp.status_code == 401, f"Expected 401 for no_auth, got {resp.status_code}: {resp.text}"


@pytest.mark.asyncio
async def test_owner_session_only_delete_target(local_token_client, no_auth_client):
    """Agent tokens, registry tokens, and device bearers MUST get 403 on DELETE /targets/{id}."""
    resp = await local_token_client.delete("/api/cluster/redundancy/targets/some-id")
    assert resp.status_code == 403, f"Expected 403 for local_token, got {resp.status_code}: {resp.text}"
    resp = await no_auth_client.delete("/api/cluster/redundancy/targets/some-id")
    assert resp.status_code == 401, f"Expected 401 for no_auth, got {resp.status_code}: {resp.text}"


@pytest.mark.asyncio
async def test_owner_session_only_post_scan(local_token_client, no_auth_client):
    """Agent tokens, registry tokens, and device bearers MUST get 403 on POST /scan."""
    body = {"redact_for_cloud": False}
    resp = await local_token_client.post("/api/cluster/redundancy/scan", json=body)
    assert resp.status_code == 403, f"Expected 403 for local_token, got {resp.status_code}: {resp.text}"
    resp = await no_auth_client.post("/api/cluster/redundancy/scan", json=body)
    assert resp.status_code == 401, f"Expected 401 for no_auth, got {resp.status_code}: {resp.text}"


# ---------------------------------------------------------------------------
# RED tests: phone device_class rejected with 422
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_phone_rejected_in_home_priority(client):
    """PUT /policy with 'phone' in home_priority MUST return 422."""
    body = {"home_priority": ["phone", "node-1"]}
    resp = await client.put("/api/cluster/redundancy/policy", json=body)
    assert resp.status_code == 422, f"Expected 422, got {resp.status_code}: {resp.text}"
    assert "phone" in resp.text.lower()


@pytest.mark.asyncio
async def test_phone_rejected_in_bus_priority(client):
    """PUT /policy with 'phone' in bus_priority MUST return 422."""
    body = {"bus_priority": ["node-1", "phone"]}
    resp = await client.put("/api/cluster/redundancy/policy", json=body)
    assert resp.status_code == 422, f"Expected 422, got {resp.status_code}: {resp.text}"
    assert "phone" in resp.text.lower()


# ---------------------------------------------------------------------------
# RED tests: live_sync_enabled blocked with 409 until recovery kit verified
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_live_sync_blocked_without_recovery_kit(client, app):
    """POST /targets with live_sync_enabled=true MUST return 409 without recovery kit."""
    # Ensure no recovery kit is verified
    secrets_store = app.state.secrets
    await secrets_store.delete("recovery-kit-verified")

    body = {
        "name": "Live Sync Target",
        "kind": "local_mount",
        "location_ref": "/mnt/live",
        "live_sync_enabled": True,
    }
    resp = await client.post("/api/cluster/redundancy/targets", json=body)
    assert resp.status_code == 409, f"Expected 409, got {resp.status_code}: {resp.text}"
    assert "recovery kit" in resp.text.lower()


@pytest.mark.asyncio
async def test_live_sync_patch_blocked_without_recovery_kit(client, app):
    """PATCH /targets enabling live_sync MUST return 409 without recovery kit."""
    # First create a target without live_sync
    body = {
        "name": "Test Target",
        "kind": "local_mount",
        "location_ref": "/mnt/test",
        "live_sync_enabled": False,
    }
    resp = await client.post("/api/cluster/redundancy/targets", json=body)
    assert resp.status_code == 200
    target_id = resp.json()["id"]

    # Ensure no recovery kit is verified
    secrets_store = app.state.secrets
    await secrets_store.delete("recovery-kit-verified")

    # Now try to enable live_sync
    patch_body = {"live_sync_enabled": True}
    resp = await client.patch(f"/api/cluster/redundancy/targets/{target_id}", json=patch_body)
    assert resp.status_code == 409, f"Expected 409, got {resp.status_code}: {resp.text}"
    assert "recovery kit" in resp.text.lower()


# ---------------------------------------------------------------------------
# GREEN tests: owner session works
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_owner_session_get_policy_works(client):
    """Owner session CAN access GET /policy."""
    resp = await client.get("/api/cluster/redundancy/policy")
    assert resp.status_code == 200
    data = resp.json()
    assert "policy" in data
    assert "tier" in data
    assert "targets" in data


@pytest.mark.asyncio
async def test_owner_session_put_policy_works(client):
    """Owner session CAN update policy."""
    body = {
        "home_priority": ["node-1", "node-2"],
        "bus_priority": ["node-3"],
        "failover_threshold_secs": 300,
        "bus_independent_failover": True,
    }
    resp = await client.put("/api/cluster/redundancy/policy", json=body)
    assert resp.status_code == 200
    data = resp.json()
    assert data["policy"]["home_priority"] == ["node-1", "node-2"]
    assert data["policy"]["bus_priority"] == ["node-3"]
    assert data["policy"]["failover_threshold_secs"] == 300
    assert data["policy"]["bus_independent_failover"] is True


@pytest.mark.asyncio
async def test_owner_session_get_status_works(client):
    """Owner session CAN access GET /status."""
    resp = await client.get("/api/cluster/redundancy/status")
    assert resp.status_code == 200
    data = resp.json()
    assert "policy" in data
    assert "tier" in data
    assert "targets" in data


@pytest.mark.asyncio
async def test_owner_session_crud_targets_works(client):
    """Owner session CAN CRUD targets."""
    # Create
    body = {
        "name": "Test Target",
        "kind": "local_mount",
        "location_ref": "/mnt/backup",
        "snapshot_interval_secs": 7200,
    }
    resp = await client.post("/api/cluster/redundancy/targets", json=body)
    assert resp.status_code == 200
    target = resp.json()
    target_id = target["id"]
    assert target["name"] == "Test Target"
    assert target["kind"] == "local_mount"
    assert target["secret_ref"] is None or target["secret_ref"] == "***"

    # List
    resp = await client.get("/api/cluster/redundancy/policy")
    assert resp.status_code == 200
    targets = resp.json()["targets"]
    assert len(targets) == 1
    assert targets[0]["id"] == target_id

    # Update
    patch_body = {"name": "Updated Target", "snapshot_interval_secs": 3600}
    resp = await client.patch(f"/api/cluster/redundancy/targets/{target_id}", json=patch_body)
    assert resp.status_code == 200
    assert resp.json()["name"] == "Updated Target"
    assert resp.json()["snapshot_interval_secs"] == 3600

    # Delete
    resp = await client.delete(f"/api/cluster/redundancy/targets/{target_id}")
    assert resp.status_code == 200
    assert resp.json()["status"] == "deleted"

    # Verify deleted
    resp = await client.get("/api/cluster/redundancy/policy")
    assert len(resp.json()["targets"]) == 0


@pytest.mark.asyncio
async def test_secret_ref_redacted_in_output(client):
    """secret_ref MUST be redacted in API output (never return actual secret)."""
    body = {
        "name": "Secret Target",
        "kind": "s3",
        "location_ref": "s3://bucket/path",
        "secret_ref": "my-secret-name",
    }
    resp = await client.post("/api/cluster/redundancy/targets", json=body)
    assert resp.status_code == 200
    target = resp.json()
    assert target["secret_ref"] == "***"

    # List also redacts
    resp = await client.get("/api/cluster/redundancy/policy")
    targets = resp.json()["targets"]
    for t in targets:
        if t["secret_ref"]:
            assert t["secret_ref"] == "***"


# ---------------------------------------------------------------------------
# GREEN tests: scan output has no IPs, secrets, or raw file listings
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_scan_no_ips_or_secrets(client, app):
    """POST /scan MUST NOT include IP addresses, tokens, secrets, or raw file listings."""
    # Register a worker first using the app's pairing store
    pairing = app.state.cluster_pairing
    if pairing._db is None:  # noqa: SLF001
        await pairing.init()
    
    # Pair and register a worker
    code = "test-scan-code"
    code_hash = hashlib.sha256(code.encode()).hexdigest()
    await pairing.announce("scan-worker", "http://192.168.1.100:9000", "linux", code_hash)
    await pairing.confirm("scan-worker", code)
    key = await pairing.claim("scan-worker", code)
    assert key is not None, "Failed to claim worker key"

    # Register worker
    import json as _json
    reg_body = _json.dumps({
        "name": "scan-worker",
        "url": "http://192.168.1.100:9000",
        "hardware": {"cpu": "Test CPU", "ram_mb": 16384},
        "capabilities": ["chat", "embed"],
        "models": ["llama3"],
        "host_lan_ip": "192.168.1.100",
    }).encode()
    
    ts = str(int(time.time()))
    body_hash = hashlib.sha256(reg_body).hexdigest()
    message = f"{ts}.POST./api/cluster/workers.{body_hash}".encode()
    sig = hmac.new(key, message, hashlib.sha256).hexdigest()
    headers = {
        "X-TAOS-Worker-Name": "scan-worker",
        "X-TAOS-Timestamp": ts,
        "X-TAOS-Signature": sig,
        "content-type": "application/json",
    }
    await client.post("/api/cluster/workers", content=reg_body, headers=headers)

    # Now scan
    resp = await client.post("/api/cluster/redundancy/scan", json={"redact_for_cloud": False})
    assert resp.status_code == 200
    data = resp.json()

    # Check no IP addresses in output
    scan_str = json.dumps(data)
    assert "192.168.1.100" not in scan_str
    assert "10.0.0.1" not in scan_str
    assert "172.16.0.1" not in scan_str

    # More precise check: traverse the structure
    def check_no_secrets(obj, path=""):
        if isinstance(obj, dict):
            for k, v in obj.items():
                if k.lower() in ("token", "secret", "password", "key", "credential", "authorization"):
                    # Value should be redacted or absent
                    assert v == "***" or v == "" or v is None, f"Secret at {path}.{k} not redacted: {v}"
                check_no_secrets(v, f"{path}.{k}")
        elif isinstance(obj, list):
            for i, v in enumerate(obj):
                check_no_secrets(v, f"{path}[{i}]")

    check_no_secrets(data)


# ---------------------------------------------------------------------------
# GREEN tests: redact_for_cloud strips hostnames and mount paths
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_scan_redact_for_cloud(client, app):
    """redact_for_cloud=true MUST replace hostnames and mount paths with opaque IDs."""
    # Register a worker using the app's pairing store
    pairing = app.state.cluster_pairing
    if pairing._db is None:  # noqa: SLF001
        await pairing.init()
    
    code = "test-scan-code-2"
    code_hash = hashlib.sha256(code.encode()).hexdigest()
    await pairing.announce("scan-worker-2", "http://10.0.0.50:9000", "linux", code_hash)
    await pairing.confirm("scan-worker-2", code)
    key = await pairing.claim("scan-worker-2", code)
    assert key is not None, "Failed to claim worker key"

    import json as _json
    reg_body = _json.dumps({
        "name": "scan-worker-2",
        "url": "http://10.0.0.50:9000",
        "hardware": {"cpu": "Test CPU", "ram_mb": 16384},
        "capabilities": ["chat"],
        "models": [],
        "host_lan_ip": "10.0.0.50",
    }).encode()
    
    ts = str(int(time.time()))
    body_hash = hashlib.sha256(reg_body).hexdigest()
    message = f"{ts}.POST./api/cluster/workers.{body_hash}".encode()
    sig = hmac.new(key, message, hashlib.sha256).hexdigest()
    headers = {
        "X-TAOS-Worker-Name": "scan-worker-2",
        "X-TAOS-Timestamp": ts,
        "X-TAOS-Signature": sig,
        "content-type": "application/json",
    }
    await client.post("/api/cluster/workers", content=reg_body, headers=headers)

    # Create a target with a mount path
    await client.post("/api/cluster/redundancy/targets", json={
        "name": "NAS Target",
        "kind": "nfs",
        "location_ref": "/mnt/nas/backups",
    })

    # Scan with redact_for_cloud
    resp = await client.post("/api/cluster/redundancy/scan", json={"redact_for_cloud": True})
    assert resp.status_code == 200
    data = resp.json()

    scan_str = json.dumps(data)
    
    # Hostnames and IPs should be replaced with node-N
    assert "10.0.0.50" not in scan_str
    assert "scan-worker-2" not in scan_str  # hostname-like
    # Should have node-1 style IDs
    assert "node-1" in scan_str or "node-" in scan_str

    # Mount paths should be replaced with mount-XXXXXXXX
    assert "/mnt/nas/backups" not in scan_str
    assert "mount-" in scan_str


# ---------------------------------------------------------------------------
# GREEN tests: tier detection (0-3)
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_tier_detection(client, app):
    """Tier detection MUST work correctly (0-3)."""
    # Tier 0: No config, no targets
    resp = await client.get("/api/cluster/redundancy/policy")
    assert resp.status_code == 200
    assert resp.json()["tier"] == 0

    # Tier 1: Home priority but no live sync targets
    await client.put("/api/cluster/redundancy/policy", json={
        "home_priority": ["node-1"],
    })
    resp = await client.get("/api/cluster/redundancy/policy")
    assert resp.json()["tier"] == 1

    # Tier 2: Home priority + live sync target (but no recovery kit, so live_sync will be rejected)
    # We need a recovery kit to enable live_sync
    secrets_store = app.state.secrets
    await secrets_store.add("recovery-kit-verified", "true", "general", "Recovery kit verified")
    
    await client.post("/api/cluster/redundancy/targets", json={
        "name": "Live Target",
        "kind": "local_mount",
        "location_ref": "/mnt/live",
        "live_sync_enabled": True,
    })
    resp = await client.get("/api/cluster/redundancy/policy")
    assert resp.json()["tier"] == 2

    # Tier 3: Home + bus priority + live sync
    await client.put("/api/cluster/redundancy/policy", json={
        "home_priority": ["node-1", "node-2"],
        "bus_priority": ["node-3"],
    })
    resp = await client.get("/api/cluster/redundancy/policy")
    assert resp.json()["tier"] == 3


# ---------------------------------------------------------------------------
# Additional validation tests
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_failover_threshold_min_60(client):
    """failover_threshold_secs MUST be at least 60."""
    resp = await client.put("/api/cluster/redundancy/policy", json={
        "failover_threshold_secs": 30,
    })
    assert resp.status_code == 422
    assert "60" in resp.text


@pytest.mark.asyncio
async def test_invalid_target_kind_rejected(client):
    """Invalid target kind MUST be rejected with 422."""
    resp = await client.post("/api/cluster/redundancy/targets", json={
        "name": "Bad Target",
        "kind": "invalid_kind",
        "location_ref": "/mnt/test",
    })
    assert resp.status_code == 422


@pytest.mark.asyncio
async def test_snapshot_interval_min_60(client):
    """snapshot_interval_secs MUST be at least 60."""
    resp = await client.post("/api/cluster/redundancy/targets", json={
        "name": "Test",
        "kind": "local_mount",
        "location_ref": "/mnt/test",
        "snapshot_interval_secs": 30,
    })
    assert resp.status_code == 422


@pytest.mark.asyncio
async def test_llm_stage_pins_stored_and_returned(client):
    """llm_stage_pins MUST be stored and returned correctly."""
    pins = {
        "draft": {"node_id": "node-1", "model_id": "model-a", "weights_digest": "abc123"},
        "refine": {"node_id": "node-2", "model_id": "model-b", "weights_digest": "def456"},
    }
    resp = await client.put("/api/cluster/redundancy/policy", json={
        "llm_stage_pins": pins,
    })
    assert resp.status_code == 200
    assert resp.json()["policy"]["llm_stage_pins"] == pins

    # Verify it persists
    resp = await client.get("/api/cluster/redundancy/policy")
    assert resp.json()["policy"]["llm_stage_pins"] == pins


# Imports needed at module level
