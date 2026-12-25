from __future__ import annotations

import asyncio
import hashlib
import logging
import re
import subprocess
import time
import uuid
from dataclasses import asdict

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, field_validator
from pydantic.types import StrictInt

from tinyagentos.auth_context import require_admin
from tinyagentos.cluster.capabilities import hardware_to_targets
from tinyagentos.cluster.capabilities import potential_capabilities as _potential_capabilities
from tinyagentos.cluster.optimiser import ClusterOptimiser
from tinyagentos.cluster.worker_auth import _HMACError, require_worker_hmac
from tinyagentos.cluster.worker_protocol import WorkerInfo
from tinyagentos.rate_limit import MovingWindowLimiter, rate_limited_response
from tinyagentos.routes.auth import _require_admin
from tinyagentos.routes.cluster_body_checks import _bad_hardware, _bad_resources
from tinyagentos.task_utils import _create_supervised_task
from tinyagentos.trace_store import TraceWriteError

logger = logging.getLogger(__name__)

router = APIRouter()

_update_jobs: dict[str, dict] = {}

# Admin-only fleet mutations / worker execution (tsk-exyzu4).
# _ADMIN = [Depends(require_admin)] accepts admin session cookie OR host
# local token (via auth_context.require_admin). Routes using _ADMIN:
#   POST /api/cluster/route, POST /api/cluster/workers/{name}/deploy,
#   POST /api/cluster/workers/{name}/remote, POST /api/cluster/move,
#   POST /api/cluster/promote-archived.
# Individual handlers that use _require_admin (from routes.auth) —
# admin-only, no local token: unregister_worker, revoke/block/unblock,
# drain, cancel-drain, update-worker, update-all.
_ADMIN = [Depends(require_admin)]


# ---------------------------------------------------------------------------
# Manual-claim throttle
# ---------------------------------------------------------------------------
#
# /api/cluster/pairing/manual-claim is unauthenticated and matches a worker
# purely by sha256(code), so a wrong code is indistinguishable from a worker
# polling before the admin has authorised (both return "awaiting"). That means
# a failure-counting cap would throttle legitimate polling. Instead we cap the
# raw request rate per client IP. A real worker polls every few seconds (well
# under the limit); an attacker trying to brute-force the code is held to a few
# attempts per window, which on top of the high-entropy PIN makes guessing the
# code within its 15-minute TTL infeasible.
_MANUAL_CLAIM_WINDOW_SECS = 10.0
_MANUAL_CLAIM_MAX_PER_WINDOW = 20
_manual_claim_limiter = MovingWindowLimiter(
    _MANUAL_CLAIM_MAX_PER_WINDOW, _MANUAL_CLAIM_WINDOW_SECS
)
# ip -> the claim timestamps still inside its window. Aliased here so tests and
# an operator can reset a window; the limiter mutates it in place.
_manual_claim_hits = _manual_claim_limiter.hits


# ---------------------------------------------------------------------------
# Pairing models
# ---------------------------------------------------------------------------

class PairingAnnounce(BaseModel):
    name: str
    url: str
    platform: str = ""
    code_hash: str


class PairingConfirm(BaseModel):
    name: str
    code: str


class PairingClaim(BaseModel):
    name: str
    code: str


class PairingIdentityProof(BaseModel):
    nonce: str


# ---------------------------------------------------------------------------
# Pairing endpoints
# ---------------------------------------------------------------------------

_CODE_HASH_RE = re.compile(r"^[0-9a-f]{64}$")


@router.post("/api/cluster/pairing/announce")
async def pairing_announce(request: Request, body: PairingAnnounce):
    """Unauthenticated — worker announces itself with a code hash."""
    if not body.name or not body.url:
        return JSONResponse({"error": "name and url are required"}, status_code=400)
    if not _CODE_HASH_RE.match(body.code_hash):
        return JSONResponse(
            {"error": "code_hash must be 64 lowercase hex characters"},
            status_code=400,
        )
    store = request.app.state.cluster_pairing
    await store.announce(body.name, body.url, body.platform, body.code_hash)
    return {"status": "pending"}


@router.get("/api/cluster/pairing/pending")
async def pairing_pending(request: Request):
    """Admin session required -- list pending pairing announcements."""
    ok, err = _require_admin(request)
    if not ok:
        return err
    store = request.app.state.cluster_pairing
    items = await store.list_pending()
    return items


@router.post("/api/cluster/pairing/confirm")
async def pairing_confirm(request: Request, body: PairingConfirm):
    """Admin session required -- confirm a pending pairing."""
    ok, err = _require_admin(request)
    if not ok:
        return err
    store = request.app.state.cluster_pairing
    state = await store.pairing_state(body.name)
    if state is None or not state["has_pending"]:
        return JSONResponse({"error": "No pending pairing for this worker"}, status_code=404)
    if state["attempts_capped"]:
        return JSONResponse({"error": "No pending pairing for this worker"}, status_code=404)
    if state["expired"]:
        return JSONResponse({"error": "Pairing request has expired"}, status_code=410)
    confirmed = await store.confirm(body.name, body.code, getattr(request.state, "user_id", "") or "")
    if not confirmed:
        return JSONResponse({"error": "Incorrect pairing code"}, status_code=403)
    return {"status": "confirmed"}


@router.post("/api/cluster/pairing/claim")
async def pairing_claim(request: Request, body: PairingClaim):
    """Unauthenticated -- worker claims its signing key after admin confirmation."""
    store = request.app.state.cluster_pairing
    state = await store.pairing_state(body.name)
    if state is None or not state["has_pending"]:
        return JSONResponse({"error": "Unknown or invalidated worker"}, status_code=404)
    # Check invalidation before the confirmed check so workers get actionable
    # errors instead of polling 202 indefinitely on a dead entry.
    if state["attempts_capped"]:
        return JSONResponse({"error": "Unknown or invalidated worker"}, status_code=404)
    if state["expired"]:
        return JSONResponse(
            {"error": "Pairing request expired; please re-announce"},
            status_code=410,
        )
    if not state["confirmed"]:
        return JSONResponse({"status": "awaiting_confirm"}, status_code=202)
    key = await store.claim(body.name, body.code)
    if key is None:
        # Re-check state: if the entry was cleared by a concurrent winner or
        # became invalidated, return 404; otherwise it is a wrong code.
        state2 = await store.pairing_state(body.name)
        if state2 is None or not state2["has_pending"]:
            return JSONResponse({"error": "Unknown or invalidated worker"}, status_code=404)
        return JSONResponse({"error": "Incorrect pairing code"}, status_code=403)
    return {"signing_key": key.hex()}


_NONCE_RE = re.compile(r"^[0-9a-f]{32,128}$")


@router.post("/api/cluster/pairing/identity-proof")
async def pairing_identity_proof(request: Request, body: PairingIdentityProof):
    """Unauthenticated -- prove this controller holds its hub key.

    A worker that found this controller through the mDNS discovery
    service (#119) challenges it with a random nonce before pairing:
    the reply carries the hub signing public key and a signature over
    the nonce, so the worker can check the key's fingerprint against
    the one the TXT record advertised and verify the signature. An
    impostor advertising someone else's fingerprint cannot produce
    this proof, and the worker refuses it before any pairing state is
    created. Only public material (already broadcast via mDNS) and a
    signature over a domain-separated message leave the node.
    """
    if not _NONCE_RE.match(body.nonce):
        return JSONResponse(
            {"error": "nonce must be 32-128 lowercase hex characters"},
            status_code=400,
        )
    from tinyagentos.hub.identity import build_pairing_proof

    return build_pairing_proof(body.nonce)


class ManualPairAuthorize(BaseModel):
    url: str
    code: str


class ManualPairClaim(BaseModel):
    name: str
    code: str
    platform: str = ""


@router.post("/api/cluster/pairing/manual")
async def pairing_manual(request: Request, body: ManualPairAuthorize):
    """Admin session required -- the free-tier 'Add worker' path. The admin types
    the worker's LAN address and the pairing code the worker displayed; this
    authorises that code so the worker's poll can claim its signing key. No
    announce or network discovery: the admin supplies the address by hand."""
    ok, err = _require_admin(request)
    if not ok:
        return err
    url = body.url.strip()
    code = body.code.strip()
    if not url or not code:
        return JSONResponse({"error": "url and code are required"}, status_code=400)
    if "://" not in url:
        url = "http://" + url
    from urllib.parse import urlparse
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        return JSONResponse({"error": "invalid worker address"}, status_code=400)
    store = request.app.state.cluster_pairing
    await store.manual_authorize(url, code, getattr(request.state, "user_id", "") or "")
    return {"status": "authorized"}


@router.post("/api/cluster/pairing/manual-claim")
async def pairing_manual_claim(request: Request, body: ManualPairClaim):
    """Unauthenticated -- a manually-paired worker polls with its name + the code
    it displayed. Returns the signing key + the admin-supplied url once the admin
    has authorised the matching code; 202 awaiting otherwise."""
    client_ip = request.client.host if request.client else "unknown"
    if not _manual_claim_limiter.check(client_ip):
        return rate_limited_response(
            "too many pairing attempts; slow down and retry",
            _manual_claim_limiter.retry_after(client_ip),
        )
    store = request.app.state.cluster_pairing
    result = await store.manual_claim(body.name, body.code)
    if result is None:
        return JSONResponse({"status": "awaiting"}, status_code=202)
    key, url = result
    return {"signing_key": key.hex(), "url": url}


