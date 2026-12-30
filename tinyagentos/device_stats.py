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
    "inflight": None,
    "inflight_key": None,
    "sampled_at": None,
}
_CACHE_TTL = 2.0
_MEASURE_TIMEOUT = 2.0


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
    if not mount.startswith("/") or os.path.isfile(mount):   # a container gets single files as mounts
        return False
    bad_prefixes = ("/dev", "/proc", "/sys", "/run", "/snap", "/boot/efi")
    for prefix in bad_prefixes:
        if mount == prefix or mount.startswith(prefix + "/"):
            return False
    return True


def _measure(hardware: dict) -> dict:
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

    # GPUs
    gpus_for_stats = []
    if isinstance(gpus_block, list):
        for g in gpus_block:
            if isinstance(g, dict):
                gpus_for_stats.append({
                    "type": g.get("type"),
                    "model": g.get("model"),
                    "vram_mb": g.get("vram_mb"),
                    "pci_address": g.get("pci_address"),
                })
    if not gpus_for_stats and isinstance(gpu_block, dict):
        gt = gpu_block.get("type")
        if gt:
            gpus_for_stats = [{"type": gt}]

    try:
        from tinyagentos.system_stats import get_all_gpu_loads

        gpu_loads = _safe(get_all_gpu_loads, gpus_for_stats) or []
    except Exception:
        gpu_loads = []

    gpus = []
    if isinstance(gpus_block, list):
        for i, g in enumerate(gpus_block):
            if not isinstance(g, dict):
                continue
            load_info = gpu_loads[i] if i < len(gpu_loads) and isinstance(gpu_loads[i], dict) else {}
            load_percent = load_info.get("load_percent")
            vram_percent = load_info.get("vram_percent")
            vram_used_mb = load_info.get("vram_used_mb")
            vram_total_mb = load_info.get("vram_total_mb")
            temperature = load_info.get("temperature")
            if temperature is None:
                temperature = load_info.get("temp_c")
            if temperature is None:
                temperature = load_info.get("temperature_c")
            watts = load_info.get("watts")
            if watts is None:
                watts = load_info.get("power_w")
            if watts is None:
                watts = load_info.get("power_draw_w")
            entry = {
                "index": i,
                "model": g.get("model"),
                "type": g.get("type"),
                "load": load_percent,
                "vram": {
                    "percent": vram_percent,
                    "used_mb": vram_used_mb,
                    "total_mb": vram_total_mb,
                },
                "temperature": temperature,
                "watts": watts,
            }
            if load_info.get("freq_hz") is not None:
                entry["freq_hz"] = load_info.get("freq_hz")
            if load_info.get("freq_max_hz") is not None:
                entry["freq_max_hz"] = load_info.get("freq_max_hz")
            if load_info.get("shared_memory") is not None:
                entry["shared_memory"] = load_info.get("shared_memory")
            gpus.append(entry)
    elif isinstance(gpu_block, dict) and gpu_block.get("type"):
        gpus.append({
            "index": 0,
            "model": gpu_block.get("model"),
            "type": gpu_block.get("type"),
            "load": None,
            "vram": {"percent": None, "used_mb": None, "total_mb": None},
            "temperature": None,
            "watts": None,
        })

    # Thermal
    try:
        from tinyagentos.system_stats import get_thermal_zones

        thermal = _safe(get_thermal_zones)
    except Exception:
        thermal = None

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

    # Network
    try:
        from tinyagentos.system_stats import get_network_rates

        network = _safe(get_network_rates)
    except Exception:
        network = None

    return {
        "cpu": cpu,
        "memory": memory,
        "npu": npu,
        "gpus": gpus,
        "thermal": thermal,
        "disk": disk,
        "network": network,
    }


def device_stats(hardware: object = None) -> dict | None:
    """Return live measurements for *hardware* (a dict or dataclass).

    Cached for ``_CACHE_TTL`` seconds per distinct hardware input; concurrent
    callers share one measurement. A measurement that takes longer than
    ``_MEASURE_TIMEOUT`` seconds is treated as failed and ``None`` is returned
    so callers keep the last good sample instead of showing fake fresh numbers.
    """
    hw = _to_dict(hardware)
    key = _cache_key(hw)

    with _CACHE_LOCK:
        now = time.monotonic()
        if (_CACHE["key"] == key and _CACHE["value"] is not None
                and now < _CACHE["expires"]):
            return _CACHE["value"]
        inflight = _CACHE["inflight"]
        shared = isinstance(inflight, threading.Thread) and inflight.is_alive() and _CACHE["inflight_key"] == key

        def _runner() -> None:
            try:
                value = _measure(hw)
            except Exception:  # noqa: BLE001
                logger.exception("device_stats measurement failed")
                value = None
            with _CACHE_LOCK:
                if _CACHE["inflight"] is thread:
                    _CACHE["inflight"] = None
                    _CACHE["inflight_key"] = None
                if isinstance(value, dict) and time.monotonic() - now <= _MEASURE_TIMEOUT:   # late = old, not kept
                    _CACHE["key"] = key
                    _CACHE["value"] = value
                    _CACHE["expires"] = time.monotonic() + _CACHE_TTL
                    _CACHE["sampled_at"] = time.monotonic()

        if shared:
            thread = inflight
        else:
            thread = threading.Thread(target=_runner, daemon=True)
            _CACHE["inflight"] = thread
            _CACHE["inflight_key"] = key
            thread.start()

    thread.join(timeout=_MEASURE_TIMEOUT)
    if thread.is_alive():
        return None
    with _CACHE_LOCK:
        value = _CACHE["value"] if _CACHE["key"] == key else None
    if not isinstance(value, dict):
        return None
    return value
