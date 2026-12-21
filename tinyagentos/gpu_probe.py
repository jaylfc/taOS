"""Per-GPU NVIDIA probe: one row per card, keyed by GPU UUID.

Every VRAM reader used to look at the first line of nvidia-smi output, so a
second card was invisible to admission. This module is the single probe: it
returns a list of :class:`GpuDevice` (index, uuid, name, total, used, free),
and keeps clearly named aggregate helpers for callers that want one number.

``None`` means "could not be read" and is deliberately distinct from an empty
or zero reading: admission fails open on ``None``.
"""

from __future__ import annotations

import shutil
import subprocess
from dataclasses import dataclass

QUERY_FIELDS = "index,uuid,name,memory.total,memory.used"
# ``probe_gpus(with_pci=True)`` appends the bus id; both row shapes parse.
PCI_FIELD = "pci.bus_id"
_FIELD_COUNTS = (5, 6)


@dataclass(frozen=True)
class GpuDevice:
    """One GPU as read from nvidia-smi. Sizes are MiB."""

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


def probe_gpus(timeout: float = 3.0, *, with_pci: bool = False) -> list[GpuDevice] | None:
    """Return every NVIDIA GPU, or ``None`` when nvidia-smi cannot be read.

    ``with_pci`` also reads each card's PCI bus id (the worker heartbeat joins
    cards to the hardware profile by it).
    """
    fields = f"{QUERY_FIELDS},{PCI_FIELD}" if with_pci else QUERY_FIELDS
    if not shutil.which("nvidia-smi"):
        return None
    try:
        out = subprocess.run(
            [
                "nvidia-smi",
                f"--query-gpu={fields}",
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


COMPUTE_QUERY_FIELDS = "pid,used_memory"


def parse_compute_apps(output: str) -> list[dict]:
    """Parse ``nvidia-smi --query-compute-apps=pid,used_memory --format=csv,noheader``.

    Returns ``[{"pid": int, "used_memory_mb": int}]`` for every compute app row.
    Unparseable rows are skipped, never read as zero. Empty output means no
    compute apps.
    """
    apps: list[dict] = []
    for line in output.strip().splitlines():
        parts = [p.strip() for p in line.split(",")]
        if len(parts) != 2:
            continue
        try:
            apps.append({"pid": int(parts[0]), "used_memory_mb": int(parts[1])})
        except ValueError:
            continue
    return apps


def compute_apps_on(gpu_uuid: str, *, timeout: float = 3.0) -> list[dict] | None:
    """Compute apps running on *gpu_uuid*.

    Runs ``nvidia-smi --query-compute-apps=pid,used_memory --format=csv,noheader
    -i <gpu_uuid>`` and returns ``[{"pid", "used_memory_mb"}]``, or ``None`` when
    nvidia-smi cannot be read. An empty list means the card has no compute apps.
    """
    if not shutil.which("nvidia-smi"):
        return None
    try:
        out = subprocess.run(
            [
                "nvidia-smi",
                f"--query-compute-apps={COMPUTE_QUERY_FIELDS}",
                "--format=csv,noheader",
                "-i",
                gpu_uuid,
            ],
            capture_output=True,
            text=True,
            timeout=timeout,
        )
    except (subprocess.SubprocessError, FileNotFoundError):
        return None
    if out.returncode != 0:
        return None
    return parse_compute_apps(out.stdout)
