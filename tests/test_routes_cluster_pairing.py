"""Tests for the cluster pairing flow and HMAC gate on worker endpoints.

Coverage:
- announce -> pending visible to admin
- confirm right/wrong code, expiry, attempt cap invalidation
- claim before confirm (202), after confirm (key once, second claim 404)
- full happy path announce -> confirm -> claim -> HMAC register -> heartbeat
- unsigned register/heartbeat -> 401 worker_not_paired
- bad signature, stale timestamp, header/body name mismatch
- GET /api/cluster/workers still public
- pairing pending/confirm require a session
"""
from __future__ import annotations

import hashlib
import hmac
import secrets
import time

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient


# ---------------------------------------------------------------------------
# Helpers shared across tests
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
    code: str = "test-code-123",
) -> bytes:
    """Drive the full pairing flow and return the signing key."""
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


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest_asyncio.fixture
async def unauthed_client(app, tmp_data_dir):
    """Client with no session cookie (anonymous)."""
    store = app.state.cluster_pairing
    await store.init()
    app.state._startup_complete = True
    transport = ASGITransport(app=app)
    async with AsyncClient(
        transport=transport,
        base_url="http://test",
    ) as c:
        yield c
    await store.close()


# ---------------------------------------------------------------------------
# announce
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_announce_returns_pending(client, app):
    """A valid announce creates a pending entry visible to admin."""
    await app.state.cluster_pairing.init()
    code = "secret-code"
    resp = await client.post(
        "/api/cluster/pairing/announce",
        json={
            "name": "worker-a",
            "url": "http://10.0.0.1:9000",
            "platform": "linux",
            "code_hash": _code_hash(code),
        },
    )
    assert resp.status_code == 200
    assert resp.json()["status"] == "pending"

    resp = await client.get("/api/cluster/pairing/pending")
    assert resp.status_code == 200
    items = resp.json()
    assert any(w["name"] == "worker-a" for w in items)
    await app.state.cluster_pairing.close()


@pytest.mark.asyncio
async def test_announce_rejects_invalid_code_hash(client, app):
    """code_hash that is not 64 lowercase hex chars -> 400."""
    await app.state.cluster_pairing.init()
    resp = await client.post(
        "/api/cluster/pairing/announce",
        json={"name": "w1", "url": "http://10.0.0.1:9000", "code_hash": "tooshort"},
    )
    assert resp.status_code == 400
    await app.state.cluster_pairing.close()


@pytest.mark.asyncio
async def test_announce_rejects_empty_name(client, app):
    """Empty name -> 400."""
    await app.state.cluster_pairing.init()
    resp = await client.post(
        "/api/cluster/pairing/announce",
        json={"name": "", "url": "http://10.0.0.1:9000", "code_hash": _code_hash("x")},
    )
    assert resp.status_code == 400
    await app.state.cluster_pairing.close()


@pytest.mark.asyncio
async def test_announce_rejects_empty_url(client, app):
    """Empty url -> 400."""
    await app.state.cluster_pairing.init()
    resp = await client.post(
        "/api/cluster/pairing/announce",
        json={"name": "w1", "url": "", "code_hash": _code_hash("x")},
    )
    assert resp.status_code == 400
    await app.state.cluster_pairing.close()


@pytest.mark.asyncio
async def test_announce_no_auth_required(app, tmp_data_dir):
    """announce is unauthenticated — no session cookie needed."""
    await app.state.cluster_pairing.init()
    transport = ASGITransport(app=app)
    app.state._startup_complete = True
    async with AsyncClient(transport=transport, base_url="http://test") as c:
        resp = await c.post(
            "/api/cluster/pairing/announce",
            json={"name": "anon-worker", "url": "http://10.0.0.2:9000", "code_hash": _code_hash("c")},
        )
    # 200 or 400 acceptable (auth must not be the reason for failure)
    assert resp.status_code != 401
    await app.state.cluster_pairing.close()


# ---------------------------------------------------------------------------
# pending (admin-only)
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_pending_requires_session(app, tmp_data_dir):
    """GET /api/cluster/pairing/pending without a session -> 401 or redirect."""
    await app.state.cluster_pairing.init()
    transport = ASGITransport(app=app)
    app.state._startup_complete = True
    app.state.auth.setup_user("admin", "Admin", "", "testpass123")
    async with AsyncClient(transport=transport, base_url="http://test") as c:
        resp = await c.get("/api/cluster/pairing/pending")
    assert resp.status_code in (401, 403)
    await app.state.cluster_pairing.close()


