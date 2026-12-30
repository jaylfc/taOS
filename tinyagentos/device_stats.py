"""Live measurements for one device (controller or worker).

One function, ``device_stats``, reads the host's CPU, memory, NPU, GPUs,
thermal zones, mounted drives and network interfaces and returns a plain
dict. It is the single source used by ``GET /api/activity`` (controller)
and by the worker heartbeat (``stats`` field), so every device reports the
same shape.

A figure that cannot be read is ``None``, never ``0``. Measurement is
synchronous and may touch the filesystem and subprocesses; callers on an
event loop must run it in a worker thread.
"""
from __future__ import annotations

import json
import logging
import os
import threading
import time
from dataclasses import asdict, is_dataclass

import psutil

logger = logging.getLogger(__name__)

_CACHE_LOCK = threading.Lock()
_CACHE: dict[str, object] = {
    "key": None,
    "value": None,
    "expires": 0.0,
    "sampled_at": None,
}
_INFLIGHT: dict[str, _Attempt] = {}   # the running measurement of each kind of hardware
_CACHE_TTL = 2.0
_MEASURE_TIMEOUT = 4.0   # longer than one GPU tool may take (system_stats.GPU_TOOL_TIMEOUT)
_BLOCKS = ("cpu", "memory", "npu", "gpus", "thermal", "disk", "network")
_is_absolute = os.path.isabs


def _to_dict(hardware: object) -> dict:
    if hardware is None:
        return {}
    if is_dataclass(hardware) and not isinstance(hardware, type):
        try:
            return asdict(hardware)
        except (TypeError, ValueError):
            return {}
    if isinstance(hardware, dict):
        return hardware
    if hasattr(hardware, "__dict__"):
        try:
            return dict(hardware.__dict__)
        except Exception:
            return {}
    return {}


def _cache_key(hardware: dict) -> str:
    try:
        return json.dumps(hardware, sort_keys=True, default=str)
    except (TypeError, ValueError):
        return repr(hardware)


def _safe(callable_, *args, **kwargs):
    try:
        return callable_(*args, **kwargs)
    except Exception:  # noqa: BLE001 - a broken reader must not kill the whole block
        return None


def _under_home(path: str) -> bool:
    try:
        home = os.path.expanduser("~")
    except Exception:
        home = ""
    if not path:
        return False
    norm = os.path.abspath(path)
    if home and (norm == home or norm.startswith(home + os.sep)):
        return True
    # Also treat common home prefixes defensively.
    return norm.startswith("/home/") or norm.startswith("/Users/")


def _real_drive(partition) -> bool:
    fstype = (getattr(partition, "fstype", "") or "").lower()
    if not fstype:
        return False
    pseudo = {"tmpfs", "devtmpfs", "squashfs", "overlay", "proc", "sysfs",
              "devpts", "cgroup", "cgroup2", "fusectl", "securityfs",
              "pstore", "bpf", "tracefs", "debugfs", "mqueue", "hugetlbfs",
              "ramfs", "fuse.gvfsd-fuse", "autofs", "binfmt_misc"}
    if fstype in pseudo:
        return False
    mount = getattr(partition, "mountpoint", "") or ""
    if not _is_absolute(mount) or os.path.isfile(mount):   # a container gets single files as mounts
        return False
    bad_prefixes = ("/dev", "/proc", "/sys", "/run", "/snap", "/boot/efi")
    for prefix in bad_prefixes:
        if mount == prefix or mount.startswith(prefix + "/"):
            return False
    return True


