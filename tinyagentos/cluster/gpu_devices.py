"""Per-card VRAM on the controller: heartbeat intake and lease admission.

tsk-3whzhd. A worker heartbeat carries one row per GPU (``gpu_devices``, built
by ``tinyagentos/cluster/gpu_device_probe.py``):

    {"id": "gpu-cuda-1", "uuid": "GPU-...", "vendor": "nvidia", "index": 1,
     "name": "...", "total_mb": 12288, "used_mb": 100, "free_mb": 12188,
     "measured": true}

``id`` is the lease resource name the card backs. A lease names a card by that
id, by its uuid, or as ``any``; this module resolves the name to the card and
admits the claim against THAT card's free memory.

Unknown stays unknown. A row with ``measured: false``, or a list whose sample
is older than :data:`DEVICE_SAMPLE_MAX_AGE_S`, reads as ``free_mb: None``: the
lease path then admits unverified (its long-standing rule for a worker that
cannot report VRAM), and never treats the card as 0 MiB free or reuses the
last value. A worker that never sent the list (older worker) keeps the single
``free_vram_mb`` figure, the behaviour before this change.
"""
from __future__ import annotations

import logging
import time

from pydantic import BaseModel, Field, ValidationError

from tinyagentos.cluster.worker_protocol import WORKER_HEARTBEAT_INTERVAL_S

# A per-card sample older than this reads as unknown.
DEVICE_SAMPLE_MAX_AGE_S = 3 * WORKER_HEARTBEAT_INTERVAL_S
MAX_GPU_DEVICES = 64
ANY_RESOURCE = "any"

logger = logging.getLogger(__name__)


class GpuDeviceReport(BaseModel):
    """One heartbeat row, validated at the route."""

    id: str = Field(pattern=r"^[a-z0-9][a-z0-9-]{0,63}$")
    uuid: str | None = Field(default=None, max_length=128)
    vendor: str = Field(default="", max_length=32)
    index: int = Field(default=0, ge=0, le=4096)
    name: str = Field(default="", max_length=128)
    total_mb: int | None = Field(default=None, ge=0)
    used_mb: int | None = Field(default=None, ge=0)
    free_mb: int | None = Field(default=None, ge=0)
    measured: bool = False


def clean_device_rows(rows) -> list[dict]:
    """The usable rows of a heartbeat's list, at most :data:`MAX_GPU_DEVICES`.

    A row that does not validate, or names a card another row already named
    (by id or uuid), is dropped: one card must never be reachable under two
    names. A measured row whose figures do not add up is kept unmeasured.
    """
    out: list[dict] = []
    names: set[str] = set()
    for raw in (rows if isinstance(rows, list) else [])[:MAX_GPU_DEVICES]:
        try:
            row = GpuDeviceReport.model_validate(raw).model_dump()
        except ValidationError:
            logger.warning("worker heartbeat: dropped an invalid gpu_devices row")
            continue
        keys = {row["id"]} | ({row["uuid"].casefold()} if row["uuid"] else set())
        if keys & names:
            logger.warning("worker heartbeat: dropped a duplicate gpu_devices row %s", row["id"])
            continue
        names |= keys
        total, used, free = row["total_mb"], row["used_mb"], row["free_mb"]
        if row["measured"] and (total is None or free is None or free > total
                                or (used is not None and used + free > total + 1)):
            row.update(measured=False, used_mb=None, free_mb=None)
        out.append(row)
    return out


def apply_vram_report(worker, free_vram_mb, used_vram_mb, vram_sampled_age_ms) -> None:
    """Store the legacy single VRAM figure from a heartbeat."""
    if free_vram_mb is not None:
        worker.free_vram_mb = int(free_vram_mb)
        # Use worker-sampled age when available to avoid over-admission during heartbeat transit.
        # Clamp to 0 to guard against direct callers or misbehaving workers sending a
        # negative age, which would otherwise set vram_sampled_at in the future and
        # cause claim_lease to omit every active lease from already_held.
        safe_age = max(0, vram_sampled_age_ms) if vram_sampled_age_ms is not None else None
        if safe_age is not None:
            worker.last_vram_report_at = time.time() - (safe_age / 1000.0)
            # Store the sample time itself (when the VRAM snapshot was taken)
            worker.vram_sampled_at = worker.last_vram_report_at
        else:
            worker.last_vram_report_at = time.time()
            worker.vram_sampled_at = None
    if used_vram_mb is not None:
        worker.used_vram_mb = int(used_vram_mb)