# ---------------------------------------------------------------------------
# confirm
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_confirm_right_code(client, app):
    """Admin confirms with correct code -> 200 confirmed."""
    await app.state.cluster_pairing.init()
    code = "right-code"
    await client.post(
        "/api/cluster/pairing/announce",
        json={"name": "w2", "url": "http://10.0.0.3:9000", "code_hash": _code_hash(code)},
    )
    resp = await client.post("/api/cluster/pairing/confirm", json={"name": "w2", "code": code})
    assert resp.status_code == 200
    assert resp.json()["status"] == "confirmed"
    await app.state.cluster_pairing.close()


@pytest.mark.asyncio
async def test_confirm_wrong_code(client, app):
    """Wrong code -> 403."""
    await app.state.cluster_pairing.init()
    await client.post(
        "/api/cluster/pairing/announce",
        json={"name": "w3", "url": "http://10.0.0.4:9000", "code_hash": _code_hash("real-code")},
    )
    resp = await client.post("/api/cluster/pairing/confirm", json={"name": "w3", "code": "wrong-code"})
    assert resp.status_code == 403
    await app.state.cluster_pairing.close()


@pytest.mark.asyncio
async def test_confirm_unknown_worker(client, app):
    """No pending entry for name -> 404."""
    await app.state.cluster_pairing.init()
    resp = await client.post("/api/cluster/pairing/confirm", json={"name": "nobody", "code": "x"})
    assert resp.status_code == 404
    await app.state.cluster_pairing.close()


@pytest.mark.asyncio
async def test_confirm_expired_entry(client, app, monkeypatch):
    """Entry older than 15 min -> 410 Gone."""
    await app.state.cluster_pairing.init()
    code = "exp-code"
    await client.post(
        "/api/cluster/pairing/announce",
        json={"name": "w-exp", "url": "http://10.0.0.5:9000", "code_hash": _code_hash(code)},
    )
    # Monkeypatch time so the entry appears expired
    import tinyagentos.cluster.pairing_store as _ps
    monkeypatch.setattr(_ps, "_now", lambda: time.time() + 1000)
    resp = await client.post("/api/cluster/pairing/confirm", json={"name": "w-exp", "code": code})
    assert resp.status_code == 410
    await app.state.cluster_pairing.close()


@pytest.mark.asyncio
async def test_confirm_attempt_cap_invalidates(client, app):
    """5 wrong codes invalidate the pending entry -> further confirm returns 404."""
    await app.state.cluster_pairing.init()
    await client.post(
        "/api/cluster/pairing/announce",
        json={"name": "w-cap", "url": "http://10.0.0.6:9000", "code_hash": _code_hash("real")},
    )
    for _ in range(5):
        await client.post("/api/cluster/pairing/confirm", json={"name": "w-cap", "code": "wrong"})
    # 5 attempts exhausted — next call should 404 (invalidated)
    resp = await client.post("/api/cluster/pairing/confirm", json={"name": "w-cap", "code": "real"})
    assert resp.status_code == 404
    await app.state.cluster_pairing.close()


@pytest.mark.asyncio
async def test_confirm_requires_session(app, tmp_data_dir):
    """confirm without a session -> 401."""
    await app.state.cluster_pairing.init()
    transport = ASGITransport(app=app)
    app.state._startup_complete = True
    app.state.auth.setup_user("admin", "Admin", "", "testpass123")
    async with AsyncClient(transport=transport, base_url="http://test") as c:
        resp = await c.post("/api/cluster/pairing/confirm", json={"name": "w", "code": "c"})
    assert resp.status_code in (401, 403)
    await app.state.cluster_pairing.close()


# ---------------------------------------------------------------------------
# claim
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_claim_before_confirm_returns_202(client, app):
    """Claim before admin has confirmed -> 202 awaiting_confirm."""
    await app.state.cluster_pairing.init()
    code = "claim-code"
    await client.post(
        "/api/cluster/pairing/announce",
        json={"name": "w-claim", "url": "http://10.0.0.7:9000", "code_hash": _code_hash(code)},
    )
    resp = await client.post("/api/cluster/pairing/claim", json={"name": "w-claim", "code": code})
    assert resp.status_code == 202
    assert resp.json()["status"] == "awaiting_confirm"
    await app.state.cluster_pairing.close()


