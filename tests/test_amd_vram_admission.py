"""AMD memory check before a model loads (#5004, part 1).

A fake sysfs tree in ``tmp_path`` stands in for ``/sys/class/drm``, with
``cardN/device`` a symlink into the PCI tree as on a real machine. The tests
drive a real ``VramReservationManager()`` with no probe argument, so they
cover the path the controller uses.
"""

from __future__ import annotations

import shutil
import subprocess

import pytest

from tinyagentos import system_stats
from tinyagentos.gpu_probe import probe_gpus
from tinyagentos.vram_reservation import VramReservationManager

MIB = 1024 * 1024


class Sysfs:
    """A DRM tree with AMD cards whose memory figures can change."""

    def __init__(self, root):
        self.root = root
        self.drm = root / "class" / "drm"
        self.drm.mkdir(parents=True)

    def add(self, n: int, total_mib: int, used_mib: int, vendor: str = "0x1002"):
        device = self.root / "devices" / "pci0000:00" / f"0000:0{n + 1}:00.0"
        device.mkdir(parents=True)
        (device / "vendor").write_text(f"{vendor}\n")
        (device / "mem_info_vram_total").write_text(f"{total_mib * MIB}\n")
        card = self.drm / f"card{n}"
        card.mkdir()
        (card / "device").symlink_to(device)
        # A connector: its "device" is the card, which has no vendor file.
        connector = self.drm / f"card{n}-DP-1"
        connector.mkdir()
        (connector / "device").symlink_to(card)
        self.use(n, used_mib)
        return device

    def use(self, n: int, used_mib: int) -> None:
        device = self.root / "devices" / "pci0000:00" / f"0000:0{n + 1}:00.0"
        (device / "mem_info_vram_used").write_text(f"{used_mib * MIB}\n")


@pytest.fixture
def sysfs(tmp_path, monkeypatch):
    tree = Sysfs(tmp_path / "sys")
    monkeypatch.setattr(system_stats, "_DRM_ROOT", tree.drm)
    monkeypatch.setattr(shutil, "which", lambda _name: None)
    return tree


@pytest.mark.asyncio
async def test_a_card_with_room_admits_and_the_second_load_waits(sysfs):
    sysfs.add(0, total_mib=16384, used_mib=1024)
    mgr = VramReservationManager()
    first = await mgr.reserve(10000, caller="a")
    assert first is not None
    assert first.device_id == "amd-0000:01:00.0"
    # The memory is promised, not used yet: the second load must see that.
    assert await mgr.reserve(10000, caller="b") is None
    mgr.release(first.reservation_id)
    assert await mgr.reserve(10000, caller="b") is not None


@pytest.mark.asyncio
async def test_a_full_card_refuses_until_memory_is_given_back(sysfs):
    sysfs.add(0, total_mib=16384, used_mib=16000)
    mgr = VramReservationManager()
    assert await mgr.reserve(4096) is None
    assert mgr.available_vram() == (384, 16384)
    sysfs.use(0, 2048)
    assert await mgr.reserve(4096) is not None


@pytest.mark.asyncio
async def test_a_graphics_part_with_a_small_reserved_piece_is_not_checked(sysfs):
    sysfs.add(0, total_mib=512, used_mib=400)
    mgr = VramReservationManager()
    reservation = await mgr.reserve(8192)
    assert reservation is not None and reservation.device_id is None
    assert mgr.available_vram() == (0, 0)


@pytest.mark.asyncio
async def test_a_small_part_beside_a_real_card_does_not_count(sysfs):
    sysfs.add(0, total_mib=512, used_mib=0)
    sysfs.add(1, total_mib=16384, used_mib=16000)
    mgr = VramReservationManager()
    assert await mgr.reserve(400) is None
    assert set(mgr.available_by_device()) == {"amd-0000:02:00.0"}


@pytest.mark.parametrize("total_mib,checked", [(6143, False), (6144, True)])
def test_the_size_limit_is_six_gib(sysfs, total_mib, checked):
    sysfs.add(0, total_mib=total_mib, used_mib=0)
    assert bool(VramReservationManager().available_by_device()) is checked


@pytest.mark.asyncio
@pytest.mark.parametrize("missing", ["mem_info_vram_total", "mem_info_vram_used"])
async def test_a_missing_figure_means_cannot_know(sysfs, missing):
    device = sysfs.add(0, total_mib=16384, used_mib=16384)
    (device / missing).unlink()
    reservation = await VramReservationManager().reserve(8192)
    assert reservation is not None and reservation.device_id is None


@pytest.mark.asyncio
async def test_two_cards_are_counted_apart(sysfs):
    sysfs.add(0, total_mib=16384, used_mib=12000)
    sysfs.add(1, total_mib=24576, used_mib=0)
    mgr = VramReservationManager()
    big = await mgr.reserve(20000)
    assert big is not None and big.device_id == "amd-0000:02:00.0"
    # 4384 + 4576 MiB are free in all, but no single card has 8000.
    assert await mgr.reserve(8000) is None
    small = await mgr.reserve(4000)
    assert small is not None and small.device_id == "amd-0000:01:00.0"


@pytest.mark.asyncio
async def test_an_nvidia_smi_that_does_not_answer_is_not_replaced_by_the_amd_card(sysfs, monkeypatch):
    # The AMD card is full: were it asked, this load would be refused.
    sysfs.add(0, total_mib=16384, used_mib=16384)
    monkeypatch.setattr(shutil, "which", lambda name: f"/usr/bin/{name}")

    def no_answer(cmd, **_kwargs):
        return subprocess.CompletedProcess(cmd, 9, stdout="", stderr="driver not loaded")

    monkeypatch.setattr(subprocess, "run", no_answer)
    mgr = VramReservationManager()
    reservation = await mgr.reserve(8192)
    assert reservation is not None and reservation.device_id is None
    assert mgr.available_by_device() == {}


@pytest.mark.asyncio
async def test_a_full_nvidia_card_is_not_helped_by_a_free_amd_card(sysfs, monkeypatch):
    sysfs.add(0, total_mib=24576, used_mib=0)
    monkeypatch.setattr(shutil, "which", lambda name: f"/usr/bin/{name}")
    monkeypatch.setattr(subprocess, "run", lambda cmd, **_kwargs: subprocess.CompletedProcess(
        cmd, 0, stdout="0, GPU-aaaa, NVIDIA GeForce RTX 3090, 24576, 24000\n"))
    assert await VramReservationManager().reserve(8192) is None


def test_other_vendors_are_not_read(sysfs):
    sysfs.add(0, total_mib=16384, used_mib=0, vendor="0x8086")
    assert VramReservationManager().available_by_device() == {}


def test_the_nvidia_probe_still_answers_for_nvidia_only(sysfs):
    """Dashboards label this answer NVIDIA, so an AMD card must not show up in it."""
    sysfs.add(0, total_mib=16384, used_mib=0)
    assert probe_gpus() is None
