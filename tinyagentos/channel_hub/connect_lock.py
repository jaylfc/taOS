"""Per-key locking and replacement of channel connectors."""
from __future__ import annotations

import logging

from tinyagentos.keyed_lock import KeyedLock

logger = logging.getLogger(__name__)

# One lock per connector key, held across stop-old + start-new + map-assign
# (and around disconnects). Two concurrent connects for the same key would
# otherwise both pop (second gets None), both start, and the loser's
# connector stays alive but unreachable via the map, so it could never be
# stopped.
connect_lock = KeyedLock().hold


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
