"""Per-GPU VRAM probe and ledger (card tsk-ew4mtd, design F5).

A fake ``nvidia-smi`` serves a captured 2-GPU table (24 GB + 12 GB) and a
1-GPU table. Tests drive the real callers (the probe, the ledger with its
default probe, the arbiter's admission) through that fake, so they fail on a
reader that only looks at the first card.
"""

from __future__ import annotations

import subprocess
from unittest.mock import patch

import pytest

from tinyagentos.scheduler.gpu_arbiter import GpuArbiter
from tinyagentos.vram_reservation import VramReservationManager

UUID_A = "GPU-aaaaaaaa-0000-0000-0000-000000000001"
UUID_B = "GPU-bbbbbbbb-0000-0000-0000-000000000002"

# index, uuid, name, memory.total, memory.used (MiB)
TWO_GPUS = [
    (0, UUID_A, "NVIDIA GeForce RTX 3090", 24576, 0),
    (1, UUID_B, "NVIDIA GeForce RTX 3060", 12288, 0),
]
ONE_GPU = [(0, UUID_A, "NVIDIA GeForce RTX 3090", 24576, 4096)]


def _fake_smi(table):
    """Return a subprocess.run stand-in answering any --query-gpu field list."""

    def column(row, field):
        index, uuid, name, total, used = row
        return {
            "index": str(index),
            "uuid": uuid,
            "name": name,
            "memory.total": str(total),
            "memory.used": str(used),
            "memory.free": str(total - used),
            "count": str(len(table)),
        }[field]

    def run(cmd, **_kwargs):
        query = next(a for a in cmd if a.startswith("--query-gpu="))
        fields = query.split("=", 1)[1].split(",")
        lines = [", ".join(column(r, f) for f in fields) for r in table]
        return subprocess.CompletedProcess(cmd, 0, stdout="\n".join(lines) + "\n")

    return run


def _host(table):
    run = patch("subprocess.run", side_effect=_fake_smi(table))
    which = patch("shutil.which", return_value="/usr/bin/nvidia-smi")
    return run, which


class _Host:
    def __init__(self, table):
        self._patches = _host(table)

    def __enter__(self):
        for p in self._patches:
            p.start()

    def __exit__(self, *exc):
        for p in self._patches:
            p.stop()


def _full_first_card():
    return [(0, UUID_A, "NVIDIA GeForce RTX 3090", 24576, 24576), TWO_GPUS[1]]


# (a) the probe returns one row per card -------------------------------------


def test_probe_returns_both_cards_keyed_by_uuid():
    from tinyagentos.gpu_probe import probe_gpus

    with _Host(TWO_GPUS):
        devices = probe_gpus()
    assert [d.uuid for d in devices] == [UUID_A, UUID_B]
    assert [d.index for d in devices] == [0, 1]
    assert [d.total_mb for d in devices] == [24576, 12288]
    assert [d.free_mb for d in devices] == [24576, 12288]


def test_read_nvidia_vram_aggregates_every_card():
    from tinyagentos.system_stats import read_nvidia_vram

    with _Host(TWO_GPUS):
        assert read_nvidia_vram() == (0, 24576 + 12288)


# (b) a reservation on card two leaves card one untouched --------------------


@pytest.mark.asyncio
async def test_reservation_on_second_card_leaves_first_card_free_unchanged():
    with _Host(TWO_GPUS):
        mgr = VramReservationManager()
        before = mgr.available_by_device()
        res = await mgr.reserve(10240, caller="t", device_id=UUID_B)
        after = mgr.available_by_device()
    assert res is not None and res.device_id == UUID_B
    assert after[UUID_A] == before[UUID_A] == (24576, 24576)
    assert after[UUID_B] == (12288 - 10240, 12288)


@pytest.mark.asyncio
async def test_reservation_cannot_overcommit_one_card():
    with _Host(TWO_GPUS):
        mgr = VramReservationManager()
        assert await mgr.reserve(10240, device_id=UUID_B) is not None
        assert await mgr.reserve(10240, device_id=UUID_B) is None
        assert await mgr.reserve(10240, device_id=UUID_A) is not None


