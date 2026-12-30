"""Load of each processor core, the same for every thread that asks."""
from __future__ import annotations

import threading
import time

import psutil

_LOCK = threading.Lock()
_LAST: list | None = None


def _busy_percent(before, after) -> float:
    total = sum(after[:8]) - sum(before[:8])   # guest time (fields 9, 10) is in user time already
    idle = sum(getattr(after, f, 0.0) - getattr(before, f, 0.0) for f in ("idle", "iowait"))
    return round(min(100.0, max(0.0, 100.0 * (total - idle) / total)), 1) if total > 0 else 0.0


def cpu_loads() -> list[float]:
    """Load of each core since the last call, whichever thread made it.

    psutil.cpu_percent() keeps its last reading per thread, so in a thread of its own the answer is a false 0.
    The very first call looks twice, 0.1 s apart: call it off the event loop.
    """
    global _LAST
    with _LOCK:
        before = _LAST
        if before is None:
            before = psutil.cpu_times(percpu=True)
            time.sleep(0.1)
        after = psutil.cpu_times(percpu=True)
        _LAST = after
    return [_busy_percent(b, a) for b, a in zip(before, after)] if len(before) == len(after) else []
