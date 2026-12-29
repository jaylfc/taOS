"""GPU Arbiter — VRAM-accounted admission + queue + eviction for GPU workloads.

Slice 2 of taOS #894 — builds on Slice 1 (VRAM endpoint) and the lease
system (#893). Provides admission control, queuing, and priority-based
eviction to prevent concurrent-load driver crashes (NVIDIA Xid 62).
"""
from __future__ import annotations

import asyncio
import logging
import time
from dataclasses import dataclass, field
from typing import Callable

from tinyagentos.scheduler.types import (
    NoResourceAvailableError,
    Task,
)
from tinyagentos.gpu_probe import aggregate_free_total, probe_gpus
from tinyagentos.vram_reservation import VramReservationManager
from tinyagentos.cluster import lease_liveness

logger = logging.getLogger(__name__)


def _default_vram_probe() -> tuple[int, int]:
    """No-GPU fallback: returns (0, 0)."""
    return 0, 0


def _probe_nvidia_vram() -> tuple[int, int]:
    """Probe free/total VRAM summed over every NVIDIA GPU: ``(free_mb, total_mb)``.

    Aggregate helper for capacity registration. Admission is per device and
    goes through the shared ``VramReservationManager``.
    """
    try:
        devices = probe_gpus(timeout=5)
        if not devices:
            return 0, 0
        return aggregate_free_total(devices)
    except Exception:
        return 0, 0


@dataclass(order=True)
class _QueuedGpuTask:
    """Internal queue entry, ordered by (priority, seq)."""
    priority: int
    seq: int
    task: Task = field(compare=False)
    required_vram_mb: int = field(compare=False)
    evictable: bool = field(compare=False)
    required_gpu_arch: str | None = field(default=None, compare=False)
    queued_at: float = field(default_factory=time.time, compare=False)
    op: str = field(default="inference", compare=False)
    model: str | None = field(default=None, compare=False)
    backend_name: str | None = field(default=None, compare=False)
    resource_id: str | None = field(default=None, compare=False)


@dataclass
class GpuAdmission:
    """Result of a GPU admission check."""
    admitted: bool
    reason: str | None = None
    existing_lease_id: str | None = None
    existing_lease_holder: str | None = None
    free_vram_mb: int = 0
    required_vram_mb: int = 0