@pytest.mark.asyncio
async def test_release_returns_capacity_to_its_own_card():
    with _Host(TWO_GPUS):
        mgr = VramReservationManager()
        res = await mgr.reserve(10240, device_id=UUID_B)
        assert mgr.release(res.reservation_id)
        assert mgr.available_by_device()[UUID_B] == (12288, 12288)
        assert mgr.reserved_vram_mb == 0


@pytest.mark.asyncio
async def test_unspecified_device_lands_on_a_card_that_fits():
    with _Host(_full_first_card()):
        mgr = VramReservationManager()
        res = await mgr.reserve(8192, caller="t")
    assert res is not None and res.device_id == UUID_B


@pytest.mark.asyncio
async def test_unknown_device_id_is_refused_not_admitted_anywhere():
    with _Host(TWO_GPUS):
        mgr = VramReservationManager()
        assert await mgr.reserve(1024, device_id="GPU-missing") is None


# (c) the arbiter sees the second card when the first is full ----------------


@pytest.mark.asyncio
async def test_arbiter_admits_on_second_card_when_first_is_full():
    with _Host(_full_first_card()):
        arbiter = GpuArbiter()
        admission = await arbiter._reserve_and_check("task-1", 8192)
    assert admission.admitted, admission.reason
    assert admission.free_vram_mb == 12288


@pytest.mark.asyncio
async def test_arbiter_refuses_when_no_single_card_fits():
    with _Host(_full_first_card()):
        arbiter = GpuArbiter()
        admission = await arbiter._reserve_and_check("task-1", 16384)
    assert not admission.admitted


# (d) a 1-GPU host behaves exactly as before ---------------------------------


@pytest.mark.asyncio
async def test_single_gpu_host_is_unchanged():
    with _Host(ONE_GPU):
        mgr = VramReservationManager()
        assert mgr.available_vram() == (24576 - 4096, 24576)
        res = await mgr.reserve(10000, caller="t")
        assert res is not None
        assert mgr.reserved_vram_mb == 10000
        assert mgr.available_vram() == (24576 - 4096 - 10000, 24576)
        assert await mgr.reserve(20000) is None
        stats = mgr.stats()
    assert stats["free_vram_mb"] == 24576 - 4096
    assert stats["total_vram_mb"] == 24576
    assert stats["reserved_vram_mb"] == 10000
    assert stats["effective_free_mb"] == 24576 - 4096 - 10000


@pytest.mark.asyncio
async def test_single_gpu_arbiter_admission_is_unchanged():
    with _Host(ONE_GPU):
        arbiter = GpuArbiter()
        ok = await arbiter._reserve_and_check("t1", 8192)
        no = await arbiter._reserve_and_check("t2", 16384)
    assert ok.admitted
    assert not no.admitted


# other first-GPU-only readers ----------------------------------------------


def test_arbiter_probe_helper_aggregates_every_card():
    from tinyagentos.scheduler.gpu_arbiter import _probe_nvidia_vram

    with _Host(TWO_GPUS):
        assert _probe_nvidia_vram() == (24576 + 12288, 24576 + 12288)


def test_resource_manager_detect_gpu_counts_every_card():
    from tinyagentos.scheduling.resource_manager import _detect_gpu

    with _Host(TWO_GPUS):
        gpu = _detect_gpu()
    assert gpu["count"] == 2
    assert gpu["vram_mb"] == 24576 + 12288
    assert gpu["name"] == "NVIDIA GeForce RTX 3090"


def test_gpu_load_averages_every_card():
    from tinyagentos.system_stats import read_nvidia_gpu_load

    result = subprocess.CompletedProcess(args=[], returncode=0, stdout="10\n50\n")
    with patch("tinyagentos.system_stats.shutil.which", return_value="/usr/bin/nvidia-smi"), patch(
        "tinyagentos.system_stats.subprocess.run", return_value=result
    ):
        assert read_nvidia_gpu_load() == pytest.approx(30.0)
