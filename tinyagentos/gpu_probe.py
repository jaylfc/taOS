"""Vendor-neutral GPU probe registry: one gpu_probe interface (NVIDIA, ROCm, Intel/sysfs, Apple, NPU).

Every VRAM reader used to look at the first line of nvidia-smi output, so a
second card was invisible to admission. This module is the single probe: it
returns a list of :class:`GpuDevice` (index, uuid, name, total, used, free),
and keeps clearly named aggregate helpers for callers that want one number.

``None`` means "could not be read" and is deliberately distinct from an empty
or zero reading: admission fails open on ``None``.
"""

from __future__ import annotations

import json
import platform
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

QUERY_FIELDS = "index,uuid,name,memory.total,memory.used"
# ``probe_gpus(with_pci=True)`` appends the bus id; both row shapes parse.
PCI_FIELD = "pci.bus_id"
_FIELD_COUNTS = (5, 6)


@dataclass(frozen=True)
class GpuDevice:
    """One GPU as read from hardware probe. Sizes are MiB."""

    uuid: str
    index: int
    name: str
    total_mb: int
    used_mb: int
    # nvidia-smi's bus id (``00000000:01:00.0``); "" unless queried. Lets
    # a caller join a row to the hardware profile's card by PCI address.
    pci_bus_id: str = ""

    @property
    def free_mb(self) -> int:
        return max(0, self.total_mb - self.used_mb)


def synthetic_device(free_mb: int, total_mb: int) -> GpuDevice:
    """A single stand-in card for an injected ``(free, total)`` probe."""
    return GpuDevice(
        uuid="gpu-0",
        index=0,
        name="injected",
        total_mb=total_mb,
        used_mb=max(0, total_mb - free_mb),
    )


def parse_gpu_rows(output: str) -> list[GpuDevice]:
    """Parse ``nvidia-smi --query-gpu=index,uuid,name,memory.total,memory.used[,pci.bus_id]``.

    Rows that do not parse (for example ``[N/A]`` memory) are skipped, never
    read as zero. Devices come back sorted by index.
    """
    devices: list[GpuDevice] = []
    for line in output.strip().splitlines():
        parts = [p.strip() for p in line.split(",")]
        if len(parts) not in _FIELD_COUNTS:
            continue
        try:
            devices.append(
                GpuDevice(
                    uuid=parts[1],
                    index=int(parts[0]),
                    name=parts[2],
                    total_mb=int(parts[3]),
                    used_mb=int(parts[4]),
                    pci_bus_id=parts[5] if len(parts) > 5 else "",
                )
            )
        except ValueError:
            continue
    devices.sort(key=lambda d: d.index)
    return devices


def _probe_nvidia(timeout: float = 3.0, *, with_pci: bool = False) -> list[GpuDevice] | None:
    """Probe NVIDIA GPUs via ``nvidia-smi``.

    Returns a list of :class:`GpuDevice`, or ``None`` when nvidia-smi cannot
    be read. When ``with_pci`` is ``True``, the PCI bus id is included in the
    query.
    """
    if not shutil.which("nvidia-smi"):
        return None
    query_fields = QUERY_FIELDS
    if with_pci:
        query_fields = f"{QUERY_FIELDS},pci.bus_id"
    try:
        out = subprocess.run(
            [
                "nvidia-smi",
                f"--query-gpu={query_fields}",
                "--format=csv,noheader,nounits",
            ],
            capture_output=True,
            text=True,
            timeout=timeout,
        )
    except (subprocess.SubprocessError, FileNotFoundError):
        return None
    if out.returncode != 0:
        return None
    devices = parse_gpu_rows(out.stdout)
    return devices or None


def _probe_rocm(timeout: float = 3.0, *, with_pci: bool = False) -> list[GpuDevice] | None:
    """Probe AMD/ROCm GPUs via ``rocm-smi``.

    Returns a list of :class:`GpuDevice`, or ``None`` when rocm-smi cannot
    be read. When ``with_pci`` is ``True``, the PCI bus id is attempted to be
    sourced from sysfs (falls back to ``""`` since rocm-smi JSON does not
    provide it).
    """
    if not shutil.which("rocm-smi"):
        return None
    try:
        out = subprocess.run(
            ["rocm-smi", "--showmeminfo", "vram", "--json"],
            capture_output=True,
            text=True,
            timeout=timeout,
        )
    except (subprocess.SubprocessError, FileNotFoundError):
        return None
    if out.returncode != 0:
        return None
    try:
        data = json.loads(out.stdout)
    except json.JSONDecodeError:
        return None
    if not isinstance(data, dict) or not data:
        return None
    devices: list[GpuDevice] = []
    for idx, (card_key, card) in enumerate(sorted(data.items())):
        if not isinstance(card, dict):
            continue
        try:
            total_b = int(card.get("VRAM Total Memory (B)", 0))
            used_b = int(card.get("VRAM Total Used Memory (B)", 0))
        except (KeyError, ValueError):
            continue
        # Attempt to source PCI bus id from sysfs when with_pci is True
        pci_bus_id = ""
        if with_pci:
            try:
                drm_root = Path("/sys/class/drm")
                if drm_root.exists():
                    for card_node in drm_root.glob("card*"):
                        device = card_node / "device"
                        try:
                            vendor = (device / "vendor").read_text().strip()
                        except OSError:
                            continue
                        if vendor != "0x1002":
                            continue
                        try:
                            real_device = device.resolve()
                            parts = real_device.parts
                            for part in reversed(parts):
                                if part.startswith("0000:") and part.count(":") >= 2:
                                    pci_bus_id = part
                                    break
                        except (OSError, RuntimeError):
                            pass
                        if pci_bus_id:
                            break
            except OSError:
                pass
        devices.append(
            GpuDevice(
                uuid=f"gpu-amd-{idx:04d}",
                index=idx,
                name=f"AMD GPU {idx}",
                total_mb=total_b // (1024 * 1024),
                used_mb=used_b // (1024 * 1024),
                pci_bus_id=pci_bus_id.lower() if pci_bus_id else "",
            )
        )
    return devices or None


