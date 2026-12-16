"""Per-GPU worker heartbeat and per-device lease admission (tsk-3whzhd).

Seen live: a worker with two cards reported one VRAM figure, and every lease
claim was compared against it. A claim on the idle second card was refused
because the first card was busy, and on a worker that reported the SUM of its
cards a claim on the full first card was admitted because the second had room.

Contract pinned here, through the real routes and the real heartbeat:

* the worker heartbeat carries one row per card (id, uuid, vendor, index,
  total, free/used, measured), with the lease resource name joined to the
  card by PCI address, not by probe order;
* ``/api/cluster/leases/claim`` and ``/api/a2a/gpu/check`` resolve the
  requested resource (``gpu-<class>-<n>``, a card uuid, or ``any``) to that
  card and admit against ITS free memory, and name the card in the response;
* a card under two names (id and uuid) is still one lease;
* a stale or unmeasured card reads as unknown, never as 0 MiB free;
* a heartbeat with no per-card list (older worker) keeps the single-figure
  behaviour.
"""
from __future__ import annotations

import asyncio
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

import pytest
import pytest_asyncio

from test_leases import _auth, _heartbeat, _register_worker
from test_routes_a2a_gpu_lease import bus, lease_client  # noqa: F401  (fixtures)

from tinyagentos.hardware import GpuInfo, HardwareProfile
from tinyagentos.worker.agent import WorkerAgent

_NODE = "gpu-node"
_URL = "http://gpu-node.test:9000"
_RESOURCES = ["cpu-inference", "gpu-cuda-0", "gpu-cuda-1"]


def _card(idx: int, uuid: str, total: int, used: int, *, measured: bool = True) -> dict:
    return {
        "id": f"gpu-cuda-{idx}",
        "uuid": uuid,
        "vendor": "nvidia",
        "index": idx,
        "name": f"card {idx}",
        "total_mb": total,
        "used_mb": used if measured else None,
        "free_mb": (total - used) if measured else None,
        "measured": measured,
    }


# Card 0 is nearly full (484 MiB free), card 1 is idle (12188 MiB free).
_BUSY_0 = _card(0, "GPU-aaaa-0000", 24576, 24092)
_IDLE_1 = _card(1, "GPU-bbbb-1111", 12288, 100)


async def _two_card_worker(client, app, *, legacy_free: int, devices=None, age_ms=50):
    key = await _register_worker(client, app, _NODE, _URL)
    await _heartbeat(
        client, key, _NODE,
        resources=_RESOURCES,
        free_vram_mb=legacy_free,
        used_vram_mb=0,
        gpu_devices=devices if devices is not None else [_BUSY_0, _IDLE_1],
        gpu_devices_age_ms=age_ms,
    )
    return key


async def _claim(client, app, resource: str, mb: int):
    return await client.post(
        "/api/cluster/leases/claim", headers=_auth(app),
        json={
            "resource_id": f"{_NODE}:{resource}",
            "caller": "skald-dispatcher",
            "ttl_seconds": 60,
            "required_vram_mb": mb,
        },
    )


