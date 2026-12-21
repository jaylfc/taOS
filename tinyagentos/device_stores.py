"""Device-family stores holder (tsk-iwcu2s rework, lead msg 9797 option (a)).

DeviceStore and the lock-feed token store are opened, initialised (under the
store registry in the app lifespan) and closed together, so they live in one
small holder instead of being wired inline in app.py with semicolon
statement-joins to meet the size ratchet. Construct with open_device_stores,
close with DeviceStores.close, and publish both onto app.state with
DeviceStores.attach_to.
"""
from __future__ import annotations

from pathlib import Path

from tinyagentos.device_store import DeviceStore
from tinyagentos.lock_feed_store import LockFeedTokenStore

#: Re-exported so app.py can name LockFeedTokenStore for the store-wiring
#: gate's name check without a second import (lead msg 9797).
__all__ = ["DeviceStores", "LockFeedTokenStore", "open_device_stores"]


class DeviceStores:
    """The device-family stores, opened and closed as a unit."""

    def __init__(self, device: DeviceStore, lock_feed: LockFeedTokenStore) -> None:
        self.device = device
        self.lock_feed = lock_feed

    async def close(self) -> None:
        """Close both stores. Idempotent; the shutdown backstop also closes any
        store that registered itself, so a double close is a harmless no-op."""
        await self.device.close()
        await self.lock_feed.close()

    def attach_to(self, app) -> None:
        """Publish both stores onto app.state under the names the routes read
        (routes/lock_feed.py reads request.app.state.lock_feed_store)."""
        app.state.device_store = self.device
        app.state.lock_feed_store = self.lock_feed


def open_device_stores(data_dir: Path) -> DeviceStores:
    """Open the device + lock-feed stores. Schema init runs under the store
    registry in the app lifespan, not here."""
    return DeviceStores(
        DeviceStore(data_dir / "devices.db"),
        LockFeedTokenStore(data_dir / "lock_feed_tokens.db"),
    )