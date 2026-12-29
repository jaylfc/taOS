"""Keep everything that orders backends in step with the configuration."""
from __future__ import annotations


def apply_priority(app_state, backend: dict, priority: int) -> None:
    """Set ``priority`` on a configured backend, live, without a restart.

    The model gateway sorts ``config.backends`` on every request, so the dict
    is enough for it. The fallback keeps its own sorted list and the backend
    catalog copies the number at each probe, so both are told here.
    """
    backend["priority"] = priority
    fallback = getattr(app_state, "fallback", None)
    if fallback is not None:
        fallback.resort()
    catalog = getattr(app_state, "backend_catalog", None)
    if catalog is not None:
        catalog.set_priority(backend["name"], priority)


async def adopt_backends(app_state, backends: list[dict]) -> None:
    """Point the fallback and the catalog at the entries of a replaced config.

    Both took the list at start-up. Left alone they keep the old dictionaries,
    so a later change to the live ones never reaches them. The catalog is
    changed between probe passes: one under way would write the old entries back.
    """
    fallback = getattr(app_state, "fallback", None)
    if fallback is not None:
        fallback.backends = list(backends)
        fallback.resort()
    catalog = getattr(app_state, "backend_catalog", None)
    if catalog is None:
        return
    async with catalog._lock:
        catalog._backends_config = list(backends)
        configured = {b["name"]: b for b in backends if b.get("name")}
        for entry in catalog.backends():
            backend = configured.get(entry.name)
            if backend is None:
                catalog._entries.pop(entry.name, None)
            else:
                entry.priority = backend.get("priority", 99)
                entry.enabled = backend.get("enabled", True)


async def adopt_live_backends(app_state) -> None:
    """Re-point the catalog and the fallback at the LIVE config's backends.

    The provider CRUD routes mutate ``app.state.config.backends`` in place (add,
    remove, repoint, enable/disable) and save, but the catalog and the fallback
    kept the list they took at start-up, so a change made while the controller
    runs never reached them until a restart. This is the single function the
    routes call after a save so both see the change at once; a request walking
    the old list is not disturbed (``adopt_backends`` assigns a new list and
    mutates the catalog between probe passes).
    """
    config = getattr(app_state, "config", None)
    if config is None:
        return
    await adopt_backends(app_state, config.backends)
