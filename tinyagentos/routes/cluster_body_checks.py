"""Body checks shared by worker registration and heartbeat routes.

Moved out of ``tinyagentos/routes/cluster.py`` unchanged.
"""
from __future__ import annotations

from tinyagentos.cluster.worker_protocol import (
    MAX_DISK_INVENTORY_ENTRIES,
    invalid_resource_classes,
)

# The disk inventory (tsk-bguwkt) rides inside ``hardware["disks"]``. Bounds
# keep one worker from flooding the stored hardware dict. The cap is the SAME
# constant the worker caps its list at before sending (CR 4999710109), so the
# two sides cannot drift.
_MAX_DISKS = MAX_DISK_INVENTORY_ENTRIES
_DISK_FIELDS = {"id", "model", "size_bytes", "rotational", "transport", "partitions"}


def _bad_disk_entry(d: dict, index: int) -> str | None:
    """Return an error string if one disk entry breaks the shape, else None."""
    if not isinstance(d, dict):
        return f"hardware.disks[{index}] must be an object"
    extra = set(d) - _DISK_FIELDS
    if extra:
        return f"hardware.disks[{index}] has unknown fields: {', '.join(sorted(extra))}"
    if not isinstance(d.get("id"), str) or not d.get("id"):
        return f"hardware.disks[{index}].id must be a non-empty string"
    if not isinstance(d.get("model"), str):
        return f"hardware.disks[{index}].model must be a string"
    if not isinstance(d.get("size_bytes"), int) or isinstance(d.get("size_bytes"), bool):
        return f"hardware.disks[{index}].size_bytes must be an integer"
    if not isinstance(d.get("rotational"), bool):
        return f"hardware.disks[{index}].rotational must be a boolean"
    if not isinstance(d.get("transport"), str):
        return f"hardware.disks[{index}].transport must be a string"
    parts = d.get("partitions")
    if not isinstance(parts, list):
        return f"hardware.disks[{index}].partitions must be a list"
    for j, p in enumerate(parts):
        if not isinstance(p, dict):
            return f"hardware.disks[{index}].partitions[{j}] must be an object"
        if set(p) != {"fstype", "mountpoints", "avail_bytes", "use_pct"}:
            return f"hardware.disks[{index}].partitions[{j}] has wrong fields"
        if not isinstance(p.get("fstype"), str) or not isinstance(p.get("use_pct"), str):
            return f"hardware.disks[{index}].partitions[{j}].fstype/use_pct must be strings"
        if not isinstance(p.get("mountpoints"), list):
            return f"hardware.disks[{index}].partitions[{j}].mountpoints must be a list"
        # Every mountpoint must be a string (CR 4999710087): a list of anything
        # else (e.g. [123]) is rejected, and the same check runs on the register
        # and heartbeat paths because both go through _bad_hardware.
        if not all(isinstance(m, str) for m in p.get("mountpoints")):
            return f"hardware.disks[{index}].partitions[{j}].mountpoints must be strings"
        if not isinstance(p.get("avail_bytes"), int) or isinstance(p.get("avail_bytes"), bool):
            return f"hardware.disks[{index}].partitions[{j}].avail_bytes must be an integer"
    return None


def _bad_disks(disks) -> str | None:
    """Validate the optional ``hardware.disks`` inventory (tsk-bguwkt)."""
    if disks is None:
        return None
    if not isinstance(disks, list):
        return "hardware.disks must be a list"
    if len(disks) > _MAX_DISKS:
        return f"hardware.disks may carry at most {_MAX_DISKS} entries"
    for i, d in enumerate(disks):
        err = _bad_disk_entry(d, i)
        if err:
            return err
    return None


def _bad_hardware(hw: dict | None) -> str | None:
    """Return an error string if hardware carries non-int ram_mb/vram_mb, else None."""
    if not hw:
        return None
    ram = hw.get("ram_mb")
    if ram is not None and not isinstance(ram, int):
        return "hardware.ram_mb must be an integer"
    gpu = hw.get("gpu")
    if isinstance(gpu, dict):
        vram = gpu.get("vram_mb")
        if vram is not None and not isinstance(vram, int):
            return "hardware.gpu.vram_mb must be an integer"
    return _bad_disks(hw.get("disks"))


def _bad_resources(resources: list[str] | None) -> str | None:
    """Return an error string if the resource inventory breaks the class grammar.

    The advertised inventory is what the controller authorises lease claims
    against and shows in the cluster UI. install-worker.sh exports
    TAOS_WORKER_RESOURCES, so this list is partly operator-supplied; storing an
    unchecked string here would let a typo (or a bad override) reach the
    scheduler. The class grammar is the one in
    docs/design/resource-scheduler.md, shared with ClusterManager via
    worker_protocol.RESOURCE_CLASS_RE.
    """
    invalid = invalid_resource_classes(resources)
    if invalid:
        return (
            "resources must be scheduler resource classes "
            f"(docs/design/resource-scheduler.md); got: {', '.join(invalid)}"
        )
    return None
