"""Clean the live figures a worker sends with its heartbeat (``stats``).

Only the fields named here are kept, each checked on its own: a value that makes no sense becomes ``None``
("cannot be read") and never takes the rest of the report, or the heartbeat, down with it.
"""
from __future__ import annotations

import logging
import math
import time

logger = logging.getLogger(__name__)

_INT_MAX = 2**63 - 1
_warned: set[tuple[str, str]] = set()


def _number(value: object) -> int | float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    if isinstance(value, float) and not math.isfinite(value):
        return None
    return value if abs(value) <= _INT_MAX else None


def _percent(value: object) -> int | float | None:
    n = _number(value)
    return None if n is None else min(100, max(0, n))


def _count(value: object) -> int | None:
    n = _number(value)
    return int(n) if n is not None and n >= 0 else None


def _text(limit: int):
    return lambda value: value[:limit] if isinstance(value, str) else None


def _flag(value: object) -> bool | None:
    return value if isinstance(value, bool) else None


def _loads(value: object) -> list[float] | None:
    if not isinstance(value, list):
        return None
    out = [_number(v) for v in value[:3]]
    return out if out and None not in out else None


def _block(fields: dict):
    def clean(value: object) -> dict | None:
        if not isinstance(value, dict):
            return None
        return {key: check(value[key]) for key, check in fields.items() if key in value}
    return clean


def _rows(fields: dict, limit: int):
    row = _block(fields)

    def clean(value: object) -> list[dict] | None:
        if not isinstance(value, list):
            return None
        return [cleaned for item in value[:limit] if (cleaned := row(item))]
    return clean


_CORE = {"core": _count, "load_percent": _percent}
_STATS = {
    "cpu": _block({
        "cores": _rows({**_CORE, "freq_khz": _count, "min_khz": _count, "max_khz": _count, "governor": _text(32)}, 512),
        "load_avg": _loads,
        "overall_percent": _percent,
    }),
    "memory": _block({
        "total_mb": _count, "used_mb": _count, "available_mb": _count, "percent": _percent,
        "swap_total_mb": _count, "swap_used_mb": _count, "swap_percent": _percent,
    }),
    "npu": _block({"cores": _rows(_CORE, 64), "freq_hz": _count, "type": _text(64), "tops": _number}),
    "gpus": _rows({
        "index": _count, "model": _text(128), "type": _text(64), "load": _percent,
        "vram": _block({"percent": _percent, "used_mb": _count, "total_mb": _count}),
        "temperature": _number, "watts": _number, "freq_hz": _count, "freq_max_hz": _count, "shared_memory": _flag,
    }, 16),
    "thermal": _rows({"name": _text(128), "temp_c": _number}, 64),
    "disk": _rows({"name": _text(256), "used": _count, "total": _count}, 32),
    "network": _rows({"name": _text(64), "rx_bps": _count, "tx_bps": _count, "rx_total": _count, "tx_total": _count}, 64),
}


def clean_device_stats(raw: object, worker: str = "") -> dict | None:
    """The figures with all seven parts, or ``None`` when *raw* is no set of figures at all."""
    if not isinstance(raw, dict):
        return None
    out = {part: clean(raw.get(part)) for part, clean in _STATS.items()}
    for part, value in out.items():
        if value is None and raw.get(part) is not None and (worker, part) not in _warned and len(_warned) < 1000:
            _warned.add((worker, part))
            logger.warning("worker %s: its %s figures make no sense and are left out", worker or "?", part)
    return out


def apply_stats_report(worker: object, stats: dict | None, age_ms: int | None) -> None:
    """Keep the newest figures of *worker* (in memory only). No figures sent = the last ones stay and grow old."""
    if stats is None:
        return
    worker.stats = stats
    worker.stats_sampled_at = time.monotonic() - max(0, int(age_ms or 0)) / 1000.0