class GpuArbiter:
    """VRAM-accounted admission control layered on top of the Scheduler.

    Usage:
        arbiter = GpuArbiter(scheduler=sched, cluster_manager=cm)
        await arbiter.start()
        result = await arbiter.submit_gpu(task, required_vram_mb=4096)
        await arbiter.stop()
    """

    def __init__(
        self,
        scheduler=None,
        cluster_manager=None,
        vram_probe: Callable[[], tuple[int, int]] | None = None,
        vram_reservation: VramReservationManager | None = None,
        max_queue_size: int = 100,
        eviction_enabled: bool = True,
        drain_tick_seconds: float = 2.0,
    ):
        self._scheduler = scheduler
        self._cluster_manager = cluster_manager
        self._max_queue_size = max_queue_size
        self._eviction_enabled = eviction_enabled
        self._queue: asyncio.PriorityQueue[_QueuedGpuTask] = asyncio.PriorityQueue(maxsize=max_queue_size)
        self._seq = 0
        self._running: dict[str, tuple[Task, str | None, int, int]] = {}
        self._RENEW_INTERVAL_S: float = 200
        # While a worker is offline the renewal loop re-checks this often (up
        # to the lease expiry) so a worker that comes back with lease time
        # remaining is renewed at once, and a lapsed lease ends the job right
        # after the expiry instead of at the next full-interval look.
        self._OFFLINE_POLL_S: float = 10.0

        self._running_tasks: dict[str, asyncio.Task] = {}
        # lease_id -> epoch of the lease this arbiter claimed; renew/release
        # present it so a lease taken over by another holder is refused.
        self._lease_epochs: dict[str, str | None] = {}
        self._running_lock = asyncio.Lock()
        self._queued_entries: dict[str, _QueuedGpuTask] = {}
        self._cancelled_ids: set[str] = set()

        # --- Single VRAM authority (taOS #185) ---
        # The arbiter does NOT keep its own VRAM ledger. It reserves against a
        # shared VramReservationManager — the same instance the model-load path
        # (routes/models.py) uses — so GPU tasks and model loads never
        # double-count. The manager does atomic check-and-reserve with an
        # nvidia-smi probe run in a worker thread (no event-loop stall) plus a
        # TTL sweep for hung reservations, which is why folding it in also
        # closes the arbiter's own probe-under-lock and stale-hold gaps.
        #
        # When a legacy ``vram_probe`` (free, total) is supplied (tests/standalone),
        # adapt it to the manager's ``(free, total) | None`` convention: a total
        # of 0 means "no local GPU" so admission routes to the cluster instead
        # of fail-open-admitting locally.
        if vram_reservation is not None:
            self._vram = vram_reservation
        else:
            probe_adapter: Callable[[], tuple[int, int] | None] | None = None
            if vram_probe is not None:
                def probe_adapter() -> tuple[int, int] | None:
                    free_mb, total_mb = vram_probe()
                    return (free_mb, total_mb) if total_mb > 0 else None
            self._vram = VramReservationManager(probe=probe_adapter)
        # task_id -> reservation_id held in the shared ledger (None-safe pop).
        self._pending_reservations: dict[str, str] = {}

        self._queue_processor_task: asyncio.Task | None = None
        self._submitted = 0
        self._admitted = 0
        self._queued = 0
        self._evicted = 0
        self._dropped = 0
        # ── taOS #796: pause/resume queue control ────────────────────────
        self._paused: bool = False
        self._paused_at: float | None = None

        # ── taOS #1864 A3: event-driven wakeup ───────────────────────────
        self._drain_tick_seconds = max(drain_tick_seconds, 0.01)
        self._wake: asyncio.Event = asyncio.Event()

    async def start(self) -> None:
        if self._queue_processor_task is not None:
            return
        self._paused = False
        self._queue_processor_task = asyncio.create_task(self._process_queue(), name="gpu-arbiter-queue")

    async def stop(self) -> None:
        if self._queue_processor_task is not None:
            self._queue_processor_task.cancel()
            try:
                await self._queue_processor_task
            except asyncio.CancelledError:
                pass
            self._queue_processor_task = None

    # ── taOS #796: pause/resume queue control ──────────────────────────

    @property
    def paused(self) -> bool:
        """Whether the queue processor is currently paused."""
        return self._paused

    def pause(self) -> bool:
        """Pause queue processing. New tasks still queue; running tasks finish.

        Returns True if paused, False if already paused.
        """
        if self._paused:
            return False
        self._paused = True
        self._paused_at = time.time()
        logger.info("gpu-arbiter: queue processing paused (queue_depth=%d, running=%d)",
                     self._queue.qsize(), len(self._running))
        return True

    def resume(self) -> bool:
        """Resume queue processing after a pause.

        Returns True if resumed, False if not paused.
        """
        if not self._paused:
            return False
        self._paused = False
        paused_for = time.time() - (self._paused_at or time.time())
        logger.info("gpu-arbiter: queue processing resumed (was paused for %.1fs, queue_depth=%d)",
                     paused_for, self._queue.qsize())
        self._paused_at = None
        return True

    # ── taOS #796: hardware-aware LLM admission ────────────────────────

    def _check_gpu_arch_compatibility(
        self, required_gpu_arch: str | None, resource_id: str | None = None,
    ) -> tuple[bool, str | None]:
        """Check if a worker's GPU architecture satisfies the requirement.

        ``required_gpu_arch`` is a CUDA compute-capability string like
        ``"sm_86"`` or ``"sm_75"``.  When the caller specifies this, the
        arbiter checks that at least one online cluster worker has a
        compatible GPU.  Without a cluster_manager, the check is skipped
        (standalone mode trusts the local GPU).

        Returns ``(True, None)`` if compatible or no arch requirement,
        ``(False, reason)`` if incompatible.
        """
        if not required_gpu_arch:
            return True, None
        if self._cluster_manager is None:
            return True, None

        for worker in self._cluster_manager.get_workers():
            if worker.status not in ("online", "draining"):
                continue
            if getattr(worker, "kind", "worker") == "device":
                continue  # a taOSusb board is never a job/admission candidate
            gpu_info = worker.hardware.get("gpu", {}) if isinstance(worker.hardware, dict) else {}
            gpu_model = gpu_info.get("model", "") or ""
            cc = gpu_info.get("compute_cap", "") or ""
            # compute_cap is the authoritative token (e.g. "sm_86") — match it
            # exactly so "sm_8" cannot prefix-match "sm_86"; the freeform model
            # string keeps a substring match for vendor-name requirements.
            if required_gpu_arch == cc or required_gpu_arch in gpu_model:
                if resource_id is None or self._resource_on_worker(resource_id, worker.name):
                    return True, None
        return False, f"no online worker with GPU architecture {required_gpu_arch}"

    def _resource_on_worker(self, resource_id: str, worker_name: str) -> bool:
        """True when *resource_id* names a resource on *worker_name*.

        Uses the cluster manager's exact parse when available so that
        ``gpu-node`` does not match ``gpu-node-2`` (the same prefix-collision
        #1726 fixed on the lease paths); falls back to a colon-delimited match.
        """
        if self._cluster_manager is not None:
            parsed = self._cluster_manager._parse_resource_id(resource_id)
            if parsed is not None:
                return parsed[0] == worker_name
        return resource_id.startswith(worker_name + ":")

    # ── Reservation helpers (TOCTOU fix) ──────────────────────────────

    def _release_reservation(self, task_id: str) -> None:
        """Release an in-flight VRAM reservation for *task_id*.

        Idempotent — safe to call on a task that was never reserved (e.g.
        a zero-VRAM task, an eviction of a queued-but-not-yet-admitted entry,
        or a task whose _run_gpu_task finally already released it).
        """
        reservation_id = self._pending_reservations.pop(task_id, None)
        if reservation_id is not None:
            self._vram.release(reservation_id)
            logger.debug("gpu-arbiter: released reservation %s for task %s", reservation_id, task_id)
            self._signal_capacity()  # taOS #1864 A3: wake drain loop immediately

    async def _reserve_and_check(self, task_id: str, required_vram_mb: int) -> GpuAdmission:
        """Atomically check admission and reserve VRAM if admitted.

        Reserves against the shared VramReservationManager (the single VRAM
        authority, taOS #185), whose ``reserve`` is itself atomic
        check-and-reserve, so two concurrent callers cannot both pass before
        either consumes physical VRAM. Local admission is decided by the
        manager; when the host has no local GPU probe the request routes to
        the cluster instead.

        Returns the GpuAdmission. The caller MUST call _release_reservation
        when the task finishes or is evicted.
        """
        if required_vram_mb <= 0:
            return GpuAdmission(admitted=True)

        # available_vram() reports (effective_free, total); total==0 means no
        # local GPU probe. Run it in a thread — nvidia-smi is a blocking
        # subprocess and this is on the admission hot path.
        effective_free, total = await asyncio.to_thread(self._vram.available_vram)
        if total > 0:
            # Local GPU present — atomic check-and-reserve on the shared ledger.
            reservation = await self._vram.reserve(required_vram_mb, caller=f"gpu-task:{task_id}")
            if reservation is not None:
                self._pending_reservations[task_id] = reservation.reservation_id
                return GpuAdmission(admitted=True, free_vram_mb=effective_free,
                                    required_vram_mb=required_vram_mb)
            return GpuAdmission(
                admitted=False, free_vram_mb=effective_free, required_vram_mb=required_vram_mb,
                reason=(f"insufficient local VRAM: need {required_vram_mb} MiB, "
                        f"have {effective_free} MiB available"),
            )
        # No local GPU probe: try the cluster.
        if self._cluster_manager is not None:
            return self._check_cluster_admission(required_vram_mb)
        # No local GPU and no cluster: fail open with bookkeeping, matching the
        # reservation manager's no-probe convention (cluster claim_lease parity).
        reservation = await self._vram.reserve(required_vram_mb, caller=f"gpu-task:{task_id}")
        if reservation is not None:
            self._pending_reservations[task_id] = reservation.reservation_id
        return GpuAdmission(admitted=True, required_vram_mb=required_vram_mb)

    async def reserve_vram(self, vram_mb: int, caller: str = "", device_id: str | None = None):
        """Front-door VRAM reservation for non-task callers (e.g. model loads).

        Reserves against the arbiter's single shared ledger so model loads and
        GPU scheduler tasks draw from ONE authority and never double-count
        (taOS #185). Returns a ``VramReservation`` or ``None`` when there is
        not enough VRAM; the caller MUST call :meth:`release_vram` when done.
        """
        return await self._vram.reserve(vram_mb, caller=caller, device_id=device_id)

    def release_vram(self, reservation_id: str) -> bool:
        """Release a reservation taken via :meth:`reserve_vram`. Idempotent."""
        return self._vram.release(reservation_id)

    # ── Public API ────────────────────────────────────────────────────

    async def submit_gpu(
        self, task: Task, required_vram_mb: int = 0,
        evictable: bool = False, resource_id: str | None = None,
        required_gpu_arch: str | None = None,
        op: str = "inference",
        model: str | None = None,
        backend_name: str | None = None,
    ) -> object:
        """Submit a GPU task with optional hardware-architecture requirements.

        Args:
            task: The Task to run.
            required_vram_mb: VRAM needed in MiB (0 = no VRAM check).
            evictable: Whether lower-priority tasks can be evicted for this.
            resource_id: Specific cluster resource to target.
            required_gpu_arch: CUDA compute capability required (e.g. ``"sm_86"``).
            op: Operation kind — ``"inference"`` or ``"load"``.
            model: Backend model name (e.g. ``"qwen2.5:7b"``).
            backend_name: Config backend name (e.g. ``"local-ollama"``).
        """
        self._submitted += 1

        # Validate op kind — only 'inference' and 'load' are known.
        if op not in ("inference", "load"):
            raise ValueError(
                f"unknown gpu_op: {op!r} (expected 'inference' or 'load')"
            )

        # Hardware architecture check (taOS #796)
        if required_gpu_arch:
            arch_ok, arch_reason = self._check_gpu_arch_compatibility(
                required_gpu_arch, resource_id,
            )
            if not arch_ok:
                raise NoResourceAvailableError(
                    f"GPU architecture requirement not met: {arch_reason} "
                    f"(task {task.id})"
                )

        if required_vram_mb > 0:
            admission = await self._reserve_and_check(task.id, required_vram_mb)
            if not admission.admitted:
                # Not admitted — release the reservation (belt-and-suspenders:
                # _reserve_and_check only reserves on admit, but be safe).
                self._release_reservation(task.id)
                if self._queue.full():
                    self._dropped += 1
                    raise NoResourceAvailableError(
                        f"GPU arbiter queue full ({self._max_queue_size}), "
                        f"dropped task {task.id}"
                    )
                self._seq += 1
                entry = _QueuedGpuTask(
                    priority=int(task.priority), seq=self._seq, task=task,
                    required_vram_mb=required_vram_mb, evictable=evictable,
                    required_gpu_arch=required_gpu_arch,
                    op=op, model=model, backend_name=backend_name,
                    resource_id=resource_id,
                )
                await self._queue.put(entry)
                self._queued_entries[task.id] = entry
                self._queued += 1
                loop = asyncio.get_running_loop()
                done: asyncio.Future = loop.create_future()
                entry.task._arbiter_future = done  # type: ignore[attr-defined]
                try:
                    return await done
                except asyncio.CancelledError:
                    self._queued_entries.pop(task.id, None)
                    self._cancelled_ids.add(task.id)
                    self._evicted += 1
                    raise
            # Admitted — reservation already held by _reserve_and_check, so
            # _run_gpu_task can proceed safely.
        return await self._run_gpu_task(task, required_vram_mb, evictable, resource_id)

    def _check_cluster_admission(self, required_vram_mb: int) -> GpuAdmission:
        """Check whether a cluster worker can host *required_vram_mb*.

        Used only when the local host has no GPU probe. Subtracts each
        worker's active GPU leases and the shared ledger's in-flight
        reservations so a task whose model is still loading is accounted for
        (taOS #1705).
        """
        if self._cluster_manager is None:
            return GpuAdmission(admitted=True, required_vram_mb=required_vram_mb)
        leases = self._cluster_manager.get_leases()
        reserved = self._vram.reserved_vram_mb
        for worker in self._cluster_manager.get_workers():
            if worker.status != "online":
                continue
            if getattr(worker, "kind", "worker") == "device":
                continue  # a taOSusb board is never a job/admission candidate
            if worker.free_vram_mb is None:
                continue  # non-NVIDIA worker — no VRAM probe
            worker_leases = sum(
                lease.required_vram_mb for lease in leases
                if self._resource_on_worker(lease.resource_id, worker.name) and lease.required_vram_mb > 0
            )
            available = worker.free_vram_mb - worker_leases - reserved
            if available >= required_vram_mb:
                return GpuAdmission(
                    admitted=True,
                    free_vram_mb=available,
                    required_vram_mb=required_vram_mb,
                )
        return GpuAdmission(
            admitted=False, required_vram_mb=required_vram_mb,
            reason=f"no cluster worker with {required_vram_mb} MiB free VRAM",
        )

    async def _renew_lease_loop(
        self, lease_id: str, stop_event: asyncio.Event,
        task_to_cancel: asyncio.Task | None = None,
        arbiter_future: asyncio.Future | None = None,
        epoch: str | None = None,
    ) -> None:
        """Periodically renew a lease until *stop_event* is set.

        Renews every 200 s so the lease never expires mid-run (the claim
        TTL is 300 s).  When *task_to_cancel* is provided and a renewal
        failure or expiry is detected the referenced task is cancelled so
        it doesn't keep executing GPU work without a valid lease (taOS
        #1984 — lease-loss detection).

        On lease loss, *arbiter_future* (the submitter's
        ``_arbiter_future``) is also cancelled so the submitter does not
        hang forever — ``_propagate`` skips already-cancelled futures,
        so the lease-loss path must resolve the future directly (taOS
        #1984 — lease-loss cancellation hang fix).
        """
        RENEW_INTERVAL = self._RENEW_INTERVAL_S
        while not stop_event.is_set():
            try:
                await asyncio.wait_for(stop_event.wait(), timeout=RENEW_INTERVAL)
                return  # stop_event set — exit cleanly
            except asyncio.TimeoutError:
                pass  # it's time to renew
            # tsk-qokywl round 2: do NOT extend a lease whose worker is
            # offline. Round 3: while offline lease_outage_wait re-checks every
            # _OFFLINE_POLL_S (up to the expiry), so a worker back in time is
            # renewed at once and a lapsed lease ends the job right after the
            # expiry, not at the next full-interval look.
            if self._cluster_manager is not None:
                try:
                    worker_live = await lease_liveness.lease_worker_live(
                        self._cluster_manager, lease_id,
                    )
                except Exception:
                    worker_live = True  # cannot tell — keep the old behaviour
                if not worker_live:
                    try:
                        outage = await lease_liveness.lease_outage_wait(
                            self._cluster_manager, lease_id,
                            self._OFFLINE_POLL_S, stop_event,
                        )
                    except Exception:
                        outage = "renew"  # cannot tell — keep the old behaviour
                    if outage == "stop":
                        return
                    if outage == "lapsed":
                        logger.warning(
                            "gpu-arbiter: worker for lease %s is offline and the "
                            "lease lapsed — cancelling running task", lease_id,
                        )
                        if task_to_cancel is not None and not task_to_cancel.done():
                            task_to_cancel.cancel()
                        if arbiter_future is not None and not arbiter_future.done():
                            arbiter_future.cancel()
                        return
                    if outage == "renew":
                        logger.info(
                            "gpu-arbiter: worker for lease %s is back — renewing at once",
                            lease_id,
                        )
            try:
                if self._cluster_manager is not None:
                    renewed = await self._cluster_manager.renew_lease(
                        lease_id, ttl_seconds=300, epoch=epoch,
                    )
                    if renewed is None:
                        logger.warning(
                            "gpu-arbiter: lease %s expired mid-renewal — "
                            "cancelling running task", lease_id,
                        )
                        if task_to_cancel is not None and not task_to_cancel.done():
                            task_to_cancel.cancel()
                        if arbiter_future is not None and not arbiter_future.done():
                            arbiter_future.cancel()
                        return
                    logger.debug("gpu-arbiter: renewed lease %s", lease_id)
            except Exception:
                logger.warning(
                    "gpu-arbiter: failed to renew lease %s — retrying once",
                    lease_id,
                )
                # One retry before declaring lease loss — a single transient
                # network blip shouldn't kill a healthy running task.
                try:
                    if self._cluster_manager is not None:
                        renewed2 = await self._cluster_manager.renew_lease(
                            lease_id, ttl_seconds=300, epoch=epoch,
                        )
                        if renewed2 is not None:
                            logger.info(
                                "gpu-arbiter: lease %s renewal succeeded on retry",
                                lease_id,
                            )
                            continue
                except Exception:
                    pass
                logger.exception(
                    "gpu-arbiter: failed to renew lease %s after retry — "
                    "cancelling running task", lease_id,
                )
                if task_to_cancel is not None and not task_to_cancel.done():
                    task_to_cancel.cancel()
                if arbiter_future is not None and not arbiter_future.done():
                    arbiter_future.cancel()
                return

    async def _run_gpu_task(
        self, task: Task, required_vram_mb: int, evictable: bool, resource_id: str | None,
    ) -> object:
        """Execute a GPU task, holding a VRAM reservation for its duration.

        The caller (submit_gpu or _drain_queue) must have already reserved
        VRAM via _reserve_and_check.  This method releases the reservation
        in its finally block.

        The lease claim and _running registration are inside the try block
        so that the finally always releases the reservation, even when
        claim_lease fails (taOS #1705 — reservation leak fix).
        """
        lease_id: str | None = None
        registered: bool = False
        renew_task: asyncio.Task | None = None
        renew_stop: asyncio.Event | None = None
        try:
            if self._cluster_manager is not None and resource_id is not None:
                lease = await self._cluster_manager.claim_lease(
                    resource_id=resource_id, caller=task.submitter,
                    ttl_seconds=300, required_vram_mb=required_vram_mb,
                )
                if lease is None:
                    raise NoResourceAvailableError(
                        f"GPU lease claim failed for {resource_id} (task {task.id})"
                    )
                lease_id = lease.lease_id
                self._lease_epochs[lease_id] = getattr(lease, "epoch", None)
                # Start periodic lease renewal so the lease doesn't expire
                # mid-run (taOS #1864 defect 4 — fixed 300 s TTL).
                renew_stop = asyncio.Event()
                current = asyncio.current_task()
                renew_task = asyncio.create_task(
                    self._renew_lease_loop(
                        lease_id, renew_stop, current,
                        getattr(task, "_arbiter_future", None),
                        epoch=self._lease_epochs.get(lease_id),
                    ),
                    name=f"gpu-arbiter-renew-{task.id}",
                )
            current = asyncio.current_task()
            async with self._running_lock:
                self._running[task.id] = (task, lease_id, int(task.priority), required_vram_mb)
                registered = True
                if current is not None:
                    self._running_tasks[task.id] = current
            if self._scheduler is not None:
                result = await self._scheduler.submit(task)
            else:
                result = await task.payload(None)
            self._admitted += 1
            return result
        except asyncio.CancelledError:
            logger.info("gpu-arbiter: task %s preempted via CancelledError (pri=%d, vram=%d)",
                         task.id, task.priority, required_vram_mb)
            raise
        finally:
            # Stop lease renewal (taOS #1864 defect 4).
            if renew_stop is not None:
                renew_stop.set()
            if renew_task is not None:
                renew_task.cancel()
                try:
                    await renew_task
                except asyncio.CancelledError:
                    pass
            # Release the VRAM reservation whether we completed, errored,
            # or were cancelled.  _evict_task handles its own reservation
            # release so idempotency matters.
            self._release_reservation(task.id)
            async with self._running_lock:
                entry = self._running.pop(task.id, None)
                self._running_tasks.pop(task.id, None)
            # _release_reservation above calls _signal_capacity (taOS #1864 A3).
            # Release the lease only for normal completion (not eviction).
            # When _evict_task evicts us it pops self._running first and
            # handles the lease — our pop above returns None, so we skip.
            if entry is not None:
                _task, _lid, _pri, _vram = entry
                if _lid is not None and self._cluster_manager is not None:
                    await self._cluster_manager.release_lease(
                        _lid, epoch=self._lease_epochs.pop(_lid, None),
                    )
            # If we claimed a lease but failed to register (task cancelled between claim and _running add),
            # we still need to release the lease and stop renewal.
            if lease_id is not None and not registered and self._cluster_manager is not None:
                # Stop lease renewal (if any) - already handled above (lines 566-571)
                try:
                    await self._cluster_manager.release_lease(
                        lease_id, epoch=self._lease_epochs.pop(lease_id, None)
                    )
                except Exception:
                    logger.warning(
                        "gpu-arbiter: failed to release lease %s for cancelled task %s",
                        lease_id, task.id,
                    )

    async def cancel_running_for_leases(self, lease_ids: set[str]) -> tuple[int, int]:
        """Cancel all running GPU tasks whose leases are in *lease_ids*.

        Called from ClusterManager drain paths when a worker's leases are
        force-released — the running GPU task must be evicted so its VRAM
        and asyncio resources are freed.

        Returns (cancelled, already_completed) so operators can distinguish
        force-kills from natural completions.
        """
        if not lease_ids:
            return 0, 0
        victim_ids: list[str] = []
        async with self._running_lock:
            for task_id, (_task, lease_id, _pri, _vram) in self._running.items():
                if lease_id in lease_ids:
                    victim_ids.append(task_id)
        cancelled = 0
        already_completed = 0
        for task_id in victim_ids:
            if await self._evict_task(task_id):
                cancelled += 1
            else:
                already_completed += 1
        if cancelled or already_completed:
            logger.info("gpu-arbiter: drain cancelled %d, already-done %d (leases=%d)",
                         cancelled, already_completed, len(lease_ids))
        return cancelled, already_completed

    async def evict_lowest_priority(self, min_priority: int | None = None) -> int:
        if not self._eviction_enabled:
            return 0
        async with self._running_lock:
            victim_id, victim_priority = None, -1
            for tid, (_t, _lid, pri, _vram) in self._running.items():
                # Only STRICTLY lower-priority running tasks are eviction
                # candidates. With "lower int = higher priority", skip anything
                # whose priority value is <= the requester's so an equal-priority
                # task is never preempted (avoids eviction thrash between peers).
                if min_priority is not None and pri <= min_priority:
                    continue
                if pri > victim_priority:
                    victim_priority, victim_id = pri, tid
        if victim_id is None:
            return 0
        return await self._evict_task(victim_id)

    async def _evict_task(self, task_id: str) -> int:
        async with self._running_lock:
            if task_id not in self._running:
                return 0
            task, lease_id, _pri, _vram = self._running.pop(task_id)
            asyncio_task = self._running_tasks.pop(task_id, None)
        # ORDERING MATTERS (Xid-62 fix, taOS #894): cancel the running task and
        # AWAIT it to completion BEFORE releasing the VRAM reservation and lease.
        # cancel() is cooperative — the model is still physically resident when
        # cancel() returns. If we freed the reservation first, an evict-to-make-
        # room re-admission could pass against not-yet-reclaimed VRAM and start a
        # second concurrent load (the exact driver crash the arbiter prevents).
        # Awaiting lets the task's coroutine unwind (its finally releases its own
        # reservation) so the capacity is genuinely free before re-admission.
        if (asyncio_task is not None and not asyncio_task.done()
                and asyncio_task is not asyncio.current_task()):
            asyncio_task.cancel()
            try:
                await asyncio_task
            except (asyncio.CancelledError, Exception):
                # Swallow the cancellation and any teardown error — the task is
                # being force-evicted; its result/exception is intentionally
                # discarded and surfaced to the submitter via _arbiter_future.
                pass
        # Now the VRAM is physically reclaimed. Release the reservation
        # (idempotent — the task's own finally may already have) and the lease
        # (the task skipped it because we popped _running first).
        self._release_reservation(task_id)
        if lease_id is not None and self._cluster_manager is not None:
            await self._cluster_manager.release_lease(
                lease_id, epoch=self._lease_epochs.pop(lease_id, None),
            )
        # Also cancel the arbiter future for queued tasks (belt-and-suspenders)
        future = getattr(task, "_arbiter_future", None)
        if future is not None and not future.done():
            future.cancel()
        self._evicted += 1
        logger.info("gpu-arbiter: evicted task %s (pri=%d, vram=%d, task_cancelled=%s)",
                     task_id, _pri, _vram, asyncio_task is not None)
        return 1

    def _signal_capacity(self) -> None:
        """Wake the drain loop on every reservation release and op completion.

        Decision 7 (taOS #1864 A3): a release immediately wakes the drain so
        a queued op admits in << 2 s instead of ≤ 2 s.  ``Event.set()`` is
        idempotent — multiple callers may fire it without harm.
        """
        self._wake.set()

    async def _process_queue(self) -> None:
        try:
            MAX_CONSECUTIVE_FAILURES = 10
            COOLDOWN_BACKOFF = 300  # seconds to wait before restarting the processor
            while True:
                consecutive_failures = 0
                while True:
                    try:
                        await asyncio.wait_for(self._wake.wait(),
                                               timeout=self._drain_tick_seconds)
                    except asyncio.TimeoutError:
                        pass
                    self._wake.clear()
                    if not self._paused:  # taOS #796: skip drain while paused
                        try:
                            await self._drain_queue()
                            consecutive_failures = 0  # reset on success
                        except (NoResourceAvailableError, asyncio.TimeoutError, OSError):
                            consecutive_failures += 1
                            backoff = min(2 * (2 ** consecutive_failures), 60)
                            logger.exception(
                                "gpu-arbiter: _drain_queue raised (consecutive=%d/%d) — "
                                "backing off %ds",
                                consecutive_failures, MAX_CONSECUTIVE_FAILURES, backoff,
                            )
                            if consecutive_failures >= MAX_CONSECUTIVE_FAILURES:
                                logger.critical(
                                    "gpu-arbiter: _drain_queue failed %d consecutive "
                                    "times — restarting queue processor after %ds cooldown",
                                    consecutive_failures, COOLDOWN_BACKOFF,
                                )
                                break
                            await asyncio.sleep(backoff)
                        except Exception:
                            logger.exception(
                                "gpu-arbiter: _drain_queue raised an unexpected "
                                "error — restarting queue processor after %ds cooldown",
                                COOLDOWN_BACKOFF,
                            )
                            break
                # Outer restart loop: wait cooldown, then restart the inner loop
                await asyncio.sleep(COOLDOWN_BACKOFF)
                logger.warning(
                    "gpu-arbiter: restarting queue processor after cooldown"
                )
        except asyncio.CancelledError:
            raise

    async def _drain_queue(self) -> None:
        """Drain the admission queue one task at a time.

        Queue processing is intentionally serial — only one queued task is
        admitted per drain cycle to avoid flooding the GPU with concurrent
        loads.  The admitted task is spawned as a background asyncio Task so
        the drain loop can continue on the next tick and handle
        eviction-to-make-room for higher-priority arrivals.

        Uses _reserve_and_check so the queue processor doesn't race with
        concurrent submit_gpu calls — the reservation is atomic with the
        admission check (TOCTOU-safe).
        """
        retry: list[_QueuedGpuTask] = []
        drained = False
        while not self._queue.empty() and not drained:
            entry = self._queue.get_nowait()
            if entry.task.id in self._cancelled_ids:
                self._cancelled_ids.discard(entry.task.id)
                continue
            admission = await self._reserve_and_check(entry.task.id, entry.required_vram_mb)
            if not admission.admitted:
                # Try eviction-to-make-room for higher-priority queued tasks.
                # evict_lowest_priority(min_priority=N) skips running tasks
                # whose priority value is *lower* than N (i.e. tasks that are
                # actually higher priority), so only lower-or-equal priority
                # running tasks are candidates for eviction.
                evicted = await self.evict_lowest_priority(min_priority=int(entry.task.priority))
                if evicted > 0:
                    admission = await self._reserve_and_check(entry.task.id, entry.required_vram_mb)
            if admission.admitted:
                # Re-check cancelled_ids after the await window above
                # (reserve_and_check / eviction).  cancel_op may have fired
                # concurrently while we were suspended, removing the entry
                # from _queued_entries and cancelling its future.  Without
                # this re-check the cancelled task is still admitted and
                # runs to completion despite the cancellation.
                if entry.task.id in self._cancelled_ids:
                    self._cancelled_ids.discard(entry.task.id)
                    self._release_reservation(entry.task.id)
                    continue
                future = getattr(entry.task, "_arbiter_future", None)
                # Spawn as background task so drain doesn't block and
                # eviction-to-make-room stays responsive on subsequent ticks.
                t = asyncio.create_task(
                    self._run_gpu_task(entry.task, entry.required_vram_mb, entry.evictable, entry.resource_id),
                    name=f"gpu-arbiter-drain-{entry.task.id}",
                )

                # Wire result / exception from the background task back to the
                # submitter's _arbiter_future once it finishes (or fails).
                if future is not None:
                    def _propagate(ct: asyncio.Task, f: asyncio.Future = future) -> None:
                        if f.done():
                            return
                        if ct.cancelled():
                            return  # _evict_task already cancelled the future
                        exc = ct.exception()
                        if exc is not None:
                            f.set_exception(exc)
                        else:
                            f.set_result(ct.result())

                    t.add_done_callback(_propagate)

                self._queued_entries.pop(entry.task.id, None)  # promoted → _running
                drained = True
            else:
                # Not admitted — release reservation (idempotent) and retry later.
                self._release_reservation(entry.task.id)
                retry.append(entry)
        # Re-queue tasks that still can't be admitted
        for entry in retry:
            # Skip entries cancelled during the admission-await window
            # (same race: cancel_op fired while we awaited reserve_and_check).
            if entry.task.id in self._cancelled_ids:
                self._cancelled_ids.discard(entry.task.id)
                continue
            if not self._queue.full():
                self._queue.put_nowait(entry)
                self._queued_entries[entry.task.id] = entry
                # Re-check _cancelled_ids after insertion — cancel_op may have
                # fired between the check above and the put_nowait+dict insert,
                # which would resurrect the shadow entry and leak a queue slot.
                if entry.task.id in self._cancelled_ids:
                    self._queued_entries.pop(entry.task.id, None)
                    self._cancelled_ids.discard(entry.task.id)
                    # The physical PriorityQueue entry can't be removed but
                    # _drain_queue skips cancelled entries at dequeue time.
            else:
                self._dropped += 1
                self._queued_entries.pop(entry.task.id, None)
                future = getattr(entry.task, "_arbiter_future", None)
                if future is not None and not future.done():
                    future.set_exception(NoResourceAvailableError("queue full, task dropped"))

    async def stats(self) -> dict:
        async with self._running_lock:
            running_count = len(self._running)
        return {
            "submitted": self._submitted, "admitted": self._admitted,
            "queued": self._queued, "evicted": self._evicted,
            "dropped": self._dropped, "queue_depth": self._queue.qsize(),
            "running": running_count, "max_queue_size": self._max_queue_size,
            "eviction_enabled": self._eviction_enabled,
            "reserved_vram_mb": self._vram.reserved_vram_mb,
            "pending_reservations": len(self._pending_reservations),
        }

    async def running_tasks(self) -> list[dict]:
        async with self._running_lock:
            return [
                {"task_id": tid, "capability": task.capability.value,
                 "submitter": task.submitter, "priority": pri,
                 "vram_mb": vram, "lease_id": lid}
                for tid, (task, lid, pri, vram) in self._running.items()
            ]

    def _ordered_queued(self) -> list[_QueuedGpuTask]:
        return sorted(self._queued_entries.values(), key=lambda e: (e.priority, e.seq))

    def queue_position(self, task_id: str) -> int | None:
        entry = self._queued_entries.get(task_id)
        if entry is None:
            return None
        ahead = 0
        for other in self._ordered_queued():
            if other.task.id == task_id:
                break
            if entry.op == "inference":
                if other.model == entry.model:
                    ahead += 1
            else:
                ahead += 1
        return ahead + 1

    async def cancel_op(self, task_id: str) -> bool:
        entry = self._queued_entries.pop(task_id, None)
        if entry is not None:
            self._cancelled_ids.add(task_id)
            # Release the VRAM reservation immediately so capacity is freed
            # rather than leaking until _drain_queue eventually skips the entry.
            # _release_reservation is idempotent — safe if no reservation exists.
            self._release_reservation(task_id)
            future = getattr(entry.task, "_arbiter_future", None)
            if future is not None and not future.done():
                future.cancel()
            return True
        async with self._running_lock:
            running = task_id in self._running
        if running:
            return bool(await self._evict_task(task_id))
        return False

    async def cancel_queued_for_resource(self, resource_id: str | None) -> int:
        """Cancel every queued GPU task targeting *resource_id*.

        Fence-handler companion to ``cancel_running_for_leases``: when a worker
        is fenced the arbiter must proactively cancel queued ops destined for it
        rather than let them sit until ``claim_lease`` rejects them on
        admission (a delayed error rather than a proactive cancel).

        Reuses ``cancel_op``'s race-safe ``_cancelled_ids`` path so the
        cooperative re-checks in ``_drain_queue`` (at dequeue, post-admit, and
        post-re-queue) stay consistent, with no second cancellation mechanism
        invented. If a victim was promoted to ``_running`` during the await
        window, ``cancel_op`` falls through to eviction of the running task.

        Returns the number of queued entries cancelled.
        """
        if resource_id is None:
            return 0
        victims = [
            e.task.id for e in self._queued_entries.values()
            if e.resource_id == resource_id
        ]
        cancelled = 0
        for task_id in victims:
            if await self.cancel_op(task_id):
                cancelled += 1
        if cancelled:
            logger.info(
                "gpu-arbiter: cancelled %d queued op(s) for fenced "
                "resource %s", cancelled, resource_id,
            )
        return cancelled

    def queue_snapshot(self) -> list[dict]:
        now = time.time()
        return [
            {"task_id": e.task.id, "capability": e.task.capability.value,
             "op": e.op, "model": e.model, "backend_name": e.backend_name,
             "resource_id": e.resource_id,
             "submitter": e.task.submitter, "priority": e.priority,
             "vram_mb": e.required_vram_mb,
             "queued_seconds": now - e.queued_at,
             "position": self.queue_position(e.task.id)}
            for e in self._ordered_queued()
        ]
