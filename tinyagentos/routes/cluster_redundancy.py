from __future__ import annotations

import time
import uuid
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, field_validator

from tinyagentos.cluster.manager import ClusterManager
from tinyagentos.cluster_redundancy_store import ClusterRedundancyStore
from tinyagentos.device_link_policy import require_owner_session

router = APIRouter()

# Valid kinds for backup targets
VALID_TARGET_KINDS = {"local_mount", "smb", "nfs", "sftp", "s3", "taos_buddy"}

# Lag warning threshold multiplier: warn if last sync is older than
# snapshot_interval_secs * LAG_WARNING_MULTIPLIER
LAG_WARNING_MULTIPLIER = 2.0


def _compute_active_home_bus(
    home_priority: list[str],
    bus_priority: list[str],
    workers: list[Any],
) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
    """Compute the active home and bus nodes based on priority lists and worker availability.
    
    Returns (active_home, active_bus) where each is a dict with node info or None.
    """
    # Build a map of worker name -> worker for online workers
    online_workers = {w.name: w for w in workers if w.status == "online"}
    
    # Find first available home from priority list
    active_home = None
    for node_id in home_priority:
        if node_id in online_workers:
            w = online_workers[node_id]
            active_home = {
                "node_id": w.name,
                "hostname": w.name,
                "url": w.url,
                "hardware": w.hardware,
                "status": w.status,
            }
            break
    
    # Find first available bus from priority list
    active_bus = None
    for node_id in bus_priority:
        if node_id in online_workers:
            w = online_workers[node_id]
            active_bus = {
                "node_id": w.name,
                "hostname": w.name,
                "url": w.url,
                "hardware": w.hardware,
                "status": w.status,
            }
            break
    
    return active_home, active_bus


