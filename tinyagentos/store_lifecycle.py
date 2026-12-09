"""Lifecycle helper for SQLite-backed stores.

A ``StoreRegistry`` tracks every ``BaseStore`` constructed during
``create_app()`` and drives their ``init()`` / ``close()`` calls. Independent
``.db`` files are initialised with bounded parallelism (``asyncio.Semaphore(8)``)
while stores that share a ``.db`` file (``projects.db``, ``chat.db``,
``council.db``) are serialised so WAL pragmas and migrations never race.
"""
from __future__ import annotations

import asyncio
import logging
from typing import Iterable, Optional

logger = logging.getLogger(__name__)

_CURRENT_STORE_REGISTRY = None


def set_current_store_registry(registry) -> None:
    global _CURRENT_STORE_REGISTRY
    _CURRENT_STORE_REGISTRY = registry


def get_current_store_registry():
    return _CURRENT_STORE_REGISTRY


class StoreRegistry:
    """Track and lifecycle-manage ``BaseStore`` instances."""

    def __init__(self, concurrency: int = 8):
        self.concurrency = concurrency
        self._semaphore = asyncio.Semaphore(concurrency)
        self._stores: list = []
        self._locks: dict = {}

    @property
    def stores(self):
        return list(self._stores)

    def register(self, store) -> None:
        if store not in self._stores:
            self._stores.append(store)

    def add(self, store) -> None:
        self.register(store)

    def track(self, store) -> None:
        self.register(store)

    def register_store(self, store) -> None:
        self.register(store)

    def _lock_for(self, store):
        path = str(getattr(store, "db_path", store))
        lock = self._locks.get(path)
        if lock is None:
            lock = asyncio.Lock()
            self._locks[path] = lock
        return lock, path

    async def init(self, store=None) -> None:
        """Initialise a single store under the bounded semaphore.

        Stores sharing a ``.db`` file are serialised via a per-path lock.
        """
        if store is None:
            await self.init_all()
            return
        self.register(store)
        lock, _path = self._lock_for(store)
        async with self._semaphore:
            async with lock:
                await store.init()

    async def init_all(self, stores: Optional[Iterable] = None) -> None:
        """Initialise (possibly many) stores in bounded parallel."""
        target = list(stores) if stores is not None else list(self._stores)
        for s in target:
            self.register(s)

        groups: dict = {}
        for s in target:
            path = str(getattr(s, "db_path", s))
            groups.setdefault(path, []).append(s)

        async def run_group(path, group):
            lock = self._locks.get(path)
            if lock is None:
                lock = asyncio.Lock()
                self._locks[path] = lock
            async with self._semaphore:
                for s in group:
                    async with lock:
                        await s.init()

        await asyncio.gather(*(run_group(p, g) for p, g in groups.items()))

    async def close(self, store=None) -> None:
        if store is None:
            await self.close_all()
            return
        try:
            await store.close()
        except Exception:  # noqa: BLE001
            logger.exception("shutdown: close failed for %s", type(store).__name__)
        if store in self._stores:
            self._stores.remove(store)

    async def close_all(self) -> None:
        for store in list(self._stores):
            try:
                await store.close()
            except Exception:  # noqa: BLE001
                logger.exception("shutdown: close failed for %s", type(store).__name__)
        self._stores.clear()

    async def shutdown(self) -> None:
        await self.close_all()

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        await self.close_all()
        return False
