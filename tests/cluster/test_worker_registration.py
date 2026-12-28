"""Task 22: Tests for extended WorkerInfo fields + ClusterManager.get_worker."""
from __future__ import annotations

import asyncio
import json as _json
from dataclasses import asdict

import pytest

from tinyagentos.cluster.worker_protocol import WorkerInfo
from tinyagentos.cluster.manager import ClusterManager


class TestWorkerInfoNewFields:
    """WorkerInfo should carry worker_url, signing_key, and tls_cert_provider."""

    def test_worker_url_defaults_to_none(self):
        w = WorkerInfo(name="w", url="http://localhost:9000")
        assert w.worker_url is None

    def test_signing_key_defaults_to_empty_bytes(self):
        w = WorkerInfo(name="w", url="http://localhost:9000")
        assert isinstance(w.signing_key, bytes)
        assert w.signing_key == b""

    def test_tls_cert_provider_defaults_to_none(self):
        w = WorkerInfo(name="w", url="http://localhost:9000")
        assert w.tls_cert_provider is None

    def test_can_set_worker_url(self):
        w = WorkerInfo(name="w", url="http://localhost:9000", worker_url="http://10.0.0.1:6969")
        assert w.worker_url == "http://10.0.0.1:6969"

    def test_can_set_signing_key(self):
        key = b"\x01" * 32
        w = WorkerInfo(name="w", url="http://localhost:9000", signing_key=key)
        assert w.signing_key == key

    def test_can_set_tls_cert_provider(self):
        w = WorkerInfo(name="w", url="http://localhost:9000", tls_cert_provider="letsencrypt")
        assert w.tls_cert_provider == "letsencrypt"

    def test_new_fields_serialise_via_asdict(self):
        key = b"\xab" * 32
        w = WorkerInfo(
            name="w",
            url="http://localhost:9000",
            worker_url="http://10.0.0.1:6969",
            signing_key=key,
            tls_cert_provider="letsencrypt",
        )
        d = asdict(w)
        assert d["worker_url"] == "http://10.0.0.1:6969"
        assert d["signing_key"] == key
        assert d["tls_cert_provider"] == "letsencrypt"


class TestClusterManagerGetWorker:
    """ClusterManager.get_worker should return the named worker or None."""

    def test_get_worker_returns_none_when_empty(self):
        mgr = ClusterManager()
        assert mgr.get_worker("nonexistent") is None

    def test_get_worker_returns_worker_after_register(self):
        mgr = ClusterManager()
        w = WorkerInfo(name="myworker", url="http://localhost:9001")
        asyncio.run(mgr.register_worker(w))
        result = mgr.get_worker("myworker")
        assert result is not None
        assert result.name == "myworker"

    def test_get_worker_returns_correct_instance(self):
        mgr = ClusterManager()
        w1 = WorkerInfo(name="alpha", url="http://localhost:9001")
        w2 = WorkerInfo(name="beta", url="http://localhost:9002")
        asyncio.run(mgr.register_worker(w1))
        asyncio.run(mgr.register_worker(w2))
        assert mgr.get_worker("alpha").name == "alpha"
        assert mgr.get_worker("beta").name == "beta"
        assert mgr.get_worker("gamma") is None

    def test_get_worker_sees_signing_key(self):
        key = b"\x42" * 32
        mgr = ClusterManager()
        w = WorkerInfo(name="local", url="http://127.0.0.1:6969", signing_key=key)
        asyncio.run(mgr.register_worker(w))
        found = mgr.get_worker("local")
        assert found.signing_key == key


@pytest.mark.asyncio
async def test_worker_register_accepts_lxc_capacity_fields(client, app, pair_and_register_worker):
    payload = {
        "name": "test-worker-lxc-fields",
        "url": "http://192.168.1.50:6970",
        "host_lan_ip": "192.168.1.50",
        "storage_cap_bytes": 500_000_000_000,
        "storage_used_bytes": 12_345_678,
        "bytes_deduped_total": 0,
        "worker_lxc_image_version": "ubuntu/24.04/amd64",
    }
    resp = await pair_and_register_worker(client, app, payload)
    assert resp.status_code == 200
    workers = (await client.get("/api/cluster/workers")).json()
    me = next(w for w in workers if w["name"] == "test-worker-lxc-fields")
    assert me["host_lan_ip"] == "192.168.1.50"
    assert me["storage_cap_bytes"] == 500_000_000_000
    assert me["storage_used_bytes"] == 12_345_678
    assert me["bytes_deduped_total"] == 0
    assert me["worker_lxc_image_version"] == "ubuntu/24.04/amd64"


# --- disk inventory (tsk-bguwkt) ------------------------------------------

_GOOD_DISK = {
    "id": "abc123def456",
    "model": "Samsung SSD 860",
    "size_bytes": 512_110_190_592,
    "rotational": False,
    "transport": "sata",
    "partitions": [
        {"fstype": "ext4", "mountpoints": ["/"], "avail_bytes": 240_000_000_000, "use_pct": "53%"}
    ],
}