class WorkerRegister(BaseModel):
    name: str
    url: str
    hardware: dict = {}
    backends: list[dict] = []
    models: list[str] = []
    capabilities: list[str] = []
    platform: str = ""
    resources: list[str] = []
    # KV quant support, asymmetric K/V plus boundary-layer flag. Defaults
    # to fp16-only so legacy workers that don't send these still validate.
    kv_cache_quant_support: list[str] = ["fp16"]
    kv_cache_quant_k_support: list[str] = ["fp16"]
    kv_cache_quant_v_support: list[str] = ["fp16"]
    kv_cache_quant_boundary_layer_protect: bool = False
    # LXC capacity fields — absent from legacy flat-mode workers, safe defaults.
    host_lan_ip: str | None = None
    storage_cap_bytes: int = 0
    storage_used_bytes: int = 0
    bytes_deduped_total: int = 0
    worker_lxc_image_version: str | None = None
    # One-shot marker delivered by install-worker.sh when it backed up
    # an existing taos-worker-pool. Controller materialises it as a
    # workspace text file + notification so the user knows old data was
    # preserved under the renamed pool. Worker deletes its local marker
    # after a successful registration so this never repeats.
    pending_storage_backup: dict | None = None
    # taOS #640: split-brain protection — worker echoes the controller's
    # generation. Legacy workers that don't send it get a pass.
    generation: int | None = None


class HeartbeatBody(BaseModel):
    name: str
    load: float = 0.0
    models: list[str] | None = None
    resources: list[str] | None = None
    # Backend-driven fields (worker agent v2+). Both optional so legacy
    # worker agents that only report load + models still validate.
    backends: list[dict] | None = None
    capabilities: list[str] | None = None
    # KV quant support. Each field is optional; None means the worker didn't
    # send it and the controller leaves the cached value unchanged rather
    # than overwriting with a default.
    kv_cache_quant_support: list[str] | None = None
    kv_cache_quant_k_support: list[str] | None = None
    kv_cache_quant_v_support: list[str] | None = None
    kv_cache_quant_boundary_layer_protect: bool | None = None
    # LXC byte counters — optional so legacy workers that don't send them
    # leave the stored values unchanged (Task 4 wires these through).
    storage_cap_bytes: int | None = None
    storage_used_bytes: int | None = None
    bytes_deduped_total: int | None = None
    # Real-time GPU VRAM reported by the worker on every heartbeat.
    # Optional so legacy workers that don't send them leave stored values
    # unchanged. Consumers (e.g. Skald's TaosDispatcher) use these to
    # rank candidates by actual free memory, not total capacity.
    free_vram_mb: int | None = None
    used_vram_mb: int | None = None
    # Worker-sampled age of the VRAM report in milliseconds. When present,
    # the controller uses the sample time (not the receipt time) to avoid
    # over-admitting during heartbeat transit. If absent, keep the current
    # receipt-time behavior (old workers, backward compatibility). Must be
    # non-negative; negative values are rejected with a 422.
    vram_sampled_age_ms: int | None = Field(default=None, ge=0)
    # One row per card with its own VRAM (tsk-3whzhd) and the age of that
    # sample; absent from older workers. Rows are checked one by one at intake
    # (cluster/gpu_devices.py clean_device_rows): a bad row is dropped, never
    # a reason to refuse the whole heartbeat and take the worker offline.
    gpu_devices: list[dict] | None = None
    gpu_devices_age_ms: int | None = Field(default=None, ge=0)
    # Registration-drift refresh (taOS #1538): workers report their live
    # host_lan_ip, url, and hardware on every heartbeat so the cluster
    # manager stays in sync with container reality. Optional so legacy
    # workers that don't send them leave stored values unchanged.
    host_lan_ip: str | None = None
    url: str | None = None
    hardware: dict | None = None
    # Worker-initiated state transitions (taOS #890 C2).
    # When the worker reports status="draining", the controller initiates
    # a graceful drain. status="update-available" signals an update is
    # ready but the worker is still accepting tasks.
    status: str | None = None
    drain_reason: str | None = None
    # taOS #640: split-brain protection — worker echoes the controller's
    # generation. Legacy workers that don't send it get a pass.
    generation: int | None = None
    # Worker-hosted service manifests (no secrets, no paths).
    services: list[dict] | None = None


class RouteRequest(BaseModel):
    capability: str
    method: str = "POST"
    path: str
    body: dict | None = None
    timeout: float = 60
    affinity_key: str | None = None


class MoveRequest(BaseModel):
    item: str
    from_worker: str | None = None
    to_worker: str


# The cluster_read tier also filters each backend entry: a backend entry
# carries its own url (the worker's LAN address), which the tier's
# top-level allowlist exists to withhold (jaylfc, PR #4370). Only these
# keys may reach a cluster_read caller.
_CLUSTER_READ_BACKEND_KEYS = (
    "name", "type", "capabilities", "models", "loaded_models", "status",
)


def _cluster_read_backend(backend: dict) -> dict:
    return {key: backend[key] for key in _CLUSTER_READ_BACKEND_KEYS if key in backend}


@router.get("/api/cluster/workers")
async def list_workers(request: Request):
    is_admin = getattr(request.state, "is_admin", False)
    # taOS #3227: headless callers presenting a valid local token, device
    # token, or registry JWT on this exempt GET get the full worker view
    # (the middleware sets headless_full_view). A registry JWT holding the
    # cluster_read scope instead gets the restricted tier below (the
    # middleware sets cluster_read_view): an allowlist of operational
    # fields only. signing_key stays stripped for everyone -- see below.
    full_view = is_admin or getattr(request.state, "headless_full_view", False)
    cluster_read_view = getattr(request.state, "cluster_read_view", False)
    cluster = request.app.state.cluster_manager
    pairing = getattr(request.app.state, "cluster_pairing", None)
    registry = getattr(request.app.state, "registry", None)
    links = getattr(request.app.state, "worker_links", None)
    workers = cluster.get_workers()
    result = []
    for w in workers:
        d = asdict(w)
        # signing_key is the worker's raw HMAC secret (bytes). Two reasons
        # to strip it from API responses: (1) FastAPI's default encoder
        # tries to utf-8 decode bytes fields, which crashes on random key
        # material -- the entire workers list 500s when any worker has a
        # non-utf8 signing key, and (2) even when serialization didn't
        # crash, the secret has no business being on the wire.
        d.pop("signing_key", None)
        if not full_view and not cluster_read_view:
            result.append({
                "name": d["name"],
                "status": d["status"],
                "tier_id": d.get("tier_id", ""),
                "kind": d.get("kind", "worker"),
            })
            continue
        if cluster_read_view and not is_admin:
            # Full but not admin (taOS #3227): an ALLOWLIST, not a denylist
            # (jaylfc, PR #4370). The tier returns ONLY the fields below;
            # dropping a few keys from the full record still leaked url and
            # worker_url (the same LAN address removing host_lan_ip was
            # meant to withhold) plus the storage and TLS fields. Least
            # privilege wins: this tier applies even when the caller also
            # qualified for headless_full_view -- a JWT holding both
            # agents:read and cluster_read gets the narrower view.
            result.append({
                "name": d["name"],
                "status": d["status"],
                "tier_id": d.get("tier_id", ""),
                "kind": d.get("kind", "worker"),
                "capabilities": d.get("capabilities", []),
                "backends": [
                    _cluster_read_backend(b) for b in d.get("backends", [])
                ],
                "resources": d.get("resources", []),
                "free_vram_mb": d.get("free_vram_mb"),
                "models": d.get("models", []),
            })
            continue
        # Surface the persistent auth state from the pairing store so the
        # Cluster UI can show whether a node's signing key is live (not
        # revoked/blocked) and offer revoke/block/unblock actions. A worker
        # with no pairing row (e.g. the local controller) is treated as
        # having a live token.
        if pairing is not None:
            state = await pairing.pairing_state(w.name)
            if state is not None:
                d["revoked"] = state["revoked"]
                d["blocked"] = state["blocked"]
                d["live_token"] = not state["revoked"] and not state["blocked"]
            else:
                d["revoked"] = False
                d["blocked"] = False
                d["live_token"] = True
        else:
            d["revoked"] = False
            d["blocked"] = False
            d["live_token"] = True
        if links is not None:
            d["link"] = {k: v for k, v in links.state(w.name).items() if k != "conn_id"}
        if registry is not None:
            tier_id, pot_caps = _potential_capabilities(w.hardware, registry)
            d["tier_id"] = tier_id
            d["potential_capabilities"] = pot_caps
            # Keep WorkerInfo fields in sync too so in-memory state is consistent
            w.tier_id = tier_id
            w.potential_capabilities = pot_caps
        result.append(d)
    return result


