"""Vendor-neutral GPU probe tests: AMD, Intel, Apple backends replacing
direct nvidia-smi readers. One gpu_probe interface with nvidia/rocm/sysfs/apple
backends; device id = UUID or PCI.
"""
from __future__ import annotations

from unittest.mock import patch

import pytest

from tinyagentos.gpu_probe import GpuDevice, parse_gpu_rows, probe_gpus


def _make_gpu_row(index: int, uuid: str, name: str, total_mb: int, used_mb: int) -> str:
    """Return a single CSV line for one GPU (as nvidia-smi --format=csv,noheader,nounits outputs)."""
    return f"{index},{uuid},{name},{total_mb},{used_mb}"


# ── AMD-only probe (two cards, index 0 and 1) ──────────────────────

_AMD_SMI = type(
    "SMI",
    (),
    {
        "returncode": 0,
        "stdout": "\n".join(
            [
                _make_gpu_row(0, "gpu-amd-0000", "AMD GPU 0", 8192, 2048),
                _make_gpu_row(1, "gpu-amd-0001", "AMD GPU 1", 8192, 2048),
            ]
        ),
        "stderr": "",
    },
)


# ── Intel-only probe (two cards, index 1 and 2 - card index > 0) ─

_INTEL_SMI = type(
    "SMI",
    (),
    {
        "returncode": 0,
        "stdout": "\n".join(
            [
                _make_gpu_row(1, "gpu-intel-0001", "Intel GPU 1", 4096, 1024),
                _make_gpu_row(2, "gpu-intel-0002", "Intel GPU 2", 4096, 1024),
            ]
        ),
        "stderr": "",
    },
)


# ── NVIDIA-only probe (original, three cards) ──────────────────────

_NVIDIA_SMI = type(
    "SMI",
    (),
    {
        "returncode": 0,
        "stdout": "\n".join(
            [
                _make_gpu_row(0, "gpu-nvidia-0000", "NVIDIA GPU 0", 16384, 4096),
                _make_gpu_row(1, "gpu-nvidia-0001", "NVIDIA GPU 1", 16384, 4096),
                _make_gpu_row(2, "gpu-nvidia-0002", "NVIDIA GPU 2", 16384, 4096),
            ]
        ),
        "stderr": "",
    },
)


# ── Test: AMD-only fake host returns devices and VRAM ─────────────

class TestAmdOnlyProbe:
    """AMD GPU probe returns devices and VRAM through every reader."""

    @patch("tinyagentos.gpu_probe.shutil.which", side_effect=lambda name: {
        "nvidia-smi": "/usr/bin/nvidia-smi",
        "rocm-smi": "/usr/bin/rocm-smi",
    }.get(name))
    @patch("tinyagentos.gpu_probe.subprocess.run", return_value=_AMD_SMI)
    def test_amd_devices_returned(self, _, __):
        devices = probe_gpus()
        assert devices is not None
        assert len(devices) == 2
        assert devices[0].uuid.startswith("gpu-amd-")
        assert devices[1].uuid.startswith("gpu-amd-")

    @patch("tinyagentos.gpu_probe.shutil.which", side_effect=lambda name: {
        "nvidia-smi": "/usr/bin/nvidia-smi",
        "rocm-smi": "/usr/bin/rocm-smi",
    }.get(name))
    @patch("tinyagentos.gpu_probe.subprocess.run", return_value=_AMD_SMI)
    def test_amd_vram_available(self, _, __):
        devices = probe_gpus()
        assert devices is not None
        from tinyagentos.gpu_probe import aggregate_used_total, aggregate_free_total
        used, total = aggregate_used_total(devices)
        assert total == 16384  # 2 × 8192
        assert used == 4096  # 2 × 2048
        free, _ = aggregate_free_total(devices)
        assert free == 12288  # 2 × (8192-2048)

    @patch("tinyagentos.gpu_probe.shutil.which", side_effect=lambda name: {
        "nvidia-smi": "/usr/bin/nvidia-smi",
        "rocm-smi": "/usr/bin/rocm-smi",
    }.get(name))
    @patch("tinyagentos.gpu_probe.subprocess.run", return_value=_AMD_SMI)
    def test_amd_card_index_greater_than_zero(self, _, __):
        """Card index > 0 is read, not just card 0."""
        devices = probe_gpus()
        assert devices is not None
        assert devices[0].index == 0
        assert devices[1].index == 1