@pytest.mark.asyncio
async def test_claim_after_confirm_delivers_key_once(client, app):
    """After confirm the key is delivered exactly once; second claim -> 404."""
    await app.state.cluster_pairing.init()
    code = "once-code"
    await client.post(
        "/api/cluster/pairing/announce",
        json={"name": "w-once", "url": "http://10.0.0.8:9000", "code_hash": _code_hash(code)},
    )
    await client.post("/api/cluster/pairing/confirm", json={"name": "w-once", "code": code})

    # First claim delivers key
    resp = await client.post("/api/cluster/pairing/claim", json={"name": "w-once", "code": code})
    assert resp.status_code == 200
    key_hex = resp.json()["signing_key"]
    assert len(bytes.fromhex(key_hex)) == 32

    # Second claim -> 404 (pending fields cleared)
    resp2 = await client.post("/api/cluster/pairing/claim", json={"name": "w-once", "code": code})
    assert resp2.status_code == 404
    await app.state.cluster_pairing.close()


@pytest.mark.asyncio
async def test_claim_wrong_code_after_confirm(client, app):
    """After confirm, wrong code on claim -> 403."""
    await app.state.cluster_pairing.init()
    code = "right"
    await client.post(
        "/api/cluster/pairing/announce",
        json={"name": "w-wrong", "url": "http://10.0.0.9:9000", "code_hash": _code_hash(code)},
    )
    await client.post("/api/cluster/pairing/confirm", json={"name": "w-wrong", "code": code})
    resp = await client.post("/api/cluster/pairing/claim", json={"name": "w-wrong", "code": "bad"})
    assert resp.status_code == 403
    await app.state.cluster_pairing.close()


@pytest.mark.asyncio
async def test_claim_unknown_worker(client, app):
    """claim for unknown name -> 404."""
    await app.state.cluster_pairing.init()
    resp = await client.post("/api/cluster/pairing/claim", json={"name": "ghost", "code": "x"})
    assert resp.status_code == 404
    await app.state.cluster_pairing.close()


@pytest.mark.asyncio
async def test_claim_no_auth_required(app, tmp_data_dir):
    """claim is unauthenticated."""
    await app.state.cluster_pairing.init()
    transport = ASGITransport(app=app)
    app.state._startup_complete = True
    app.state.auth.setup_user("admin", "Admin", "", "testpass123")
    async with AsyncClient(transport=transport, base_url="http://test") as c:
        resp = await c.post("/api/cluster/pairing/claim", json={"name": "nobody", "code": "c"})
    # 404 for unknown, but NOT a 401
    assert resp.status_code != 401
    await app.state.cluster_pairing.close()


# ---------------------------------------------------------------------------
# Full happy path
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_full_pairing_flow_then_hmac_register_and_heartbeat(client, app):
    """announce -> confirm -> claim -> HMAC-signed register -> signed heartbeat."""
    await app.state.cluster_pairing.init()

    key = await pair_worker(client, app, "full-worker", "http://10.1.0.1:9000")

    # Signed register
    import json as _json
    reg_body = _json.dumps({
        "name": "full-worker",
        "url": "http://10.1.0.1:9000",
        "platform": "linux",
    }).encode()
    headers = sign_worker_request(key, "full-worker", "POST", "/api/cluster/workers", reg_body)
    resp = await client.post(
        "/api/cluster/workers",
        content=reg_body,
        headers={**headers, "content-type": "application/json"},
    )
    assert resp.status_code == 200
    assert resp.json()["status"] == "registered"

    # Signed heartbeat
    hb_body = _json.dumps({"name": "full-worker", "load": 0.1}).encode()
    headers = sign_worker_request(key, "full-worker", "POST", "/api/cluster/heartbeat", hb_body)
    resp = await client.post(
        "/api/cluster/heartbeat",
        content=hb_body,
        headers={**headers, "content-type": "application/json"},
    )
    assert resp.status_code == 200
    assert resp.json()["status"] == "ok"

    await app.state.cluster_pairing.close()


# ---------------------------------------------------------------------------
# HMAC gate: unsigned requests
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_unsigned_register_returns_401_worker_not_paired(client, app):
    """POST /api/cluster/workers without HMAC headers -> 401 worker_not_paired."""
    await app.state.cluster_pairing.init()
    resp = await client.post(
        "/api/cluster/workers",
        json={"name": "unsigned-worker", "url": "http://10.0.0.10:9000"},
    )
    assert resp.status_code == 401
    data = resp.json()
    assert data.get("code") == "worker_not_paired"
    await app.state.cluster_pairing.close()


