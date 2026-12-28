"""Per-card GPU probe for the worker heartbeat (tsk-3whzhd).

The heartbeat used to carry one VRAM figure for the whole worker, so lease
admission could not tell which card had room. This module reads every card the
worker can probe, any vendor, and names each row with the lease resource it
backs (``gpu-cuda-1``), so the controller can admit a claim against that card.

Resource names come from the hardware profile (``detect_hardware``), which
numbers cards per class in PCI order and counts unusable cards too, so a name
never shifts when a sibling's driver state changes. A probe row is joined to
its card by PCI address when both sides know it, and by position within the
vendor otherwise: probe order is not guaranteed to be PCI order.

Unknown stays unknown: a row whose memory could not be read carries
``measured: False`` and ``None`` for free/used, never 0.
"""
from __future__ import annotations

import time

# Hardware ``gpu.type`` -> (lease resource class, usability flag on the card).
_RESOURCE_CLASS = {
    "nvidia": ("gpu-cuda", "cuda"),
    "cuda": ("gpu-cuda", "cuda"),
    "amd": ("gpu-rocm", "rocm"),
    "rocm": ("gpu-rocm", "rocm"),
}
# Canonical vendor label per hardware type.
_VENDOR = {"nvidia": "nvidia", "cuda": "nvidia", "amd": "amd", "rocm": "amd", "intel": "intel"}


def normalize_pci(addr: str | None) -> str:
    """``00000000:0A:00.0`` (nvidia-smi) and ``0000:0a:00.0`` (sysfs) -> one form."""
    parts = (addr or "").strip().lower().split(":")
    if len(parts) >= 3 and len(parts[0]) > 4:
        parts[0] = parts[0][-4:]
    return ":".join(parts) if parts != [""] else ""


def gpu_resource_slots(hardware: dict | None) -> list[dict]:
    """One slot per enumerated CUDA/ROCm card: vendor, pci, resource, usable."""
    gpus = hardware.get("gpus") if isinstance(hardware, dict) else None
    if not isinstance(gpus, list):
        return []
    counters: dict[str, int] = {}
    slots: list[dict] = []
    for entry in gpus:
        if not isinstance(entry, dict) or entry.get("type") not in _RESOURCE_CLASS:
            continue
        resource_class, usable_flag = _RESOURCE_CLASS[entry["type"]]
        index = counters.get(resource_class, 0)
        counters[resource_class] = index + 1
        slots.append({
            "vendor": _VENDOR[entry["type"]],
            "pci": normalize_pci(entry.get("pci_address")),
            "resource": f"{resource_class}-{index}",
            "usable": bool(entry.get(usable_flag)),
        })
    return slots


def enumerated_gpu_resources(hardware: dict | None) -> list[str]:
    """One leasable resource per usable enumerated GPU in ``hardware["gpus"]``.

    ``detect_hardware()`` enumerates every GPU (``_detect_gpus``, PCI
    order, so indices are stable across restarts); the singular
    ``hardware["gpu"]`` is just the first entry. Indices count within
    each class in that detection order: the second NVIDIA card is
    ``gpu-cuda-1`` whatever else is installed. Indices are positional:
    an unusable card still consumes its index, so a usable card's
    resource name never shifts when a sibling's driver state changes.
    Each entry must carry its own ``cuda``/``rocm`` usability flag
    (#3242) -- a PCI-visible card with no loaded driver is not leasable.

    Returns an empty list when the profile carries no usable enumerated
    GPU; the caller then falls back to the singular derivation, so
    profiles serialised before the ``gpus`` list existed (or assembled
    by hand without per-entry flags) keep their previous behaviour.
    """
    return [s["resource"] for s in gpu_resource_slots(hardware) if s["usable"]]