@pytest.mark.asyncio
class TestClusterLeaseClaimPerDevice:
    async def test_claim_on_idle_second_card_is_admitted_while_first_is_full(self, client, app):
        # Legacy figure as an older worker sends it: the FIRST card only.
        await _two_card_worker(client, app, legacy_free=484)
        resp = await _claim(client, app, "gpu-cuda-1", 6000)
        assert resp.status_code == 200, resp.text
        data = resp.json()
        assert data["resource_id"] == f"{_NODE}:gpu-cuda-1"
        assert data["device"]["id"] == "gpu-cuda-1"
        assert data["device"]["uuid"] == "GPU-bbbb-1111"
        assert data["device"]["free_mb"] == 12188

    async def test_claim_on_full_first_card_is_refused_though_second_has_room(self, client, app):
        # Legacy figure as the current worker sends it: the SUM of both cards.
        await _two_card_worker(client, app, legacy_free=484 + 12188)
        resp = await _claim(client, app, "gpu-cuda-0", 6000)
        assert resp.status_code == 409, resp.text
        assert "gpu-cuda-0" in resp.json()["error"]

    async def test_uuid_resolves_to_the_card_and_is_the_same_lease(self, client, app):
        await _two_card_worker(client, app, legacy_free=484)
        resp = await _claim(client, app, "GPU-bbbb-1111", 6000)
        assert resp.status_code == 200, resp.text
        assert resp.json()["resource_id"] == f"{_NODE}:gpu-cuda-1"
        again = await _claim(client, app, "gpu-cuda-1", 100)
        assert again.status_code == 409
        assert again.json()["error"] == "resource already leased"

    async def test_any_picks_the_card_with_room(self, client, app):
        await _two_card_worker(client, app, legacy_free=484)
        resp = await _claim(client, app, "any", 6000)
        assert resp.status_code == 200, resp.text
        assert resp.json()["resource_id"] == f"{_NODE}:gpu-cuda-1"
        assert resp.json()["device"]["id"] == "gpu-cuda-1"

    async def test_any_is_refused_when_no_card_has_room(self, client, app):
        await _two_card_worker(client, app, legacy_free=484 + 12188)
        resp = await _claim(client, app, "any", 20000)
        assert resp.status_code == 409, resp.text

    async def test_stale_card_sample_reads_unknown_not_zero(self, client, app):
        # Card 1 last reported FULL, but that sample is far older than the
        # freshness bound: it must read as unknown (admitted unverified, the
        # lease path's rule for an unmeasured worker), never as 0 MiB free.
        full_1 = _card(1, "GPU-bbbb-1111", 12288, 12288)
        await _two_card_worker(
            client, app, legacy_free=0, devices=[_BUSY_0, full_1], age_ms=3_600_000,
        )
        resp = await _claim(client, app, "gpu-cuda-1", 6000)
        assert resp.status_code == 200, resp.text
        assert resp.json()["device"]["free_mb"] is None

    async def test_unmeasured_card_reads_unknown_not_zero(self, client, app):
        unmeasured_1 = _card(1, "GPU-bbbb-1111", 12288, 0, measured=False)
        await _two_card_worker(client, app, legacy_free=0, devices=[_BUSY_0, unmeasured_1])
        resp = await _claim(client, app, "gpu-cuda-1", 6000)
        assert resp.status_code == 200, resp.text
        assert resp.json()["device"]["measured"] is False

    async def test_freshness_bound_is_three_heartbeats(self, client, app):
        full_1 = _card(1, "GPU-bbbb-1111", 12288, 12288)
        # 14 s old: still fresh, so the full card is refused on its own figure.
        await _two_card_worker(client, app, legacy_free=0, devices=[_BUSY_0, full_1], age_ms=14_000)
        assert (await _claim(client, app, "gpu-cuda-1", 6000)).status_code == 409

    async def test_sample_just_past_the_bound_reads_unknown(self, client, app):
        full_1 = _card(1, "GPU-bbbb-1111", 12288, 12288)
        await _two_card_worker(client, app, legacy_free=0, devices=[_BUSY_0, full_1], age_ms=16_000)
        resp = await _claim(client, app, "gpu-cuda-1", 6000)
        assert resp.status_code == 200, resp.text
        assert resp.json()["device"]["free_mb"] is None

    async def test_bad_and_duplicate_rows_are_dropped_not_the_heartbeat(self, client, app):
        bad = {**_IDLE_1, "id": "NOT VALID", "uuid": "GPU-cccc"}
        dup = {**_card(1, "GPU-aaaa-0000", 12288, 0)}  # claims card 0's uuid under card 1's id
        await _two_card_worker(client, app, legacy_free=0, devices=[_BUSY_0, bad, dup, _IDLE_1])
        worker = app.state.cluster_manager.get_worker(_NODE)
        assert [r["id"] for r in worker.gpu_devices] == ["gpu-cuda-0", "gpu-cuda-1"]
        assert worker.gpu_devices[1]["uuid"] == "GPU-bbbb-1111"

    async def test_two_any_claims_land_on_different_cards(self, client, app):
        roomy_0 = _card(0, "GPU-aaaa-0000", 24576, 100)
        await _two_card_worker(client, app, legacy_free=0, devices=[roomy_0, _IDLE_1])
        first, second = await asyncio.gather(
            _claim(client, app, "any", 6000), _claim(client, app, "any", 6000))
        assert first.status_code == second.status_code == 200, (first.text, second.text)
        assert {first.json()["resource_id"], second.json()["resource_id"]} == {
            f"{_NODE}:gpu-cuda-0", f"{_NODE}:gpu-cuda-1"}

    async def test_old_single_device_heartbeat_still_admitted_against_its_card(self, client, app):
        key = await _register_worker(client, app, _NODE, _URL)
        await _heartbeat(
            client, key, _NODE, resources=["cpu-inference", "gpu-cuda-0"],
            free_vram_mb=8000, used_vram_mb=4000,
        )
        ok = await _claim(client, app, "gpu-cuda-0", 6000)
        assert ok.status_code == 200, ok.text
        assert ok.json()["resource_id"] == f"{_NODE}:gpu-cuda-0"
        await client.post(
            "/api/cluster/leases/release", headers=_auth(app),
            json={"lease_id": ok.json()["lease_id"]},
        )
        too_big = await _claim(client, app, "gpu-cuda-0", 9000)
        assert too_big.status_code == 409