@pytest.mark.asyncio
async def test_unsigned_heartbeat_returns_401_worker_not_paired(client, app):
    """POST /api/cluster/heartbeat without HMAC headers -> 401 worker_not_paired."""
    await app.state.cluster_pairing.init()
    resp = await client.post(
        "/api/cluster/heartbeat",
        json={"name": "unsigned-worker"},
    )
    assert resp.status_code == 401
    data = resp.json()
    assert data.get("code") == "worker_not_paired"
    await app.state.cluster_pairing.close()


@pytest.mark.asyncio
async def test_bad_signature_returns_401(client, app):
    """Correct headers but wrong signature -> 401 bad_signature."""
    await app.state.cluster_pairing.init()
    _key = await pair_worker(client, app, "sig-worker", "http://10.1.0.2:9000")

    import json as _json
    reg_body = _json.dumps({"name": "sig-worker", "url": "http://10.1.0.2:9000"}).encode()
    ts = str(int(time.time()))
    resp = await client.post(
        "/api/cluster/workers",
        content=reg_body,
        headers={
            "X-TAOS-Worker-Name": "sig-worker",
            "X-TAOS-Timestamp": ts,
            "X-TAOS-Signature": "a" * 64,
            "content-type": "application/json",
        },
    )
    assert resp.status_code == 401
    assert resp.json().get("code") == "bad_signature"
    await app.state.cluster_pairing.close()


@pytest.mark.asyncio
async def test_stale_timestamp_returns_401(client, app):
    """Timestamp more than 300s old -> 401 stale_timestamp."""
    await app.state.cluster_pairing.init()
    key = await pair_worker(client, app, "ts-worker", "http://10.1.0.3:9000")

    import json as _json
    reg_body = _json.dumps({"name": "ts-worker", "url": "http://10.1.0.3:9000"}).encode()
    stale_ts = str(int(time.time()) - 400)
    body_hash = hashlib.sha256(reg_body).hexdigest()
    message = f"{stale_ts}.POST./api/cluster/workers.{body_hash}".encode()
    sig = hmac.new(key, message, hashlib.sha256).hexdigest()
    resp = await client.post(
        "/api/cluster/workers",
        content=reg_body,
        headers={
            "X-TAOS-Worker-Name": "ts-worker",
            "X-TAOS-Timestamp": stale_ts,
            "X-TAOS-Signature": sig,
            "content-type": "application/json",
        },
    )
    assert resp.status_code == 401
    assert resp.json().get("code") == "stale_timestamp"
    await app.state.cluster_pairing.close()


@pytest.mark.asyncio
async def test_unknown_worker_name_in_header_returns_401(client, app):
    """HMAC headers present but worker name not paired -> 401 worker_not_paired."""
    await app.state.cluster_pairing.init()
    import json as _json
    reg_body = _json.dumps({"name": "unknown-ghost", "url": "http://10.1.0.4:9000"}).encode()
    ts = str(int(time.time()))
    fake_key = secrets.token_bytes(32)
    body_hash = hashlib.sha256(reg_body).hexdigest()
    message = f"{ts}.POST./api/cluster/workers.{body_hash}".encode()
    sig = hmac.new(fake_key, message, hashlib.sha256).hexdigest()
    resp = await client.post(
        "/api/cluster/workers",
        content=reg_body,
        headers={
            "X-TAOS-Worker-Name": "unknown-ghost",
            "X-TAOS-Timestamp": ts,
            "X-TAOS-Signature": sig,
            "content-type": "application/json",
        },
    )
    assert resp.status_code == 401
    assert resp.json().get("code") == "worker_not_paired"
    await app.state.cluster_pairing.close()


@pytest.mark.asyncio
async def test_header_body_name_mismatch_returns_403(client, app):
    """Header worker name != body name -> 403."""
    await app.state.cluster_pairing.init()
    key_a = await pair_worker(client, app, "worker-a2", "http://10.2.0.1:9000")

    import json as _json
    # Sign as worker-a2 but body says worker-b
    reg_body = _json.dumps({"name": "worker-b", "url": "http://10.2.0.2:9000"}).encode()
    headers = sign_worker_request(key_a, "worker-a2", "POST", "/api/cluster/workers", reg_body)
    resp = await client.post(
        "/api/cluster/workers",
        content=reg_body,
        headers={**headers, "content-type": "application/json"},
    )
    assert resp.status_code == 403
    await app.state.cluster_pairing.close()


