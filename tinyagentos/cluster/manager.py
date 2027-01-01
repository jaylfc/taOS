from __future__ import annotations

import asyncio
import json
import logging
import time
from typing import TYPE_CHECKING, Coroutine

from tinyagentos.cluster.monitor_error import RepeatedErrorLog
from tinyagentos.cluster.offline_alert import offline_alert_text, offline_duration_prefix
from tinyagentos.cluster.gpu_devices import (
    apply_device_report,
    apply_vram_report,
    card_resource_for_uuid,
    device_views,
    find_device,
    normalize_primary_gpu,
    resolve_resource,
    vram_refusal,
)
from tinyagentos.cluster.lease_swap import (
    ClaimLease,
    engine_returning,
    grant_lease,
    make_room_for_lease,
    take_and_give_back,
)
from tinyagentos.cluster.gpu_hold import renew_with_hold, retire_expired_for_claim, stale_figure_refusal
from tinyagentos.cluster.worker_protocol import (
    RESOURCE_CLASS_RE,
    GpuLease,
    WorkerInfo,
    canonical_capabilities,
    canonical_capability,
)

if TYPE_CHECKING:
    from tinyagentos.cluster.failure_tracker import FailureTracker
    from tinyagentos.cluster.worker_registry_store import WorkerRegistryStore
    from tinyagentos.scheduler.gpu_arbiter import GpuArbiter

logger = logging.getLogger(__name__)

HEARTBEAT_TIMEOUT = 30  # seconds before marking worker offline

# Resource-name grammar for backward compatibility with workers that
# do not send a `resources` inventory on registration. Aliases the same
# grammar the register/heartbeat paths validate against, so the two cannot
# drift: the local copy this replaced predated `gpu-metal` and would have
# rejected an Apple Silicon worker's lease claim.
_LEGACY_RESOURCE_RE = RESOURCE_CLASS_RE

# Valid worker-initiated status values that gate drain/update protection.
# Keep in sync with the notification block below and the heartbeat guard.
_VALID_STATUSES: frozenset[str] = frozenset({"draining", "update-available", "updating", "yielded"})


def _format_hw(hw) -> str:
    """Format hardware info for notification messages."""
    if not isinstance(hw, dict):
        return "Unknown hardware"
    parts = []

    def _safe_int(val) -> int:
        try:
            return int(val)
        except (TypeError, ValueError):
            return 0

    ram = _safe_int(hw.get("ram_mb", 0))
    if ram:
        parts.append(f"{ram // 1024}GB RAM")
    gpu = hw.get("gpu", {})
    if isinstance(gpu, dict) and gpu.get("type") not in (None, "none", ""):
        vram = _safe_int(gpu.get("vram_mb", 0))
        parts.append(f"{gpu.get('model', gpu['type'])}" + (f" {vram // 1024}GB" if vram else ""))
    npu = hw.get("npu", {})
    if isinstance(npu, dict) and npu.get("type", "none") != "none":
        parts.append(f"{npu['type']} {npu.get('tops', 0)} TOPS")
    return ", ".join(parts) if parts else "CPU only"