def _assign_ids(rows: list[dict], slots: list[dict], vendor: str) -> None:
    """Name each probe row of *vendor* with its card's resource id."""
    mine = [s for s in slots if s["vendor"] == vendor]
    by_pci = {s["pci"]: s["resource"] for s in mine if s["pci"]}
    pcis = [r["pci"] for r in rows]
    # Join by PCI only when every row has a distinct address the profile knows;
    # a partial join could hand two rows the same name.
    joinable = bool(rows) and len(set(pcis)) == len(pcis) and all(p in by_pci for p in pcis)
    # Without the PCI join, position is only trustworthy when the probe saw
    # exactly the cards the profile lists; otherwise a skipped row would shift
    # every later card's memory, and its uuid, onto a neighbour's name. Such
    # rows get a name no lease can use and no uuid, and are sent unmeasured.
    positional = len(rows) == len(mine)
    for pos, row in enumerate(rows):
        if joinable:
            row["id"] = by_pci[row["pci"]]
            continue
        if mine and not positional:
            row.update(id=f"unmatched-{vendor}-{row['index']}", uuid=None,
                       measured=False, used_mb=None, free_mb=None)
            continue
        if pos < len(mine):
            row["id"] = mine[pos]["resource"]
        else:
            # Vendors with no lease class (Intel today) get an informational id
            # that is never in the worker's resources, so it is never leased.
            klass = _RESOURCE_CLASS.get(vendor, (f"gpu-{vendor}", ""))[0]
            row["id"] = f"{klass}-{row['index']}"


def _row(vendor: str, index: int, name: str, total, used, *, uuid=None, pci="") -> dict:
    measured = isinstance(total, int) and total > 0 and isinstance(used, int) and used >= 0
    return {
        "id": "",
        "uuid": uuid or None,
        "vendor": vendor,
        "index": index,
        "name": (name or "")[:128],
        "total_mb": total if isinstance(total, int) and total > 0 else None,
        "used_mb": used if measured else None,
        "free_mb": max(0, total - used) if measured else None,
        "measured": measured,
        "pci": normalize_pci(pci),
    }


def _nvidia_rows() -> list[dict]:
    from tinyagentos.gpu_probe import probe_gpus

    return [
        _row("nvidia", d.index, d.name, d.total_mb, d.used_mb, uuid=d.uuid, pci=d.pci_bus_id)
        for d in probe_gpus(with_pci=True) or []
    ]


def _amd_rows() -> list[dict]:
    from tinyagentos import system_stats

    rows = []
    for g in system_stats.read_all_amd_gpus() or []:
        total, used = g.get("mem_total_mb"), g.get("mem_used_mb")
        # read_all_amd_gpus reports a missing figure as 0: a card with memory
        # never reads exactly 0 MiB used, so 0 is treated as not measured.
        if not used:
            used = None
        rows.append(_row("amd", int(g.get("index", len(rows))), g.get("name", ""), total, used))
    return rows


def _intel_rows() -> list[dict]:
    from tinyagentos import system_stats

    rows = []
    for g in system_stats.read_all_intel_gpus() or []:
        rows.append(_row(
            "intel", int(g.get("index", len(rows))), g.get("name", ""),
            g.get("vram_total_mb"), g.get("vram_used_mb"), pci=g.get("pci_address", ""),
        ))
    return rows


def probe_gpu_devices(hardware: dict | None) -> list[dict] | None:
    """Every card this worker can probe, or None when no probe answered."""
    slots = gpu_resource_slots(hardware)
    devices: list[dict] = []
    for vendor, reader in (("nvidia", _nvidia_rows), ("amd", _amd_rows), ("intel", _intel_rows)):
        try:
            rows = reader()
        except Exception:  # noqa: BLE001 (one vendor's probe must not hide another's)
            rows = []
        _assign_ids(rows, slots, vendor)
        devices.extend(rows)
    for row in devices:
        row.pop("pci", None)
    return devices or None


def gpu_devices_snapshot(hardware: dict | None) -> dict | None:
    """``{"devices": [...], "sampled_at": <unix ts>}`` or None (no probe)."""
    # Dated at the start: a slow probe must not make its reading look younger.
    sampled_at = time.time()
    devices = probe_gpu_devices(hardware)
    if devices is None:
        return None
    return {"devices": devices, "sampled_at": sampled_at}