# ---------------------------------------------------------------------------
# GET /api/cluster/workers still public
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_list_workers_still_public(app, tmp_data_dir):
    """GET /api/cluster/workers must be accessible without any auth."""
    await app.state.cluster_pairing.init()
    transport = ASGITransport(app=app)
    app.state._startup_complete = True
    app.state.auth.setup_user("admin", "Admin", "", "testpass123")
    async with AsyncClient(transport=transport, base_url="http://test") as c:
        resp = await c.get("/api/cluster/workers")
    assert resp.status_code == 200
    assert isinstance(resp.json(), list)
    await app.state.cluster_pairing.close()


# ---------------------------------------------------------------------------
# Admin gate: non-admin session is rejected on pending + confirm
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_pending_non_admin_gets_403(client, app, monkeypatch):
    """Authenticated but non-admin session: GET /api/cluster/pairing/pending -> 403."""
    await app.state.cluster_pairing.init()
    monkeypatch.setattr(app.state.auth, "session_user", lambda token, user_agent=None: {"is_admin": False})
    resp = await client.get("/api/cluster/pairing/pending")
    assert resp.status_code == 403
    await app.state.cluster_pairing.close()


@pytest.mark.asyncio
async def test_confirm_non_admin_gets_403(client, app, monkeypatch):
    """Authenticated but non-admin session: POST /api/cluster/pairing/confirm -> 403."""
    await app.state.cluster_pairing.init()
    monkeypatch.setattr(app.state.auth, "session_user", lambda token, user_agent=None: {"is_admin": False})
    resp = await client.post("/api/cluster/pairing/confirm", json={"name": "w", "code": "c"})
    assert resp.status_code == 403
    await app.state.cluster_pairing.close()


# ---------------------------------------------------------------------------
# Atomic claim: concurrent double-claim delivers key exactly once
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_concurrent_claim_delivers_key_exactly_once(client, app):
    """Two simultaneous claims: exactly one receives the key, the other gets None/404."""
    import asyncio
    await app.state.cluster_pairing.init()
    code = "concurrent-code"
    await client.post(
        "/api/cluster/pairing/announce",
        json={"name": "w-concurrent", "url": "http://10.3.0.1:9000", "code_hash": _code_hash(code)},
    )
    await client.post("/api/cluster/pairing/confirm", json={"name": "w-concurrent", "code": code})

    async def do_claim():
        return await client.post(
            "/api/cluster/pairing/claim", json={"name": "w-concurrent", "code": code}
        )

    r1, r2 = await asyncio.gather(do_claim(), do_claim())
    statuses = sorted([r1.status_code, r2.status_code])
    # One must succeed (200); the other must fail (403 or 404).
    # sorted ascending: [200, 4xx] -> statuses[0]==200, statuses[1] in (403,404).
    assert statuses[0] == 200, f"No successful claim: {r1.status_code}, {r2.status_code}"
    assert statuses[1] in (403, 404), f"Both claims succeeded: {r1.status_code}, {r2.status_code}"
    await app.state.cluster_pairing.close()


# ---------------------------------------------------------------------------
# list_pending excludes confirmed and capped rows
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_list_pending_excludes_confirmed_and_capped(client, app):
    """list_pending must not include rows with confirmed=1 or exhausted attempts."""
    await app.state.cluster_pairing.init()

    # Row 1: clean pending (should appear)
    await client.post(
        "/api/cluster/pairing/announce",
        json={"name": "w-visible", "url": "http://10.4.0.1:9000", "code_hash": _code_hash("c1")},
    )

    # Row 2: confirmed (should NOT appear)
    await client.post(
        "/api/cluster/pairing/announce",
        json={"name": "w-confirmed", "url": "http://10.4.0.2:9000", "code_hash": _code_hash("c2")},
    )
    await client.post("/api/cluster/pairing/confirm", json={"name": "w-confirmed", "code": "c2"})

    # Row 3: attempts capped (should NOT appear)
    await client.post(
        "/api/cluster/pairing/announce",
        json={"name": "w-capped", "url": "http://10.4.0.3:9000", "code_hash": _code_hash("c3")},
    )
    for _ in range(5):
        await client.post("/api/cluster/pairing/confirm", json={"name": "w-capped", "code": "wrong"})

    resp = await client.get("/api/cluster/pairing/pending")
    assert resp.status_code == 200
    names = [item["name"] for item in resp.json()]
    assert "w-visible" in names, "visible pending row missing"
    assert "w-confirmed" not in names, "confirmed row should be excluded"
    assert "w-capped" not in names, "attempts-capped row should be excluded"
    await app.state.cluster_pairing.close()


