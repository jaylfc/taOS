"""Scheduler -- dispatcher across registered Resources.

Phase 1 is deliberately minimal: tasks are routed synchronously in the
order of their preferred_resources list, the first resource that passes
admission runs it, and every dispatch is recorded to a bounded history
for the Activity app.

Phase 2 adds per-resource priority queues with task aging and
max_wait_ms enforcement.
"""
from __future__ import annotations

import asyncio
import collections
import logging
import time
from typing import TYPE_CHECKING, Optional

from tinyagentos.scheduler.resource import Resource
from tinyagentos.scheduler.types import (
    NoResourceAvailableError,
    ResourceRef,
    Task,
    TaskRecord,
    TaskStatus,
)

if TYPE_CHECKING:
    from tinyagentos.scheduler.history_store import HistoryStore

logger = logging.getLogger(__name__)

HISTORY_MAX = 500


class _QueueItem:
    """A task waiting in a resource queue with its effective priority."""

    __slots__ = ("task", "ref", "enqueued_at", "future")

    def __init__(self, task: Task, ref, enqueued_at: float):
        self.task = task
        self.ref = ref
        self.enqueued_at = enqueued_at
        self.future: asyncio.Future = asyncio.get_running_loop().create_future()

    def priority_key(self, now: float) -> tuple[int, float]:
        """Sort key for priority queue: (effective_priority, enqueued_at).

        Lower effective_priority wins (higher priority). Ties broken by FIFO.
        """
        return (self.task.effective_priority(now), self.enqueued_at)

    def __lt__(self, other: "_QueueItem") -> bool:
        # PriorityQueue uses __lt__ for ordering. We need a stable comparison.
        # Since we can't access 'now' here, we rely on the heap storing
        # (priority_key, item) tuples instead of raw items.
        return False