def apply_device_report(worker, devices: list[dict] | None, age_ms: int | None) -> None:
    """Store a heartbeat's per-card rows, dated on the controller's clock.

    A heartbeat with no usable rows (none sent, an empty list, or every row
    invalid) from a worker that reported cards before leaves the list in
    place undated, so every card reads as unknown at once, never as its last
    value. A worker that never sent rows keeps its single figure.
    """
    rows = clean_device_rows(devices) if devices else []
    if not rows:
        if getattr(worker, "gpu_devices", None):
            worker.gpu_devices_sampled_at = None
        return
    worker.gpu_devices = rows
    worker.gpu_devices_sampled_at = time.time() - max(0, age_ms or 0) / 1000.0


def device_views(worker, now: float | None = None,
                 max_age_s: float = DEVICE_SAMPLE_MAX_AGE_S) -> list[dict] | None:
    """The worker's cards as admission reads them, or None (never reported).

    Each view adds ``fresh`` and ``age_s``; ``free_mb``/``used_mb`` are None
    when the row was not measured or the sample is stale.
    """
    rows = getattr(worker, "gpu_devices", None)
    if not rows:
        return None
    now = time.time() if now is None else now
    sampled = getattr(worker, "gpu_devices_sampled_at", None)
    age = None if sampled is None else max(0.0, now - sampled)
    fresh = age is not None and age <= max_age_s
    views = []
    for row in rows:
        known = fresh and bool(row.get("measured"))
        views.append({
            **row,
            "free_mb": row.get("free_mb") if known else None,
            "used_mb": row.get("used_mb") if known else None,
            "fresh": fresh,
            "age_s": None if age is None else round(age, 1),
        })
    return views


def find_device(views: list[dict] | None, name: str) -> dict | None:
    """The card *name* refers to: its resource id, or its uuid."""
    wanted = (name or "").strip()
    for view in views or []:
        if view.get("id") == wanted:
            return view
    for view in views or []:
        uuid = view.get("uuid")
        if uuid and uuid.casefold() == wanted.casefold():
            return view
    return None


def _leasable(worker, name: str) -> bool:
    resources = getattr(worker, "resources", None) or []
    return name in resources if resources else name.startswith("gpu-")


def swappable_engine_on_card(device: dict | None, engine_specs, worker_name: str):
    """The resident engine the queue could unload to free a card, or None.

    A card reads as nearly full when a resident engine holds its memory. That
    memory is reclaimable only when an engine on the same card is one taOS can
    unload: an ``exclusive`` or ``default`` gpu_engines entry with an engine-ctl
    that can stop it (``restart_support`` True), on this worker. The engine's
    ``gpu`` field names the card by index or uuid. Returns the EngineSpec or
    None; the caller decides whether the freed memory covers the claim.
    """
    if not device or not engine_specs:
        return None
    from tinyagentos.gpu_broker.registry import restart_support
    card_index = str(device.get("index", ""))
    card_uuid = (device.get("uuid") or "").casefold()
    # An engine without a worker field is hosted by THIS controller (registry.py:
    # "None = this controller"). Map None/"" to the controller's own worker name
    # ("local") so the engine is swappable only on the controller's card, not on
    # any remote worker (tsk-nu7htk round 2, point 1).
    controller_name = "local"  # card_source.LOCAL
    for spec in engine_specs:
        spec_worker = spec.worker if spec.worker not in (None, "") else controller_name
        if spec_worker != worker_name:
            continue
        if not (spec.exclusive or spec.default):
            continue
        if restart_support(spec)[0] is not True:
            continue
        gpu = str(spec.gpu or "")
        if gpu and (gpu == card_index or gpu.casefold() == card_uuid):
            return spec
    return None


