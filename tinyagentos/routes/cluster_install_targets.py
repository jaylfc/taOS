"""``GET /api/cluster/install-targets``: the hosts an app can be installed on.

Moved out of routes/cluster.py (size ratchet); included into its router.
"""
from __future__ import annotations

import logging
from dataclasses import asdict

from fastapi import APIRouter, Request

from tinyagentos.cluster import identity
from tinyagentos.cluster.capabilities import hardware_to_targets
from tinyagentos.cluster.capabilities import potential_capabilities as _potential_capabilities
from tinyagentos.cluster.worker_protocol import WorkerInfo

logger = logging.getLogger("tinyagentos.routes.cluster")

router = APIRouter()


_BUILTIN_REMOTES = {"images", "ubuntu", "ubuntu-daily", "local"}


@router.get("/api/cluster/install-targets")
async def list_install_targets(request: Request):
    """Return the ordered list of hosts available for LXC service installs.

    Always includes the controller first ("local"), then any registered incus
    remotes whose protocol is "incus" (filters out the read-only image servers).
    Each entry carries a `tier_id` (hardware profile id, used by the Store
    filter to match against catalog `hardware_tiers`) and a `friendly_name`
    for display.
    """
    hp = getattr(request.app.state, "hardware_profile", None)
    # HardwareProfile is a flat dataclass (ram_mb / cpu / gpu / npu / disk
    # / os) — no .hardware attribute. asdict() produces the same nested
    # shape that hardware_to_targets and the Store filter expect.
    local_hw = asdict(hp) if hp is not None else {}
    here = identity.controller_identity(request.app.state)
    targets: list[dict] = [
        {
            **here,
            "name": "local",  # the routing key installers send; never shown
            "label": here["device_name"],
            "type": "local",
            "tier_id": getattr(hp, "profile_id", "") if hp else "",
            "targets": hardware_to_targets(local_hw),
            "friendly_name": here["device_name"],
        }
    ]
    # Map worker name → tier_id by reusing the existing capability resolver.
    # Also map URL-hostname → tier_id so an incus remote whose name doesn't
    # match the worker registration name (e.g. remote "fedora-worker" vs
    # worker "fedora-host") still resolves the same physical hardware.
    from urllib.parse import urlparse as _urlparse
    cluster = getattr(request.app.state, "cluster_manager", None)
    registry = getattr(request.app.state, "registry", None)
    worker_tiers: dict[str, str] = {}
    worker_tiers_by_host: dict[str, str] = {}
    workers_by_host: dict[str, "WorkerInfo"] = {}
    if cluster is not None and registry is not None:
        for w in cluster.get_workers():
            try:
                tier_id, _caps = _potential_capabilities(w.hardware, registry)
            except Exception:  # noqa: BLE001
                tier_id = ""
            worker_tiers[w.name] = tier_id
            # Index by every plausible host signal — URL hostname AND
            # host_lan_ip — so an incus remote at https://192.168.x.y:8443
            # can match a worker whose `url` field points at its local
            # Ollama (e.g. http://localhost:11434) but who registered with
            # the LAN IP it would use to reach the controller.
            host_keys: set[str] = set()
            try:
                host = _urlparse(getattr(w, "url", "") or "").hostname or ""
            except Exception:  # noqa: BLE001
                host = ""
            if host and host not in ("localhost", "127.0.0.1", "::1"):
                host_keys.add(host)
            lan_ip = getattr(w, "host_lan_ip", None) or ""
            if lan_ip:
                host_keys.add(lan_ip)
            for k in host_keys:
                worker_tiers_by_host[k] = tier_id
                workers_by_host[k] = w

    matched: dict[str, "WorkerInfo"] = {}  # remote name -> the worker it is
    try:
        import tinyagentos.containers as containers
        remotes = await containers.remote_list()
        for r in remotes:
            name = r.get("name", "")
            proto = r.get("protocol", "")
            if not name or name in _BUILTIN_REMOTES or proto != "incus":
                continue
            addr = r.get("addr", "")
            if addr.startswith("unix://"):
                # Local incus daemon — already added as the "local" controller
                # entry above. Incus exposes this as "local (current)" when it
                # is the active context, which isn't in _BUILTIN_REMOTES.
                continue
            # Look up the matching worker: by name first, then by URL host.
            worker_hw: dict = {}
            tier_id = ""
            if cluster is not None:
                named = next((w for w in cluster.get_workers() if w.name == name), None)
                if named is not None:
                    matched[name] = named
                worker_hw = next(
                    (w.hardware for w in cluster.get_workers() if w.name == name),
                    {},
                )
                tier_id = worker_tiers.get(name, "")
                if not worker_hw:
                    try:
                        remote_host = _urlparse(addr).hostname or ""
                    except Exception:  # noqa: BLE001
                        remote_host = ""
                    if remote_host and remote_host in workers_by_host:
                        matched.setdefault(name, workers_by_host[remote_host])
                        worker_hw = workers_by_host[remote_host].hardware
                        tier_id = worker_tiers_by_host.get(remote_host, tier_id)
            hardware_known = bool(worker_hw) or bool(tier_id)
            targets.append({
                "name": name,
                "label": name,
                "type": "remote",
                "addr": addr,
                "tier_id": tier_id or ("unknown" if not hardware_known else ""),
                "targets": hardware_to_targets(worker_hw),
                "hardware_known": hardware_known,
                "friendly_name": name,
            })
    except Exception as exc:  # noqa: BLE001
        logger.warning("list_install_targets: remote_list failed: %s", exc)
    remotes_found = []
    for target in targets[1:]:
        worker = matched.get(target["name"])
        who = (await identity.row_identity(request.app.state, worker) if worker
               else await identity.name_identity(request.app.state, target["name"]))
        remotes_found.append({**target, **who})
    return [targets[0], *remotes_found]
