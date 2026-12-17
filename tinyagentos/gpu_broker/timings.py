"""Per-phase monotonic timing for a GPU queue job.

Every phase is recorded against a single monotonic clock so the deltas add up
to the job's wall time. ``run_ms`` excludes the preempted/paused intervals
(kept as ``preempted`` [[start, stop], ...]) so a bench can subtract swap and
wait time and compare pure engine time across runs.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


def _monotonic() -> float:
    from time import monotonic

    return monotonic()


@dataclass
class JobTimings:
    # -- instants (monotonic seconds; None until the phase happened) ---------
    submitted: float | None = None
    admitted: float | None = None
    unload_start: dict[str, float] = field(default_factory=dict)
    unload_end: dict[str, float] = field(default_factory=dict)
    load_start: float | None = None
    load_end: float | None = None
    ready: float | None = None
    run_start: float | None = None
    run_end: float | None = None
    free_start: float | None = None
    free_end: float | None = None
    reload_start: dict[str, float] = field(default_factory=dict)
    reload_end: dict[str, float] = field(default_factory=dict)
    # preempted/paused intervals as [[start, stop], ...] in the same clock
    preempted: list[list[float]] = field(default_factory=list)
    # -- computed deltas in ms (filled by commit) ----------------------------
    wait_queue_ms: float | None = None
    wait_engine_held_ms: float | None = None
    unload_ms: dict[str, float] = field(default_factory=dict)
    load_ms: float | None = None
    ready_ms: float | None = None
    run_ms: float | None = None
    free_ms: float | None = None
    reload_ms: dict[str, float] = field(default_factory=dict)
    # -- engine identity recorded at job start -------------------------------
    engine_name: str | None = None
    engine_version: str | None = None
    engine_config_hash: str | None = None

    def commit(self) -> None:
        """Compute every delta from the recorded instants."""
        if self.submitted is not None and self.admitted is not None:
            self.wait_queue_ms = (self.admitted - self.submitted) * 1000.0
        for name, start in self.unload_start.items():
            end = self.unload_end.get(name)
            if end is not None:
                self.unload_ms[name] = (end - start) * 1000.0
        if self.load_start is not None and self.load_end is not None:
            self.load_ms = (self.load_end - self.load_start) * 1000.0
        if self.admitted is not None and self.ready is not None:
            self.ready_ms = (self.ready - self.admitted) * 1000.0
        if self.run_start is not None and self.run_end is not None:
            self.run_ms = self.run_excluding_preempted_ms()
        if self.free_start is not None and self.free_end is not None:
            self.free_ms = (self.free_end - self.free_start) * 1000.0
        for name, start in self.reload_start.items():
            end = self.reload_end.get(name)
            if end is not None:
                self.reload_ms[name] = (end - start) * 1000.0

    def run_excluding_preempted_ms(self) -> float | None:
        """run window minus preempted/paused intervals inside it."""
        if self.run_start is None or self.run_end is None:
            return None
        window = (self.run_end - self.run_start) * 1000.0
        removed = 0.0
        for start, stop in self.preempted:
            lo = max(start, self.run_start)
            hi = min(stop, self.run_end)
            if hi > lo:
                removed += (hi - lo) * 1000.0
        return max(0.0, window - removed)

    def to_dict(self) -> dict[str, Any]:
        self.commit()
        return {
            "submitted": self.submitted,
            "admitted": self.admitted,
            "wait_queue_ms": self.wait_queue_ms,
            "wait_engine_held_ms": self.wait_engine_held_ms,
            "unload_ms": self.unload_ms,
            "load_ms": self.load_ms,
            "ready_ms": self.ready_ms,
            "run_ms": self.run_ms,
            "run_window_ms": (self.run_end - self.run_start) * 1000.0
            if self.run_start is not None and self.run_end is not None
            else None,
            "free_ms": self.free_ms,
            "reload_ms": self.reload_ms,
            "preempted": [list(iv) for iv in self.preempted],
            "engine_name": self.engine_name,
            "engine_version": self.engine_version,
            "engine_config_hash": self.engine_config_hash,
        }