def pick_any(worker, required_mb: int, leased: set[str], now: float | None = None) -> str | None:
    """The card ``any`` resolves to: free, leasable, with the most room.

    A measured card with room wins; failing that, a card that cannot be
    measured (admitted unverified, never read as full). None when every
    measured card is too small and none is unknown.
    """
    views = device_views(worker, now)
    if views is None:
        # Older worker: one figure for the node; any free GPU resource.
        free = getattr(worker, "free_vram_mb", None)
        if free is not None and required_mb > free:
            return None
        names = sorted(r for r in (getattr(worker, "resources", None) or []) if r.startswith("gpu-"))
        return next((r for r in names if r not in leased), None)
    # Only cards with no lease at all are candidates, so no lease granted after
    # the sample needs subtracting here (vram_refusal does that for named cards).
    open_cards = [v for v in views if v["id"] not in leased and _leasable(worker, v["id"])]
    roomy = [v for v in open_cards if v["free_mb"] is not None and v["free_mb"] >= required_mb]
    if roomy:
        return max(roomy, key=lambda v: (v["free_mb"], -v.get("index", 0)))["id"]
    unknown = [v for v in open_cards if v["free_mb"] is None]
    return unknown[0]["id"] if unknown else None


def resolve_resource(worker, name: str, required_mb: int, leased: set[str],
                     now: float | None = None) -> str:
    """Canonical resource name for *name* (an id, a uuid or ``any``).

    Returned unchanged when it names no card, so the caller's own inventory
    check refuses it as before.
    """
    if (name or "").strip().casefold() == ANY_RESOURCE:
        return pick_any(worker, required_mb, leased, now) or name
    device = find_device(device_views(worker, now), name)
    return device["id"] if device is not None else name


def vram_refusal(worker, resource: str, required_mb: int, leases, now: float | None = None,
                 engine_specs=None):
    """``(reason or None, device view or None, swap_engine or None)`` for a
    claim of *required_mb*.

    *leases* are the worker's active leases. With per-card rows the claim is
    checked against the named card only; without them (older worker) against
    the worker's single figure, as before.

    *engine_specs* are the controller's gpu_engines entries. When the named
    card reads as too full but a resident engine taOS could unload holds its
    memory (tsk-nu7htk), the claim is admitted "with swap" and the engine's
    name is returned as the third element; the claim itself unloads nothing.
    """
    now = time.time() if now is None else now
    views = device_views(worker, now)
    if views is not None:
        device = find_device(views, resource)
        if device is None or device["free_mb"] is None or required_mb <= 0:
            return None, device, None
        sampled = worker.gpu_devices_sampled_at
        held = sum(
            lease.required_vram_mb for lease in leases
            if lease.resource_id.partition(":")[2] == resource and lease.granted_at > sampled
            and lease.expires_at > now
        )
        free = device["free_mb"] - held
        if required_mb > free:
            # tsk-nu7htk: the card may read full only because a resident
            # engine holds its memory. If taOS could unload that engine, the
            # freed memory covers the claim: admit "with swap".
            swap = swappable_engine_on_card(device, engine_specs, worker.name)
            if swap is not None:
                # (round 2, point 2) Count only what the engine REALLY holds,
                # not all used memory of the card: another program may hold the
                # rest, and that is not reclaimable. The engine's stated figure
                # (memory_mib) is its resident size; a per-card resident reading
                # (resident_mb on the device row) wins when present. Unknown =
                # refuse: do not assume the engine frees the whole card.
                held_by_engine = device.get("resident_mb")
                if held_by_engine is None:
                    held_by_engine = getattr(swap, "memory_mib", None)
                if held_by_engine is not None and required_mb <= free + int(held_by_engine):
                    return None, device, swap.display_label
            return f"{resource} has {free} MiB free, needs {required_mb} MiB", device, None
        return None, device, None
    if required_mb <= 0 or worker.free_vram_mb is None:
        return None, None, None
    # free_vram_mb is the latest heartbeat-reported free VRAM, so a leased
    # workload's allocation is already absent from it once sampled. Only count
    # leases granted after the sample time (receipt time for older workers):
    # two claims for different resources must not both pass when their sum
    # exceeds the free figure (H1).
    sample_time = getattr(worker, "vram_sampled_at", None)
    if sample_time is None:
        sample_time = worker.last_vram_report_at
    held = sum(lease.required_vram_mb for lease in leases if lease.granted_at > sample_time)
    free = worker.free_vram_mb - held
    if required_mb > free:
        return f"{worker.name} has {free} MiB free, needs {required_mb} MiB", None, None
    return None, None, None