@router.post("/api/cluster/workers")
async def register_worker(request: Request, body: WorkerRegister):
    """HMAC-signed -- a paired worker registers (or re-registers) itself.

    The signing identity must match ``body.name``. The reported hardware is
    normalised before it reaches :class:`WorkerInfo` and the capability map.
    """
    # HMAC gate — workers must be paired before registering.
    # The 'local' worker registers in-process (manager.register_worker),
    # never over HTTP, so it is unaffected by this check.
    try:
        await require_worker_hmac(request)
    except _HMACError as exc:
        return exc.response
    # The authenticated worker name must match the body name.
    if getattr(request.state, "hmac_worker_name", None) != body.name:
        return JSONResponse(
            {"error": "Worker name in header does not match body"},
            status_code=403,
        )
    cluster = request.app.state.cluster_manager
    if not body.name or not body.url:
        return JSONResponse({"error": "name and url are required"}, status_code=400)
    if body.host_lan_ip:
        existing = cluster.find_worker_by_host_lan_ip(body.host_lan_ip)
        if existing is not None and existing.name != body.name:
            return JSONResponse(
                {"error": f"Worker '{existing.name}' already registered for host {body.host_lan_ip}; only one worker LXC per host is supported"},
                status_code=409,
            )
    # Populate signing_key from pairing store so ticket-signing consumers work.
    pairing_store = getattr(request.app.state, "cluster_pairing", None)
    signing_key = b""
    # The kind is never the caller's to choose. A node whose key was issued
    # to a device (a taOSusb board paired over BLE), or that the registry
    # already lists as a device, stays kind="device" however it registers:
    # the board holds its own node_key, and a self-promotion to "worker"
    # would put it past every placement guard (chat, embed, browser).
    kind = "worker"
    existing = cluster.get_worker(body.name)
    if existing is not None and getattr(existing, "kind", "worker") == "device":
        kind = "device"
    if pairing_store is not None:
        key = await pairing_store.get_signing_key(body.name)
        if key is not None:
            signing_key = key
        if await pairing_store.get_kind(body.name) == "device":
            kind = "device"
    hw = body.hardware or {}
    # Treat null ram_mb as missing so downstream arithmetic never sees None.
    # Preserve explicit 0 (e.g. ram_mb=0 is valid).
    if hw.get("ram_mb") is None:
        hw = dict(hw)
        hw.pop("ram_mb", None)
    bad = _bad_hardware(hw)
    if bad:
        return JSONResponse({"error": bad}, status_code=400)
    bad_res = _bad_resources(body.resources)
    if bad_res:
        return JSONResponse({"error": bad_res}, status_code=400)
    info = WorkerInfo(
        name=body.name,
        url=body.url,
        hardware=hw,
        backends=body.backends,
        models=body.models,
        capabilities=body.capabilities,
        platform=body.platform,
        resources=body.resources,
        kv_cache_quant_support=body.kv_cache_quant_support,
        kv_cache_quant_k_support=body.kv_cache_quant_k_support,
        kv_cache_quant_v_support=body.kv_cache_quant_v_support,
        kv_cache_quant_boundary_layer_protect=body.kv_cache_quant_boundary_layer_protect,
        host_lan_ip=body.host_lan_ip,
        storage_cap_bytes=body.storage_cap_bytes,
        storage_used_bytes=body.storage_used_bytes,
        bytes_deduped_total=body.bytes_deduped_total,
        worker_lxc_image_version=body.worker_lxc_image_version,
        signing_key=signing_key,
        kind=kind,
    )
    ok, reason = await cluster.register_worker(info, generation=body.generation)
    if not ok:
        if reason == "stale_generation":
            return JSONResponse(
                {"error": reason, "generation": cluster.generation}, status_code=409
            )
        return JSONResponse({"error": reason}, status_code=409)
    await _record_worker_capability(request.app, body.name, body.host_lan_ip, body.hardware)
    if body.pending_storage_backup:
        await _surface_storage_backup(request.app, body.name, body.pending_storage_backup)
    cluster = request.app.state.cluster_manager
    # worker_link: this controller serves the worker link route (routes/cluster_link.py).
    return {"status": "registered", "name": body.name, "generation": cluster.generation, "worker_link": True}


async def _record_worker_capability(app, name: str, host_lan_ip: str, hardware: dict) -> None:
    """Populate the capability map from a registering worker (best effort).

    The worker's detected hardware dict already carries cpu/ram_mb/gpu/npu, the
    same shape the capability map stores, so registration doubles as a heartbeat
    that marks the node online. A failure here must never fail registration; an
    explicit admin set-status still owns 'draining'.
    """
    store = getattr(app.state, "capability_map", None)
    if store is None:
        return
    hw = hardware or {}
    try:
        current = await store.get(name)
        status = "draining" if current is not None and current["status"] == "draining" else "online"
        # The store does a full-row overwrite, so a legacy/flat-mode worker that
        # re-registers without hardware would wipe previously-detected fields.
        # Carry forward each field the incoming hardware omits.
        prev = current or {}

        def _keep(key, default):
            if key in hw and hw[key] is not None:
                return hw[key]
            return prev.get(key, default)

        await store.upsert(
            {
                "node_id": name,
                "hostname": host_lan_ip or prev.get("hostname") or name,
                "cpu": _keep("cpu", {}),
                "ram_mb": _keep("ram_mb", 0),
                "gpu": _keep("gpu", {}),
                "npu": _keep("npu", {}),
                "status": status,
            }
        )
    except Exception:  # noqa: BLE001
        logger.warning("capability-map upsert on worker registration failed for %s", name)


async def _surface_storage_backup(app, worker_name: str, marker: dict) -> None:
    """Materialise an install-worker storage-backup marker as both a
    notification and a workspace text file so the user finds out about
    the rename without needing to inspect the worker box.

    Failures are swallowed — registration must succeed even if the
    surfacing path is broken (e.g. workspace dir missing in tests).
    """
    backed_up = marker.get("backed_up_pool", "?")
    original = marker.get("original_name", "taos-worker-pool")
    timestamp = marker.get("timestamp_utc", "")
    reason = marker.get("reason", "")

    title = f"Worker '{worker_name}': storage pool backed up"
    short_msg = (
        f"The installer found an existing '{original}' on this worker and "
        f"renamed it to '{backed_up}' before creating a fresh pool. "
        f"No data was deleted — see your workspace inbox for the full note."
    )
    notif = getattr(app.state, "notifications", None)
    if notif is not None:
        try:
            await notif.add(title, short_msg, level="warning", source=f"worker:{worker_name}")
        except Exception:  # noqa: BLE001
            logger.warning("storage-backup notify: failed to add notification")

    data_dir = getattr(app.state, "data_dir", None)
    if data_dir is None:
        return
    try:
        import re as _re
        from pathlib import Path as _Path
        inbox = (_Path(data_dir) / "workspace" / "inbox").resolve()
        inbox.mkdir(parents=True, exist_ok=True)
        # Sanitise both interpolated components — worker_name and the
        # marker timestamp arrive over the wire and can carry slashes,
        # NULs, or other path-traversal characters. Strip everything
        # outside [A-Za-z0-9._-] and cap length so a hostile or weird
        # worker can't escape the inbox via crafted filename pieces.
        safe_re = _re.compile(r"[^A-Za-z0-9._-]+")
        safe_worker = safe_re.sub("-", worker_name)[:64] or "worker"
        safe_ts = safe_re.sub("-", timestamp)[:32] if timestamp else "unknown"
        fname = f"worker-storage-backup-{safe_worker}-{safe_ts}.txt"
        target = (inbox / fname).resolve()
        # Belt-and-braces — even after sanitisation, refuse to write
        # outside the inbox directory.
        if not str(target).startswith(str(inbox) + "/") and target != inbox:
            logger.warning("storage-backup notify: refusing write outside inbox (%s)", target)
            return
        body_lines = [
            f"Worker storage pool backed up — {worker_name}",
            "",
            f"When: {timestamp or 'unknown'} (UTC)",
            f"Reason: {reason or 'unspecified'}",
            f"Original pool: {original}",
            f"Renamed to:   {backed_up}",
            "",
            "What this means:",
            f"  The installer detected an existing '{original}' storage pool",
            "  on this worker and renamed it for safety before creating a",
            "  fresh pool. Nothing was deleted. Any LXCs from the previous",
            f"  install are still attached to '{backed_up}'.",
            "",
            "Recovery on the worker box:",
            f"  incus storage list                # confirm '{backed_up}' is present",
            f"  incus storage info {backed_up}    # check what's stored there",
            "",
            "Discard the backup once you're sure you don't need it:",
            f"  incus storage delete {backed_up}",
        ]
        target.write_text("\n".join(body_lines) + "\n")
    except Exception:  # noqa: BLE001
        logger.warning("storage-backup notify: failed to write workspace inbox file")


@router.post("/api/cluster/heartbeat")
async def worker_heartbeat(request: Request, body: HeartbeatBody):
    # HMAC gate — only paired, registered workers may heartbeat.
    try:
        await require_worker_hmac(request)
    except _HMACError as exc:
        return exc.response
    # The authenticated worker name must match the body name.
    if getattr(request.state, "hmac_worker_name", None) != body.name:
        return JSONResponse(
            {"error": "Worker name in header does not match body"},
            status_code=403,
        )
    bad_hw = _bad_hardware(body.hardware)
    if bad_hw:
        return JSONResponse({"error": bad_hw}, status_code=400)
    bad_res = _bad_resources(body.resources)
    if bad_res:
        return JSONResponse({"error": bad_res}, status_code=400)
    cluster = request.app.state.cluster_manager
    ok = cluster.heartbeat(
        body.name,
        load=body.load,
        models=body.models,
        resources=body.resources,
        backends=body.backends,
        capabilities=body.capabilities,
        kv_cache_quant_support=body.kv_cache_quant_support,
        kv_cache_quant_k_support=body.kv_cache_quant_k_support,
        kv_cache_quant_v_support=body.kv_cache_quant_v_support,
        kv_cache_quant_boundary_layer_protect=body.kv_cache_quant_boundary_layer_protect,
        free_vram_mb=body.free_vram_mb,
        used_vram_mb=body.used_vram_mb,
        vram_sampled_age_ms=body.vram_sampled_age_ms,
        gpu_devices=body.gpu_devices,
        gpu_devices_age_ms=body.gpu_devices_age_ms,
        # LXC storage counters (forwarded from worker heartbeat)
        storage_cap_bytes=body.storage_cap_bytes,
        storage_used_bytes=body.storage_used_bytes,
        bytes_deduped_total=body.bytes_deduped_total,
        # Registration-drift refresh (taOS #1538)
        host_lan_ip=body.host_lan_ip,
        url=body.url,
        hardware=body.hardware,
        status=body.status,
        drain_reason=body.drain_reason,
        generation=body.generation,
    )
    if not ok:
        return JSONResponse({"error": "Worker not registered"}, status_code=404)
    cluster = request.app.state.cluster_manager

    # Merge worker-hosted service records (no paths/tokens). Missing services
    # are marked offline after 3 missed heartbeats; worker offline marks all.
    svc_store = getattr(request.app.state, "cluster_service_store", None)
    if svc_store is not None:
        from tinyagentos.cluster.service_registry import merge_worker_services, mark_worker_offline
        if body.status == "offline":
            await mark_worker_offline(svc_store, worker=body.name)
        elif body.services is not None:
            await merge_worker_services(svc_store, worker=body.name, services=body.services)
        if body.status == "offline" or body.services is not None:
            from tinyagentos.gpu_broker.service import reconcile_worker_service_adapters
            try:
                records = await svc_store.list()
                reconcile_worker_service_adapters(request.app, records)
            except Exception:
                logger.exception("cluster service reconcile failed for %s", body.name)

    # Include drain status in the response so the worker's self-update
    # orchestrator can detect when in-flight leases are all released and
    # proceed with the update without waiting the full timeout (taOS #890 C3).
    worker_obj = cluster.get_worker(body.name)
    drain_complete = False
    if worker_obj is not None and worker_obj.status == "draining":
        # get_leases() filters expired leases the monitor loop has not swept
        # yet: they would hold the worker for the full drain timeout.
        active = [
            lease.lease_id for lease in cluster.get_leases()
            if (parsed := cluster._parse_resource_id(lease.resource_id))
            and parsed[0] == body.name
        ]
        drain_complete = len(active) == 0

    # HMAC-verified identity: the guard above rejects a heartbeat whose body
    # name does not match the signed worker name, so a worker can only ever
    # read its own queue entry.
    return {
        "status": "ok",
        "generation": cluster.generation,
        "drain_complete": drain_complete,
        # Queued manual benchmark run, if any. The worker agent is a poller,
        # so the heartbeat response is the only channel the controller has to
        # hand a "re-run the benchmark" click to a worker: the worker starts
        # the suite and posts results back, which clears the queue entry.
        "benchmark_request": await _pending_benchmark_request(request, body.name),
    }