# ---------------------------------------------------------------------------
# Claim differentiation: expired -> 410, capped -> 404
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_claim_expired_pending_returns_410(client, app, monkeypatch):
    """claim on expired pending entry -> 410 with re-announce message."""
    await app.state.cluster_pairing.init()
    code = "expire-claim-code"
    await client.post(
        "/api/cluster/pairing/announce",
        json={"name": "w-exp-claim", "url": "http://10.5.0.1:9000", "code_hash": _code_hash(code)},
    )
    import tinyagentos.cluster.pairing_store as _ps
    monkeypatch.setattr(_ps, "_now", lambda: time.time() + 1000)
    resp = await client.post(
        "/api/cluster/pairing/claim", json={"name": "w-exp-claim", "code": code}
    )
    assert resp.status_code == 410
    assert "re-announce" in resp.json().get("error", "").lower()
    await app.state.cluster_pairing.close()


@pytest.mark.asyncio
async def test_claim_capped_pending_returns_404(client, app):
    """claim on attempts-capped entry -> 404."""
    await app.state.cluster_pairing.init()
    await client.post(
        "/api/cluster/pairing/announce",
        json={"name": "w-cap-claim", "url": "http://10.5.0.2:9000", "code_hash": _code_hash("real")},
    )
    # Exhaust attempts via confirm
    for _ in range(5):
        await client.post("/api/cluster/pairing/confirm", json={"name": "w-cap-claim", "code": "wrong"})
    resp = await client.post(
        "/api/cluster/pairing/claim", json={"name": "w-cap-claim", "code": "real"}
    )
    assert resp.status_code == 404
    await app.state.cluster_pairing.close()


# ---------------------------------------------------------------------------
# manual (free-tier) pairing: authorize (admin) + manual-claim (worker poll)
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_manual_authorize_requires_admin(unauthed_client):
    """POST /api/cluster/pairing/manual without a session -> 401/403."""
    resp = await unauthed_client.post(
        "/api/cluster/pairing/manual",
        json={"url": "192.168.1.50", "code": "ABCD2345"},
    )
    assert resp.status_code in (401, 403)


