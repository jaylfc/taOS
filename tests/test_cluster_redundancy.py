"""Tests for cluster redundancy API routes."""
from __future__ import annotations

import hashlib
import hmac
import json
import time

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient

from tinyagentos.agent_registry_store import load_or_create_signing_keypair, mint_registry_token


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


@pytest_asyncio.fixture
async def agent_token_client(app, client) -> AsyncClient:
    """A test client presenting an agent local token (bound to an agent).
    
    This simulates a per-agent token that would be used by a deployed agent.
    """
    # Register an agent in the registry
    reg = app.state.agent_registry
    if reg._db is None:
        await reg.init()
    owner_id = app.state.auth.get_primary_user()["id"]
    row = await reg.register(framework="test", display_name="Test Agent", user_id=owner_id)
    canonical_id = row["canonical_id"]
    
    # Add agent to config so local token can be minted
    app.state.config.agents.append({
        "name": "test-agent",
        "registry_canonical_id": canonical_id,
    })
    
    # Mint the agent local token
    token = app.state.auth.mint_agent_local_token("test-agent")
    
    return AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://test",
        headers={"Authorization": f"Bearer {token}"},
    )


@pytest_asyncio.fixture
async def registry_token_client(app, client) -> AsyncClient:
    """A test client presenting a registry JWT token.
    
    This simulates an agent using its registry JWT for authentication.
    """
    # Register an agent in the registry
    reg = app.state.agent_registry
    if reg._db is None:
        await reg.init()
    owner_id = app.state.auth.get_primary_user()["id"]
    row = await reg.register(framework="test", display_name="Test Agent Registry", user_id=owner_id)
    canonical_id = row["canonical_id"]
    
    # Get the signing keypair
    keypair = load_or_create_signing_keypair(app.state.auth.data_dir)
    private_pem = keypair[0]
    
    # Mint a registry JWT token
    token = mint_registry_token(
        canonical_id=canonical_id,
        private_key_pem=private_pem,
        user_id=owner_id,
        framework="test",
        principal_type="agent",
    )
    
    return AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://test",
        headers={"Authorization": f"Bearer {token}"},
    )