async def _pending_benchmark_request(request: Request, name: str) -> dict | None:
    """The queued benchmark run for a worker, or None.

    Never raises: a heartbeat must not fail because the benchmark store is
    uninitialised (tests, early boot) or briefly unavailable -- worst case
    the worker keeps serving and picks the request up next time.
    """
    store = getattr(request.app.state, "benchmark_store", None)
    if store is None:
        return None
    try:
        return await store.get_pending_request(name)
    except Exception:  # noqa: BLE001 -- see docstring
        logger.exception("heartbeat: pending benchmark lookup failed for %s", name)
        return None


@router.delete("/api/cluster/workers/{name}")
async def unregister_worker(request: Request, name: str):
    # Admin check — only admin session, no local token
    ok, _ = _require_admin(request)
    if not ok:
        return JSONResponse({"detail": "forbidden"}, status_code=403)
    # Revoke the pairing key BEFORE deleting the worker row. If the store is
    # unavailable or revoke raises, refuse with 503 so the row is never deleted
    # while its key survives. Never skip revoke even if the worker row is absent.
    pairing = getattr(request.app.state, "cluster_pairing", None)
    if pairing is None:
        return JSONResponse({
            "error": "pairing store unavailable",
            "code": "STORE_UNAVAILABLE",
        }, status_code=503)

    try:
        await pairing.revoke(name)
    except Exception:
        return JSONResponse({
            "error": "pairing store unavailable",
            "code": "STORE_UNAVAILABLE",
        }, status_code=503)

    cluster = request.app.state.cluster_manager
    removed = await cluster.unregister_worker(name)
    if not removed:
        return JSONResponse({"error": "Worker not found"}, status_code=404)

    # Unpin every agent that was deployed against this worker. Clearing only
    # `remote` would leave a phantom local agent (restart_orchestrator treats
    # `host and not remote` as local), so clear all placement fields together.
    config = request.app.state.config
    unpinned_agents: list[str] = []
    for agent in config.agents:
        if agent.get("remote") == name:
            unpinned_agents.append(agent["name"])
            agent.pop("remote", None)
            agent.pop("placement_source", None)
            agent["host"] = ""
            agent["status"] = "failed"
            agent["placement_error"] = f"worker '{name}' was unregistered"
    if unpinned_agents:
        from tinyagentos.config import save_config_locked

        await save_config_locked(config, config.config_path)

    _revoke_node_model_keys(request, name)
    return {"status": "removed", "name": name, "unpinned_agents": unpinned_agents}


def _revoke_node_model_keys(request: Request, name: str) -> None:
    """Cut the node's LLM gateway keys in the same step as the node itself.

    Raises on failure: a node revoke that answered 200 while its model keys
    stayed live would be a silent half-revocation.
    """
    from tinyagentos.llm_gateway.auth import revoke_for_node

    revoke_for_node(name, data_dir=request.app.state.data_dir)


async def _drop_worker_link(request: Request, name: str) -> None:
    """A revoked or blocked worker loses its live link at once, not at reconnect."""
    links = getattr(request.app.state, "worker_links", None)
    if links is not None:
        await links.drop(name)


@router.post("/api/cluster/workers/{name}/revoke")
async def revoke_node(request: Request, name: str):
    """Admin -- revoke a node's signing key.

    Invalidates the node's HMAC signing key so subsequent register/heartbeat
    requests are rejected. The node can re-pair (announce/confirm/claim) to
    obtain a fresh key; this is the node analogue of device revoke.
    """
    ok, err = _require_admin(request)
    if not ok:
        return err
    pairing = getattr(request.app.state, "cluster_pairing", None)
    if pairing is None:
        return JSONResponse({"error": "pairing store unavailable"}, status_code=503)
    # The node must exist in the pairing store (have been paired at least once).
    state = await pairing.pairing_state(name)
    if state is None:
        return JSONResponse({"error": f"Worker '{name}' not found"}, status_code=404)
    changed = await pairing.revoke(name)
    _revoke_node_model_keys(request, name)
    await _drop_worker_link(request, name)
    # Flag the in-memory worker as offline so the scheduler stops routing tasks
    # to it immediately (rather than waiting for the heartbeat timeout). The
    # worker itself stays in the registry so it remains visible in /api/cluster
    # /workers and can be unblocked/re-paired from the UI.
    cluster = request.app.state.cluster_manager
    worker = cluster.get_worker(name)
    if worker is not None and worker.status == "online":
        worker.status = "offline"
    return {"revoked": True, "changed": changed}


@router.post("/api/cluster/workers/{name}/block")
async def block_node(request: Request, name: str):
    """Admin -- block a node.

    Revokes the signing key (so the node can no longer authenticate) AND
    prevents re-pairing until an admin unblocks it. The node analogue of
    device block: a blocked node is refused at the pairing gate, not just
    at the auth gate.
    """
    ok, err = _require_admin(request)
    if not ok:
        return err
    pairing = getattr(request.app.state, "cluster_pairing", None)
    if pairing is None:
        return JSONResponse({"error": "pairing store unavailable"}, status_code=503)
    state = await pairing.pairing_state(name)
    if state is None:
        return JSONResponse({"error": f"Worker '{name}' not found"}, status_code=404)
    changed = await pairing.block(name)
    _revoke_node_model_keys(request, name)
    await _drop_worker_link(request, name)
    # Same as revoke: mark in-memory worker offline so no new tasks are routed,
    # but keep it registered so it shows in the UI and can be unblocked.
    cluster = request.app.state.cluster_manager
    worker = cluster.get_worker(name)
    if worker is not None and worker.status == "online":
        worker.status = "offline"
    return {"blocked": True, "changed": changed}


@router.post("/api/cluster/workers/{name}/unblock")
async def unblock_node(request: Request, name: str):
    """Admin -- unblock a node so it may re-pair.

    Clears the blocked flag. The old signing key stays dead (revoked), so
    the node must re-pair via the normal announce/confirm/claim flow to
    obtain a fresh key. The node analogue of device unblock.
    """
    ok, err = _require_admin(request)
    if not ok:
        return err
    pairing = getattr(request.app.state, "cluster_pairing", None)
    if pairing is None:
        return JSONResponse({"error": "pairing store unavailable"}, status_code=503)
    state = await pairing.pairing_state(name)
    if state is None:
        return JSONResponse({"error": f"Worker '{name}' not found"}, status_code=404)
    changed = await pairing.unblock(name)
    return {"unblocked": True, "changed": changed}


@router.get("/api/cluster/capabilities")
async def list_capabilities(request: Request):
    cluster = request.app.state.cluster_manager
    workers = cluster.get_workers()
    caps: dict[str, list[str]] = {}
    for w in workers:
        if w.status != "online":
            continue
        for cap in w.capabilities:
            caps.setdefault(cap, []).append(w.name)
    return caps


@router.get("/api/cluster/kv-quant-options")
async def kv_quant_options(request: Request):
    """Return supported KV cache quant options as separate K and V lists.

    The deploy wizard fetches this to decide whether to render the K / V
    dropdowns and the boundary-layer toggle. When both K and V contain only
    "fp16", the wizard shows nothing (no dead control). As soon as any
    online worker advertises a second type the relevant dropdown
    materialises automatically.

    Response shape:
        {
            "options": ["fp16", ...],          # legacy flat union for old clients
            "k": ["fp16", "q8_0", ...],        # valid -ctk values
            "v": ["fp16", "turbo3", ...],      # valid -ctv values
            "boundary_layer_protect": bool     # true if any worker supports it
        }

    Keeping the legacy "options" field for one release while any older
    desktop builds in the field upgrade.
    """
    cluster = request.app.state.cluster_manager
    legacy = cluster.kv_quant_union()
    detailed = cluster.kv_quant_union_detailed()
    return {
        "options": legacy,
        "k": detailed["k"],
        "v": detailed["v"],
        "boundary_layer_protect": detailed["boundary"],
    }


