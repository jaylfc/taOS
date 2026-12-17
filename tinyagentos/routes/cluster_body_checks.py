"""Body checks shared by worker registration and heartbeat routes.

Moved out of ``tinyagentos/routes/cluster.py`` unchanged.
"""
from __future__ import annotations

from tinyagentos.cluster.worker_protocol import invalid_resource_classes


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
    return None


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