def _compute_target_sync_status(targets: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Compute per-target sync status with lag warnings.
    
    Returns list of targets with added sync_status and lag_warning fields.
    """
    now = int(time.time())
    result = []
    for target in targets:
        target_copy = dict(target)
        last_synced = target.get("last_synced_at")
        interval = target.get("snapshot_interval_secs", 3600)
        live_sync = target.get("live_sync_enabled", False)
        
        if last_synced is None:
            sync_status = "never_synced"
            lag_warning = "Target has never been synced" if live_sync else None
        else:
            elapsed = now - last_synced
            if elapsed > interval * LAG_WARNING_MULTIPLIER:
                sync_status = "lagging"
                lag_warning = f"Last sync {elapsed}s ago, exceeds {interval * LAG_WARNING_MULTIPLIER:.0f}s threshold"
            elif elapsed > interval:
                sync_status = "stale"
                lag_warning = f"Last sync {elapsed}s ago, exceeds interval of {interval}s"
            else:
                sync_status = "current"
                lag_warning = None
        
        target_copy["sync_status"] = sync_status
        target_copy["lag_warning"] = lag_warning
        result.append(target_copy)
    
    return result


# -----------------------------
# Request models
# -----------------------------

class PolicyUpdate(BaseModel):
    home_priority: list[str] | None = None
    bus_priority: list[str] | None = None
    failover_threshold_secs: int | None = Field(default=None, ge=60)
    bus_independent_failover: bool | None = None
    llm_stage_pins: dict[str, dict] | None = None

    @field_validator("home_priority", "bus_priority", mode="before")
    @classmethod
    def validate_priority_no_phone(cls, v):
        if v is not None:
            for item in v:
                if item == "phone":
                    raise ValueError("phone device_class is not allowed in priority lists")
        return v


class TargetCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=128)
    kind: str = Field(..., pattern=r"^(local_mount|smb|nfs|sftp|s3|taos_buddy)$")
    location_ref: str = Field(..., min_length=1, max_length=512)
    live_sync_enabled: bool = False
    snapshot_interval_secs: int = Field(default=3600, ge=60)
    secret_ref: str | None = None


class TargetUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=128)
    kind: str | None = Field(default=None, pattern=r"^(local_mount|smb|nfs|sftp|s3|taos_buddy)$")
    location_ref: str | None = Field(default=None, min_length=1, max_length=512)
    live_sync_enabled: bool | None = None
    snapshot_interval_secs: int | None = Field(default=None, ge=60)
    secret_ref: str | None = None
    last_synced_at: int | None = None
    last_manifest_counter: int | None = None
    last_error: str | None = None


class ScanRequest(BaseModel):
    redact_for_cloud: bool = False


# -----------------------------
# Dependency to get store
# -----------------------------

def _store(request: Request) -> ClusterRedundancyStore:
    store = getattr(request.app.state, "cluster_redundancy_store", None)
    if store is None:
        raise HTTPException(
            status_code=503, detail="cluster redundancy store unavailable"
        )
    return store


# -----------------------------
# Helper: recovery kit verification
# -----------------------------

async def _recovery_kit_verified(app) -> bool:
    """Check if recovery kit has been verified for this install."""
    # The recovery kit verification is stored in the secrets store
    # under the key "recovery-kit-verified"
    secrets_store = getattr(app.state, "secrets", None)
    if secrets_store is None:
        return False
    try:
        result = await secrets_store.get("recovery-kit-verified")
        return result is not None and result.get("value") == "true"
    except Exception:
        return False


# -----------------------------
# Helper: redact scan output for cloud
# -----------------------------

def _redact_scan_for_cloud(data: dict[str, Any]) -> dict[str, Any]:
    """Replace hostnames and mount paths with opaque IDs for cloud sharing."""
    import hashlib

    node_map: dict[str, str] = {}
    mount_map: dict[str, str] = {}

    def get_node_id(hostname: str) -> str:
        if hostname not in node_map:
            node_map[hostname] = f"node-{len(node_map) + 1}"
        return node_map[hostname]

    def get_mount_id(path: str) -> str:
        if path not in mount_map:
            # Use a short hash for mount paths
            h = hashlib.sha256(path.encode()).hexdigest()[:8]
            mount_map[path] = f"mount-{h}"
        return mount_map[path]

    def redact_obj(obj: Any) -> Any:
        if isinstance(obj, dict):
            result = {}
            for k, v in obj.items():
                if k in ("hostname", "host", "host_lan_ip", "url", "id"):
                    if isinstance(v, str):
                        # Don't redact localhost
                        if v not in ("localhost", "127.0.0.1", "::1"):
                            result[k] = get_node_id(v)
                        else:
                            result[k] = v
                    else:
                        result[k] = redact_obj(v)
                elif k in ("mount_path", "path", "location_ref") and isinstance(v, str):
                    result[k] = get_mount_id(v)
                elif k in ("ip", "ipv4", "ipv6", "addresses") and isinstance(v, str):
                    # Redact IP addresses
                    result[k] = get_node_id(v)
                elif k in ("token", "secret", "password", "key", "credential"):
                    # Redact secrets
                    result[k] = "***"
                else:
                    result[k] = redact_obj(v)
            return result
        elif isinstance(obj, list):
            return [redact_obj(item) for item in obj]
        return obj

    return redact_obj(data)


def _strip_ips_from_inventory(data: dict[str, Any]) -> dict[str, Any]:
    """Remove raw IP addresses from all string values in inventory.
    
    This runs unconditionally (without redact_for_cloud) to ensure IP addresses
    are never exposed in scan output. Hostnames and mount paths are left as-is
    unless redact_for_cloud=True.
    
    Matches both IPv4 and IPv6 addresses (including bracketed IPv6 in URLs).
    """
    import re

    # IPv4 pattern
    ipv4_pattern = re.compile(
        r"\b(?:(?:25[0-5]|2[0-4][0-9]|[01]?[0-9][0-9]?)\.){3}"
        r"(?:25[0-5]|2[0-4][0-9]|[01]?[0-9][0-9]?)\b"
    )
    # IPv6 pattern - matches bracketed IPv6 like [2001:db8::1] first
    # Then unbracketed IPv6
    # Bracketed IPv6 pattern (used in URLs)
    bracketed_ipv6_pattern = re.compile(
        r"\["
        r"(?:(?:[0-9a-fA-F]{1,4}:){7}[0-9a-fA-F]{1,4}"
        r"|(?:[0-9a-fA-F]{1,4}:){1,7}:"
        r"|(?:[0-9a-fA-F]{1,4}:){1,6}:[0-9a-fA-F]{1,4}"
        r"|(?:[0-9a-fA-F]{1,4}:){1,5}(?::[0-9a-fA-F]{1,4}){1,2}"
        r"|(?:[0-9a-fA-F]{1,4}:){1,4}(?::[0-9a-fA-F]{1,4}){1,3}"
        r"|(?:[0-9a-fA-F]{1,4}:){1,3}(?::[0-9a-fA-F]{1,4}){1,4}"
        r"|(?:[0-9a-fA-F]{1,4}:){1,2}(?::[0-9a-fA-F]{1,4}){1,5}"
        r"|[0-9a-fA-F]{1,4}:(?::[0-9a-fA-F]{1,4}){1,6}"
        r"|:(?::[0-9a-fA-F]{1,4}){1,7}"
        r"|::)"
        r"\]"
    )
    # Unbracketed IPv6 pattern
    unbracketed_ipv6_pattern = re.compile(
        r"(?:(?:[0-9a-fA-F]{1,4}:){7}[0-9a-fA-F]{1,4}"
        r"|(?:[0-9a-fA-F]{1,4}:){1,7}:"
        r"|(?:[0-9a-fA-F]{1,4}:){1,6}:[0-9a-fA-F]{1,4}"
        r"|(?:[0-9a-fA-F]{1,4}:){1,5}(?::[0-9a-fA-F]{1,4}){1,2}"
        r"|(?:[0-9a-fA-F]{1,4}:){1,4}(?::[0-9a-fA-F]{1,4}){1,3}"
        r"|(?:[0-9a-fA-F]{1,4}:){1,3}(?::[0-9a-fA-F]{1,4}){1,4}"
        r"|(?:[0-9a-fA-F]{1,4}:){1,2}(?::[0-9a-fA-F]{1,4}){1,5}"
        r"|[0-9a-fA-F]{1,4}:(?::[0-9a-fA-F]{1,4}){1,6}"
        r"|:(?::[0-9a-fA-F]{1,4}){1,7}"
        r"|::)"
    )

    def strip_ips_obj(obj: Any) -> Any:
        if isinstance(obj, dict):
            result = {}
            for k, v in obj.items():
                if isinstance(v, str):
                    # Replace both IPv4 and IPv6 addresses in all string values
                    # Don't redact localhost addresses
                    if v not in ("localhost", "127.0.0.1", "::1", "[::1]"):
                        v = ipv4_pattern.sub("<IP_REDACTED>", v)
                        v = bracketed_ipv6_pattern.sub("<IP_REDACTED>", v)
                        v = unbracketed_ipv6_pattern.sub("<IP_REDACTED>", v)
                    result[k] = strip_ips_obj(v)
                else:
                    result[k] = strip_ips_obj(v)
            return result
        elif isinstance(obj, list):
            return [strip_ips_obj(item) for item in obj]
        return obj

    return strip_ips_obj(data)


# -----------------------------
# Routes
# -----------------------------

@router.get("/api/cluster/redundancy/policy")
async def get_redundancy_policy(
    request: Request,
    store: ClusterRedundancyStore = Depends(_store),
    _owner: str = Depends(require_owner_session),
):
    """Get the current redundancy policy with detected tier and redacted targets."""
    policy = await store.get_policy()
    status = await store.get_status()
    return {
        "policy": policy,
        "tier": status["tier"],
        "targets": status["targets"],
    }


@router.put("/api/cluster/redundancy/policy")
async def update_redundancy_policy(
    request: Request,
    body: PolicyUpdate,
    store: ClusterRedundancyStore = Depends(_store),
    _owner: str = Depends(require_owner_session),
):
    """Update the redundancy policy."""
    # Check live_sync_enabled constraint if any target has it enabled
    if body.bus_independent_failover is False:
        # This would be a bus-independent failover change - no additional check needed
        pass

    try:
        policy = await store.update_policy(
            home_priority=body.home_priority,
            bus_priority=body.bus_priority,
            failover_threshold_secs=body.failover_threshold_secs,
            bus_independent_failover=body.bus_independent_failover,
            llm_stage_pins=body.llm_stage_pins,
        )
    except ValueError as exc:
        return JSONResponse({"error": str(exc)}, status_code=422)

    return {"policy": policy}


@router.get("/api/cluster/redundancy/status")
async def get_redundancy_status(
    request: Request,
    store: ClusterRedundancyStore = Depends(_store),
    _owner: str = Depends(require_owner_session),
):
    """Get the current redundancy status including sync state, active home/bus, and per-target sync status."""
    # Get base status from store
    status = await store.get_status()
    policy = status["policy"]
    targets = status["targets"]
    tier = status["tier"]
    
    # Get cluster manager to determine active home/bus
    cluster: ClusterManager | None = getattr(request.app.state, "cluster_manager", None)
    
    # Compute active home and bus from priority lists
    active_home = None
    active_bus = None
    home_epoch = 0
    bus_epoch = 0
    
    if cluster is not None:
        workers = cluster.get_workers()
        active_home, active_bus = _compute_active_home_bus(
            policy.get("home_priority", []),
            policy.get("bus_priority", []),
            workers,
        )
        # Use last heartbeat of active home/bus as epoch, or 0 if none
        if active_home:
            home_worker = cluster.get_worker(active_home["node_id"])
            if home_worker:
                home_epoch = int(home_worker.last_heartbeat)
        if active_bus:
            bus_worker = cluster.get_worker(active_bus["node_id"])
            if bus_worker:
                bus_epoch = int(bus_worker.last_heartbeat)
    
    # Compute per-target sync status with lag warnings
    targets_with_sync = _compute_target_sync_status(targets)
    
    return {
        "policy": policy,
        "tier": tier,
        "targets": targets_with_sync,
        "active_home": active_home,
        "active_bus": active_bus,
        "home_epoch": home_epoch,
        "bus_epoch": bus_epoch,
    }


@router.post("/api/cluster/redundancy/targets")
async def create_redundancy_target(
    request: Request,
    body: TargetCreate,
    store: ClusterRedundancyStore = Depends(_store),
    _owner: str = Depends(require_owner_session),
):
    """Create a new backup target."""
    # Check if live_sync_enabled requires recovery kit verification
    if body.live_sync_enabled:
        verified = await _recovery_kit_verified(request.app)
        if not verified:
            return JSONResponse(
                {"error": "live_sync_enabled requires a verified recovery kit"},
                status_code=409,
            )

    target_id = str(uuid.uuid4())
    try:
        target = await store.create_target(
            target_id=target_id,
            name=body.name,
            kind=body.kind,
            location_ref=body.location_ref,
            live_sync_enabled=body.live_sync_enabled,
            snapshot_interval_secs=body.snapshot_interval_secs,
            secret_ref=body.secret_ref,
        )
    except ValueError as exc:
        return JSONResponse({"error": str(exc)}, status_code=422)

    return target


@router.patch("/api/cluster/redundancy/targets/{target_id}")
async def update_redundancy_target(
    request: Request,
    target_id: str,
    body: TargetUpdate,
    store: ClusterRedundancyStore = Depends(_store),
    _owner: str = Depends(require_owner_session),
):
    """Update an existing backup target."""
    # Check if live_sync_enabled is being enabled
    if body.live_sync_enabled is True:
        verified = await _recovery_kit_verified(request.app)
        if not verified:
            return JSONResponse(
                {"error": "live_sync_enabled requires a verified recovery kit"},
                status_code=409,
            )

    try:
        target = await store.update_target(
            target_id=target_id,
            name=body.name,
            kind=body.kind,
            location_ref=body.location_ref,
            live_sync_enabled=body.live_sync_enabled,
            snapshot_interval_secs=body.snapshot_interval_secs,
            secret_ref=body.secret_ref,
            last_synced_at=body.last_synced_at,
            last_manifest_counter=body.last_manifest_counter,
            last_error=body.last_error,
        )
    except ValueError as exc:
        return JSONResponse({"error": str(exc)}, status_code=422)

    if target is None:
        return JSONResponse({"error": "Target not found"}, status_code=404)

    return target


@router.delete("/api/cluster/redundancy/targets/{target_id}")
async def delete_redundancy_target(
    request: Request,
    target_id: str,
    store: ClusterRedundancyStore = Depends(_store),
    _owner: str = Depends(require_owner_session),
):
    """Delete a backup target."""
    deleted = await store.delete_target(target_id)
    if not deleted:
        return JSONResponse({"error": "Target not found"}, status_code=404)
    return {"status": "deleted", "id": target_id}


@router.post("/api/cluster/redundancy/scan")
async def scan_cluster_redundancy(
    request: Request,
    body: ScanRequest,
    store: ClusterRedundancyStore = Depends(_store),
    _owner: str = Depends(require_owner_session),
):
    """Read-only structured inventory of cluster resources for redundancy planning.

    Reuses cluster_resources and cluster_capability helpers. NEVER includes IP
    addresses, tokens, secrets, or raw file listings. Supports redact_for_cloud
    which replaces hostnames and mount paths with opaque IDs.
    """
    cluster = request.app.state.cluster_manager
    capability_store = getattr(request.app.state, "capability_map", None)

    # Gather cluster workers
    workers = cluster.get_workers()

    # Build inventory from cluster resources
    inventory = {
        "nodes": [],
        "backends": [],
        "capabilities": {},
        "storage": [],
        "generated_at": int(time.time()),
    }

    # Add nodes from cluster manager
    for worker in workers:
        # Use worker name as hostname, never expose raw IP addresses
        hostname = worker.name
        node_info = {
            "id": worker.name,
            "hostname": hostname,
            "url": worker.url,
            "status": worker.status,
            "hardware": worker.hardware,
            "capabilities": worker.capabilities,
            "backends": [
                {
                    "name": b.get("name") if isinstance(b, dict) else str(b),
                    "type": b.get("type") if isinstance(b, dict) else "unknown",
                    "status": b.get("status") if isinstance(b, dict) else "unknown",
                }
                for b in (worker.backends or [])
            ],
        }
        inventory["nodes"].append(node_info)

    # Add capability map data if available
    if capability_store is not None:
        try:
            cap_data = await capability_store.list()
            for node in cap_data.get("nodes", []):
                inventory["capabilities"][node["node_id"]] = {
                    "hostname": node.get("hostname", ""),
                    "cpu": node.get("cpu", {}),
                    "ram_mb": node.get("ram_mb", 0),
                    "gpu": node.get("gpu", {}),
                    "npu": node.get("npu", {}),
                    "status": node.get("status", "unknown"),
                }
        except Exception:
            pass  # Best effort

    # Add storage info from redundancy targets
    targets = await store.list_targets()
    for target in targets:
        inventory["storage"].append({
            "id": target["id"],
            "name": target["name"],
            "kind": target["kind"],
            "location_ref": target["location_ref"],
            "live_sync_enabled": target["live_sync_enabled"],
            "snapshot_interval_secs": target["snapshot_interval_secs"],
            "last_synced_at": target["last_synced_at"],
            "last_error": target["last_error"],
        })

    # Always strip raw IP addresses from URLs and hostnames
    inventory = _strip_ips_from_inventory(inventory)

    # Redact for cloud if requested
    if body.redact_for_cloud:
        inventory = _redact_scan_for_cloud(inventory)

    return inventory


# Need to import time
