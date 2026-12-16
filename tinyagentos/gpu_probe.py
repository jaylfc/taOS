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
_FIELD_COUNT = 5


@dataclass(frozen=True)
class GpuDevice:
    """One GPU as read from nvidia-smi. Sizes are MiB."""

    uuid: str
    index: int
    name: str
    total_mb: int
    used_mb: int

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
    """Parse ``nvidia-smi --query-gpu=index,uuid,name,memory.total,memory.used``.

    Rows that do not parse (for example ``[N/A]`` memory) are skipped, never
    read as zero. Devices come back sorted by index.
    """
    devices: list[GpuDevice] = []
    for line in output.strip().splitlines():
        parts = [p.strip() for p in line.split(",")]
        if len(parts) != _FIELD_COUNT:
            continue
        try:
            devices.append(
                GpuDevice(
                    uuid=parts[1],
                    index=int(parts[0]),
                    name=parts[2],
                    total_mb=int(parts[3]),
                    used_mb=int(parts[4]),
                )
            )
        except ValueError:
            continue
    devices.sort(key=lambda d: d.index)
    return devices


def probe_gpus(timeout: float = 3.0) -> list[GpuDevice] | None:
    """Return every NVIDIA GPU, or ``None`` when nvidia-smi cannot be read."""
    if not shutil.which("nvidia-smi"):
        return None
    try:
        out = subprocess.run(
            [
                "nvidia-smi",
                f"--query-gpu={QUERY_FIELDS}",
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
