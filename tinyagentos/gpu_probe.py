"""Per-GPU memory probe: one row per card, keyed by GPU UUID.

Every VRAM reader used to look at the first line of nvidia-smi output, so a
second card was invisible to admission. This module is the single probe: it
returns a list of :class:`GpuDevice` (index, uuid, name, total, used, free),
and keeps clearly named aggregate helpers for callers that want one number.

:func:`probe_gpus` answers for NVIDIA cards only. :func:`probe_local_gpus` is
the one admission uses: NVIDIA where ``nvidia-smi`` exists, else AMD.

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
# AMD cards below this are left out. A graphics part inside the processor
# reports only the small piece reserved for it, not the system memory it really
# uses, and checking against that piece would refuse every model.
AMD_MIN_TOTAL_MIB = 6 * 1024
_MIB = 1024 * 1024


@dataclass(frozen=True)
class GpuDevice:
    """One GPU as read from nvidia-smi or sysfs. Sizes are MiB."""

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


def probe_amd_gpus() -> list[GpuDevice] | None:
    """Return every AMD card of at least 6 GiB, or ``None`` when none can be read.

    Reads the amdgpu driver's sysfs files, so it needs no ROCm tools. A card
    with a missing or unreadable figure is skipped, never read as zero.
    """
    # Imported here: system_stats imports this module.
    from tinyagentos.system_stats import _amd_device_dirs, _read_int_file

    devices: list[GpuDevice] = []
    for index, (device, pci_address) in enumerate(_amd_device_dirs()):
        total = _read_int_file(device / "mem_info_vram_total")
        used = _read_int_file(device / "mem_info_vram_used")
        if total is None or used is None or total < AMD_MIN_TOTAL_MIB * _MIB:
            continue
        card = device.parent.name
        devices.append(
            GpuDevice(
                uuid=f"amd-{pci_address or card}",
                index=index,
                name=f"AMD GPU ({card})",
                total_mb=total // _MIB,
                # Round up, so the free figure is never more than there is.
                used_mb=-(-used // _MIB),
                pci_bus_id=pci_address,
            )
        )
    return devices or None


def probe_local_gpus() -> list[GpuDevice] | None:
    """Return this host's cards for admission, or ``None`` for "cannot know".

    Where ``nvidia-smi`` exists only its answer counts, also when it fails. The
    vendors are never mixed: a model that does not fit on the NVIDIA card must
    not be let through because an AMD card has room.
    """
    if shutil.which("nvidia-smi"):
        return probe_gpus()
    return probe_amd_gpus()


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
