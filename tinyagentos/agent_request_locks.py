"""Per-request and per-agent lock registries for agent request handling.

The request lock serialises approve/deny/use-existing and the expiry sweep for
one auth/scope request. Entries are reference-counted by holders AND waiters,
so a cancelled waiter cannot unregister a lock that another caller still holds.

The assignment lock serialises grant/membership writes for one canonical agent
across use-existing, direct assignment, and approval reuse. It is re-entrant
per asyncio task so a caller can hold it across snapshot -> write -> rollback
while the inner add_agent_to_project() helper re-enters it.
"""
from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
from typing import AsyncIterator, Optional

from fastapi import Request


class _RequestEntry:
    __slots__ = ("lock", "users")

    def __init__(self) -> None:
        self.lock = asyncio.Lock()
        self.users = 0


def _request_registry(request: Request) -> dict[str, _RequestEntry]:
    registry = getattr(request.app.state, "_approve_lock_registry", None)
    if registry is None:
        registry = {}
        request.app.state._approve_lock_registry = registry
    return registry


@asynccontextmanager
async def approve_lock(request: Request, request_id: str) -> AsyncIterator[None]:
    """Hold the per-request lock, keeping the registry entry alive for waiters."""
    registry = _request_registry(request)
    entry = registry.get(request_id)
    if entry is None:
        entry = _RequestEntry()
        registry[request_id] = entry
    entry.users += 1
    try:
        await entry.lock.acquire()
        try:
            yield
        finally:
            entry.lock.release()
    finally:
        entry.users -= 1
        if entry.users == 0 and registry.get(request_id) is entry:
            registry.pop(request_id, None)


def get_request_lock(request: Request, request_id: str) -> asyncio.Lock:
    """Compatibility accessor for tests/legacy callers; production uses approve_lock."""
    registry = _request_registry(request)
    entry = registry.get(request_id)
    if entry is None:
        entry = _RequestEntry()
        registry[request_id] = entry
    return entry.lock


class _AssignmentEntry:
    __slots__ = ("lock", "users", "owner", "depth")

    def __init__(self) -> None:
        self.lock = asyncio.Lock()
        self.users = 0
        self.owner: Optional[asyncio.Task] = None
        self.depth = 0


def _assignment_registry(request: Request) -> dict[str, _AssignmentEntry]:
    registry = getattr(request.app.state, "_assignment_lock_registry", None)
    if registry is None:
        registry = {}
        request.app.state._assignment_lock_registry = registry
    return registry


@asynccontextmanager
async def assignment_lock(request: Request, canonical_id: str) -> AsyncIterator[None]:
    """Serialise project assignment writes for one canonical agent identity."""
    registry = _assignment_registry(request)
    entry = registry.get(canonical_id)
    if entry is None:
        entry = _AssignmentEntry()
        registry[canonical_id] = entry
    task = asyncio.current_task()
    if entry.owner is task:
        entry.depth += 1
        try:
            yield
        finally:
            entry.depth -= 1
        return
    entry.users += 1
    try:
        await entry.lock.acquire()
        entry.owner = task
        entry.depth = 1
        try:
            yield
        finally:
            entry.depth = 0
            entry.owner = None
            entry.lock.release()
    finally:
        entry.users -= 1
        if entry.users == 0 and registry.get(canonical_id) is entry:
            registry.pop(canonical_id, None)


async def settle_shielded(coro):
    """Await *coro* in its own task, surviving outer cancellation.

    Returns ``(result, was_cancelled)`` after the inner task settles. Used for
    decision commits so a cancellation arriving while SQLite is committing
    cannot make callers roll back an assignment whose refusal/acceptance
    actually committed.
    """
    task = asyncio.ensure_future(coro)
    was_cancelled = False
    while not task.done():
        try:
            await asyncio.shield(task)
        except asyncio.CancelledError:
            was_cancelled = True
    return task.result(), was_cancelled
