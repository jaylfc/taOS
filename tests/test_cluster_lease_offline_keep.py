"""tsk-qokywl: a worker that misses one heartbeat window must not silently drop
a long job's GPU lease.

The monitor loop in tinyagentos/cluster/manager.py used to release every lease
on a worker the moment it went offline for missed heartbeats, so the next
renewal got 409 "lease not found or expired" and the job ran with no lease
while its holder believed it had one. The fix keeps the worker's leases until
their own expires_at (the sweep lapses them if the worker never returns); a
fenced or hard-drained worker still releases at once.

These tests drive the real ClusterManager._monitor_loop with a worker whose
last_heartbeat is stale, and the real claim/renew paths.
"""

from __future__ import annotations

import asyncio
import json
import time

import pytest

from tinyagentos.cluster.manager import ClusterManager, HEARTBEAT_TIMEOUT
from tinyagentos.cluster.worker_protocol import WorkerInfo

pytestmark = [pytest.mark.asyncio, pytest.mark.timeout(20)]


def _worker(name: str, *, free_vram: int | None = 8000, status: str = "online") -> WorkerInfo:
    w = WorkerInfo(name=name, url=f"http://{name}:9000", capabilities=["llm-chat"], free_vram_mb=free_vram)
    w.status = status
    w.last_heartbeat = time.time()
    return w


async def _run_one_iteration(mgr: ClusterManager) -> None:
    """Let the monitor loop run a single pass, then stop it."""
    task = asyncio.create_task(mgr._monitor_loop())
    # One pass runs immediately; give it time to complete the offline transition
    # and the sweep, then cancel the loop.
    await asyncio.sleep(0.2)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task


async def test_lease_survives_heartbeat_timeout_and_renews():
    """(a) a lease with time left survives a heartbeat-timeout offline and renews 200."""
    mgr = ClusterManager()
    mgr._workers["gpu-node"] = _worker("gpu-node")
    lease = await mgr.claim_lease("gpu-node:gpu-cuda-0", caller="bench", ttl_seconds=1800, required_vram_mb=4000)
    assert lease is not None

    # The worker misses its heartbeat window.
    mgr._workers["gpu-node"].last_heartbeat = time.time() - HEARTBEAT_TIMEOUT - 5
    await _run_one_iteration(mgr)

    # The worker is offline but the lease is KEPT (not dropped).
    assert mgr._workers["gpu-node"].status == "offline"
    assert lease.lease_id in mgr._leases, "lease must survive a heartbeat-timeout offline"

    # Renewal succeeds while the lease has time left.
    renewed = await mgr.renew_lease(lease.lease_id, ttl_seconds=1800)
    assert renewed is not None, "renewal of an offline worker's unexpired lease must succeed"


async def test_kept_lease_lapses_at_own_expiry():
    """(b) the same lease lapses at its own expiry if the worker never returns."""
    mgr = ClusterManager()
    mgr._workers["gpu-node"] = _worker("gpu-node")
    lease = await mgr.claim_lease("gpu-node:gpu-cuda-0", caller="bench", ttl_seconds=1, required_vram_mb=4000)
    assert lease is not None

    mgr._workers["gpu-node"].last_heartbeat = time.time() - HEARTBEAT_TIMEOUT - 5
    await _run_one_iteration(mgr)
    # Still kept right after the offline transition (ttl 1s may not have elapsed yet).
    assert mgr._workers["gpu-node"].status == "offline"

    # Let the lease's own ttl elapse, then sweep again: it must lapse.
    await asyncio.sleep(1.2)
    await _run_one_iteration(mgr)
    assert lease.lease_id not in mgr._leases, "a kept lease must lapse at its own expiry"


async def test_fenced_worker_releases_leases_at_once():
    """(c) a fenced controller still releases its leases at once (unchanged)."""
    mgr = ClusterManager()
    mgr._workers["gpu-node"] = _worker("gpu-node")
    lease = await mgr.claim_lease("gpu-node:gpu-cuda-0", caller="bench", ttl_seconds=1800, required_vram_mb=4000)
    assert lease is not None

    mgr._fenced = True
    await _run_one_iteration(mgr)
    assert lease.lease_id not in mgr._leases, "a fenced controller must release leases at once"


async def test_admission_refuses_second_claim_while_offline():
    """(d) admission still refuses a second claim on the card while the worker is offline."""
    mgr = ClusterManager()
    mgr._workers["gpu-node"] = _worker("gpu-node")
    first = await mgr.claim_lease("gpu-node:gpu-cuda-0", caller="bench", ttl_seconds=1800, required_vram_mb=4000)
    assert first is not None

    mgr._workers["gpu-node"].last_heartbeat = time.time() - HEARTBEAT_TIMEOUT - 5
    await _run_one_iteration(mgr)
    assert mgr._workers["gpu-node"].status == "offline"
    assert first.lease_id in mgr._leases

    # A second claim on the same card is refused: the kept lease still counts.
    second = await mgr.claim_lease("gpu-node:gpu-cuda-0", caller="other", ttl_seconds=1800, required_vram_mb=4000)
    assert second is None, "admission must refuse a second claim while the kept lease holds the card"

async def test_renew_response_says_worker_offline(client, app):
    """(route) renewal of an offline worker's kept lease returns 200 with
    worker_offline: true so the caller can tell the worker is not heartbeating."""
    from test_routes_cluster_pairing import pair_worker, sign_worker_request

    async def _register(name, url):
        await app.state.cluster_pairing.init()
        key = await pair_worker(client, app, name, url)
        body = {"name": name, "url": url, "capabilities": ["llm-chat"],
                "hardware": {"gpu": {"model": "GTX 1080", "vram_mb": 8192}}}
        bb = json.dumps(body).encode()
        h = sign_worker_request(key, name, "POST", "/api/cluster/workers", bb)
        h["content-type"] = "application/json"
        r = await client.post("/api/cluster/workers", content=bb, headers=h)
        assert r.status_code == 200, r.text
        return key

    async def _heartbeat(key, name, **fields):
        body = {"name": name, **fields}
        bb = json.dumps(body).encode()
        h = sign_worker_request(key, name, "POST", "/api/cluster/heartbeat", bb)
        h["content-type"] = "application/json"
        r = await client.post("/api/cluster/heartbeat", content=bb, headers=h)
        assert r.status_code == 200, r.text

    key = await _register("gpu-node", "http://10.0.0.9:9000")
    await _heartbeat(key, "gpu-node", free_vram_mb=6000)

    # Claim a lease on the worker's GPU card over the real route.
    auth = {"Authorization": f"Bearer {app.state.auth.get_local_token()}"}
    claim = await client.post(
        "/api/cluster/leases/claim",
        json={"resource_id": "gpu-node:gpu-cuda-0", "caller": "bench",
              "ttl_seconds": 1800, "required_vram_mb": 4000},
        headers=auth,
    )
    assert claim.status_code == 200, claim.text
    lease_id = claim.json()["lease_id"]

    # Mark the worker offline on the controller (missed heartbeat window).
    mgr = app.state.cluster_manager
    mgr._workers["gpu-node"].last_heartbeat = time.time() - HEARTBEAT_TIMEOUT - 5
    mgr._workers["gpu-node"].status = "offline"

    # Renewal succeeds and says the worker is offline.
    renew = await client.post(
        "/api/cluster/leases/renew",
        json={"lease_id": lease_id, "ttl_seconds": 1800},
        headers=auth,
    )
    assert renew.status_code == 200, renew.text
    body = renew.json()
    assert body["status"] == "renewed"
    assert body["worker_offline"] is True