@pytest_asyncio.fixture
async def a2a_client(lease_client):  # noqa: F811  (fixture imported above)
    """The admin lease client with the stores worker registration writes to."""
    store = lease_client._app.state.notifications
    if store._db is None:
        await store.init()
    yield lease_client
    if store._db is not None:
        await store.close()


@pytest.mark.asyncio
@pytest.mark.usefixtures("bus")
class TestA2ACheckPerDevice:
    async def test_check_names_the_card_and_uses_its_free_memory(self, a2a_client):
        app = a2a_client._app
        await _two_card_worker(a2a_client, app, legacy_free=484)
        resp = await a2a_client.get(
            "/api/a2a/gpu/check",
            params={"node": _NODE, "vram_mb": 6000, "resource": "gpu-cuda-1"},
        )
        assert resp.status_code == 200, resp.text
        data = resp.json()
        assert data["admitted"] is True, data
        assert data["free_mb"] == 12188
        assert data["capacity_mb"] == 12288
        assert data["device"]["id"] == "gpu-cuda-1"

    async def test_check_any_resolves_to_the_card_with_room(self, a2a_client):
        app = a2a_client._app
        await _two_card_worker(a2a_client, app, legacy_free=484)
        resp = await a2a_client.get(
            "/api/a2a/gpu/check",
            params={"node": _NODE, "vram_mb": 6000, "resource": "any"},
        )
        assert resp.status_code == 200, resp.text
        data = resp.json()
        assert data["admitted"] is True, data
        assert data["resource"] == "gpu-cuda-1"

    async def test_any_with_no_card_that_fits_is_denied(self, a2a_client):
        app = a2a_client._app
        await _two_card_worker(a2a_client, app, legacy_free=484 + 12188)
        check = await a2a_client.get(
            "/api/a2a/gpu/check", params={"node": _NODE, "vram_mb": 20000, "resource": "any"})
        assert check.status_code == 200, check.text
        assert check.json()["admitted"] is False, check.json()
        assert "20000 MiB" in check.json()["reason"]
        claim = await a2a_client.post(
            "/api/a2a/gpu/claim", json={"node": _NODE, "vram_mb": 20000, "resource": "any"})
        assert claim.status_code == 409, claim.text
        assert app.state.cluster_manager.get_leases() == []

    async def test_claim_by_uuid_leases_the_canonical_card(self, a2a_client):
        app = a2a_client._app
        await _two_card_worker(a2a_client, app, legacy_free=484)
        resp = await a2a_client.post(
            "/api/a2a/gpu/claim",
            json={"node": _NODE, "vram_mb": 6000, "resource": "GPU-bbbb-1111"},
        )
        assert resp.status_code == 200, resp.text
        leases = app.state.cluster_manager.get_leases()
        assert [lease.resource_id for lease in leases] == [f"{_NODE}:gpu-cuda-1"]


    async def test_release_by_uuid_frees_the_card(self, a2a_client):
        app = a2a_client._app
        await _two_card_worker(a2a_client, app, legacy_free=484)
        claimed = await a2a_client.post(
            "/api/a2a/gpu/claim", json={"node": _NODE, "vram_mb": 6000, "resource": "gpu-cuda-1"})
        assert claimed.status_code == 200, claimed.text
        released = await a2a_client.post(
            "/api/a2a/gpu/release", json={"node": _NODE, "resource": "GPU-bbbb-1111"})
        assert released.status_code == 200, released.text
        assert released.json()["lease_id"] == claimed.json()["lease_id"]
        assert app.state.cluster_manager.get_leases() == []


# ── the worker side: what the real heartbeat sends ──────────────────────────

# nvidia-smi lists the cards in an order that differs from PCI order, so a
# join by position would swap the two resource names.
_NVIDIA_SMI = (
    "0, GPU-aaaa-0000, Card A, 12288, 100, 00000000:0A:00.0\n"
    "1, GPU-bbbb-1111, Card B, 24576, 24000, 00000000:01:00.0\n"
)


