"""Background loop that stops remote browsers nobody uses any more."""
from __future__ import annotations

import asyncio
import logging

from fastapi import FastAPI

logger = logging.getLogger(__name__)


async def browser_reap_loop(app: FastAPI) -> None:
    mgr = app.state.browser_sessions
    cluster = app.state.cluster_manager
    while True:
        try:
            auth_token = getattr(app.state, "browser_worker_auth_token", None)
            reaped = await mgr.reap_idle()  # flips stale running→idle, returns ids
            for sid in reaped:
                try:
                    s = await mgr.get_session(sid)
                    if s and s.get("node") and s.get("container_id"):
                        w = cluster.get_worker(s["node"])
                        if w is not None:
                            await mgr.stop_on_worker(
                                sid, worker_url=w.url, container_id=s["container_id"],
                                auth_token=auth_token, set_status=None,
                            )
                except Exception as _sid_e:
                    logger.warning("browser reap: stop for %s failed: %s", sid, _sid_e)
        except Exception as _e:
            logger.warning("browser reap failed: %s", _e)
        await asyncio.sleep(300)
