"""Load of each processor core, the same for every thread that asks."""
from __future__ import annotations

import threading
import time

import psutil

_LOCK = threading.Lock()
_LAST: list | None = None
_SHOWN: list[float] = []


def _busy_percent(before, after, shown: float) -> float:
    total = sum(after[:8]) - sum(before[:8])   # guest time (fields 9, 10) is in user time already
    idle = sum(getattr(after, f, 0.0) - getattr(before, f, 0.0) for f in ("idle", "iowait"))
    return round(min(100.0, max(0.0, 100.0 * (total - idle) / total)), 1) if total > 0 else shown


def cpu_loads() -> list[float]:
    """Load of each core since the last call, whichever thread made it.

    psutil.cpu_percent() keeps its last reading per thread, so in a thread of its own the answer is a false 0.
    Asked again before the counters moved, a core keeps the load it had.
    The very first call looks twice, 0.1 s apart: call it off the event loop.
    """
    global _LAST, _SHOWN
    with _LOCK:
        before = _LAST
        if before is None:
            before = psutil.cpu_times(percpu=True)
            time.sleep(0.1)
        after = psutil.cpu_times(percpu=True)
        _LAST = after
        shown = _SHOWN if len(_SHOWN) == len(after) else [0.0] * len(after)
        same = len(before) == len(after)
        _SHOWN = [_busy_percent(*core) for core in zip(before, after, shown)] if same else []
        return list(_SHOWN)