def _measure(hardware: dict, done: dict) -> dict:
    """Reads one block after the other into *done*."""
    hw = hardware if isinstance(hardware, dict) else {}
    hw_data = hw

    gpu_block = hw_data.get("gpu") if isinstance(hw_data, dict) else None
    gpus_block = hw_data.get("gpus") if isinstance(hw_data, dict) else None
    npu_block = hw_data.get("npu") if isinstance(hw_data, dict) else None

    # CPU
    try:
        load_avg = list(psutil.getloadavg()) if hasattr(psutil, "getloadavg") else None
    except (OSError, AttributeError):
        load_avg = None
    try:
        from tinyagentos.system_stats import get_cpu_per_core

        cpu_cores = _safe(get_cpu_per_core)
        if not isinstance(cpu_cores, list):
            cpu_cores = None
    except Exception:
        cpu_cores = None
    loads = [c["load_percent"] for c in cpu_cores or [] if c.get("load_percent") is not None]
    overall = round(sum(loads) / len(loads), 1) if loads else None
    cpu = {
        "cores": cpu_cores,
        "load_avg": load_avg,
        "overall_percent": overall,
    }

    done["cpu"] = cpu

    # Memory
    try:
        mem = psutil.virtual_memory()
        swap = psutil.swap_memory()
        memory = {
            "total_mb": mem.total // (1024 * 1024),
            "used_mb": mem.used // (1024 * 1024),
            "available_mb": mem.available // (1024 * 1024),
            "percent": mem.percent,
            "swap_total_mb": swap.total // (1024 * 1024),
            "swap_used_mb": swap.used // (1024 * 1024),
            "swap_percent": swap.percent,
        }
    except Exception:
        memory = {
            "total_mb": None,
            "used_mb": None,
            "available_mb": None,
            "percent": None,
            "swap_total_mb": None,
            "swap_used_mb": None,
            "swap_percent": None,
        }

    done["memory"] = memory

    # NPU
    npu_type = npu_block.get("type") if isinstance(npu_block, dict) else None
    npu_tops = npu_block.get("tops") if isinstance(npu_block, dict) else None
    try:
        from tinyagentos.system_stats import get_npu_per_core, get_npu_frequency

        npu_cores = _safe(get_npu_per_core)
        npu_freq = _safe(get_npu_frequency)
    except Exception:
        npu_cores = None
        npu_freq = None
    npu = {
        "cores": npu_cores,
        "freq_hz": npu_freq,
        "type": npu_type,
        "tops": npu_tops,
    }

    done["npu"] = npu

    # Thermal
    try:
        from tinyagentos.system_stats import get_thermal_zones

        thermal = _safe(get_thermal_zones)
    except Exception:
        thermal = None

    done["thermal"] = thermal

    # Disk: all mounted real drives, no paths under a home folder
    disk = None
    try:
        rows: list[dict] = []
        for part in psutil.disk_partitions(all=False):
            mount = getattr(part, "mountpoint", "") or ""
            if _under_home(mount):
                continue
            if not _real_drive(part):
                continue
            try:
                usage = psutil.disk_usage(mount)
            except (OSError, PermissionError):
                continue
            rows.append({
                "name": str(mount),
                "used": int(usage.used),
                "total": int(usage.total),
                "device": str(getattr(part, "device", "") or ""),
            })
        rows.sort(key=lambda r: (len(str(r.get("name") or "")), str(r.get("name") or "")))
        seen: set[str] = set()
        deduped: list[dict] = []
        for row in rows:
            device = row.pop("device")
            if device and device in seen:
                continue
            if device:
                seen.add(device)
            deduped.append(row)
        disk = deduped[:32]
    except Exception:
        disk = None

    done["disk"] = disk

    # Network
    try:
        from tinyagentos.system_stats import get_network_rates

        network = _safe(get_network_rates)
    except Exception:
        network = None

    done["network"] = network

    # GPUs last: their tools are the slow ones, and what was read before them is kept when they take too long
    cards = [g for g in gpus_block if isinstance(g, dict)] if isinstance(gpus_block, list) else []
    if not cards and isinstance(gpu_block, dict) and gpu_block.get("type"):
        cards = [gpu_block]   # a profile from before several cards were known
    done["gpus"] = [_gpu_entry(i, g, {}) for i, g in enumerate(cards)]
    try:
        from tinyagentos.system_stats import get_all_gpu_loads

        loads = _safe(get_all_gpu_loads, [
            {k: g.get(k) for k in ("type", "model", "vram_mb", "pci_address")} for g in cards]) or []
    except Exception:
        loads = []
    loads = [found if isinstance(found, dict) else {} for found in loads] + [{}] * len(cards)
    done["gpus"] = [_gpu_entry(i, g, loads[i]) for i, g in enumerate(cards)]
    return done