class ClusterManager:
    def __init__(
        self,
        notifications=None,
        capabilities=None,
        worker_registry_store=None,
        failure_tracker=None,
        max_leases_per_worker: int = 10,
    ):
        self._workers: dict[str, WorkerInfo] = {}
        self._leases: dict[str, GpuLease] = {}
        self._returning_engines: dict[str, str] = {}  # holder -> card, until it loads (tsk-nu7htk)
        self._claim_leases: dict[str, ClaimLease] = {}  # engine holds, internal only (tsk-nu7htk)
        # Cards whose memory figure predates a give-back that ended without a report
        # newer than READY: the figure must not be used as free until one arrives
        # (tsk-nu7htk r7, lead msg 17745). resource id -> when it was marked stale.
        self._stale_figure_cards: set[str] = set()
        self._stale_figure_cards_at: dict[str, float] = {}
        self.update_holds: set[str] = set()   # no new work, whatever they report (cluster_update)
        # Serializes all lease-table mutations (claim/release/renew/expiry
        # sweep) so a claim's find-existing -> check-VRAM -> store sequence
        # is atomic even when multiple requests are in flight at once.
        self._lease_lock = asyncio.Lock()
        self._monitor_task: asyncio.Task | None = None
        self._notifications = notifications  # NotificationStore, optional
        self._capabilities = capabilities    # CapabilityChecker, optional
        self._gpu_arbiter: GpuArbiter | None = None       # GpuArbiter, wired in app.py
        self._gpu_notify = None  # broker.notify_placement_changed, wired when the broker is built
        # Track worker names seen at least once so we only fire worker.join
        # on the very first appearance within this process lifetime.
        self._ever_seen: set[str] = set()
        # Strong references to background tasks to prevent GC before completion.
        self._background_tasks: set[asyncio.Task] = set()
        # taOS #640: persistence + split-brain + circuit breaker
        self._registry_store: WorkerRegistryStore | None = worker_registry_store
        self._failure_tracker: FailureTracker | None = failure_tracker
        self._generation: int = 1  # incremented in start() when store is wired
        self._fenced: bool = False  # True when another controller has advanced generation
        # Maximum number of leases a single worker can hold (prevents DoS)
        self._max_leases_per_worker = max_leases_per_worker
        self._lease_seq = 0

    def _spawn_background_task(self, coro: Coroutine) -> asyncio.Task:
        """Create a fire-and-forget task that survives garbage collection.

        Uses the asyncio-recommended pattern: the task is held in
        ``_background_tasks`` so the garbage collector cannot collect it
        mid-flight, and removed via ``add_done_callback(discard)`` on
        completion.  Exceptions are logged so silently-failing tasks do not
        disappear into the void.
        """
        task = asyncio.create_task(coro)
        self._background_tasks.add(task)

        def _on_done(t: asyncio.Task) -> None:
            self._background_tasks.discard(t)
            if not t.cancelled():
                exc = t.exception()
                if exc is not None:
                    logger.exception("Background task failed: %s", exc, exc_info=exc)

        task.add_done_callback(_on_done)
        return task

    async def start(self):
        # taOS #640: increment generation on each controller start (split-brain
        # protection). Workers must echo the current generation in heartbeats;
        # a stale generation means another controller instance is (or was) active.
        if self._registry_store is not None:
            self._generation = await self._registry_store.increment_generation()
            logger.info("Cluster generation: %d", self._generation)
            # Load persisted workers and mark them stale — they must
            # re-register or heartbeat before being used for routing.
            await self._load_persisted_workers()
        self._monitor_task = asyncio.create_task(self._monitor_loop())
        self._monitor_task.add_done_callback(self._monitor_task_done)

    async def stop(self):
        if self._monitor_task:
            self._monitor_task.cancel()
            try:
                await self._monitor_task
            except asyncio.CancelledError:
                pass
        if self._background_tasks:
            try:
                await asyncio.wait_for(
                    asyncio.gather(
                        *self._background_tasks, return_exceptions=True
                    ),
                    timeout=10,
                )
            except (asyncio.TimeoutError, asyncio.CancelledError):
                logger.warning(
                    "Timed out waiting for %d background tasks to complete",
                    len(self._background_tasks),
                )

    def _mark_worker_offline(self, worker) -> None:
        worker.status = "offline"
        hook = getattr(self, "_offline_hook", None)
        if hook is not None:
            hook(worker.name)

    async def _monitor_loop(self):
        """Monitor worker heartbeats, mark stale workers as offline, and
        sweep expired GPU leases.  Auto-completes draining workers
        whose leases have all been released (taOS #890)."""
        errors = RepeatedErrorLog("Monitor loop iteration error")
        while True:
            with errors:
                # taOS #640: controller fence — if another controller instance
                # has advanced the durable generation beyond ours, self-disable
                # to prevent split-brain (CodeRabbit PR #1928).
                if (
                    not self._fenced
                    and self._registry_store is not None
                ):
                    try:
                        durable_gen = await self._registry_store.current_generation()
                        if durable_gen > self._generation:
                            logger.warning(
                                "Controller fenced: durable generation %d > local %d — "
                                "disabling worker acceptance and routing",
                                durable_gen, self._generation,
                            )
                            self._fenced = True
                    except Exception:
                        logger.exception("Failed to check durable generation")
                if self._fenced:
                    # Fenced controller — release all leases, cancel arbiter tasks,
                    # mark all workers offline and stop routing.
                    for worker in list(self._workers.values()):
                        if worker.name == "local":
                            continue
                        if worker.status in ("online", "update-available"):
                            self._mark_worker_offline(worker)
                            logger.info("Worker '%s' marked offline (controller fenced)", worker.name)
                        # Release any active leases for this worker's resources —
                        # for every non-local worker regardless of status: a
                        # draining worker can still hold leases, and the fenced
                        # branch skips the normal stale-drain cleanup below.
                        # Match on the exact worker name (not a resource_id
                        # prefix) so "gpu-node" and "gpu-node-2" don't collide.
                        async with self._lease_lock:
                            offline_lids = [
                                lid for lid, lease in self._leases.items()
                                if (parsed := self._parse_resource_id(lease.resource_id))
                                and parsed[0] == worker.name
                            ]
                            for lid in offline_lids:
                                take_and_give_back(self, lid)
                                logger.debug("Lease %s released — worker %s fenced", lid, worker.name)
                        # Cancel any running GPU arbiter tasks for the
                        # released leases (taOS cross-cutting wiring).
                        if offline_lids and self._gpu_arbiter is not None:
                            try:
                                cancelled, already_done = await self._gpu_arbiter.cancel_running_for_leases(set(offline_lids))
                                logger.info(
                                    "Controller fenced: arbiter cancelled %d tasks, %d already done",
                                    cancelled, already_done)
                            except Exception:
                                logger.exception(
                                    "gpu-arbiter: cancel for fenced controller of '%s' failed",
                                    worker.name)
                    await asyncio.sleep(5)
                    continue
                now = time.time()
                for worker in list(self._workers.values()):
                    # The 'local' worker is the controller itself, kept alive by
                    # local_heartbeat_loop (15s) rather than remote heartbeats. It
                    # must never be marked offline or drained here: doing so would
                    # drop the controller's own leases and remove local backends
                    # from routing and the aggregate catalog (taOS #1690).
                    if worker.name == "local":
                        continue
                    # Handle online / update-available workers that haven't heartbeated
                    if worker.status in ("online", "update-available") and (now - worker.last_heartbeat) > HEARTBEAT_TIMEOUT:
                        self._mark_worker_offline(worker)
                        logger.warning(f"Worker '{worker.name}' marked offline (no heartbeat for {HEARTBEAT_TIMEOUT}s)")
                        if self._notifications:
                            try:
                                await self._notifications.emit_event(
                                    "worker.leave",
                                    *offline_alert_text(worker),
                                    level="warning",
                                )
                            except Exception:
                                logger.exception("Failed to emit worker.leave event")
                        # tsk-qokywl: a worker that misses one heartbeat window
                        # must not silently drop a long job's reservation. Keep
                        # this worker's leases until their own expires_at: the
                        # sweep (_sweep_expired_leases) lapses them if the worker
                        # never returns, and a returning worker's renewals keep
                        # working. They still count against admission (a second
                        # claim on the same card is refused while they hold it).
                        # A fenced controller and a hard drain still release at
                        # once; only this missed-heartbeat path keeps them.
                        async with self._lease_lock:
                            kept_lids = [
                                lid for lid, lease in self._leases.items()
                                if (parsed := self._parse_resource_id(lease.resource_id))
                                and parsed[0] == worker.name
                            ]
                        if kept_lids:
                            logger.info(
                                "Worker '%s' offline: keeping %d lease(s) until their own expiry (%s)",
                                worker.name, len(kept_lids),
                                ", ".join(sorted(kept_lids)),
                            )

                    # Handle draining workers: auto-complete if no active leases (taOS #890)
                    elif worker.status == "draining":
                        active_leases = [
                            lid for lid, lease in self._leases.items()
                            if (parsed := self._parse_resource_id(lease.resource_id))
                            and parsed[0] == worker.name
                        ]
                        if not active_leases:
                            self._mark_worker_offline(worker)
                            logger.info("Worker '%s' drained — all leases released, marked offline", worker.name)

                    # Handle yielded workers: stay yielded across heartbeats
                    # (taOS gaming mode). Leases already held are left alone.
                    elif worker.status == "yielded":
                        pass

                    # Handle updating workers: if they stop heartbeating they're
                    # stuck in a bad state — force-offline them so they can re-onboard.
                    elif worker.status == "updating":
                        if (now - worker.last_heartbeat) > HEARTBEAT_TIMEOUT:
                            self._mark_worker_offline(worker)
                            logger.warning("Worker '%s' stuck in 'updating' (no heartbeat for %ds) — marked offline", worker.name, HEARTBEAT_TIMEOUT)
                            if self._notifications:
                                try:
                                    await self._notifications.emit_event(
                                        "worker.leave",
                                        f"Worker '{worker.name}' timed out during update",
                                        "Worker was stuck in 'updating' state. Forced offline to allow re-onboarding.",
                                        level="warning",
                                    )
                                except Exception:
                                    logger.exception("Failed to emit worker.leave event")
                            async with self._lease_lock:
                                update_lids = [
                                    lid for lid, lease in self._leases.items()
                                    if (parsed := self._parse_resource_id(lease.resource_id))
                                    and parsed[0] == worker.name
                                ]
                                for lid in update_lids:
                                    take_and_give_back(self, lid)
                            # Cancel any running GPU arbiter tasks for the
                            # released leases (taOS cross-cutting wiring).
                            if update_lids and self._gpu_arbiter is not None:
                                try:
                                    cancelled, already_done = await self._gpu_arbiter.cancel_running_for_leases(set(update_lids))
                                    logger.info(
                                        "Worker '%s' stale-update: arbiter cancelled %d tasks, %d already done",
                                        worker.name, cancelled, already_done)
                                except Exception:
                                    logger.exception(
                                        "gpu-arbiter: cancel for stale-update of '%s' failed",
                                        worker.name)
                async with self._lease_lock:
                    self._sweep_expired_leases()
            await asyncio.sleep(5)

    def _monitor_task_done(self, task: asyncio.Task) -> None:
        """Called when _monitor_task finishes unexpectedly.

        Logs the exception and restarts the monitor loop task so that
        liveness detection, lease sweep and the split-brain fence remain
        active for the rest of the process lifetime.
        """
        if task.cancelled():
            # Shutdown cancels the monitor on purpose. Reading
            # .exception() here would re-raise CancelledError (that
            # was the "Exception in callback" teardown error in the
            # app-boot tests), and the monitor must not restart while
            # the process is going away.
            return
        exception = task.exception()
        if exception:
            logger.exception("Monitor loop crashed: %s", exception)
        self._monitor_task = asyncio.create_task(self._monitor_loop())

    async def register_worker(
        self, info: WorkerInfo, generation: int | None = None
    ) -> tuple[bool, str]:
        """Register a worker, returning (ok, reason).

        On success ``ok`` is True and ``reason`` is the empty string.
        On refusal ``ok`` is False and ``reason`` is one of:

        - ``"fenced"`` -- this controller instance has been superseded.
        - ``"stale_generation"`` -- the worker echoed a generation that does
          not match the controller's current generation.
        """
        caps_before = set()
        if self._capabilities:
            caps_before = {k for k, v in self._capabilities.get_all_capabilities().items() if v["available"]}

        is_first_time = info.name not in self._ever_seen

        # taOS #640: controller fence -- if this instance has been superseded
        # by another controller, reject all registrations (CodeRabbit PR #1928).
        if self._fenced:
            return (False, "fenced")
        # taOS #640: split-brain protection -- reject registration from a
        # worker that echoes a different generation (another active controller).
        # Legacy workers that don't send generation get a pass (None).
        if generation is not None and generation != self._generation:
            logger.warning(
                "Registration from '%s' rejected: generation %s != controller %s",
                info.name, generation, self._generation,
            )
            return (False, "stale_generation")
        self._ever_seen.add(info.name)

        prev = self._workers.get(info.name)
        prev_status = prev.status if prev is not None else None
        prev_last_heartbeat = getattr(prev, "last_heartbeat", None) if prev is not None else None
        # A device never becomes a worker by re-registering: the stored
        # kind="device" wins over whatever the new registration carries, so
        # the device exclusions in get_workers_for_capability and
        # browser_sessions._capable_workers keep holding (last line of
        # defence behind routes/cluster.py register_worker).
        if prev is not None and getattr(prev, "kind", "worker") == "device" and info.kind != "device":
            logger.warning("Registration for device '%s' asked for kind=%r; kept kind=device", info.name, info.kind)
            info.kind = "device"

        # taOS #3231: canonicalise legacy capability labels (asr/tts) so
        # a worker that has not upgraded yet keeps routing under the long
        # names (speech-to-text / text-to-speech).
        info.capabilities = canonical_capabilities(info.capabilities)
        normalize_primary_gpu(info.hardware)  # tsk-m3lqio: compute card, not iGPU
        info.registered_at = time.time()
        info.last_heartbeat = time.time()
        if info.free_vram_mb is not None:
            info.last_vram_report_at = time.time()
        info.status = "draining" if info.name in self.update_holds else "online"
        self._workers[info.name] = info
        logger.info(f"Worker registered: {info.name} ({info.platform}, {len(info.capabilities)} capabilities)")

        # taOS #640: persist worker to SQLite so the registry survives restarts.
        # Generation is checked at the top of this method — if the worker echoes
        # a stale generation, the registration is rejected before we reach here.
        if self._registry_store is not None:
            try:
                await self._persist_worker(info)
            except Exception:
                logger.exception("Failed to persist worker '%s'", info.name)

        # The "local" worker is the controller registering itself on every boot;
        # that is not a noteworthy cluster event, so do not notify for it. Only
        # real remote workers joining or coming back online should notify.
        if self._notifications and info.name != "local":
            newly_unlocked = []
            if self._capabilities:
                caps_after = {k for k, v in self._capabilities.get_all_capabilities().items() if v["available"]}
                newly_unlocked = sorted(caps_after - caps_before)

            hw_summary = _format_hw(info.hardware)

            if is_first_time:
                # Brand-new worker — never seen before this process started
                msg = f"Platform: {info.platform}, {hw_summary}"
                if newly_unlocked:
                    msg += f"\n\nNewly unlocked: {', '.join(newly_unlocked)}"
                    msg += "\n\nConsider running cluster optimisation to redistribute workloads."
                await self._notifications.emit_event(
                    "worker.join",
                    f"Worker '{info.name}' joined the cluster",
                    msg,
                    level="info",
                )
            elif prev_status in ("offline", "stale"):
                # Known worker re-registering after being offline
                msg = offline_duration_prefix(prev_last_heartbeat, info.registered_at) + f"Platform: {info.platform}, {hw_summary}"
                if newly_unlocked:
                    msg += f"\n\nNewly unlocked: {', '.join(newly_unlocked)}"
                await self._notifications.emit_event(
                    "worker.online",
                    f"Worker '{info.name}' came back online",
                    msg,
                    level="info",
                )

        # Promote any archived models this worker can now run.
        # Scheduled as a background task so worker registration returns
        # immediately — promotion may involve large cross-volume copies.
        async def _promote_bg() -> None:
            try:
                from tinyagentos.cluster.model_archive import (
                    promote_compatible_models,
                )

                await promote_compatible_models(
                    worker_hardware=info.hardware,
                    worker_name=info.name,
                    notifications=self._notifications,
                )
            except Exception:
                logger.exception(
                    "model_archive: promotion scan failed for worker '%s'",
                    info.name,
                )

        self._spawn_background_task(_promote_bg())
        return (True, "")

    def kv_quant_union(self) -> list[str]:
        """Return the set-union of KV cache quant types across all online workers.

        Legacy flat union, kept for consumers that have not learned the
        split K/V shape yet. New callers should use kv_quant_union_detailed().
        """
        types: set[str] = {"fp16"}
        for w in self._workers.values():
            if w.status != "online":
                continue
            types.update(w.kv_cache_quant_support or ["fp16"])
        return sorted(types)

    def kv_quant_union_detailed(self) -> dict:
        """Return separate K and V quant type unions plus boundary support.

        Shape:
            {
                "k": sorted list[str] of -ctk values any online worker supports
                "v": sorted list[str] of -ctv values any online worker supports
                "boundary": bool, True if ANY online worker supports boundary-layer protection
            }

        Always includes "fp16" in both K and V as the baseline, so a cluster
        with no TurboQuant-capable workers still returns a valid shape. The
        deploy wizard uses this to decide whether to render the K/V
        dropdowns: if both lists have only "fp16" the control is not shown.
        """
        k_types: set[str] = {"fp16"}
        v_types: set[str] = {"fp16"}
        boundary = False
        for w in self._workers.values():
            if w.status != "online":
                continue
            k_types.update(getattr(w, "kv_cache_quant_k_support", None) or ["fp16"])
            v_types.update(getattr(w, "kv_cache_quant_v_support", None) or ["fp16"])
            if getattr(w, "kv_cache_quant_boundary_layer_protect", False):
                boundary = True
        return {
            "k": sorted(k_types),
            "v": sorted(v_types),
            "boundary": boundary,
        }

    def heartbeat(
        self,
        name: str,
        load: float = 0.0,
        models: list[str] | None = None,
        backends: list[dict] | None = None,
        capabilities: list[str] | None = None,
        kv_cache_quant_support: list[str] | None = None,
        kv_cache_quant_k_support: list[str] | None = None,
        kv_cache_quant_v_support: list[str] | None = None,
        kv_cache_quant_boundary_layer_protect: bool | None = None,
        free_vram_mb: int | None = None,
        used_vram_mb: int | None = None,
        # Registration-drift refresh (taOS #1538): live values from worker
        # heartbeat to keep cluster manager in sync with container reality.
        host_lan_ip: str | None = None,
        url: str | None = None,
        hardware: dict | None = None,
        # LXC storage byte counters (taOS #1538): forwarded from worker
        # heartbeat so capacity reports stay current.
        storage_cap_bytes: int | None = None,
        storage_used_bytes: int | None = None,
        bytes_deduped_total: int | None = None,
        status: str | None = None,
        drain_reason: str | None = None,
        generation: int | None = None,
        resources: list[str] | None = None,
        vram_sampled_age_ms: int | None = None,
        gpu_devices: list[dict] | None = None,
        gpu_devices_age_ms: int | None = None,
        stats: dict | None = None,
        stats_age_ms: int | None = None,
    ) -> bool:
        """Accept a worker heartbeat.

        Backend-driven: when ``backends`` or ``capabilities`` are supplied
        (worker agent v2+), overwrite the worker's cached view so the
        cluster-wide catalog stays fresh. Old-style heartbeats that only
        carry load/models still work.

        Worker-initiated state transitions (taOS #890 C2): the worker can
        report ``status="update-available"`` or ``status="draining"`` to
        initiate a self-drain. When the worker reports ``"draining"``, the
        controller treats it identically to a controller-initiated drain:
        no new tasks are routed, existing leases complete, and the monitor
        loop auto-completes the drain when all leases are released.

        taOS #640: When ``generation`` is provided and does not match the
        controller's current generation, the heartbeat is rejected — this
        protects against split-brain where two controllers are active
        simultaneously. Workers that do not yet send generation (legacy)
        are accepted for backward compatibility.
        """
        worker = self._workers.get(name)
        if not worker:
            return False
        # taOS #640: controller fence — if this instance has been superseded
        # by another controller, reject all heartbeats (CodeRabbit PR #1928).
        if self._fenced:
            return False
        # taOS #640: split-brain protection — reject heartbeat from a worker
        # that is echoing a different generation (another active controller).
        # Legacy workers that don't send generation get a pass (None).
        if generation is not None and generation != self._generation:
            logger.warning(
                "Heartbeat from '%s' rejected: generation %s != controller %s",
                name, generation, self._generation,
            )
            return False
        if generation is None and self._generation > 1:
            logger.debug(
                "Heartbeat from '%s' accepted without generation "
                "(controller gen %d) — legacy worker or not-yet-upgraded",
                name, self._generation,
            )
        prev_status = worker.status
        worker.last_heartbeat = time.time()
        worker.load = load
        # A worker mid graceful-drain keeps heartbeating while it finishes
        # inflight work. Do NOT flip it back to "online" — that would re-enter
        # it into routing/catalog/lease-claims before its leases drain and
        # defeat the drain (taOS #890). Similarly, protect "update-available"
        # so a periodic status-less heartbeat doesn't silently cancel the
        # update signal before the worker can initiate the drain.
        # Explicit valid transitions still count; yielded may go back to online.
        if worker.status == "yielded" and status == "online":
            worker.status = "online"
        elif worker.status not in _VALID_STATUSES or (status is not None and status in _VALID_STATUSES):
            # Honour worker-initiated status transitions (taOS #890 C2).
            if status in _VALID_STATUSES:
                # Protect draining, update-available and updating from being
                # overridden by an "online" heartbeat (keep today's behaviour).
                if status == "online" and worker.status in (
                    "draining",
                    "update-available",
                    "updating",
                ):
                    pass  # keep current status
                else:
                    worker.status = status
            else:
                worker.status = "online"
        if name in self.update_holds:
            worker.status = "draining"
        if models is not None:
            worker.models = models
        if backends is not None:
            worker.backends = backends
            # Derive a flat model list from the live backend catalog for
            # compatibility with the existing worker.models field
            flat_models: list[str] = []
            for b in backends:
                for m in b.get("models") or []:
                    name_m = m.get("name") or m.get("id") or ""
                    if name_m and name_m not in flat_models:
                        flat_models.append(name_m)
            worker.models = flat_models
            # Derive available_models from the live backend catalog.
            # Each backend may carry a manifest-enriched
            # available_models list; flatten across all backends.
            flat_available: list[dict] = []
            seen_ids: set[str] = set()
            for b in backends:
                for m in b.get("available_models") or []:
                    model_id = m.get("model_id") or ""
                    if model_id and model_id not in seen_ids:
                        seen_ids.add(model_id)
                        flat_available.append(m)
            worker.available_models = flat_available
        if capabilities is not None:
            worker.capabilities = canonical_capabilities(capabilities)
        if kv_cache_quant_support is not None:
            worker.kv_cache_quant_support = list(kv_cache_quant_support)
        if kv_cache_quant_k_support is not None:
            worker.kv_cache_quant_k_support = list(kv_cache_quant_k_support)
        if kv_cache_quant_v_support is not None:
            worker.kv_cache_quant_v_support = list(kv_cache_quant_v_support)
        if kv_cache_quant_boundary_layer_protect is not None:
            worker.kv_cache_quant_boundary_layer_protect = bool(kv_cache_quant_boundary_layer_protect)
        apply_vram_report(worker, free_vram_mb, used_vram_mb, vram_sampled_age_ms)
        apply_device_report(worker, gpu_devices, gpu_devices_age_ms)  # per card (tsk-3whzhd)
        from tinyagentos.cluster.device_stats_report import apply_stats_report
        apply_stats_report(worker, stats, stats_age_ms)
        # Registration-drift refresh (taOS #1538): update cached host_lan_ip,
        # url, and hardware from every heartbeat so the cluster manager stays
        # in sync with container reality. Optional — None leaves stale values
        # untouched for legacy workers that don't send these fields.
        if host_lan_ip is not None:
            # Reject empty string — a buggy/malicious heartbeat carrying
            # "" would pass `is not None` and break find_worker_by_host_lan_ip().
            if host_lan_ip:
                worker.host_lan_ip = host_lan_ip
        if url is not None:
            # Reject empty string — same guard as host_lan_ip above.
            if url:
                worker.url = url
        if hardware is not None:
            # Reject empty dict — same guard as host_lan_ip above.
            if hardware:
                worker.hardware = normalize_primary_gpu(hardware)
        # LXC storage byte counters (taOS #1538): forward from worker
        # heartbeat so capacity reports stay current across restarts.
        if storage_cap_bytes is not None:
            worker.storage_cap_bytes = int(storage_cap_bytes)
        if storage_used_bytes is not None:
            worker.storage_used_bytes = int(storage_used_bytes)
        if bytes_deduped_total is not None:
            worker.bytes_deduped_total = int(bytes_deduped_total)
        if resources is not None:
            worker.resources = list(resources)
        # Worker-initiated drain notification (taOS #890 C2).
        # Emit when the worker transitions into draining/update-available on
        # its own initiative, so the operator sees it in the activity feed.
        # Validate: only trusted status values; HTML escaping is applied at the
        # notification sink (routes/notifications.py), so drain_reason is passed
        # through verbatim here.
        if self._notifications and status in _VALID_STATUSES and prev_status not in (status,):
            reason = drain_reason or "unspecified"
            event_type = f"worker.{status}" if status != "draining" else "worker.drain"
            title_map = {
                "draining": f"Worker '{worker.name}' self-initiated drain",
                "update-available": f"Worker '{worker.name}' has an update available",
                "updating": f"Worker '{worker.name}' is updating",
                "yielded": f"Worker '{worker.name}' yielded its GPU",
            }
            detail_map = {
                "draining": f"Worker '{worker.name}' is draining for {reason}. Tasks will complete before the update.",
                "update-available": f"Worker '{worker.name}' reports an update is available (reason: {reason}). It will drain when ready.",
                "updating": f"Worker '{worker.name}' is applying an update (reason: {reason}). It will restart when done.",
                "yielded": f"Worker '{worker.name}' yielded its GPU (reason: {reason})",
            }
            try:
                self._spawn_background_task(
                    self._notifications.emit_event(
                        event_type,
                        title_map.get(status, f"Worker '{worker.name}' {status}"),
                        detail_map.get(status, f"Worker '{worker.name}' self-reported {status}: {reason}"),
                        level="info",
                    )
                )
            except RuntimeError:
                pass
        # taOS #640: persist updated worker state to SQLite.
        if self._registry_store is not None:
            async def _safe_persist() -> None:
                try:
                    # Guard against resurrection: a queued persistence task
                    # can run after remove_worker() deletes the row — verify
                    # this exact WorkerInfo instance is still registered before
                    # upserting (CodeRabbit PR #1928).
                    if self._workers.get(worker.name) is not worker:
                        return
                    await self._persist_worker(worker)
                except Exception:
                    logger.exception("Failed to persist worker '%s'", worker.name)

            try:
                self._spawn_background_task(_safe_persist())
            except RuntimeError:
                pass  # no running loop (e.g. sync tests) — skip gracefully
        # Fire worker.online notification when a previously-offline worker recovers.
        # heartbeat() is sync, so schedule the async emit as a background task.
        # Only fire for workers that are genuinely "online" — a worker recovering
        # from a controller restart into "draining" or "updating" should NOT
        # trigger a false "back online" event (taOS #890 C2).
        if self._notifications and prev_status in ("offline", "stale", "yielded") and worker.status == "online":
            try:
                self._spawn_background_task(
                    self._notifications.emit_event(
                        "worker.online",
                        f"Worker '{worker.name}' came back online",
                        f"Resumed after being {prev_status}.",
                        level="info",
                    )
                )
            except RuntimeError:
                pass  # No running loop (e.g. in sync tests) — skip gracefully
        return True

    async def unregister_worker(self, name: str) -> bool:
        """Remove a worker and all of its active GPU leases.

        When a worker is explicitly unregistered (admin action), every
        active lease tied to the worker's resources is released so that
        those resource slots become available for new claims immediately,
        and any GPU arbiter task still running on those leases is cancelled
        so it cannot keep its VRAM reservation alongside a returning worker.
        This mirrors the lease-release logic in ``_monitor_loop`` for the
        heartbeat-timeout path (taOS #1705, taOS #1992 H2).
        """
        worker = self._workers.get(name)
        if worker is None:
            return False

        # Release all active leases for this worker's resources.
        async with self._lease_lock:
            lids: list[str] = [
                lid for lid, lease in self._leases.items()
                if (parsed := self._parse_resource_id(lease.resource_id))
                and parsed[0] == name
            ]
            for lid in lids:
                take_and_give_back(self, lid)
                logger.debug(
                    "Lease %s released — worker '%s' unregistered",
                    lid, name,
                )

            self._workers.pop(name, None)
        logger.info("Worker '%s' unregistered — %d leases released", name, len(lids))
        # taOS #1992 (H2): releasing the lease rows is not enough — a task still
        # running on the arbiter keeps its VRAM reservation and ``_running``
        # slot, so a returning worker (or a fresh claimant) would execute
        # concurrently with the orphan on the same physical GPU. Cancel those
        # tasks, mirroring the heartbeat-timeout/offline branches in
        # ``_monitor_loop`` and the force-drain path in ``drain_worker``.
        if lids and self._gpu_arbiter is not None:
            try:
                cancelled, already_done = await self._gpu_arbiter.cancel_running_for_leases(set(lids))
                logger.info(
                    "Worker '%s' unregistered — arbiter cancelled %d task(s), %d already done",
                    name, cancelled, already_done,
                )
            except Exception:
                logger.exception("gpu-arbiter: cancel for unregister of '%s' failed", name)
        # taOS #640: remove from persistent store.
        if self._registry_store is not None:
            try:
                await self._registry_store.remove_worker(name)
            except Exception:
                logger.exception("Failed to remove worker '%s' from store", name)
        return True

    def get_workers(self) -> list[WorkerInfo]:
        return list(self._workers.values())

    def get_worker(self, name: str) -> WorkerInfo | None:
        return self._workers.get(name)

    def find_worker_by_host_lan_ip(self, host_lan_ip: str) -> WorkerInfo | None:
        """Return the worker registered for this bare host's LAN IP, or None.

        Only worker-LXC mode workers send host_lan_ip; legacy flat-mode workers
        have host_lan_ip=None and don't collide via this check.
        """
        for w in self._workers.values():
            if w.host_lan_ip == host_lan_ip:
                return w
        return None

    # ── Lease management ───────────────────────────────────────────────

    def _parse_resource_id(self, resource_id: str) -> tuple[str, str] | None:
        """Split ``"worker-name:gpu-cuda-0"`` into (worker_name, resource_name)."""
        if ":" not in resource_id:
            return None
        worker, rest = resource_id.split(":", 1)
        return worker, rest

    def _worker_for_resource(self, resource_id: str) -> WorkerInfo | None:
        """Return the WorkerInfo for a resource_id, or None.

        Excludes draining and offline workers (taOS #890). Validates that the
        resource part of the resource_id matches one of the worker's reported
        scheduler resources to prevent a compromised worker from fabricating arbitrary
        resources (S2-24)."""
        parsed = self._parse_resource_id(resource_id)
        if parsed is None:
            return None
        worker_name, resource_part = parsed
        worker = self._workers.get(worker_name)
        if worker is None or worker.status not in ("online", "update-available"):
            return None
        
        # Validate that the resource part matches one of the worker's reported resources
        if worker.resources:
            # Worker has a non-empty resource inventory (scheduler-based discovery)
            if resource_part not in worker.resources:
                return None
        else:
            # Worker has no resource inventory (older worker, or registration without resources)
            # Fall back to the legacy grammar check for backward compatibility
            logger.warning(
                "Worker '%s' has no resource inventory; falling back to legacy grammar check for resource '%s'",
                worker_name, resource_part,
            )
            if not _LEGACY_RESOURCE_RE.match(resource_part):
                return None
            
        return worker

    def _active_worker_leases(self, worker_name: str) -> list[GpuLease]:
        return [lease for lease in self.get_leases() if lease.resource_id.partition(":")[0] == worker_name]

    def resolve_resource_id(self, resource_id: str, required_vram_mb: int = 0) -> str:
        """``worker:<card>`` for a card named by id, uuid or ``any`` (tsk-3whzhd)."""
        worker_name, _, name = resource_id.partition(":")
        worker = self._workers.get(worker_name)
        if worker is None or not name:
            return resource_id
        leased = {lease.resource_id.partition(":")[2] for lease in self._active_worker_leases(worker_name)}
        return f"{worker_name}:{resolve_resource(worker, name, required_vram_mb, leased)}"

    def gpu_device(self, resource_id: str) -> dict | None:
        """The card *resource_id* names, as admission reads it now, or None."""
        worker_name, _, name = resource_id.partition(":")
        worker = self._workers.get(worker_name)
        return find_device(device_views(worker), name) if worker is not None else None

    def find_existing_lease(self, resource_id: str) -> GpuLease | None:
        """Return the active (non-expired) lease for a resource, if any."""
        now = time.time()
        for lease in self._leases.values():
            if lease.resource_id == resource_id and lease.expires_at > now:
                return lease
        return None

    def lease_for_card_uuid(self, uuid: str):
        """The lease whose card has this uuid, or None (the queue's card_lease callable)."""
        for worker in self.get_workers():
            if resource := card_resource_for_uuid(worker, uuid):
                if lease := self.find_existing_lease(f"{worker.name}:{resource}"):
                    return lease
        return None

    def notify_queue_freed(self) -> None:
        """Wake the queue's waiting jobs: a lease just left a card (tsk-4orsmy)."""
        if self._gpu_notify is not None:
            self._gpu_notify()

    async def claim_lease(
        self,
        resource_id: str,
        caller: str = "",
        ttl_seconds: float = 30,
        required_vram_mb: int = 0,
        claim_channel: str = "",
    ) -> GpuLease | None:
        """Attempt to claim a GPU lease on ``resource_id``.

        Fails if:
        - The resource_id is malformed.
        - The target worker is not online.
        - Another active lease already exists for this resource.
        - ``required_vram_mb`` exceeds the named card's free VRAM (per-card
          heartbeat rows), or the worker's single figure for an older
          worker (``cluster/gpu_devices.py``). An unknown figure (never
          reported, unmeasured or stale) is never refused on VRAM grounds
          since we cannot prove insufficient capacity.

        The resource may name a card by uuid or as ``any``; it is resolved to
        the card's ``gpu-<class>-<n>`` id first, so one card is one lease.

        The find-existing / check-VRAM / store sequence runs under
        ``_lease_lock`` so two concurrent claims for the same resource
        cannot both succeed. A too-full card on the controller's own machine
        makes room by unloading an idle engine (``cluster/lease_swap.py``).
        """
        resource_id = self.resolve_resource_id(resource_id, required_vram_mb)
        record, card_lock, need_swap = None, None, False
        async with self._lease_lock:
            # Resolve the worker and re-check its status inside the lock: the
            # monitor loop marks workers offline and sweeps their leases under
            # this same lock, so a lookup before the lock could admit a lease
            # against a worker that went offline while we waited (TOCTOU).
            worker = self._worker_for_resource(resource_id)
            if worker is None:
                logger.debug("claim_lease: worker not found or offline for %s", resource_id)
                return None
            # Point 8: an expired lease the sweep has not taken yet is retired
            # through take_and_give_back under _lease_lock (this section) before
            # the claim proceeds; then the returning rule decides. Never skipped.
            retire_expired_for_claim(self, resource_id)
            existing = self.find_existing_lease(resource_id)
            if existing is not None:
                logger.debug(
                    "claim_lease: resource %s already leased by %r (expires in %.0fs)",
                    resource_id, existing.caller, existing.expires_at - time.time(),
                )
                return None
            refusal, device = vram_refusal(worker, resource_id.partition(":")[2],
                                           required_vram_mb, self._active_worker_leases(worker.name))
            stale = stale_figure_refusal(self, resource_id, required_vram_mb)
            if stale is not None:
                # figure predates a give-back with no newer report: refuse (msg 17745)
                logger.debug("claim_lease: %s refused: %s", caller, stale)
                return None
            if refusal is not None:
                # Only the controller's own card can have room made (limit 5).
                if worker.name != "local":
                    logger.debug("claim_lease: %s refused: %s (a remote card is never swapped)",
                                 caller, refusal)
                    return None
                need_swap = True
            elif engine_returning(self, resource_id):  # looks free, the engine is about to load
                refusal, need_swap = "an engine is loading on this card again", True

        if need_swap:  # make room on the controller's own card (cluster/lease_swap.py)
            record, card_lock = await make_room_for_lease(self, worker, resource_id,
                                                          required_vram_mb, ttl_seconds)
            if record is None:
                logger.debug("claim_lease: %s refused: %s", caller, refusal)
                return None

        # Both paths look at the lease table and the worker again (cluster/lease_swap.py).
        return await grant_lease(self, resource_id, record, card_lock, ttl_seconds,
                                 required_vram_mb, caller, claim_channel, device)

    async def release_lease_result(self, lease_id: str, epoch: str | None = None) -> tuple[bool, str]:
        """Release a lease by id, returning ``(ok, lease_epoch)`` atomically.

        ``lease_epoch`` is the epoch of the lease that was just popped, or an
        empty string when no lease existed (already released or expired).  On
        an epoch mismatch the lease is left in place and ``(False, "")`` is
        returned."""
        async with self._lease_lock:
            lease = self._leases.get(lease_id)
            if lease is not None:
                if epoch is not None and epoch != lease.epoch:
                    logger.warning("lease %s epoch mismatch", lease_id)
                    return False, ""
                if epoch is None:
                    logger.debug("lease %s: unfenced release accepted (epoch=None)", lease_id)
                take_and_give_back(self, lease_id)  # record popped + engine given back (review point 2)
                logger.info("Lease released: %s on %s", lease_id, lease.resource_id)
                return True, lease.epoch
        return True, ""  # idempotent

    async def release_lease(self, lease_id: str, epoch: str | None = None) -> bool:
        """Release a lease by id.  Idempotent, returns True even if the
        lease was already expired or never existed."""
        ok, _ = await self.release_lease_result(lease_id, epoch=epoch)
        return ok

    async def renew_lease(self, lease_id: str, ttl_seconds: float = 30, epoch: str | None = None) -> GpuLease | None:
        """Extend a lease's TTL.  Returns the lease, or None if expired/unknown."""
        lease, _previous_expiry = await self.renew_lease_with_previous(
            lease_id, ttl_seconds=ttl_seconds, epoch=epoch
        )
        return lease

    async def renew_lease_with_previous(
        self, lease_id: str, ttl_seconds: float = 30, epoch: str | None = None
    ) -> tuple[GpuLease | None, float | None]:
        """Extend a lease's TTL, returning ``(lease, previous_expiry)``.

        ``previous_expiry`` is the expiry this renewal actually REPLACED, read
        under ``_lease_lock`` in the same critical section that writes the new
        one. A caller that wants to undo a failed keep-alive needs exactly that
        value: capturing the expiry before the lock (or from a lease object read
        outside it) can be stale - another renewal may complete in between - and
        restoring a stale expiry would clobber a newer renewal that owns the
        lease (CR on #2988). ``None`` for both when the lease is unknown or
        already expired, matching :meth:`renew_lease`'s contract.
        """
        # Round 7 point 7: a lease WITH an engine hold confirms the engine's
        # renewal BEFORE the new expiry is visible (cluster/gpu_hold.py); a lease
        # without one takes the unchanged path. previous_expiry keeps its contract.
        return await renew_with_hold(self, lease_id, ttl_seconds, epoch)

    async def restore_lease_expiry(
        self, lease_id: str, expires_at: float, *, attempted_expiry: float
    ) -> bool:
        """Put a lease's expiry back after a keep-alive's other half failed.

        Renewal has two halves: the local reservation and the peer-visible
        claim published on the bus. When the second cannot be refreshed, the
        first must not stay extended - peers would then free the card at the
        expiry they still hold while this controller believes it is reserved.
        Restoring the previous instant makes the two views agree again, so the
        caller can retry rather than sit on a renewal nobody else can see.

        Restores only while the lease still carries *attempted_expiry*, the
        extension this caller made. The bus post happens outside ``_lease_lock``,
        so a renewal can land in between; that newer expiry owns the lease and
        must not be clobbered by this rollback. Returns False when the lease is
        gone or superseded - i.e. when there is nothing of ours to undo.
        """
        async with self._lease_lock:
            lease = self._leases.get(lease_id)
            if lease is None:
                return False
            if lease.expires_at != attempted_expiry:
                return False
            lease.expires_at = expires_at
            return True

    def get_leases(self) -> list[GpuLease]:
        """Return a snapshot of active (non-expired) leases."""
        now = time.time()
        return [lease for lease in self._leases.values() if lease.expires_at > now]

    def _sweep_expired_leases(self):
        """Remove leases whose TTL has elapsed.  Called from _monitor_loop
        while holding ``_lease_lock``."""
        now = time.time()
        expired = [
            lid for lid, lease in self._leases.items()
            if lease.expires_at <= now
        ]
        for lid in expired:
            lease = self._leases.pop(lid)
            take_and_give_back(self, lid)  # record popped + engine given back (review point 2)
            logger.debug("Lease expired: %s on %s", lid, lease.resource_id)

    # ── taOS #890: graceful worker drain for auto-update ───────────────

    async def drain_worker(self, name: str, graceful: bool = True) -> dict:
        """Begin draining a worker — gracefully detach without dropping tasks.

        When ``graceful=True`` (the default):
        1. Worker enters ``"draining"`` status — no new tasks routed to it.
        2. Existing leases are allowed to run to completion (TTL not touched).
        3. The monitor loop will eventually sweep expired leases and then
           mark the worker ``"offline"`` once all leases are released.

        When ``graceful=False``:
        1. Worker enters ``"draining"`` status.
        2. All active leases for this worker are released immediately.
        3. Any running GPU arbiter tasks are cancelled.
        4. Worker is marked ``"offline"`` immediately.

        Returns a dict with ``worker``, ``previous_status``, ``released_leases``,
        and ``status``.
        """
        worker = self._workers.get(name)
        if worker is None:
            return {"worker": name, "error": "worker not found"}
        prev_status = worker.status
        worker.status = "draining"
        logger.info("Worker '%s' entering drain (was %s, graceful=%s)",
                     name, prev_status, graceful)

        released = 0

        if not graceful:
            # Force-release all leases for this worker, holding _lease_lock
            # so the mutation is serialized with claim/release/sweep.
            async with self._lease_lock:
                lids: list[str] = [
                    lid for lid, lease in self._leases.items()
                    if (parsed := self._parse_resource_id(lease.resource_id))
                    and parsed[0] == name
                ]
                for lid in lids:
                    take_and_give_back(self, lid)
                    released += 1
                self._mark_worker_offline(worker)
            logger.info("Worker '%s' drain: force-released %d leases", name, released)

            # Cancel any running GPU arbiter tasks for the released leases
            # so eviction isn't a prod no-op (taOS cross-cutting wiring).
            if released > 0 and self._gpu_arbiter is not None:
                try:
                    cancelled, already_done = await self._gpu_arbiter.cancel_running_for_leases(set(lids))
                    logger.info(
                        "Worker '%s' drain: arbiter cancelled %d tasks, %d already done",
                        name, cancelled, already_done)
                except Exception:
                    logger.exception("gpu-arbiter: cancel for drain of '%s' failed", name)

        if self._notifications:
            detail = (
                f"Worker '{name}' is draining. "
                f"{'Tasks will complete before detach.' if graceful else 'All leases released immediately.'}"
            )
            try:
                self._spawn_background_task(
                    self._notifications.emit_event(
                        "worker.drain",
                        f"Worker '{name}' draining",
                        detail,
                        level="info",
                    )
                )
            except RuntimeError:
                pass

        return {
            "worker": name,
            "previous_status": prev_status,
            "status": worker.status,
            "released_leases": released,
        }

    async def cancel_drain(self, name: str) -> dict:
        """Back to online; only from ``"draining"``, and not during an update."""
        worker = self._workers.get(name)
        if worker is None:
            return {"worker": name, "error": "worker not found"}
        if name in self.update_holds:   # the update frees it itself, before it calls this
            return {"worker": name, "code": "update_held",
                    "error": "This worker is being updated. It takes work again when the update has checked it."}
        if worker.status != "draining":
            return {"worker": name, "error": f"worker is not draining (status={worker.status})"}
        worker.status = "online"
        logger.info("Worker '%s' drain cancelled — back online", name)

        if self._notifications:
            try:
                self._spawn_background_task(
                    self._notifications.emit_event(
                        "worker.online",
                        f"Worker '{name}' drain cancelled",
                        f"Worker '{name}' is back online after drain was cancelled.",
                        level="info",
                    )
                )
            except RuntimeError:
                pass

        return {"worker": name, "status": "online"}

    # ── Capability routing ─────────────────────────────────────────────

    def get_workers_for_capability(self, capability: str) -> list[WorkerInfo]:
        """Get online workers that support a capability, sorted by priority (lowest load first).

        Draining workers are excluded (taOS #890). A ``kind="device"`` node
        (a taOSusb board paired over Bluetooth) is excluded unconditionally,
        never by whatever it happens to list in ``capabilities`` -- a
        capability flag alone reads as fine until someone adds a new job
        type that a device's capability list was never checked against (see
        docs/taosusb-pairing-plan.md). This is the model mesh's candidate
        pool (``TaskRouter.route_request`` -> chat/embed/image-generation),
        so the guard here is the one that matters most."""
        capability = canonical_capability(capability)
        eligible = [
            w for w in self._workers.values()
            if w.status in ("online", "update-available")
            and capability in canonical_capabilities(w.capabilities)
            and getattr(w, "kind", "worker") != "device"
        ]
        return sorted(eligible, key=lambda w: w.load)

    def get_best_worker(self, capability: str) -> WorkerInfo | None:
        """Get the best available worker for a capability."""
        workers = self.get_workers_for_capability(capability)
        return workers[0] if workers else None

    def aggregate_catalog(self) -> dict:
        """Cluster-wide union of every online worker's live BackendCatalog.

        Each online worker reports its own backends + models on every
        heartbeat. This method joins them into a single view keyed on
        ``f"{worker_name}:{backend_name}"`` so the Cluster page and the
        cluster-aware scheduler dispatch (Phase 2) can see 'what the
        entire mesh can do right now' without polling every worker
        individually.

        Offline workers are skipped entirely, their stale data is not
        useful and could mislead routing. The in-process BackendCatalog
        on the controller handles the local-host view; this method
        handles the remote-worker view.

        Returns:
            A dict with:
            - ``workers``: per-worker summary (name, status, capabilities,
              backend count, model count)
            - ``backends``: flat list of every remote backend entry with
              its owning worker tagged. Note: each entry's ``url`` is the
              worker-local probe address -- cross-host calls must go via
              ``worker_url`` (the worker agent), never the backend ``url``.
            - ``capabilities``: set of capabilities present somewhere in
              the mesh (union across workers)
            - ``models``: flat list of every model loaded on any online
              worker, tagged with its owning worker and backend
        """
        workers_summary = []
        flat_backends: list[dict] = []
        flat_models: list[dict] = []
        all_capabilities: set[str] = set()

        for worker in self._workers.values():
            if worker.status not in ("online", "update-available"):
                continue  # skip offline, draining, and updating workers (taOS #890)

            worker_caps = set(worker.capabilities or [])
            all_capabilities |= worker_caps

            wbackends = worker.backends or []
            for b in wbackends:
                entry = {
                    **b,
                    "worker": worker.name,
                    "worker_url": worker.url,
                    "worker_platform": getattr(worker, "platform", ""),
                }
                flat_backends.append(entry)
                for m in b.get("models") or []:
                    flat_models.append({
                        **m,
                        "worker": worker.name,
                        "worker_url": worker.url,
                        "backend_name": b.get("name", ""),
                        "backend_type": b.get("type", ""),
                    })

            workers_summary.append({
                "name": worker.name,
                "url": worker.url,
                "platform": getattr(worker, "platform", ""),
                "status": worker.status,
                "load": worker.load,
                "capabilities": sorted(worker_caps),
                "backend_count": len(wbackends),
                "model_count": sum(len(b.get("models") or []) for b in wbackends),
            })

        return {
            "workers": workers_summary,
            "backends": flat_backends,
            "capabilities": sorted(all_capabilities),
            "models": flat_models,
        }

    # ── taOS #640: persistence + split-brain helpers ───────────────────

    @property
    def generation(self) -> int:
        """Current controller generation for split-brain protection."""
        return self._generation

    @property
    def failure_tracker(self):
        """Circuit breaker for worker routing failures (Fix 3)."""
        return self._failure_tracker

    async def _persist_worker(self, worker: WorkerInfo) -> None:
        """Serialize a WorkerInfo to a dict and upsert into the registry store."""
        if self._registry_store is None:
            return
        info: dict = {
            "name": worker.name,
            "url": worker.url,
            "hardware": json.dumps(worker.hardware or {}),
            "backends": json.dumps(worker.backends or []),
            "models": json.dumps(worker.models or []),
            "available_models": json.dumps(worker.available_models or []),
            "capabilities": json.dumps(worker.capabilities or []),
            "status": worker.status,
            "last_heartbeat": worker.last_heartbeat,
            "registered_at": worker.registered_at,
            "load": worker.load,
            "platform": worker.platform,
            "tier_id": worker.tier_id,
            "potential_capabilities": json.dumps(worker.potential_capabilities or []),
            "kv_cache_quant_support": json.dumps(
                worker.kv_cache_quant_support or ["fp16"]
            ),
            "kv_cache_quant_k_support": json.dumps(
                worker.kv_cache_quant_k_support or ["fp16"]
            ),
            "kv_cache_quant_v_support": json.dumps(
                worker.kv_cache_quant_v_support or ["fp16"]
            ),
            "kv_cache_quant_boundary_layer_protect": int(
                worker.kv_cache_quant_boundary_layer_protect
            ),
            "worker_url": worker.worker_url,
            "signing_key": worker.signing_key,
            "tls_cert_provider": worker.tls_cert_provider,
            "host_lan_ip": worker.host_lan_ip,
            "storage_cap_bytes": worker.storage_cap_bytes,
            "storage_used_bytes": worker.storage_used_bytes,
            "bytes_deduped_total": worker.bytes_deduped_total,
            "worker_lxc_image_version": worker.worker_lxc_image_version,
            "degraded": int(worker.degraded),
            "degraded_reason": worker.degraded_reason,
            "free_vram_mb": worker.free_vram_mb,
            "used_vram_mb": worker.used_vram_mb,
            "resources": json.dumps(worker.resources or []),
            "kind": worker.kind or "worker",
        }
        await self._registry_store.upsert_worker(info)

    async def _load_persisted_workers(self) -> None:
        """Load persisted workers from the store and mark them 'stale'.

        On restart, all loaded workers start in 'stale' status — they must
        re-register or heartbeat before being considered online for routing.
        The 'local' worker is skipped (it re-registers on every controller
        boot from ``local_worker.enroll_local_worker()``).
        """
        if self._registry_store is None:
            return
        rows = await self._registry_store.load_all()
        for row in rows:
            name = row["name"]
            if name == "local":
                continue  # local worker re-registers on every boot
            try:
                worker = WorkerInfo(
                    name=name,
                    url=row.get("url", ""),
                    hardware=normalize_primary_gpu(json.loads(row.get("hardware", "{}"))),
                    backends=json.loads(row.get("backends", "[]")),
                    models=json.loads(row.get("models", "[]")),
                    available_models=json.loads(row.get("available_models", "[]")),
                    capabilities=canonical_capabilities(
                        json.loads(row.get("capabilities", "[]"))
                    ),
                    status="stale",
                    last_heartbeat=row.get("last_heartbeat", 0),
                    registered_at=row.get("registered_at", 0),
                    load=row.get("load", 0.0),
                    platform=row.get("platform", ""),
                    tier_id=row.get("tier_id", ""),
                    potential_capabilities=json.loads(
                        row.get("potential_capabilities", "[]")
                    ),
                    kv_cache_quant_support=json.loads(
                        row.get("kv_cache_quant_support", '["fp16"]')
                    ),
                    kv_cache_quant_k_support=json.loads(
                        row.get("kv_cache_quant_k_support", '["fp16"]')
                    ),
                    kv_cache_quant_v_support=json.loads(
                        row.get("kv_cache_quant_v_support", '["fp16"]')
                    ),
                    kv_cache_quant_boundary_layer_protect=bool(
                        row.get("kv_cache_quant_boundary_layer_protect", 0)
                    ),
                    worker_url=row.get("worker_url"),
                    signing_key=row.get("signing_key", b""),
                    tls_cert_provider=row.get("tls_cert_provider"),
                    host_lan_ip=row.get("host_lan_ip"),
                    storage_cap_bytes=row.get("storage_cap_bytes", 0),
                    storage_used_bytes=row.get("storage_used_bytes", 0),
                    bytes_deduped_total=row.get("bytes_deduped_total", 0),
                    worker_lxc_image_version=row.get("worker_lxc_image_version"),
                    degraded=bool(row.get("degraded", 0)),
                    degraded_reason=row.get("degraded_reason"),
                    free_vram_mb=row.get("free_vram_mb"),
                    used_vram_mb=row.get("used_vram_mb"),
                    resources=json.loads(row.get("resources", "[]")),
                    kind=row.get("kind") or "worker",
                )
                self._workers[name] = worker
                self._ever_seen.add(name)
                logger.info(
                    "Loaded persisted worker '%s' (was %s, now stale)",
                    name, row.get("status", "unknown"),
                )
            except Exception:
                logger.exception("Failed to deserialize persisted worker '%s'", name)