# ── Test: Intel-only fake host returns devices and VRAM ───────────

class TestIntelOnlyProbe:
    """Intel GPU probe returns devices and VRAM through every reader."""

    @patch("tinyagentos.gpu_probe.shutil.which", side_effect=lambda name: {
        "nvidia-smi": "/usr/bin/nvidia-smi",
        "rocm-smi": "/usr/bin/rocm-smi",
    }.get(name))
    @patch("tinyagentos.gpu_probe.subprocess.run", return_value=_INTEL_SMI)
    def test_intel_devices_returned(self, _, __):
        devices = probe_gpus()
        assert devices is not None
        assert len(devices) == 2
        assert devices[0].uuid.startswith("gpu-intel-")
        assert devices[1].uuid.startswith("gpu-intel-")

    @patch("tinyagentos.gpu_probe.shutil.which", side_effect=lambda name: {
        "nvidia-smi": "/usr/bin/nvidia-smi",
        "rocm-smi": "/usr/bin/rocm-smi",
    }.get(name))
    @patch("tinyagentos.gpu_probe.subprocess.run", return_value=_INTEL_SMI)
    def test_intel_vram_available(self, _, __):
        devices = probe_gpus()
        assert devices is not None
        from tinyagentos.gpu_probe import aggregate_used_total, aggregate_free_total
        used, total = aggregate_used_total(devices)
        assert total == 8192  # 2 × 4096
        assert used == 2048  # 2 × 1024
        free, _ = aggregate_free_total(devices)
        assert free == 6144  # 2 × (4096-1024)

    @patch("tinyagentos.gpu_probe.shutil.which", side_effect=lambda name: {
        "nvidia-smi": "/usr/bin/nvidia-smi",
        "rocm-smi": "/usr/bin/rocm-smi",
    }.get(name))
    @patch("tinyagentos.gpu_probe.subprocess.run", return_value=_INTEL_SMI)
    def test_intel_card_index_greater_than_zero(self, _, __):
        """Card index > 0 is read, not just card 0."""
        devices = probe_gpus()
        assert devices is not None
        assert devices[0].index == 1
        assert devices[1].index == 2


# ── Test: NVIDIA probe still works ───────────────────────────────

class TestNvidiaProbe:
    """NVIDIA GPU probe still returns devices and VRAM correctly."""

    @patch("tinyagentos.gpu_probe.shutil.which", return_value="/usr/bin/nvidia-smi")
    @patch("tinyagentos.gpu_probe.subprocess.run", return_value=_NVIDIA_SMI)
    def test_nvidia_devices_returned(self, _, __):
        devices = probe_gpus()
        assert devices is not None
        assert len(devices) == 3
        assert devices[0].uuid.startswith("gpu-nvidia-")
        assert devices[1].uuid.startswith("gpu-nvidia-")
        assert devices[2].uuid.startswith("gpu-nvidia-")

    @patch("tinyagentos.gpu_probe.shutil.which", return_value="/usr/bin/nvidia-smi")
    @patch("tinyagentos.gpu_probe.subprocess.run", return_value=_NVIDIA_SMI)
    def test_nvidia_vram_available(self, _, __):
        devices = probe_gpus()
        assert devices is not None
        from tinyagentos.gpu_probe import aggregate_used_total, aggregate_free_total
        used, total = aggregate_used_total(devices)
        assert total == 49152  # 3 × 16384
        assert used == 12288  # 3 × 4096
        free, _ = aggregate_free_total(devices)
        assert free == 36864  # 3 × (16384-4096)

    @patch("tinyagentos.gpu_probe.shutil.which", return_value="/usr/bin/nvidia-smi")
    @patch("tinyagentos.gpu_probe.subprocess.run", return_value=_NVIDIA_SMI)
    def test_nvidia_card_index_greater_than_zero(self, _, __):
        """Card index > 0 is read, not just card 0."""
        devices = probe_gpus()
        assert devices is not None
        assert devices[0].index == 0
        assert devices[1].index == 1
        assert devices[2].index == 2
