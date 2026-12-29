"""Per-card leases: a card the controller cannot measure reads as unknown.

Review follow-ups to tsk-3whzhd (see test_worker_pergpu_leases.py for the
main contract). Each case here pins one way a stale, unmeasured or
unidentifiable card used to pass as measured:

* the A2A check answered ``vram_verified: true`` for an unmeasured card,
  because the card's total size stood in for its free memory;
* a worker whose probe stopped returning rows kept its last list fresh;
* a probe row that could be named neither by PCI address nor by position
  carried its real uuid under a neighbour's resource id;
* a slow probe dated its reading at the end of the probe, not the start;
* an expired lease still counted against a card's free memory.
"""
from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import patch

import pytest

from test_leases import _heartbeat
from test_routes_a2a_gpu_lease import bus, lease_client  # noqa: F401  (fixtures)
from test_worker_pergpu_leases import (  # noqa: F401  (a2a_client is a fixture)
    _BUSY_0, _IDLE_1, _NODE, _card, _claim, _two_card_worker, a2a_client,
)

from tinyagentos.cluster import gpu_device_probe
from tinyagentos.cluster.gpu_devices import vram_refusal
from tinyagentos.cluster.worker_protocol import GpuLease
from tinyagentos.hardware import GpuInfo


@pytest.mark.asyncio
@pytest.mark.usefixtures("bus")
@pytest.mark.parametrize("age_ms, measured", [(50, False), (3_600_000, True)])
async def test_a2a_check_on_an_unknown_card_is_admitted_unverified(a2a_client, age_ms, measured):  # noqa: F811
    app = a2a_client._app
    card_1 = _card(1, "GPU-bbbb-1111", 12288, 100, measured=measured)
    await _two_card_worker(a2a_client, app, legacy_free=0, devices=[_BUSY_0, card_1], age_ms=age_ms)
    resp = await a2a_client.get(
        "/api/a2a/gpu/check", params={"node": _NODE, "vram_mb": 6000, "resource": "gpu-cuda-1"})
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert data["admitted"] is True, data
    assert data["vram_verified"] is False, data
    assert data["free_mb"] is None and data["capacity_mb"] is None, data
    assert data["device"]["id"] == "gpu-cuda-1"


@pytest.mark.asyncio
@pytest.mark.parametrize("next_rows", [[], None, [{"id": "NOT VALID"}]], ids=["empty", "absent", "invalid"])
async def test_a_worker_that_stops_reporting_cards_reads_unknown_at_once(client, app, next_rows):
    key = await _two_card_worker(client, app, legacy_free=0)
    # Card 0 is nearly full on the first sample: a 6000 MiB claim is refused.
    assert (await _claim(client, app, "gpu-cuda-0", 6000)).status_code == 409
    # The next heartbeat carries no usable rows (the probe stopped answering).
    await _heartbeat(client, key, _NODE, resources=["cpu-inference", "gpu-cuda-0", "gpu-cuda-1"],
                     free_vram_mb=0, used_vram_mb=0, gpu_devices=next_rows, gpu_devices_age_ms=50)
    resp = await _claim(client, app, "gpu-cuda-0", 6000)
    assert resp.status_code == 200, resp.text
    assert resp.json()["device"]["free_mb"] is None


@pytest.mark.asyncio
async def test_worker_with_no_card_rows_keeps_the_single_figure(client, app):
    """An older worker never sent rows: an empty list changes nothing for it."""
    from test_leases import _register_worker
    from test_worker_pergpu_leases import _URL

    key = await _register_worker(client, app, _NODE, _URL)
    await _heartbeat(client, key, _NODE, resources=["cpu-inference", "gpu-cuda-0"],
                     free_vram_mb=4000, used_vram_mb=0, gpu_devices=[])
    worker = app.state.cluster_manager.get_worker(_NODE)
    assert not getattr(worker, "gpu_devices", None)
    assert (await _claim(client, app, "gpu-cuda-0", 6000)).status_code == 409


def _unjoinable_probe() -> list[dict]:
    """Two cards in the profile, no PCI data, and nvidia-smi lists only card 1."""
    a = GpuInfo(type="nvidia", model="A", vram_mb=24576, cuda=True)
    b = GpuInfo(type="nvidia", model="B", vram_mb=12288, cuda=True)
    smi = SimpleNamespace(returncode=0, stdout="1, GPU-bbbb-1111, B, 12288, 100, \n", stderr="")
    with patch("tinyagentos.gpu_probe.shutil.which", return_value="/usr/bin/nvidia-smi"), \
            patch("tinyagentos.gpu_probe.subprocess.run", return_value=smi), \
            patch("tinyagentos.system_stats.read_all_amd_gpus", return_value=None), \
            patch("tinyagentos.system_stats.read_all_intel_gpus", return_value=None):
        return gpu_device_probe.probe_gpu_devices({"gpus": [vars(a), vars(b)]})


@pytest.mark.asyncio
async def test_an_unnamed_probe_row_never_binds_its_uuid_to_a_neighbour(client, app):
    rows = _unjoinable_probe()
    assert len(rows) == 1
    assert rows[0]["id"] not in ("gpu-cuda-0", "gpu-cuda-1"), rows
    assert rows[0]["uuid"] is None and rows[0]["measured"] is False, rows
    # Through the controller: card 1's uuid must not lease card 0.
    await _two_card_worker(client, app, legacy_free=0, devices=rows)
    resp = await _claim(client, app, "GPU-bbbb-1111", 100)
    assert resp.status_code != 200 or resp.json()["resource_id"] != f"{_NODE}:gpu-cuda-0", resp.text
    assert app.state.cluster_manager.get_leases() == []


def test_a_slow_probe_is_dated_from_its_start():
    from tinyagentos.worker.heartbeat_gpu import gpu_heartbeat_fields

    clock = SimpleNamespace(now=1000.0)
    fake_time = SimpleNamespace(time=lambda: clock.now)

    def slow_probe(_hardware):
        clock.now += 5.0  # the probe takes 5 s
        return [dict(_IDLE_1)]

    with patch.object(gpu_device_probe, "time", fake_time), \
            patch("tinyagentos.worker.heartbeat_gpu.time", fake_time), \
            patch.object(gpu_device_probe, "probe_gpu_devices", slow_probe), \
            patch("tinyagentos.cluster.worker_capacity.gpu_vram_snapshot", return_value=None):
        fields = gpu_heartbeat_fields(None)
    assert fields["gpu_devices_age_ms"] >= 5000, fields


def test_an_expired_lease_does_not_count_against_the_card():
    now = 2000.0
    worker = SimpleNamespace(
        name=_NODE, resources=["gpu-cuda-0", "gpu-cuda-1"], free_vram_mb=None,
        gpu_devices=[_card(1, "GPU-bbbb-1111", 12288, 6288)], gpu_devices_sampled_at=now - 5,
    )
    expired = GpuLease(lease_id="l_old", resource_id=f"{_NODE}:gpu-cuda-1", caller="x",
                       expires_at=now - 1, required_vram_mb=6000, granted_at=now - 3)
    reason, device, _swap = vram_refusal(worker, "gpu-cuda-1", 6000, [expired], now=now)
    assert reason is None, reason
    assert device["free_mb"] == 6000
