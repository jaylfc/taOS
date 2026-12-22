"""MLX installer guards: one serving lock per event loop, safe app ids."""
from __future__ import annotations

import asyncio
import weakref

#: One serving lock per running event loop. ``_serve_port`` chooses a port from
#: the agents already on disk, and this model's agent only appears once the
#: shipped script has run -- so two Store installs awaited together would read
#: the same (empty) set and both pick the default port. The second server cannot
#: bind a port the first holds, yet its ``GET /v1/models`` probe would still see
#: the FIRST model answering there, i.e. an endpoint reported for a server that
#: serves another model. The controller runs a single process
#: (``uvicorn.run`` with no ``--workers``); the per-loop mapping exists because
#: tests run each case on its own event loop, and an asyncio primitive is bound
#: to the loop that first awaits it.
_serve_locks: weakref.WeakKeyDictionary[asyncio.AbstractEventLoop, asyncio.Lock] = (
    weakref.WeakKeyDictionary()
)


def _serve_lock() -> asyncio.Lock:
    """The MLX serving lock for the running event loop."""
    loop = asyncio.get_running_loop()
    lock = _serve_locks.get(loop)
    if lock is None:
        lock = asyncio.Lock()
        _serve_locks[loop] = lock
    return lock


def _is_safe_app_id(app_id: str) -> bool:
    """True when *app_id* is a single, plain path segment.

    ``app_id`` reaches us from a catalog manifest but names a directory this
    installer creates and later ``rmtree``s, so ``/``, ``\\`` or ``..`` -- which
    could point that delete at a sibling, an ancestor, or the whole ``mlx`` tree
    -- are rejected outright.
    """
    return bool(app_id) and not any(part in app_id for part in ("/", "\\", ".."))
