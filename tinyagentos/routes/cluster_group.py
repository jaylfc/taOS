"""Cluster-family router group (tsk-iwcu2s rework, lead msg 9797 option (b)).

Also registers the cluster worker link websocket (routes/cluster_link.py).

The cluster, drain and lock-feed routers are registered together so
routes/__init__.py makes one plain call instead of holding semicolon
statement-joins to meet the size ratchet. The drain router moved here from its
own inline include (it shared a semicolon-joined line with the lock-feed
router on #4781 and with the cluster router's neighbour).

The drain middleware wiring (wire_drain) also moved here: it was a semicolon
join on app.py:2285 (dev's pre-existing miss, lead msg 9797). wire_drain must
run AFTER every other add_middleware call so DrainMiddleware stays outermost;
include_cluster_routers is called from register_all_routers, which create_app
invokes last, so that ordering holds. It also seeds app.state._draining before
the drain router is included, so the router never sees an unseeded state.
"""
from __future__ import annotations

from fastapi import FastAPI


def include_cluster_routers(app: FastAPI, deps: list) -> None:
    """Wire the drain middleware, then register the cluster, drain and
    lock-feed routers with the CSRF deps."""
    from tinyagentos.middleware.drain import wire_drain

    # Seed app.state._draining / _drain_in_flight / _drain_starts and add the
    # DrainMiddleware (outermost). Safe here: create_app calls this after all
    # other add_middleware calls, and nothing between the old site and here
    # touches the drain state (verified on the rework branch).
    wire_drain(app)

    from tinyagentos.routes.cluster import router as cluster_router
    from tinyagentos.routes.drain import router as drain_router
    from tinyagentos.routes.lock_feed import router as lock_feed_router

    app.include_router(cluster_router, dependencies=deps)
    app.include_router(drain_router, dependencies=deps)
    from tinyagentos.routes.cluster_update import router as cluster_update_router
    app.include_router(cluster_update_router, dependencies=deps)
    app.include_router(lock_feed_router, dependencies=deps)
    # The worker link websocket takes no CSRF deps: its HMAC upgrade check and
    # in-session challenge (routes/cluster_link.py) are its only gate.
    from tinyagentos.routes.cluster_link import router as cluster_link_router
    app.include_router(cluster_link_router)