class Scheduler:
    """Registers Resources and dispatches Tasks.

    Thread/loop model: in-process with the main FastAPI app, asyncio-native.
    Task submission is async and returns when the task has actually run
    (or raised). This makes the caller's code read linearly:

        result = await scheduler.submit(task)
    """

    def __init__(self, history_store: "HistoryStore | None" = None):
        self._resources: dict[str, Resource] = {}
        self._history: collections.deque[TaskRecord] = collections.deque(maxlen=HISTORY_MAX)
        self._history_store = history_store
        self._lock = asyncio.Lock()
        self._submitted = 0
        self._rejected = 0
        self._errors = 0
        self._completed = 0
        # Phase 2: per-resource priority queues and workers
        self._queues: dict[str, asyncio.PriorityQueue] = {}
        self._workers: dict[str, asyncio.Task] = {}
        self._shutdown = False

    def _persist_terminal(self, record: TaskRecord) -> None:
        """Fire-and-forget write to the persistent history store.

        Called from the submit path on terminal transitions. If no store
        is wired up (tests, startup race) this is a no-op. Failures are
        logged by the store itself and never propagate to the caller.
        """
        if self._history_store is None:
            return
        try:
            asyncio.create_task(
                self._history_store.record_terminal(record),
                name=f"scheduler-history-{record.task_id}",
            )
        except RuntimeError:
            # No running loop (e.g. being called from a sync test)
            pass

    def register(self, resource: Resource) -> None:
        """Add a resource. Safe to call during startup only."""
        if resource.name in self._resources:
            logger.warning("Re-registering resource %s", resource.name)
        self._resources[resource.name] = resource
        # Initialize queue and worker for this resource
        self._queues[resource.name] = asyncio.PriorityQueue()
        self._workers[resource.name] = asyncio.create_task(
            self._queue_worker(resource.name), name=f"scheduler-queue-{resource.name}"
        )
        logger.info(
            "scheduler: registered resource %s (%s/%s/%s, concurrency=%d)",
            resource.name,
            resource.signature.platform,
            resource.signature.runtime,
            resource.signature.runtime_version or "any",
            resource.concurrency,
        )

    async def _queue_worker(self, resource_name: str) -> None:
        """Background worker that processes a resource's priority queue."""
        queue = self._queues[resource_name]
        resource = self._resources.get(resource_name)
        if resource is None:
            return

        while not self._shutdown:
            try:
                # Wait for the next item with the highest effective priority
                # We store (priority_key, sequence, item) to ensure FIFO tiebreaking
                priority_key, seq, item = await queue.get()
                if self._shutdown:
                    break

                task = item.task
                ref = item.ref

                # Re-check admission (resource state may have changed)
                admitted, reason = resource.can_admit(task)
                if not admitted:
                    # Re-queue with updated priority (aging will have increased it)
                    now = time.time()
                    new_key = item.priority_key(now)
                    await queue.put((new_key, seq, item))
                    # Brief sleep to avoid busy loop if resource stays unavailable
                    await asyncio.sleep(0.01)
                    continue

                # Check max_wait_ms: if we've waited longer than the hint, skip to next resource
                if ref.max_wait_ms is not None:
                    waited_ms = (time.time() - item.enqueued_at) * 1000
                    if waited_ms >= ref.max_wait_ms:
                        # Don't run on this resource; let the submit path try the next one
                        # We signal this by setting a special result on the future
                        item.future.set_result(("__max_wait_exceeded__", None))
                        queue.task_done()
                        continue

                # Run the task
                item.future.set_result(await resource.run(task))
                queue.task_done()

            except asyncio.CancelledError:
                break
            except Exception as exc:  # noqa: BLE001
                logger.exception("scheduler: queue worker for %s error", resource_name)
                # Don't crash the worker; brief pause then continue
                await asyncio.sleep(0.1)

    def resources(self) -> list[Resource]:
        return list(self._resources.values())

    def get_resource(self, name: str) -> Optional[Resource]:
        return self._resources.get(name)

    async def submit(self, task: Task) -> object:
        """Dispatch a task to the first admitted preferred resource.

        If ``task.preferred_resources`` is empty, the scheduler auto-routes
        by ``(lowest tier, best benchmark score)``, GPU before NPU before
        CPU, with benchmark scores breaking ties within a tier once the
        benchmark store has data for the (resource, capability) pair.

        If a preferred resource is at capacity and the task has a
        ``max_wait_ms`` hint on that resource, the task is enqueued and
        waits up to that duration for a slot. Aging increases the task's
        effective priority while it waits.

        Raises :class:`NoResourceAvailableError` if no resource can run it.
        """
        self._submitted += 1
        record = TaskRecord(
            task_id=task.id,
            capability=task.capability.value,
            submitter=task.submitter,
            priority=int(task.priority),
            resource=None,
            status=TaskStatus.QUEUED,
            submitted_at=task.submitted_at,
        )
        self._history.append(record)

        # Build the candidate order. If the caller supplied explicit
        # preferred_resources we honour that order. Otherwise we
        # auto-route by (tier, benchmark score).
        if task.preferred_resources:
            candidates = [
                self._resources.get(ref.name) for ref in task.preferred_resources
            ]
            # Keep explicit ref order but filter out unknowns, which we
            # still record in `tried` so observability is honest.
            ordered: list = []
            tried: list[str] = []
            for ref, resource in zip(task.preferred_resources, candidates):
                if resource is None:
                    tried.append(f"{ref.name}=unknown")
                    continue
                ordered.append((resource, ref))
        else:
            # Auto-route: every resource that might admit the task, sorted
            # by (tier, -score). Lower tier wins; higher score wins ties.
            ordered_with_key: list[tuple[int, float, "Resource", str]] = []
            tried = []
            for resource in self._resources.values():
                if task.capability.value not in resource.capabilities:
                    # Not ready right now (backend-driven), admission would
                    # reject. Include in the tried list so the error is clear.
                    tried.append(
                        f"{resource.name}=capability '{task.capability.value}' not loaded"
                    )
                    continue
                score = resource.score_for(task.capability.value, None) or 0.0
                ordered_with_key.append(
                    (resource.tier, -score, resource, resource.name)
                )
            ordered_with_key.sort(key=lambda x: (x[0], x[1]))
            ordered = [(r, ResourceRef(name)) for _, _, r, name in ordered_with_key]

        # Sequence number for FIFO tiebreaking in priority queue
        seq = 0

        for resource, ref in ordered:
            # Try immediate admission
            admitted, reason = resource.can_admit(task)
            if admitted:
                # Found a home, run it immediately
                record.resource = resource.name
                record.status = TaskStatus.RUNNING
                record.started_at = time.time()
                try:
                    result, elapsed = await resource.run(task)
                    record.status = TaskStatus.COMPLETE
                    record.completed_at = time.time()
                    record.elapsed_seconds = elapsed
                    self._completed += 1
                    self._persist_terminal(record)
                    return result
                except Exception as exc:  # noqa: BLE001, propagate after recording
                    record.status = TaskStatus.ERROR
                    record.completed_at = time.time()
                    record.error = str(exc)
                    self._errors += 1
                    logger.exception(
                        "scheduler: task %s on %s raised", task.id, resource.name
                    )
                    self._persist_terminal(record)
                    raise

            # Not admitted - check if we should queue with max_wait_ms
            if ref.max_wait_ms is not None and ref.max_wait_ms > 0:
                queue = self._queues.get(resource.name)
                if queue is not None:
                    # Enqueue and wait for the worker to run it or time out
                    enqueued_at = time.time()
                    item = _QueueItem(task, ref, enqueued_at)
                    now = time.time()
                    priority_key = item.priority_key(now)
                    await queue.put((priority_key, seq, item))
                    seq += 1

                    # Wait for the future to complete (either task runs or max_wait exceeded)
                    try:
                        result = await asyncio.wait_for(
                            item.future, timeout=ref.max_wait_ms / 1000.0
                        )
                    except asyncio.TimeoutError:
                        # Timeout - try next resource
                        tried.append(f"{resource.name}=max_wait_ms exceeded")
                        # Try to remove from queue (best effort)
                        # The worker will also check max_wait_ms on pop
                        continue

                    if result == ("__max_wait_exceeded__", None):
                        tried.append(f"{resource.name}=max_wait_ms exceeded")
                        continue

                    # Task completed successfully
                    result_obj, elapsed = result
                    record.resource = resource.name
                    record.status = TaskStatus.COMPLETE
                    record.completed_at = time.time()
                    record.elapsed_seconds = elapsed
                    self._completed += 1
                    self._persist_terminal(record)
                    return result_obj

            # Not admitted and no max_wait_ms (or max_wait_ms=0): try next resource
            tried.append(f"{resource.name}={reason}")

        # No resource accepted
        record.status = TaskStatus.REJECTED
        record.completed_at = time.time()
        record.error = "; ".join(tried) or "no preferred resources"
        self._rejected += 1
        self._persist_terminal(record)
        raise NoResourceAvailableError(
            f"no resource can run {task.capability.value} "
            f"(submitter={task.submitter}, tried: {record.error})"
        )

    def history(self, limit: int = 100) -> list[TaskRecord]:
        """Most recent in-memory task records, newest first.

        Bounded by HISTORY_MAX, for older records use
        :meth:`history_since` which reads from the persistent store.
        """
        return list(self._history)[-limit:][::-1]

    async def history_since(self, timestamp: float, limit: int = 500) -> list[dict]:
        """Persistent history query, returns dicts, newest first.

        Reads from the :class:`HistoryStore` if one is wired up, empty
        list otherwise. Use ``history()`` for the in-memory hot path
        (running tasks, very recent completions) and ``history_since``
        for trend windows that exceed the deque cap.
        """
        if self._history_store is None:
            return []
        return await self._history_store.since(timestamp, limit=limit)

    def stats(self) -> dict:
        active = sum(r.in_flight for r in self._resources.values())
        queue_depths = {
            name: q.qsize() for name, q in self._queues.items()
        }
        return {
            "submitted": self._submitted,
            "completed": self._completed,
            "errors": self._errors,
            "rejected": self._rejected,
            "active": active,
            "queue_depths": queue_depths,
            "resources": [
                {
                    "name": r.name,
                    "platform": r.signature.platform,
                    "runtime": r.signature.runtime,
                    "runtime_version": r.signature.runtime_version,
                    "concurrency": r.concurrency,
                    "in_flight": r.in_flight,
                    "tier": r.tier,
                    "capabilities": sorted(r.capabilities),
                    "potential_capabilities": sorted(r.potential_capabilities),
                }
                for r in self._resources.values()
            ],
        }

    async def shutdown(self) -> None:
        """Stop all queue workers."""
        self._shutdown = True
        for worker in self._workers.values():
            worker.cancel()
        if self._workers:
            await asyncio.gather(*self._workers.values(), return_exceptions=True)
        self._workers.clear()
        self._queues.clear()