@pytest_asyncio.fixture
async def device_bearer_client(app, client) -> AsyncClient:
    """A test client presenting a device bearer token.
    
    This simulates a paired device using its scoped token for authentication.
    """
    # Register a device
    device_store = app.state.device_store
    if device_store._db is None:
        await device_store.init()
    owner_id = app.state.auth.get_primary_user()["id"]
    device = await device_store.register(
        user_id=owner_id,
        platform="ios",
        display_name="Test Device",
    )
    scoped_token = device["scoped_token"]
    
    return AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://test",
        headers={"Authorization": f"Bearer {scoped_token}"},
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
# Table-driven owner-session-only tests for ALL token types
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_owner_session_only_all_token_types(
    client,
    local_token_client,
    agent_token_client,
    registry_token_client,
    device_bearer_client,
    no_auth_client,
):
    """All non-session token types MUST be rejected on ALL cluster redundancy routes.
    
    This table-driven test covers:
    - GET /api/cluster/redundancy/policy
    - PUT /api/cluster/redundancy/policy
    - GET /api/cluster/redundancy/status
    - POST /api/cluster/redundancy/targets
    - PATCH /api/cluster/redundancy/targets/{id}
    - DELETE /api/cluster/redundancy/targets/{id}
    - POST /api/cluster/redundancy/scan
    
    Local tokens and agent tokens (bound local tokens) pass the middleware
    but are rejected by require_owner_session with 403.
    Registry JWTs and device bearer tokens are not on the allowlist for these
    routes, so the middleware rejects them with 401.
    No auth gets 401.
    Owner session (client fixture) succeeds.
    """
    # Define all routes to test with their HTTP methods and request bodies
    routes = [
        ("GET", "/api/cluster/redundancy/policy", None),
        ("PUT", "/api/cluster/redundancy/policy", {"home_priority": ["node-1"], "bus_priority": ["node-2"]}),
        ("GET", "/api/cluster/redundancy/status", None),
        ("POST", "/api/cluster/redundancy/targets", {"name": "Test", "kind": "local_mount", "location_ref": "/mnt/test"}),
        ("PATCH", "/api/cluster/redundancy/targets/dummy-id", {"name": "Updated"}),
        ("DELETE", "/api/cluster/redundancy/targets/dummy-id", None),
        ("POST", "/api/cluster/redundancy/scan", {"redact_for_cloud": False}),
    ]
    
    # Define all non-session clients and their expected rejection codes
    # local_token and agent_token pass middleware -> require_owner_session returns 403
    # registry_token and device_bearer fail middleware allowlist -> 401
    non_session_clients = [
        ("local_token", local_token_client, 403),
        ("agent_token", agent_token_client, 403),
        ("registry_token", registry_token_client, 401),
        ("device_bearer", device_bearer_client, 401),
    ]
    
    for method, path, body in routes:
        for client_name, test_client, expected_code in non_session_clients:
            if method == "GET":
                resp = await test_client.get(path)
            elif method == "PUT":
                resp = await test_client.put(path, json=body)
            elif method == "POST":
                resp = await test_client.post(path, json=body)
            elif method == "PATCH":
                resp = await test_client.patch(path, json=body)
            elif method == "DELETE":
                resp = await test_client.delete(path)
            else:
                raise ValueError(f"Unknown method: {method}")
            
            assert resp.status_code == expected_code, (
                f"{client_name} on {method} {path} expected {expected_code}, got {resp.status_code}: {resp.text}"
            )
        
        # No auth should get 401
        if method == "GET":
            resp = await no_auth_client.get(path)
        elif method == "PUT":
            resp = await no_auth_client.put(path, json=body)
        elif method == "POST":
            resp = await no_auth_client.post(path, json=body)
        elif method == "PATCH":
            resp = await no_auth_client.patch(path, json=body)
        elif method == "DELETE":
            resp = await no_auth_client.delete(path)
        
        assert resp.status_code == 401, (
            f"no_auth on {method} {path} expected 401, got {resp.status_code}: {resp.text}"
        )
    
    # Owner session (client fixture) should work for all routes
    for method, path, body in routes:
        if method == "GET":
            resp = await client.get(path)
        elif method == "PUT":
            resp = await client.put(path, json=body)
        elif method == "POST":
            # For POST /targets, we need a valid target body
            if "targets" in path and "scan" not in path:
                body = {"name": "Test", "kind": "local_mount", "location_ref": "/mnt/test"}
            resp = await client.post(path, json=body)
        elif method == "PATCH":
            # Create a target first to patch
            create_resp = await client.post("/api/cluster/redundancy/targets", json={"name": "Test", "kind": "local_mount", "location_ref": "/mnt/test"})
            if create_resp.status_code == 200:
                target_id = create_resp.json()["id"]
                path_with_id = f"/api/cluster/redundancy/targets/{target_id}"
                resp = await client.patch(path_with_id, json=body)
            else:
                resp = create_resp
        elif method == "DELETE":
            # Create a target first to delete
            create_resp = await client.post("/api/cluster/redundancy/targets", json={"name": "Test", "kind": "local_mount", "location_ref": "/mnt/test"})
            if create_resp.status_code == 200:
                target_id = create_resp.json()["id"]
                path_with_id = f"/api/cluster/redundancy/targets/{target_id}"
                resp = await client.delete(path_with_id)
            else:
                resp = create_resp
        
        # Owner session should succeed (200 or 201 or 404 for dummy IDs)
        assert resp.status_code in (200, 201, 404), (
            f"owner_session on {method} {path} expected 200/201/404, got {resp.status_code}: {resp.text}"
        )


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