@router.get("/api/cluster/backends")
async def cluster_backends(request: Request):
    """Aggregate backend catalog across every online worker in the mesh.

    Unions each worker's latest-heartbeat BackendCatalog into a single
    cluster-wide view. This is the cluster sibling of /api/scheduler/backends
    (which shows only the local controller's backends). Used by:

    - Cluster page UI to show 'what the whole mesh can do right now'
    - Scheduler Phase 2 cluster-aware dispatch to pick remote resources
    - Model Browser's 'available on cluster' filter
    """
    cluster = request.app.state.cluster_manager
    return cluster.aggregate_catalog()


@router.post("/api/cluster/route", dependencies=_ADMIN)
async def route_task(request: Request, body: RouteRequest):
    task_router = request.app.state.task_router
    data, worker_name = await task_router.route_request(
        capability=body.capability,
        method=body.method,
        path=body.path,
        body=body.body,
        timeout=body.timeout,
        affinity_key=body.affinity_key,
    )
    if data is None:
        return JSONResponse(
            {"error": f"No available worker for capability '{body.capability}'"},
            status_code=503,
        )
    return {"data": data, "worker": worker_name}


@router.get("/api/cluster/optimise")
async def optimise_cluster(request: Request):
    cluster = request.app.state.cluster_manager
    optimiser = ClusterOptimiser(cluster)
    return optimiser.analyse()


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
    targets: list[dict] = [
        {
            "name": "local",
            "label": "This controller",
            "type": "local",
            "tier_id": getattr(hp, "profile_id", "") if hp else "",
            "targets": hardware_to_targets(local_hw),
            "friendly_name": "Controller",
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
    return targets


@router.post("/api/cluster/move", dependencies=_ADMIN)
async def move_model(request: Request, body: MoveRequest):
    cluster = request.app.state.cluster_manager
    to_worker = cluster.get_worker(body.to_worker)
    if not to_worker:
        return JSONResponse({"error": f"Worker '{body.to_worker}' not found"}, status_code=404)
    if to_worker.status != "online":
        return JSONResponse({"error": f"Worker '{body.to_worker}' is not online"}, status_code=400)

    # If from_worker specified, remove the item from it
    if body.from_worker:
        from_w = cluster.get_worker(body.from_worker)
        if from_w and body.item in from_w.models:
            from_w.models.remove(body.item)
        if from_w and body.item in from_w.capabilities:
            from_w.capabilities.remove(body.item)

    # Add to target worker's models if not already there
    if body.item not in to_worker.models:
        to_worker.models.append(body.item)

    return {"status": "moved", "item": body.item, "to": body.to_worker}


class IncusEnrollRequest(BaseModel):
    incus_url: str
    token: str


@router.post("/api/cluster/workers/{name}/incus-enroll")
async def incus_enroll(request: Request, name: str, body: IncusEnrollRequest):
    """Wire a registered worker's incus daemon into the controller's remote list.

    The worker installer calls this after completing ``POST /api/cluster/workers``.
    It adds the worker's incus HTTPS endpoint as a named remote on the controller
    so LXC services can be deployed to it without any manual incus configuration.

    Returns ``{"ok": true}`` on success or ``{"ok": false, "error": "..."}`` on
    failure. 404 when the worker is not yet registered.

    HMAC-gated like register/heartbeat: the worker signs the request with its
    pairing key (see tinyagentos.worker.enroll), so an unauthenticated caller
    cannot enrol an arbitrary incus remote.
    """
    # HMAC gate — only the paired worker may enrol its own incus daemon.
    try:
        await require_worker_hmac(request)
    except _HMACError as exc:
        return exc.response
    if getattr(request.state, "hmac_worker_name", None) != name:
        return JSONResponse(
            {"error": "Worker name in header does not match path"},
            status_code=403,
        )

    from urllib.parse import urlparse

    import tinyagentos.containers as containers

    cluster = request.app.state.cluster_manager
    worker = cluster.get_worker(name)
    if not worker:
        return JSONResponse({"error": f"Worker '{name}' not registered"}, status_code=404)

    # Validate that incus_url's hostname matches the worker's registered address
    # to prevent a confused/malicious worker from enrolling an arbitrary remote.
    try:
        incus_host = urlparse(body.incus_url).hostname or ""
        worker_host = urlparse(worker.url).hostname or ""
        if incus_host != worker_host:
            return JSONResponse(
                {
                    "error": (
                        f"incus_url host {incus_host!r} does not match "
                        f"registered worker address {worker_host!r}"
                    )
                },
                status_code=400,
            )
    except Exception as exc:
        return JSONResponse({"error": f"invalid incus_url: {exc}"}, status_code=400)

    try:
        result = await containers.remote_add(name, body.incus_url, token=body.token)
    except Exception as exc:
        return JSONResponse({"ok": False, "error": str(exc)}, status_code=500)

    if result["success"]:
        # Verify the worker LXC was launched with security.privileged=true and
        # security.nesting=true. If either is missing, mark the worker as
        # degraded so the cluster UI surfaces the warning. Don't fail the enroll
        # itself — registration is already complete.
        try:
            info_proc = await asyncio.to_thread(
                subprocess.run,
                ["incus", "info", "taos-worker", "--remote", name],
                capture_output=True,
                text=True,
                timeout=10,
            )
            if info_proc.returncode == 0:
                privileged = "security.privileged: \"true\"" in info_proc.stdout
                nesting = "security.nesting: \"true\"" in info_proc.stdout
                if not (privileged and nesting):
                    worker.degraded = True
                    missing = []
                    if not privileged:
                        missing.append("security.privileged=true")
                    if not nesting:
                        missing.append("security.nesting=true")
                    worker.degraded_reason = (
                        f"worker LXC missing {', '.join(missing)}; "
                        "nested incus operations may fail"
                    )
                    logger.warning("worker %s degraded: %s", name, worker.degraded_reason)
            # If incus info fails (returncode != 0), don't flag — could just be that
            # the worker is at incus-only state without the LXC yet (during initial
            # enrollment). Worth a debug log only.
        except Exception as exc:
            logger.warning("could not verify worker LXC privilege for %s: %s", name, exc)
        return {"ok": True}
    return JSONResponse({"ok": False, "error": result["output"]}, status_code=500)


@router.get("/api/cluster/workers/{name}/instances", dependencies=_ADMIN)
async def worker_instances(request: Request, name: str):
    """Read-only list of the incus instances on an enrolled worker (404/409)."""
    from tinyagentos.containers.remote_instances import list_worker_instances
    result = await list_worker_instances(
        request.app.state.cluster_manager, request.app.state.config, name)
    status = result.pop("status")
    return JSONResponse(result, status_code=status)


class DeployRequest(BaseModel):
    command: str


class WorkerRemoteRequest(BaseModel):
    command: str
    timeout: int = 30


DEPLOY_COMMANDS = {
    "install-ollama",
    "install-exo",
    "install-llama-cpp",
    "install-llama-cpp --cuda",
    "install-vllm",
    "install-rknpu",
    "update-worker",
    "status",
}

REMOTE_EXEC_ALLOWLIST = [
    "systemctl status",
    "systemctl restart",
    "journalctl -u",
    "df -h",
    "free -h",
    "nvidia-smi",
    "cat /proc/meminfo",
    "uname -a",
    "uptime",
    "ip addr",
    "pip list",
    "pip install",
    "apt-get update",
    "apt-get install",
    "dnf install",
]


# Per-worker deploy locks -- prevents concurrent install/restart on the
# same worker (CodeRabbit finding on PR #1910).
import collections

_worker_deploy_locks: dict[str, asyncio.Lock] = collections.defaultdict(asyncio.Lock)


@router.post("/api/cluster/workers/{name}/deploy", dependencies=_ADMIN)
async def deploy_backend(request: Request, name: str, body: DeployRequest):
    """Trigger a backend install on a remote worker.

    The controller proxies this to the worker's deploy endpoint. The
    worker runs taos-deploy-helper.sh via passwordless sudo. Only
    commands in the fixed allowlist are accepted.

    Operator action: gated by the operator session in AuthMiddleware (this
    route is not session-exempt).  A worker holds no session cookie, so it is
    already refused at the middleware; there is no HMAC gate here because the
    only legitimate caller is the session-authenticated operator.

    Per-worker asyncio.Lock prevents concurrent install/restart calls on
    the same worker from double-installing.
    """
    cluster = request.app.state.cluster_manager
    worker = cluster.get_worker(name)
    if not worker:
        return JSONResponse({"error": f"Worker '{name}' not found"}, status_code=404)
    if worker.status != "online":
        return JSONResponse({"error": f"Worker '{name}' is not online"}, status_code=400)
    if body.command not in DEPLOY_COMMANDS:
        return JSONResponse(
            {"error": f"Unknown command: {body.command}", "allowed": sorted(DEPLOY_COMMANDS)},
            status_code=400,
        )

    # Serialise deploys per worker -- concurrent calls can double-install.
    lock = _worker_deploy_locks[name]
    async with lock:
        import httpx
        try:
            async with httpx.AsyncClient(timeout=620) as client:
                resp = await client.post(
                    f"{worker.url}/api/worker/deploy",
                    json={"command": body.command},
                )
                return resp.json()
        except Exception as exc:
            return JSONResponse({"error": str(exc)}, status_code=502)


@router.post("/api/cluster/workers/{name}/remote", dependencies=_ADMIN)
async def worker_remote_command(request: Request, name: str, body: WorkerRemoteRequest):
    """Run an allowlisted command on a remote worker for debugging.

    Used by the taOS agent/expert agent and the admin UI to
    diagnose worker issues without SSH access. Commands must match
    a prefix in the allowlist. The worker-side endpoint uses
    create_subprocess_exec (no shell) with the command split into
    argv to prevent injection.
    """
    cluster = request.app.state.cluster_manager
    worker = cluster.get_worker(name)
    if not worker:
        return JSONResponse({"error": f"Worker '{name}' not found"}, status_code=404)
    if worker.status != "online":
        return JSONResponse({"error": f"Worker '{name}' is not online"}, status_code=400)

    if not any(body.command.startswith(prefix) for prefix in REMOTE_EXEC_ALLOWLIST):
        return JSONResponse(
            {"error": "Command not in allowlist", "allowed_prefixes": REMOTE_EXEC_ALLOWLIST},
            status_code=403,
        )

    import httpx
    try:
        async with httpx.AsyncClient(timeout=body.timeout + 5) as client:
            resp = await client.post(
                f"{worker.url}/api/worker/remote",
                json={"command": body.command, "timeout": body.timeout},
            )
            return resp.json()
    except Exception as exc:
        return JSONResponse({"error": str(exc)}, status_code=502)


@router.post("/api/cluster/promote-archived", dependencies=_ADMIN)
async def promote_archived_models(request: Request):
    """Manual trigger: scan all online workers and promote any archived
    models that are now compatible with cluster hardware.

    Called by the user from the Cluster page or admin CLI. Safe to call
    repeatedly — already-promoted models are skipped.
    """
    cluster = request.app.state.cluster_manager
    notifications = getattr(request.app.state, "notifications", None)

    workers = cluster.get_workers()
    online = [w for w in workers if w.status == "online"]

    from tinyagentos.cluster.model_archive import (
        find_promotable,
        promote_model,
    )

    promoted_by_worker: dict[str, list[str]] = {}
    total = 0

    for w in online:
        promotable = find_promotable(
            worker_hardware=w.hardware,
            worker_name=w.name,
        )
        for model in promotable:
            model_id = model.get("model_id", "?")
            if promote_model(model):
                promoted_by_worker.setdefault(w.name, []).append(model_id)
                total += 1
                if notifications:
                    try:
                        await notifications.emit_event(
                            "model.promoted",
                            f"Archived model '{model_id}' promoted",
                            f"Worker '{w.name}' can now run '{model_id}'. "
                            f"Moved from archive to active models.",
                            level="info",
                        )
                    except Exception:
                        logger.exception(
                            "notification emit failed for model promotion %s",
                            model_id,
                        )

    return {
        "promoted": total,
        "by_worker": promoted_by_worker,
        "workers_scanned": len(online),
    }


# ── GPU lease coordination (taOS #893) ───────────────────────────────────


# Lease TTLs are short-lived reservations; cap at a day so a bad caller
# can't pin a GPU indefinitely, and require a positive value so a zero/negative
# TTL can't mint a lease that is already expired (and thus grants no exclusion).
_LEASE_TTL_MAX = 86_400


class LeaseClaimRequest(BaseModel):
    resource_id: str
    ttl_seconds: float = Field(default=30, gt=0, le=_LEASE_TTL_MAX)
    caller: str = ""
    required_vram_mb: int = Field(default=0, ge=0)


class LeaseReleaseRequest(BaseModel):
    lease_id: str
    epoch: str | None = None


class LeaseRenewRequest(BaseModel):
    lease_id: str
    ttl_seconds: float = Field(default=30, gt=0, le=_LEASE_TTL_MAX)
    epoch: str | None = None


_PRINCIPAL_UNSET = object()


async def _identify_principal(request: Request) -> str | None:
    """Return which principal authenticated the request.

    Returns one of: "admin", "local", "worker", or None if not authenticated.
    Used by report_task to bind worker HMAC callers to their identity.

    The result is cached on ``request.state`` so the worker HMAC (and its
    timestamp skew check) is verified only once per request even when both
    ``_require_lease_access`` and ``report_task`` consult this helper.
    """
    cached = getattr(request.state, "_taos_principal", _PRINCIPAL_UNSET)
    if cached is not _PRINCIPAL_UNSET:
        return cached

    result: str | None = None
    ok, _ = _require_admin(request)
    if ok:
        result = "admin"
    else:
        auth_header = request.headers.get("authorization", "")
        if auth_header.lower().startswith("bearer "):
            presented = auth_header[7:].strip()
            if presented and request.app.state.auth.validate_local_token(presented):
                # Only the HOST local token is a trusted principal. A per-agent
                # token is excluded: it would otherwise list, claim and release
                # other agents' leases and report tasks.
                if not request.app.state.auth.get_local_token_agent(presented):
                    result = "local"
        if result is None:
            try:
                await require_worker_hmac(request)
                result = "worker"
            except _HMACError:
                result = None
    request.state._taos_principal = result
    return result


async def _require_lease_access(request: Request) -> JSONResponse | None:
    """Gate the lease coordination endpoints.

    Leases are a controller-internal coordination surface (claimed by
    controller-side dispatchers, A2A agents, or paired workers), so restrict
    them to trusted principals: an admin session, a valid local token
    (same-host trust), or a signed worker HMAC. Returns an error response to
    return to the client if denied, or ``None`` when access is allowed.

    Without this gate the endpoints are reachable unauthenticated, so any LAN
    process could list every lease id and release them, re-enabling the
    concurrent-GPU-load the lease system exists to prevent.
    """
    principal = await _identify_principal(request)
    if principal is not None:
        return None
    return JSONResponse({"error": "forbidden"}, status_code=403)


@router.post("/api/cluster/leases/claim")
async def claim_lease(request: Request, body: LeaseClaimRequest):
    """Claim a GPU lease on a cluster resource.

    Returns 200 with lease details on success, 409 if the resource is
    already leased or the worker has insufficient free VRAM.
    """
    denied = await _require_lease_access(request)
    if denied is not None:
        return denied
    
    principal = await _identify_principal(request)
    if principal is None:
        return JSONResponse({"error": "unidentified caller"}, status_code=403)
    
    # For worker HMAC callers, the lease owner must be the authenticated worker name
    if principal == "worker":
        authenticated_worker = getattr(request.state, "hmac_worker_name", None)
        if authenticated_worker is None:
            return JSONResponse({"error": "worker not authenticated"}, status_code=403)
        
        # The lease owner is the authenticated worker, not body.caller
        # If body.caller differs from authenticated worker, reject with 403
        if body.caller != authenticated_worker:
            return JSONResponse({"error": "caller does not match authenticated worker"}, status_code=403)
        
        caller = authenticated_worker
    else:
        # For admin and local token principals, use body.caller as before
        caller = body.caller
    
    cluster = request.app.state.cluster_manager
    lease = await cluster.claim_lease(
        resource_id=body.resource_id,
        caller=caller,
        ttl_seconds=body.ttl_seconds,
        required_vram_mb=body.required_vram_mb,
    )
    if lease is None:
        # Check why it failed: already leased or insufficient VRAM? A uuid names
        # one card, so name it; "any" is not re-picked here (outside the lease
        # lock it could name a card the claim never tried).
        any_card = body.resource_id.partition(":")[2].strip().casefold() == "any"
        resolved = body.resource_id if any_card else cluster.resolve_resource_id(body.resource_id)
        existing = cluster.find_existing_lease(resolved)
        if existing is not None:
            return JSONResponse({
                "error": "resource already leased",
                "lease_id": existing.lease_id,
                "caller": existing.caller,
                "expires_at": existing.expires_at,
            }, status_code=409)
        return JSONResponse({
            "error": f"{resolved} unavailable: check worker status and VRAM",
            "resource_id": resolved, "device": cluster.gpu_device(resolved),
        }, status_code=409)

    return {
        "status": "claimed",
        "lease_id": lease.lease_id,
        "resource_id": lease.resource_id,
        "epoch": lease.epoch,
        "expires_at": lease.expires_at,
        "ttl_seconds": int(body.ttl_seconds),
        "required_vram_mb": lease.required_vram_mb,
        "device": lease.device,  # the card admitted against (None: no per-card report)
    }


@router.post("/api/cluster/leases/release")
async def release_lease(request: Request, body: LeaseReleaseRequest):
    """Release a GPU lease by id.  Idempotent."""
    denied = await _require_lease_access(request)
    if denied is not None:
        return denied
    
    principal = await _identify_principal(request)
    if principal is None:
        return JSONResponse({"error": "unidentified caller"}, status_code=403)
    
    cluster = request.app.state.cluster_manager
    
    # Get the lease to check ownership
    lease = cluster._leases.get(body.lease_id)
    if lease is not None:
        # For worker HMAC callers, only allow release if lease owner matches authenticated worker
        if principal == "worker":
            authenticated_worker = getattr(request.state, "hmac_worker_name", None)
            if authenticated_worker is None:
                return JSONResponse({"error": "worker not authenticated"}, status_code=403)
            
            if lease.caller != authenticated_worker:
                return JSONResponse({"error": "lease owner does not match authenticated worker"}, status_code=403)
        # For admin and local token principals, allow release of any lease
    
    released, epoch = await cluster.release_lease_result(body.lease_id, epoch=body.epoch)
    if not released:
        return JSONResponse({
            "error": "lease epoch mismatch",
            "lease_id": body.lease_id,
        }, status_code=409)
    return {
        "status": "released",
        "lease_id": body.lease_id,
        "epoch": epoch,
    }


@router.post("/api/cluster/leases/renew")
async def renew_lease(request: Request, body: LeaseRenewRequest):
    """Extend a lease's TTL.  Returns 409 if the lease is expired."""
    denied = await _require_lease_access(request)
    if denied is not None:
        return denied
    
    principal = await _identify_principal(request)
    if principal is None:
        return JSONResponse({"error": "unidentified caller"}, status_code=403)
    
    cluster = request.app.state.cluster_manager
    
    # Get the lease to check ownership
    lease = cluster._leases.get(body.lease_id)
    if lease is not None:
        # For worker HMAC callers, only allow renew if lease owner matches authenticated worker
        if principal == "worker":
            authenticated_worker = getattr(request.state, "hmac_worker_name", None)
            if authenticated_worker is None:
                return JSONResponse({"error": "worker not authenticated"}, status_code=403)
            
            if lease.caller != authenticated_worker:
                return JSONResponse({"error": "lease owner does not match authenticated worker"}, status_code=403)
        # For admin and local token principals, allow renew of any lease
    
    lease = await cluster.renew_lease(body.lease_id, ttl_seconds=body.ttl_seconds, epoch=body.epoch)
    if lease is None:
        return JSONResponse({
            "error": "lease not found or expired",
            "lease_id": body.lease_id,
        }, status_code=409)
    return {
        "status": "renewed",
        "lease_id": lease.lease_id,
        "epoch": lease.epoch,
        "expires_at": lease.expires_at,
    }


@router.get("/api/cluster/leases")
async def list_leases(request: Request):
    """Return active (non-expired) GPU leases."""
    denied = await _require_lease_access(request)
    if denied is not None:
        return denied
    
    principal = await _identify_principal(request)
    if principal is None:
        return JSONResponse({"error": "unidentified caller"}, status_code=403)
    
    cluster = request.app.state.cluster_manager
    
    # Get all leases and filter by owner for worker HMAC callers
    all_leases = cluster.get_leases()
    
    if principal == "worker":
        authenticated_worker = getattr(request.state, "hmac_worker_name", None)
        if authenticated_worker is None:
            return JSONResponse({"error": "worker not authenticated"}, status_code=403)
        
        # Only return leases owned by the authenticated worker
        leases = [lease for lease in all_leases if lease.caller == authenticated_worker]
    else:
        # For admin and local token principals, return all leases as before
        leases = all_leases
    return {
        "leases": [
            {
                "lease_id": lease.lease_id,
                "resource_id": lease.resource_id,
                "caller": lease.caller,
                "expires_at": lease.expires_at,
                "required_vram_mb": lease.required_vram_mb,
            }
            for lease in leases
        ],
        "count": len(leases),
    }


# ── taOS #3233: external task report / load-feedback ──────────────────────

_TASK_REPORT_SLUG = "taos-cluster-tasks"


class TaskReportRequest(BaseModel):
    """Job outcome reported by an external scheduler.

    External GPU schedulers report job outcomes here to the trace store.
    Rows are written under slug taos-cluster-tasks and readable via GET /api/trace.
    """

    worker: str = Field(..., min_length=1, max_length=128)
    resource_id: str = Field(..., min_length=1, max_length=128)
    lease_id: str | None = Field(default=None, max_length=128)
    caller: str = Field(default="", max_length=256)
    model: str = Field(default="", max_length=256)
    duration_s: float = Field(..., ge=0, le=86_400 * 30, allow_inf_nan=False)
    status: str = Field(..., pattern="^(success|failure|cancelled)$")
    tokens: dict[str, StrictInt] | None = None

    @field_validator("worker", "resource_id")
    @classmethod
    def _strip_blank(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("must not be blank")
        return v

    @field_validator("tokens")
    @classmethod
    def _validate_tokens(cls, v: dict[str, StrictInt] | None) -> dict[str, StrictInt] | None:
        if v is None:
            return None
        if len(v) > 16:
            raise ValueError("tokens must have at most 16 keys")
        for k, val in v.items():
            if not isinstance(k, str) or not (1 <= len(k) <= 64):
                raise ValueError("each token key must be a string of length 1..64")
            if not (0 <= val <= 10**9):
                raise ValueError("each token value must be an integer 0..1_000_000_000")
        return v


@router.post("/api/cluster/tasks/report")
async def report_task(request: Request, body: TaskReportRequest):
    """Record an external scheduler's job outcome in the trace store.

    Authenticated like the lease endpoints (admin session, local token,
    or worker HMAC). Writes a ``task_report`` event under the
    ``taos-cluster-tasks`` slug.

    When the caller authenticated ONLY via worker HMAC, body.worker must
    match the x-taos-worker-name header; otherwise 403.
    """
    # Verify the caller identity once and reuse it for both the lease-access
    # gate and the worker HMAC identity binding below (avoids a second HMAC
    # verification / timestamp-skew check).
    principal = await _identify_principal(request)
    if principal is None:
        return JSONResponse({"error": "unidentified caller"}, status_code=403)
    # Identity binding for worker HMAC callers: must match body.worker
    if principal == "worker":
        hmac_worker = getattr(request.state, "hmac_worker_name", None)
        if hmac_worker != body.worker:
            return JSONResponse(
                {"error": "worker mismatch"}, status_code=403
            )

    registry = getattr(request.app.state, "trace_registry", None)
    if registry is None:
        return JSONResponse(
            {"error": "trace registry not configured"}, status_code=503
        )
    store = await registry.get(_TASK_REPORT_SLUG)
    payload: dict = {
        "worker": body.worker,
        "resource_id": body.resource_id,
        "caller": body.caller,
        "status": body.status,
    }
    if body.lease_id:
        # Store lease_id hash as lease_ref (first 16 hex chars of sha256)
        lease_ref = hashlib.sha256(body.lease_id.encode()).hexdigest()[:16]
        payload["lease_ref"] = lease_ref
    elif body.lease_id is not None:
        # lease_id is explicitly set to None (distinct from not provided)
        # Don't store lease_ref in this case
        pass
    if body.tokens is not None:
        payload["tokens"] = body.tokens
    try:
        env = await store.record(
            "task_report",
            model=body.model or None,
            duration_ms=int(body.duration_s * 1000),
            error=None if body.status == "success" else body.status,
            payload=payload,
            strict=True,
        )
    except ValueError as e:
        return JSONResponse({"error": str(e)}, status_code=400)
    except TraceWriteError:
        return JSONResponse({"error": "trace write failed"}, status_code=503)
    return {
        "status": "recorded",
        "id": env["id"],
        "worker": body.worker,
        "resource_id": body.resource_id,
    }


# ── taOS #890: worker auto-update with graceful drain ────────────────────


class DrainRequest(BaseModel):
    graceful: bool = True


@router.post("/api/cluster/workers/{name}/drain")
async def drain_worker(request: Request, name: str, body: DrainRequest = DrainRequest()):
    """Begin draining a worker — gracefully detach without dropping tasks.

    When ``graceful=true`` (the default), the worker enters "draining" status:
    no new tasks are routed to it, but existing leases run to completion.
    The monitor loop auto-completes the drain when all leases are released.

    When ``graceful=false``, all leases are force-released and the worker
    is marked offline immediately.
    """
    ok, err = _require_admin(request)
    if not ok:
        return err
    cluster = request.app.state.cluster_manager
    result = await cluster.drain_worker(name, graceful=body.graceful)
    if "error" in result:
        return JSONResponse(result, status_code=404)
    return result


@router.post("/api/cluster/workers/{name}/cancel-drain")
async def cancel_drain(request: Request, name: str):
    """Cancel an in-progress drain and return the worker to online status."""
    ok, err = _require_admin(request)
    if not ok:
        return err
    cluster = request.app.state.cluster_manager
    result = await cluster.cancel_drain(name)
    if "error" in result:
        return JSONResponse(result, status_code=404)
    return result


async def _do_single_worker_update(cluster, worker) -> dict:
    """Run one worker through the drain→deploy update sequence.

    Shared helper called by both the single-worker ``update_worker`` route
    and the rolling ``update_all_workers`` route (taOS #1876).

    Returns a dict with at least ``"success": bool``, ``"worker"``, and
    ``"drain_cancelled": bool`` (whether ``cancel_drain`` was actually called).
    On success: ``{"success": True, "worker": ..., "status": "updating", ...}``.
    On failure: ``{"success": False, "worker": ..., "error": "..."}``.
    Never raises -- all exceptions are caught and converted into error dicts.

    Per-worker asyncio.Lock prevents concurrent update calls on the same
    worker from double-draining or double-deploying (CodeRabbit, PR #1910).
    """
    name = worker.name

    # Serialise updates per worker -- concurrent calls can double-drain/deploy.
    lock = _worker_deploy_locks[name]
    async with lock:
        return await _do_single_worker_update_locked(cluster, worker)


async def _do_single_worker_update_locked(cluster, worker) -> dict:
    """Inner implementation of _do_single_worker_update (lock held)."""
    name = worker.name

    # Step 1: Begin draining (with exception isolation -- drain_worker
    # may raise from notification or background-task failures).
    try:
        drain_result = await cluster.drain_worker(name, graceful=True)
    except Exception as exc:
        logger.exception("drain_worker('%s') raised during update", name)
        return {
            "success": False,
            "worker": name,
            "error": f"Worker drain failed: {exc}",
            "drain_cancelled": False,
        }
    if "error" in drain_result:
        return {
            "success": False,
            "worker": name,
            "error": drain_result["error"],
            "drain_cancelled": False,
        }

    # Step 2: Trigger the update-worker deploy command on the worker
    import httpx
    deploy_result = None
    try:
        async with httpx.AsyncClient(timeout=620) as htx_client:
            resp = await htx_client.post(
                f"{worker.url}/api/worker/deploy",
                json={"command": "update-worker"},
            )
            resp.raise_for_status()
            deploy_result = resp.json()
    except (httpx.RemoteProtocolError, httpx.ReadError, httpx.ReadTimeout):
        # The deploy request blocks until update-worker restarts the worker
        # service, which drops the connection mid-response. This is the
        # EXPECTED happy path: the update was accepted and is running. Keep
        # the worker draining; the monitor loop auto-completes the drain once
        # the restarted worker re-registers and heartbeats.
        return {
            "success": True,
            "worker": name,
            "status": "updating",
            "previous_status": drain_result["previous_status"],
            "drain": drain_result,
            "deploy": None,
            "drain_cancelled": False,
            "message": (
                "Worker accepted the update and is restarting. The connection "
                "dropped as expected during the restart; the monitor loop will "
                "auto-complete the drain once it re-registers and heartbeats."
            ),
        }
    except httpx.ConnectError as exc:
        # Connection refused / DNS failure: the worker is unreachable and the
        # update was never delivered. Cancel the drain so it keeps serving.
        drain_cancelled = False
        try:
            await cluster.cancel_drain(name)
            drain_cancelled = True
        except Exception:
            logger.exception("cancel_drain('%s') raised after ConnectError", name)
        return {
            "success": False,
            "worker": name,
            "error": f"Worker unreachable for update: {exc}",
            "drain_cancelled": drain_cancelled,
        }
    except Exception as exc:
        # Non-2xx worker response (raise_for_status) or any other unexpected
        # error: real failure, cancel drain so worker can still serve traffic.
        drain_cancelled = False
        try:
            await cluster.cancel_drain(name)
            drain_cancelled = True
        except Exception:
            logger.exception("cancel_drain('%s') raised after deploy failure", name)
        return {
            "success": False,
            "worker": name,
            "error": f"Worker update deploy failed: {exc}",
            "drain_cancelled": drain_cancelled,
        }

    return {
        "success": True,
        "worker": name,
        "status": "updating",
        "previous_status": drain_result["previous_status"],
        "drain": drain_result,
        "deploy": deploy_result,
        "drain_cancelled": False,
        "message": (
            "Worker is draining and updating. It will restart and re-register. "
            "The controller monitor loop will auto-complete the drain once "
            "all leases are released and the new worker process heartbeats."
        ),
    }


@router.post("/api/cluster/workers/{name}/update")
async def update_worker(request: Request, name: str):
    """Trigger a full auto-update sequence on a worker.

    Orchestrates the graceful update sequence:
    1. Pause incoming tasks — worker enters "draining" status.
    2. Inflight leases run to completion (drain).
    3. Send ``update-worker`` deploy command to the worker.
    4. Worker restarts, re-registers, returns to "online".
    5. Routing resumes automatically once the worker is back online.
    """
    ok, err = _require_admin(request)
    if not ok:
        return err
    cluster = request.app.state.cluster_manager
    worker = cluster.get_worker(name)
    if not worker:
        return JSONResponse({"error": f"Worker '{name}' not found"}, status_code=404)
    if worker.status not in ("online", "draining"):
        return JSONResponse(
            {"error": f"Worker '{name}' is not online (status={worker.status})"},
            status_code=400,
        )

    result = await _do_single_worker_update(cluster, worker)
    if not result["success"]:
        return JSONResponse(
            {**result, "drain_cancelled": result.get("drain_cancelled", False)},
            status_code=502,
        )
    return result


@router.post("/api/cluster/workers/update-all")
async def update_all_workers(request: Request):
    """Rolling update of the entire worker fleet -- one at a time (taOS #1876).

    Updates every online worker sequentially, draining and updating at most
    one worker at any moment so the fleet never fully drains. Skips the
    ``local`` worker (the controller itself) and any worker that is not
    ``online``. Workers already ``draining`` are not counted as skipped -- they
    are likely mid-update from a prior action.

    If one worker's update fails, the roll continues to the remaining workers.
    After a successful update, the route waits (with a timeout) for the worker
    to re-register as ``online`` before proceeding to the next target.

    Returns 202 with a ``job_id`` immediately; the actual roll runs as a
    tracked background task. Poll ``GET /api/cluster/workers/update-all/<job_id>``
    for progress and final results.
    """
    ok, err = _require_admin(request)
    if not ok:
        return err
    cluster = request.app.state.cluster_manager

    workers = cluster.get_workers()
    targets = [w for w in workers if w.status == "online" and w.name != "local"]
    skipped: list[str] = [
        w.name for w in workers
        if w.name == "local" or w.status not in ("online", "draining")
    ]
    if not targets:
        return JSONResponse({
            "updated": [],
            "failed": [],
            "skipped": skipped,
            "total_targets": 0,
            "message": "No online remote workers to update",
        }, status_code=202)

    job_id = uuid.uuid4().hex
    _update_jobs[job_id] = {
        "job_id": job_id,
        "status": "running",
        "updated": [],
        "failed": [],
        "skipped": skipped,
        "total_targets": len(targets),
        "created_at": time.time(),
        "completed_at": None,
    }

    async def _run() -> None:
        try:
            await _run_update_all_job(cluster, targets, job_id)
        except Exception:
            logger.exception("update-all job %s crashed", job_id)
            job = _update_jobs.get(job_id)
            if job is not None:
                job["status"] = "failed"
                job["completed_at"] = time.time()

    bg = getattr(request.app.state, "_background_tasks", None)
    _create_supervised_task(_run(), bg)

    return JSONResponse({"job_id": job_id, "status": "running"}, status_code=202)


async def _run_update_all_job(cluster, targets, job_id: str) -> None:
    """Execute the rolling update and record results in ``_update_jobs``."""
    job = _update_jobs[job_id]
    updated: list[str] = []
    failed: list[dict] = []

    RE_REGISTER_TIMEOUT = 300
    RE_REGISTER_POLL = 5

    for worker in targets:
        try:
            result = await _do_single_worker_update(cluster, worker)
        except Exception as exc:
            logger.exception(
                "update-all: unexpected exception for worker '%s' (continuing roll)",
                worker.name,
            )
            failed.append({"name": worker.name, "error": f"Unexpected error: {type(exc).__name__}: {exc}"})
            continue

        if result["success"]:
            updated.append(worker.name)
            waited = 0
            while waited < RE_REGISTER_TIMEOUT:
                await asyncio.sleep(RE_REGISTER_POLL)
                waited += RE_REGISTER_POLL
                w = cluster.get_worker(worker.name)
                if w is not None and w.status == "online":
                    logger.info(
                        "update-all: worker '%s' re-registered online after %ds",
                        worker.name, waited,
                    )
                    break
            else:
                logger.warning(
                    "update-all: worker '%s' did not re-register within %ds timeout; "
                    "continuing roll",
                    worker.name, RE_REGISTER_TIMEOUT,
                )
        else:
            failed.append({"name": worker.name, "error": result.get("error", "unknown")})
            logger.warning(
                "update-all: worker '%s' update failed (continuing roll): %s",
                worker.name, result.get("error", "unknown"),
            )

    job["updated"] = updated
    job["failed"] = failed
    job["status"] = "completed"
    job["completed_at"] = time.time()


@router.get("/api/cluster/workers/update-all/{job_id}")
async def get_update_all_job_status(request: Request, job_id: str):
    """Poll the status of a fleet update started by POST /api/cluster/workers/update-all."""
    job = _update_jobs.get(job_id)
    if job is None:
        return JSONResponse({"error": f"Job '{job_id}' not found"}, status_code=404)
    return job


# ── Worker self-update outcome reporting (taOS #890 C3) ──────────────────


class UpdateOutcomeBody(BaseModel):
    """Payload for the worker to report its update outcome."""
    name: str
    outcome: str  # "success" | "rollback"
    from_version: str = ""
    to_version: str = ""
    failure_reason: str = ""
    rollback_to: str = ""


@router.post("/api/cluster/workers/{name}/update-outcome")
async def report_update_outcome(request: Request, name: str, body: UpdateOutcomeBody):
    """Record the outcome of a worker self-update.

    Called by the worker after restart + health-check, or on rollback.

    HMAC-signed: the worker's signing key validates that the outcome
    came from the actual worker, not a spoofed request.
    """
    try:
        await require_worker_hmac(request)
    except _HMACError as exc:
        return exc.response

    # Verify the HMAC-authenticated worker matches the body name.
    # Without this, worker A could spoof an outcome report for
    # worker B (the HMAC only proves the caller IS a paired worker,
    # not WHICH worker).
    if getattr(request.state, "hmac_worker_name", None) != name:
        return JSONResponse(
            {"error": "Worker name in header does not match path"},
            status_code=403,
        )

    cluster = request.app.state.cluster_manager
    worker = cluster.get_worker(name)
    if not worker:
        return JSONResponse({"error": f"Worker '{name}' not found"}, status_code=404)

    outcome = body.outcome
    logger.info(
        "worker '%s' reported update outcome: %s (from=%s to=%s)",
        name, outcome, body.from_version[:8], body.to_version[:8],
    )

    notifications = getattr(request.app.state, "notifications", None)

    if outcome == "success":
        # Worker is already back online via re-registration.
        # Nothing to do — the heartbeat loop handles it.
        logger.info("worker '%s' self-update SUCCESS", name)
        # Emit a success notification so the operator has an audit trail.
        if notifications:
            try:
                await notifications.emit_event(
                    "worker.update-success",
                    f"Worker '{name}' self-update succeeded",
                    (
                        f"Updated from {body.from_version[:8] or 'unknown'} "
                        f"to {body.to_version[:8] or 'unknown'}."
                    ),
                    level="info",
                )
            except Exception:
                logger.exception(
                    "notification emit failed for update success"
                )

    elif outcome == "rollback":
        # Worker rolled back after a failed health-check.
        logger.warning(
            "worker '%s' self-update ROLLBACK: %s (from %s to %s, rolled back to %s)",
            name,
            body.failure_reason or "unknown failure",
            body.from_version[:8],
            body.to_version[:8],
            body.rollback_to[:8] or "checkpoint",
        )
        if notifications:
            try:
                await notifications.emit_event(
                    "worker.update-rollback",
                    f"Worker '{name}' rolled back after failed update",
                    (
                        f"Update from {body.from_version[:8]} to {body.to_version[:8]} "
                        f"failed: {body.failure_reason or 'health check failed'}. "
                        f"Rolled back to {body.rollback_to[:8] or 'checkpoint'}."
                    ),
                    level="warning",
                )
            except Exception:
                logger.exception("notification emit failed for update rollback")

    else:
        return JSONResponse(
            {"error": f"unknown outcome: {outcome}"}, status_code=400
        )

    return {
        "worker": name,
        "outcome": outcome,
        "acknowledged": True,
    }
