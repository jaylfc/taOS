"""GPU fields of the worker heartbeat.

Two views travel on every heartbeat:

* the legacy single figure (``free_vram_mb`` / ``used_vram_mb``) that older
  controllers and the node-level schedulers read;
* the per-card list (``gpu_devices``, tsk-3whzhd) that lease admission reads,
  with the age of its sample so the controller can date it on its own clock.

``None`` (not 0) when a probe is unavailable, so the controller can tell
"unknown" apart from "no VRAM free".
"""
from __future__ import annotations

import time


def _age_ms(sampled_at: float | None) -> int | None:
    if sampled_at is None:
        return None
    # Clamp: a sample can never be younger than now.
    return max(0, int((time.time() - sampled_at) * 1000))


def gpu_heartbeat_fields(hardware: dict | None) -> dict:
    """The heartbeat's GPU keys for this worker, probed now."""
    # Module attributes, not names bound at import, so tests can patch them.
    from tinyagentos.cluster import gpu_device_probe, worker_capacity

    vram = worker_capacity.gpu_vram_snapshot()
    cards = gpu_device_probe.gpu_devices_snapshot(hardware)
    return {
        "free_vram_mb": vram["free_vram_mb"] if vram else None,
        "used_vram_mb": vram["used_vram_mb"] if vram else None,
        # Age since the sample was taken, so the controller does not
        # over-admit during heartbeat transit.
        "vram_sampled_age_ms": _age_ms(vram.get("sampled_at", time.time())) if vram else None,
        "gpu_devices": cards["devices"] if cards else None,
        "gpu_devices_age_ms": _age_ms(cards["sampled_at"]) if cards else None,
    }
