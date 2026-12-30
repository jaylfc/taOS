from __future__ import annotations

import threading
import time

from tinyagentos import device_stats as _device_stats


class HeartbeatStatsSampler:
    def __init__(self) -> None:
        self._cache: dict | None = None
        self._sampled_at: float | None = None
        self._inflight: threading.Thread | None = None
        self._last_attempt: float = 0.0
        self._lock = threading.Lock()

    def maybe_start(self, hardware: object) -> tuple[dict | None, int | None]:
        now = time.monotonic()
        with self._lock:
            inflight_alive = self._inflight is not None and self._inflight.is_alive()
            due = self._sampled_at is None or (now - self._sampled_at) >= 5.0
            can_start = due and not inflight_alive and (now - self._last_attempt) >= 5.0
            if can_start:
                self._last_attempt = now

                def _run() -> None:
                    try:
                        value, measured_at = _device_stats.device_sample(hardware)
                    except Exception:  # noqa: BLE001
                        value = measured_at = None
                    with self._lock:
                        if isinstance(value, dict) and measured_at is not None:
                            self._cache = value
                            self._sampled_at = measured_at
                        self._inflight = None

                thread = threading.Thread(target=_run, daemon=True)
                self._inflight = thread
                thread.start()

            cache = self._cache
            sampled_at = self._sampled_at
        if not isinstance(cache, dict) or sampled_at is None:
            return None, None
        age_ms = max(0, int((time.monotonic() - sampled_at) * 1000))
        return cache, age_ms