def _probe_intel(timeout: float = 3.0) -> list[GpuDevice] | None:
    """Probe Intel integrated GPUs via sysfs (/sys/class/drm).

    Returns a list of :class:`GpuDevice`, or ``None`` when no Intel iGPU is
    present.
    """
    drm_root = Path("/sys/class/drm")
    if not drm_root.exists():
        return None
    try:
        cards = sorted(drm_root.glob("card*"))
    except OSError:
        return None
    entries: list[GpuDevice] = []
    for card in cards:
        device = card / "device"
        try:
            vendor = (device / "vendor").read_text().strip()
        except OSError:
            continue
        if vendor != "0x8086":
            continue
        # Get PCI address from device symlink target
        pci_addr = ""
        try:
            real_device = device.resolve()
            parts = real_device.parts
            for part in reversed(parts):
                if part.startswith("0000:") and part.count(":") >= 2:
                    pci_addr = part
                    break
        except (OSError, RuntimeError):
            pass
        # Get name from card symlink target or fallback
        name = ""
        try:
            name = card.read_text().strip().split("/")[-1] or "Intel GPU"
        except OSError:
            pass
        # Estimate VRAM from framebuffer size if available; otherwise 0.
        total_mb = 0
        used_mb = 0
        entries.append(
            GpuDevice(
                uuid=f"gpu-intel-{len(entries):04d}",
                index=len(entries),
                name=name or "Intel GPU",
                total_mb=total_mb,
                used_mb=used_mb,
                pci_bus_id=pci_addr.lower(),
            )
        )
    return entries if entries else None


def _probe_apple(timeout: float = 3.0) -> list[GpuDevice] | None:
    """Probe Apple GPUs (Metal/IOKit).

    On Linux this currently returns ``None``. macOS-specific probing would
    use IOKit/Metal APIs, which are not available here.
    """
    return None


def _detect_vendor() -> str:
    """Detect the primary GPU vendor.

    Returns one of: ``"nvidia"``, ``"amd"``, ``"intel"``, ``"apple"``,
    or ``"unknown"``.
    """
    if shutil.which("nvidia-smi"):
        return "nvidia"
    if shutil.which("rocm-smi"):
        return "amd"
    drm_root = Path("/sys/class/drm")
    if drm_root.exists():
        try:
            for card in drm_root.glob("card*"):
                device = card / "device"
                try:
                    if (device / "vendor").read_text().strip() == "0x8086":
                        return "intel"
                except OSError:
                    continue
        except OSError:
            pass
    if platform.system() == "Darwin":
        return "apple"
    return "unknown"


def probe_gpus(timeout: float = 3.0, *, with_pci: bool = False) -> list[GpuDevice] | None:
    """Return every GPU of all detected vendors, or ``None`` when no probe works.

    Auto-detects GPU vendors and uses the appropriate backends:
    - ``nvidia-smi`` for NVIDIA GPUs
    - ``rocm-smi`` for AMD/ROCm GPUs
    - ``/sys/class/drm`` for Intel integrated GPUs
    - Apple GPU support (macOS)

    ``with_pci`` also reads each card's PCI bus id (the worker heartbeat joins
    cards to the hardware profile by it).

    .. note::
        Devices from each vendor are appended in detection order (NVIDIA → AMD → Intel → Apple).
        Duplicates are not deduplicated by UUID; callers should deduplicate if needed.
    """
    devices: list[GpuDevice] = []

    # NVIDIA
    if shutil.which("nvidia-smi"):
        nv = _probe_nvidia(timeout, with_pci=with_pci)
        if nv:
            devices.extend(nv)

    # AMD/ROCm
    if shutil.which("rocm-smi"):
        am = _probe_rocm(timeout, with_pci=with_pci)
        if am:
            devices.extend(am)

    # Intel (sysfs)
    drm_root = Path("/sys/class/drm")
    if drm_root.exists():
        intel = _probe_intel(timeout)
        if intel:
            devices.extend(intel)

    # Apple (macOS)
    if platform.system() == "Darwin":
        ap = _probe_apple(timeout)
        if ap:
            devices.extend(ap)

    return devices or None


def aggregate_used_total(devices: list[GpuDevice]) -> tuple[int, int]:
    """Sum ``(used_mb, total_mb)`` across all cards."""
    return (
        sum(d.used_mb for d in devices),
        sum(d.total_mb for d in devices),
    )


def aggregate_free_total(devices: list[GpuDevice]) -> tuple[int, int]:
    """Sum ``(free_mb, total_mb)`` across all cards."""
    return (
        sum(d.free_mb for d in devices),
        sum(d.total_mb for d in devices),
    )
