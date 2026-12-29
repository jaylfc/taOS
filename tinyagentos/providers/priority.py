"""Apply a changed provider priority to everything that orders backends."""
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