@pytest.mark.asyncio
async def test_manual_authorize_then_claim_happy_path(client, app):
    """Admin authorises {ip, code}; the worker poll returns the key + url.

    This exercises the route layer (regression guard for the urlparse import:
    a bare-host url must be normalised and parsed without raising)."""
    await app.state.cluster_pairing.init()
    # Bare host (no scheme) must be accepted and normalised to http://.
    resp = await client.post(
        "/api/cluster/pairing/manual",
        json={"url": "192.168.1.50:9000", "code": "ABCD2345"},
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["status"] == "authorized"

    # The worker polls (unauthenticated) with its name + the same code.
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as c:
        claim = await c.post(
            "/api/cluster/pairing/manual-claim",
            json={"name": "manual-worker", "code": "ABCD2345"},
        )
    assert claim.status_code == 200, claim.text
    body = claim.json()
    assert "signing_key" in body and len(body["signing_key"]) == 64
    assert body["url"] == "http://192.168.1.50:9000"
    await app.state.cluster_pairing.close()


@pytest.mark.asyncio
async def test_manual_authorize_rejects_empty(client, app):
    """Empty url or code -> 400."""
    await app.state.cluster_pairing.init()
    r1 = await client.post("/api/cluster/pairing/manual", json={"url": "", "code": "x"})
    r2 = await client.post("/api/cluster/pairing/manual", json={"url": "1.2.3.4", "code": ""})
    assert r1.status_code == 400
    assert r2.status_code == 400
    await app.state.cluster_pairing.close()


@pytest.mark.asyncio
async def test_manual_authorize_rejects_invalid_address(client, app):
    """A url with no hostname -> 400."""
    await app.state.cluster_pairing.init()
    resp = await client.post(
        "/api/cluster/pairing/manual",
        json={"url": "http://", "code": "ABCD2345"},
    )
    assert resp.status_code == 400
    await app.state.cluster_pairing.close()


@pytest.mark.asyncio
async def test_manual_claim_awaiting_before_authorize(unauthed_client):
    """Polling before any authorise -> 202 awaiting (not an error)."""
    resp = await unauthed_client.post(
        "/api/cluster/pairing/manual-claim",
        json={"name": "w-await", "code": "NOPE2345"},
    )
    assert resp.status_code == 202
    assert resp.json()["status"] == "awaiting"


@pytest.mark.asyncio
async def test_manual_claim_rate_limited(unauthed_client):
    """Exceeding the per-IP window on manual-claim -> 429."""
    import tinyagentos.routes.cluster as _cl
    _cl._manual_claim_hits.clear()
    last = None
    for _ in range(_cl._MANUAL_CLAIM_MAX_PER_WINDOW + 3):
        last = await unauthed_client.post(
            "/api/cluster/pairing/manual-claim",
            json={"name": "w-flood", "code": "GUESS234"},
        )
    assert last.status_code == 429
    _cl._manual_claim_hits.clear()


@pytest.mark.asyncio
async def test_manual_claim_429_carries_retry_after(unauthed_client):
    """A 429 must tell a well-behaved worker how long to wait."""
    import tinyagentos.routes.cluster as _cl
    _cl._manual_claim_hits.clear()
    try:
        last = None
        for _ in range(_cl._MANUAL_CLAIM_MAX_PER_WINDOW + 3):
            last = await unauthed_client.post(
                "/api/cluster/pairing/manual-claim",
                json={"name": "w-retry", "code": "GUESS234"},
            )
        assert last.status_code == 429
        retry_after = int(last.headers["retry-after"])
        assert 1 <= retry_after <= int(_cl._MANUAL_CLAIM_WINDOW_SECS)
    finally:
        _cl._manual_claim_hits.clear()


# ---------------------------------------------------------------------------
# Pairing identity proof (#119): the controller proves possession of the
# hub key whose fingerprint it advertises over mDNS, so a worker can
# refuse a LAN impostor before any pairing state is created.
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_identity_proof_returns_verifiable_proof(
    unauthed_client, tmp_data_dir, monkeypatch
):
    """Unauthenticated like announce/claim. The returned pubkey must hash
    to the node's advertised hub fingerprint and the signature must
    verify over the worker's nonce."""
    from tinyagentos.hub import identity

    monkeypatch.setenv("TAOS_DATA_DIR", str(tmp_data_dir))
    nonce = secrets.token_hex(32)
    resp = await unauthed_client.post(
        "/api/cluster/pairing/identity-proof", json={"nonce": nonce}
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["fingerprint"] == identity.signing_fingerprint()
    assert identity.fingerprint(body["signing_pubkey"]) == body["fingerprint"]
    assert identity.verify_signature(
        body["signing_pubkey"],
        identity.pairing_proof_message(nonce),
        body["signature"],
    )


@pytest.mark.asyncio
async def test_identity_proof_signature_is_bound_to_the_nonce(
    unauthed_client, tmp_data_dir, monkeypatch
):
    """A proof captured for one nonce must not verify for another."""
    from tinyagentos.hub import identity

    monkeypatch.setenv("TAOS_DATA_DIR", str(tmp_data_dir))
    nonce = secrets.token_hex(32)
    resp = await unauthed_client.post(
        "/api/cluster/pairing/identity-proof", json={"nonce": nonce}
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    other = secrets.token_hex(32)
    assert not identity.verify_signature(
        body["signing_pubkey"],
        identity.pairing_proof_message(other),
        body["signature"],
    )


@pytest.mark.asyncio
async def test_identity_proof_rejects_malformed_nonce(
    unauthed_client, tmp_data_dir, monkeypatch
):
    monkeypatch.setenv("TAOS_DATA_DIR", str(tmp_data_dir))
    for bad in ("", "zz" * 32, "ab" * 8, "AB" * 32, "a" * 200):
        resp = await unauthed_client.post(
            "/api/cluster/pairing/identity-proof", json={"nonce": bad}
        )
        assert resp.status_code == 400, (bad, resp.text)


# ---------------------------------------------------------------------------
# Reserved names are refused at pairing
# ---------------------------------------------------------------------------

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
