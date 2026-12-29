"""Keep everything that orders backends in step with the configuration."""
from __future__ import annotations

from tinyagentos.task_utils import _create_supervised_task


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


def adopt_live_backends(app_state) -> None:
    """Tell the fallback and the catalog that a provider was added, changed or removed.

    The fallback has the new list at once. The catalog follows in the background,
    with a probe right away: it is locked while it asks every backend, and a save
    must not wait for a slow one.
    """
    fallback = getattr(app_state, "fallback", None)
    if fallback is not None:
        fallback.backends = list(app_state.config.backends)
        fallback.resort()
    catalog = getattr(app_state, "backend_catalog", None)
    if catalog is not None:
        _create_supervised_task(_follow(app_state, catalog), app_state._background_tasks)


async def _follow(app_state, catalog) -> None:
    await adopt_backends(app_state, app_state.config.backends)
    await catalog.refresh()