def _profile() -> HardwareProfile:
    a = GpuInfo(type="nvidia", model="Card B", vram_mb=24576, cuda=True, pci_address="0000:01:00.0")
    b = GpuInfo(type="nvidia", model="Card A", vram_mb=12288, cuda=True, pci_address="0000:0a:00.0")
    return HardwareProfile(ram_mb=16384, gpu=a, gpus=[a, b])


def _capturing_client(captured: dict):
    class _Client:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            pass

        async def post(self, url, **kwargs):
            captured["body"] = json.loads(kwargs["content"])
            resp = Mock()
            resp.status_code = 200
            resp.json.return_value = {"status": "ok", "generation": 1}
            return resp

    return _Client


_KV = {"legacy": ["fp16"], "k": ["fp16"], "v": ["fp16"], "boundary": False}


@pytest.mark.asyncio
async def test_worker_heartbeat_sends_one_row_per_card_joined_by_pci():
    captured: dict = {}
    agent = WorkerAgent(controller_url="http://controller.test:9000", name="w", worker_port=9000)
    agent._registered = True
    smi = SimpleNamespace(returncode=0, stdout=_NVIDIA_SMI, stderr="")
    snap = {"storage_cap_bytes": 0, "storage_used_bytes": 0, "bytes_deduped_total": 0}
    with patch("tinyagentos.worker.pairing.load_signing_key", return_value=b"k"), \
            patch("httpx.AsyncClient", _capturing_client(captured)), \
            patch("tinyagentos.hardware.detect_hardware", return_value=_profile()), \
            patch.object(agent, "detect_backends", new_callable=AsyncMock, return_value=[]), \
            patch.object(agent, "detect_capabilities", return_value=[]), \
            patch.object(agent, "detect_kv_quant_support", return_value=_KV), \
            patch("tinyagentos.cluster.worker_capacity.capacity_snapshot", return_value=snap), \
            patch("tinyagentos.cluster.worker_capacity.gpu_vram_snapshot", return_value=None), \
            patch("tinyagentos.gpu_probe.shutil.which", return_value="/usr/bin/nvidia-smi"), \
            patch("tinyagentos.gpu_probe.subprocess.run", return_value=smi), \
            patch("tinyagentos.system_stats.read_all_amd_gpus", return_value=None), \
            patch("tinyagentos.system_stats.read_all_intel_gpus", return_value=None), \
            patch("tinyagentos.worker.agent.psutil.cpu_percent", return_value=0.0):
        assert await agent.heartbeat() == 200
    body = captured["body"]
    rows = {row["uuid"]: row for row in body["gpu_devices"]}
    # The lowest PCI address is gpu-cuda-0 (detect_hardware's order), even
    # though nvidia-smi lists it second.
    assert rows["GPU-bbbb-1111"]["id"] == "gpu-cuda-0"
    assert rows["GPU-aaaa-0000"]["id"] == "gpu-cuda-1"
    assert rows["GPU-bbbb-1111"]["free_mb"] == 576
    assert rows["GPU-aaaa-0000"]["free_mb"] == 12188
    assert all(r["vendor"] == "nvidia" and r["measured"] is True for r in rows.values())
    assert isinstance(body["gpu_devices_age_ms"], int)


def test_without_a_pci_join_a_skipped_probe_row_is_sent_unmeasured():
    """nvidia-smi dropped card 0's row and nothing carries a PCI address: the
    remaining row cannot be named by position, so its figures must not be
    trusted under a neighbour's name."""
    from tinyagentos.cluster.gpu_device_probe import probe_gpu_devices

    a = GpuInfo(type="nvidia", model="A", vram_mb=24576, cuda=True)
    b = GpuInfo(type="nvidia", model="B", vram_mb=12288, cuda=True)
    hardware = {"gpus": [vars(a), vars(b)]}
    smi = SimpleNamespace(returncode=0, stdout="1, GPU-bbbb-1111, B, 12288, 100, \n", stderr="")
    with patch("tinyagentos.gpu_probe.shutil.which", return_value="/usr/bin/nvidia-smi"), \
            patch("tinyagentos.gpu_probe.subprocess.run", return_value=smi), \
            patch("tinyagentos.system_stats.read_all_amd_gpus", return_value=None), \
            patch("tinyagentos.system_stats.read_all_intel_gpus", return_value=None):
        rows = probe_gpu_devices(hardware)
    assert len(rows) == 1
    assert rows[0]["measured"] is False and rows[0]["free_mb"] is None
