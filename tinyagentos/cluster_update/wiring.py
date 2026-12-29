"""Start-up of the update plan: made in create_app, started in the lifespan."""
from __future__ import annotations

from tinyagentos.cluster_update.service import ClusterUpdates
from tinyagentos.cluster_update.store import ClusterUpdateStore
from tinyagentos.task_utils import _create_supervised_task


def init_cluster_updates(app, data_dir) -> ClusterUpdateStore:
    app.state.cluster_updates = ClusterUpdates(app, data_dir)
    return app.state.cluster_updates.store


async def start_cluster_updates(app) -> None:
    """After everything else is up: go on with a saved plan, if there is one."""
    updates = app.state.cluster_updates
    await updates.start()
    _create_supervised_task(updates.loop(), app.state._background_tasks)
