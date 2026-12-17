"""The app's one GpuPlacementStore, shared by the placement API and the broker."""
from __future__ import annotations


async def get_placement_store(app):
    store = getattr(app.state, "gpu_placement_store", None)
    if store is None:
        from tinyagentos.gpu_placement_store import GpuPlacementStore

        store = GpuPlacementStore(app.state.data_dir / "gpu_placement.db")
        await store.init()
        app.state.gpu_placement_store = store
    return store


def notify_broker(app) -> None:
    """Tell waiting jobs placement changed. No broker built yet means nothing is waiting."""
    broker = getattr(app.state, "gpu_broker", None)
    if broker is not None:
        broker.notify_placement_changed()