def _reg_payload(name: str, hardware: dict, host_ip: str = "192.168.1.60") -> dict:
    return {
        "name": name,
        "url": f"http://{host_ip}:6971",
        "host_lan_ip": host_ip,
        "hardware": hardware,
    }


@pytest.mark.asyncio
async def test_register_with_disks_round_trips_into_workers(
    client, app, pair_and_register_worker
):
    hw = {"ram_mb": 8192, "disks": [_GOOD_DISK]}
    resp = await pair_and_register_worker(client, app, _reg_payload("disk-worker", hw))
    assert resp.status_code == 200
    workers = (await client.get("/api/cluster/workers")).json()
    me = next(w for w in workers if w["name"] == "disk-worker")
    assert me["hardware"]["disks"] == [_GOOD_DISK]


@pytest.mark.asyncio
async def test_register_rejects_too_many_disks(client, app, pair_and_register_worker):
    hw = {"ram_mb": 8192, "disks": [_GOOD_DISK] * 65}
    resp = await pair_and_register_worker(client, app, _reg_payload("disk-flood", hw))
    assert resp.status_code == 400
    assert "disks" in resp.json()["error"]


@pytest.mark.asyncio
async def test_register_rejects_non_list_disks(client, app, pair_and_register_worker):
    hw = {"ram_mb": 8192, "disks": "not-a-list"}
    resp = await pair_and_register_worker(client, app, _reg_payload("disk-bad", hw))
    assert resp.status_code == 400
    assert "disks" in resp.json()["error"]


@pytest.mark.asyncio
async def test_register_without_disks_still_works(client, app, pair_and_register_worker):
    hw = {"ram_mb": 8192}
    resp = await pair_and_register_worker(client, app, _reg_payload("disk-none", hw))
    assert resp.status_code == 200
    workers = (await client.get("/api/cluster/workers")).json()
    me = next(w for w in workers if w["name"] == "disk-none")
    assert "disks" not in me["hardware"]


@pytest.mark.asyncio
async def test_register_rejects_non_string_mountpoints(client, app, pair_and_register_worker):
    """CR 4999710087: every mountpoints item must be a str, e.g. [123] -> 400."""
    bad = dict(_GOOD_DISK)
    bad["partitions"] = [
        {"fstype": "ext4", "mountpoints": [123], "avail_bytes": 1, "use_pct": "1%"}
    ]
    hw = {"ram_mb": 8192, "disks": [bad]}
    resp = await pair_and_register_worker(client, app, _reg_payload("disk-mp", hw))
    assert resp.status_code == 400
    assert "mountpoints" in resp.json()["error"]


@pytest.mark.asyncio
async def test_heartbeat_rejects_non_string_mountpoints(
    client, app, pair_and_register_worker, worker_request_signer
):
    """The same mountpoints check runs on the heartbeat path (lead 13089 item 3).

    The heartbeat route is HMAC-gated (`require_worker_hmac`), so this posts a
    properly signed request for the registered worker; an unsigned post is 401,
    not the 400 under test.
    """
    await pair_and_register_worker(client, app, _reg_payload("disk-hb", {"ram_mb": 8192}))
    bad = dict(_GOOD_DISK)
    bad["partitions"] = [
        {"fstype": "ext4", "mountpoints": [123], "avail_bytes": 1, "use_pct": "1%"}
    ]
    body = _json.dumps(
        {"name": "disk-hb", "load": 0.1, "backends": [], "hardware": {"disks": [bad]}}
    ).encode()
    signing_key = await app.state.cluster_pairing.get_signing_key("disk-hb")
    headers = worker_request_signer(
        signing_key, "disk-hb", "POST", "/api/cluster/heartbeat", body
    )
    resp = await client.post(
        "/api/cluster/heartbeat",
        content=body,
        headers={**headers, "content-type": "application/json"},
    )
    assert resp.status_code == 400
    assert "mountpoints" in resp.json()["error"]


@pytest.mark.asyncio
async def test_register_accepts_exactly_the_cap_and_rejects_one_over(
    client, app, pair_and_register_worker
):
    """The controller cap is the shared constant: 64 entries pass, 65 -> 400.

    Each registration uses a distinct worker name (pairing is keyed by name; a
    re-pair of the same name returns 409, not the 400 under test).
    """
    from tinyagentos.cluster.worker_protocol import MAX_DISK_INVENTORY_ENTRIES

    hw = {"ram_mb": 8192, "disks": [_GOOD_DISK] * MAX_DISK_INVENTORY_ENTRIES}
    resp = await pair_and_register_worker(client, app, _reg_payload("disk-cap-a", hw, "192.168.1.70"))
    assert resp.status_code == 200
    hw = {"ram_mb": 8192, "disks": [_GOOD_DISK] * (MAX_DISK_INVENTORY_ENTRIES + 1)}
    resp = await pair_and_register_worker(client, app, _reg_payload("disk-cap-b", hw, "192.168.1.71"))
    assert resp.status_code == 400
    assert "disks" in resp.json()["error"]
