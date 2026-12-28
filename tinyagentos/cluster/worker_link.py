"""Controller side of the cluster worker link: the registry of live links.

A paired worker opens one websocket to ``/api/cluster/workers/{name}/link``
(routes/cluster_link.py). Once the in-session controller proof has passed,
the route attaches a :class:`~tinyagentos.cluster.worker_link_session.ControllerLink`
here; ``taos-worker://`` URLs (cluster/worker_link_transport.py) are served
through it. Link state (up/down, since) is separate from the 30 s heartbeat
offline mark.
"""
from __future__ import annotations

import asyncio
import itertools
import logging
import time
from typing import TYPE_CHECKING, Callable

import httpx

from tinyagentos.cluster.link_frames import CLOSE_REPLACED, CLOSE_REVOKED, LinkSettings
from tinyagentos.gpu_broker.errors import EngineError

if TYPE_CHECKING:
    from tinyagentos.cluster.worker_link_session import ControllerLink

logger = logging.getLogger(__name__)

NONCE_WINDOW_S = 300
NONCE_PER_WORKER_MAX = 1_000  # far above one upgrade a second for 10 minutes


class WorkerUnreachable(EngineError, httpx.TransportError):
    """No live link to the worker, or the link dropped mid-request.

    An :class:`EngineError` for the broker and an ``httpx.TransportError`` so
    every existing ``except httpx.HTTPError`` (gateway, ComfyUI client) treats
    it as an unreachable backend instead of a crash.
    """

    def __init__(self, worker: str, reason: str = "no live link"):
        EngineError.__init__(self, f"worker {worker!r} unreachable: {reason}", 503)
        self.worker = worker
        self._request = None


class NonceCache:
    """Signed upgrade nonces seen inside the timestamp window (replay guard).

    Bounded per worker, so one paired worker that reconnects in a loop can
    only exhaust its own allowance, never another worker's.
    """

    def __init__(self, clock: Callable[[], float] = time.time, window_s: float = NONCE_WINDOW_S,
                 per_worker_max: int = NONCE_PER_WORKER_MAX):
        self._clock, self._window, self._max = clock, window_s, per_worker_max
        self._seen: dict[str, dict[str, float]] = {}

    def add(self, worker: str, nonce: str) -> bool:
        """Remember a nonce; False when it was already used (a replay) or this
        worker's allowance is full of live entries (refuse rather than forget)."""
        now = self._clock()
        seen = self._seen.setdefault(worker, {})
        if len(seen) >= self._max:
            seen = self._seen[worker] = {n: t for n, t in seen.items() if t > now}
        if seen.get(nonce, 0) > now or len(seen) >= self._max:
            return False
        seen[nonce] = now + 2 * self._window  # covers +/- skew of the signed timestamp
        return True


class WorkerLinkRegistry:
    def __init__(self, settings: LinkSettings | None = None, proof_builder: Callable[[str], dict] | None = None,
                 clock: Callable[[], float] = time.time):
        self.settings = settings or LinkSettings()
        self._proof_builder = proof_builder
        self._clock = clock
        self.nonces = NonceCache(clock)
        self._links: dict[str, ControllerLink] = {}
        self._state: dict[str, dict] = {}
        self._conn_ids = itertools.count(1)
        self._waiters: list[asyncio.Future] = []

    def new_conn_id(self) -> int:
        return next(self._conn_ids)

    def proof(self, nonce: str) -> dict:
        if self._proof_builder is not None:
            return self._proof_builder(nonce)
        from tinyagentos.hub.identity import build_pairing_proof
        return build_pairing_proof(nonce)

    def attach(self, link: ControllerLink) -> ControllerLink | None:
        """Make ``link`` the worker's live link; returns the link it replaced."""
        old = self._links.get(link.name)
        self._links[link.name] = link
        self._state[link.name] = {"state": "up", "since": self._clock(), "conn_id": link.conn_id}
        if old is not None and old is not link:
            old.fail_all("replaced by a newer link")
            logger.info("worker link %s: conn %s replaced conn %s", link.name, link.conn_id, old.conn_id)
        else:
            old = None
        for fut in self._waiters:
            if not fut.done():
                fut.set_result(None)
        self._waiters = []
        return old

    def detach(self, link: ControllerLink) -> None:
        """Remove ``link`` only if it is still the registered one (a late
        cleanup of a replaced link must not remove its successor)."""
        link.fail_all("link closed")
        if self._links.get(link.name) is link:
            del self._links[link.name]
            self._state[link.name] = {"state": "down", "since": self._clock(), "conn_id": link.conn_id}

    def get(self, name: str) -> ControllerLink | None:
        return self._links.get(name)

    def resolve(self, host: str) -> ControllerLink | None:
        """Find a link by URL host. URL parsing case-folds the host, so match
        case-insensitively and refuse a match that is ambiguous."""
        link = self._links.get(host)
        if link is not None:
            return link
        hits = [v for k, v in self._links.items() if k.casefold() == host.casefold()]
        if len(hits) > 1:
            raise WorkerUnreachable(host, "worker name is ambiguous")
        return hits[0] if hits else None

    async def wait_for(self, host: str, timeout: float | None) -> ControllerLink | None:
        deadline = time.monotonic() + (timeout or 0)
        while True:
            link = self.resolve(host)
            if link is not None:
                return link
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                return None
            fut = asyncio.get_running_loop().create_future()
            self._waiters.append(fut)
            try:
                await asyncio.wait_for(fut, remaining)
            except asyncio.TimeoutError:
                return self.resolve(host)
            finally:
                if fut in self._waiters:
                    self._waiters.remove(fut)

    def state(self, name: str) -> dict:
        return dict(self._state.get(name) or {"state": "down", "since": None, "conn_id": None})

    async def drop(self, name: str, code: int = CLOSE_REVOKED) -> bool:
        """Close a worker's live link (pairing revoked or blocked)."""
        link = self._links.get(name)
        if link is None:
            return False
        self.detach(link)
        await link.close(code)
        return True

    async def close_replaced(self, old: ControllerLink) -> None:
        await old.close(CLOSE_REPLACED)


_registry: WorkerLinkRegistry | None = None


def set_registry(registry: WorkerLinkRegistry) -> None:
    global _registry
    _registry = registry


def get_registry() -> WorkerLinkRegistry:
    """The process registry ``make_http_client`` serves ``taos-worker://`` from."""
    global _registry
    if _registry is None:
        _registry = WorkerLinkRegistry()
    return _registry


def install_registry(server_cfg: dict | None) -> WorkerLinkRegistry:
    """Create this app's registry from ``config.server['worker_link']`` and make it the process one."""
    registry = WorkerLinkRegistry(settings=LinkSettings.from_server_config(server_cfg))
    set_registry(registry)
    return registry