def _gpu_entry(index: int, card: dict, found: dict) -> dict:
    def first(*names):
        return next((found[n] for n in names if found.get(n) is not None), None)

    entry = {
        "index": index,
        "model": card.get("model"),
        "type": card.get("type"),
        "load": found.get("load_percent"),
        "vram": {"percent": found.get("vram_percent"), "used_mb": found.get("vram_used_mb"),
                 "total_mb": found.get("vram_total_mb")},
        "temperature": first("temperature", "temp_c", "temperature_c"),
        "watts": first("watts", "power_w", "power_draw_w"),
    }
    entry.update({k: found[k] for k in ("freq_hz", "freq_max_hz", "shared_memory") if found.get(k) is not None})
    return entry


class _Attempt:
    """One measurement. What it has read so far is in ``done``."""

    def __init__(self, hardware: dict, key: str) -> None:
        self.key = key
        self.done: dict = {}
        self.value: dict | None = None
        self.sampled_at: float | None = None
        self.started = time.monotonic()
        self.thread = threading.Thread(target=self._run, args=(hardware,), daemon=True)

    def _run(self, hardware: dict) -> None:
        try:
            value = _measure(hardware, self.done)
        except Exception:  # noqa: BLE001
            logger.exception("device_stats measurement failed")
            value = None
        with _CACHE_LOCK:
            if _INFLIGHT.get(self.key) is self:
                del _INFLIGHT[self.key]
            if isinstance(value, dict) and time.monotonic() - self.started <= _MEASURE_TIMEOUT:   # late = old
                self.keep(value)

    def keep(self, value: dict) -> None:
        """Under the lock: these are the figures of this attempt."""
        self.value, self.sampled_at = value, self.started   # as old as the first figure in it
        _CACHE.update(key=self.key, value=value, sampled_at=self.sampled_at, expires=time.monotonic() + _CACHE_TTL)


def device_sample(hardware: object = None) -> tuple[dict | None, float | None]:
    """Live measurements for *hardware* (a dict or dataclass) and when they were taken (``time.monotonic``).

    Kept for ``_CACHE_TTL`` seconds per distinct hardware input; callers at the same moment share one
    measurement. After ``_MEASURE_TIMEOUT`` seconds the blocks read so far are the answer, the others are
    ``None``. ``(None, None)`` when nothing could be read: never the figures of an earlier look.
    """
    hw = _to_dict(hardware)
    key = _cache_key(hw)
    with _CACHE_LOCK:
        if _CACHE["key"] == key and _CACHE["value"] is not None and time.monotonic() < _CACHE["expires"]:
            return _CACHE["value"], _CACHE["sampled_at"]
        attempt = _INFLIGHT.get(key)
        if attempt is None or not attempt.thread.is_alive():
            attempt = _INFLIGHT[key] = _Attempt(hw, key)
            attempt.thread.start()
        elif attempt.value is not None:   # a reader still hangs: its answer was given, with its real age
            return attempt.value, attempt.sampled_at
    attempt.thread.join(timeout=max(0.0, attempt.started + _MEASURE_TIMEOUT - time.monotonic()))
    with _CACHE_LOCK:
        if attempt.value is None and attempt.done:
            attempt.keep(dict.fromkeys(_BLOCKS) | attempt.done)
        return attempt.value, attempt.sampled_at


def device_stats(hardware: object = None) -> dict | None:
    """The figures of ``device_sample`` without their time."""
    return device_sample(hardware)[0]
