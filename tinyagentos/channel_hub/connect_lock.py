"""Per-key locking and replacement of channel connectors."""
from __future__ import annotations

import asyncio
import logging
from contextlib import asynccontextmanager

logger = logging.getLogger(__name__)

# One lock per connector key, held across stop-old + start-new + map-assign
# (and around disconnects). Two concurrent connects for the same key would
# otherwise both pop (second gets None), both start, and the loser's
# connector stays alive but unreachable via the map, so it could never be
# stopped. Refcounted so an entry is evicted once no task holds or awaits it
# (the map must not grow forever); the bookkeeping has no awaits, so it is
# atomic under asyncio's single-threaded scheduling.
_connect_locks: dict[str, asyncio.Lock] = {}
_connect_lock_refs: dict[str, int] = {}


@asynccontextmanager
async def connect_lock(connector_key: str):
    _connect_lock_refs[connector_key] = _connect_lock_refs.get(connector_key, 0) + 1
    lock = _connect_locks.setdefault(connector_key, asyncio.Lock())
    try:
        async with lock:
            yield
    finally:
        remaining = _connect_lock_refs[connector_key] - 1
        if remaining:
            _connect_lock_refs[connector_key] = remaining
        else:
            del _connect_lock_refs[connector_key]
            _connect_locks.pop(connector_key, None)


async def stop_prior_connector(connectors: dict, connector_key: str) -> None:
    """Stop and drop any prior connector under this key. Reconnecting (e.g.
    after a token rotation) must not silently orphan the previous connector's
    background task/client.

    The pop happens before the await on purpose: callers hold the per-key
    connect lock, so nothing can observe the gap, and the caller is about to
    overwrite the slot with a fresh connector either way. If stop() raises,
    the old connector's task may live until process restart; that is logged
    loudly rather than blocking the reconnect, because keeping a broken
    connector registered would be strictly worse."""
    old = connectors.pop(connector_key, None)
    if old is not None and hasattr(old, "stop"):
        try:
            await old.stop()
        except Exception:
            logger.error(
                "channel-hub: failed to stop prior %s connector on reconnect; "
                "its background task may persist until restart",
                connector_key,
                exc_info=True,
            )
