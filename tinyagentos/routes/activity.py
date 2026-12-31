from __future__ import annotations

import asyncio
import time
from dataclasses import asdict

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from tinyagentos.cluster import identity
from tinyagentos.routes.activity_models import router as models_router

router = APIRouter()
router.include_router(models_router)


def _build_activity(request: Request) -> JSONResponse:
    import psutil

    from tinyagentos.system_stats import (
        get_all_gpu_loads,
        get_cpu_per_core,
        get_disk_io_rate,
        get_gpu_load,
        get_network_rates,
        get_npu_frequency,
        get_npu_per_core,
        get_thermal_zones,
        get_top_processes,
        get_vram_usage,
        get_zram_stats,
    )
    from tinyagentos.device_stats import device_stats

    hw = getattr(request.app.state, "hardware_profile", None)
    try:
        hw_data = asdict(hw) if hw is not None else {}
    except (TypeError, AttributeError):
        hw_data = {}

    try:
        unified = device_stats(hw)
    except Exception:  # noqa: BLE001
        unified = None
    if not isinstance(unified, dict):
        unified = None

    mem = psutil.virtual_memory()
    swap = psutil.swap_memory()

    gpu_block = hw_data.get("gpu") if isinstance(hw_data, dict) else None
    gpus_block = hw_data.get("gpus") if isinstance(hw_data, dict) else None
    npu_block = hw_data.get("npu") if isinstance(hw_data, dict) else None

    gpu_type = getattr(getattr(hw, "gpu", None), "type", None) or ""
    gpus_for_stats: list[dict] = []
    if isinstance(gpus_block, list):
        for g in gpus_block:
            if isinstance(g, dict):
                gpus_for_stats.append({
                    "type": g.get("type"),
                    "model": g.get("model"),
                    "vram_mb": g.get("vram_mb"),
                    "pci_address": g.get("pci_address"),
                })
    if not gpus_for_stats and gpu_type:
        gpus_for_stats = [{"type": gpu_type}]

    gpu_loads: list[dict] = []
    if unified is None:
        try:
            gpu_loads = get_all_gpu_loads(gpus_for_stats)
        except Exception:
            gpu_loads = []

    try:
        vram_pct, vram_used_mb, vram_total_mb = get_vram_usage(gpu_type)
    except Exception:
        vram_pct = vram_used_mb = vram_total_mb = None

    try:
        load_avg = list(psutil.getloadavg()) if hasattr(psutil, "getloadavg") else None
    except OSError:
        load_avg = None

    try:
        du = psutil.disk_usage("/")
        disk_info = {
            "io_rate": get_disk_io_rate(),
            "usage_percent": du.percent,
            "total_gb": du.total // (1024 ** 3),
            "used_gb": du.used // (1024 ** 3),
        }
    except OSError:
        disk_info = {
            "io_rate": get_disk_io_rate(),
            "usage_percent": 0,
            "total_gb": 0,
            "used_gb": 0,
        }

    cpu_block = hw_data.get("cpu") if isinstance(hw_data, dict) else None

    board = None
    if isinstance(cpu_block, dict):
        board = cpu_block.get("soc") or cpu_block.get("model")

    npu_type = npu_block.get("type") if isinstance(npu_block, dict) else None
    npu_tops = npu_block.get("tops") if isinstance(npu_block, dict) else None
    gpu_name = gpu_block.get("type") if isinstance(gpu_block, dict) else None

    u = unified if isinstance(unified, dict) else {}
    u_cpu = u.get("cpu") if isinstance(u.get("cpu"), dict) else {}
    cpu_cores = u_cpu.get("cores")
    if cpu_cores is None and unified is None:
        try:
            cpu_cores = get_cpu_per_core()
        except Exception:
            cpu_cores = []
    elif cpu_cores is None:
        cpu_cores = []
    u_load_avg = u_cpu.get("load_avg")
    if isinstance(u_load_avg, list):
        load_avg = u_load_avg
    overall_percent = u_cpu.get("overall_percent")
    if overall_percent is None:
        try:
            overall_percent = psutil.cpu_percent()
        except Exception:
            overall_percent = None

    u_npu = u.get("npu") if isinstance(u.get("npu"), dict) else {}
    npu_cores = u_npu.get("cores")
    if npu_cores is None and unified is None:
        try:
            npu_cores = get_npu_per_core()
        except Exception:
            npu_cores = []
    elif npu_cores is None:
        npu_cores = []
    npu_freq = u_npu.get("freq_hz")
    if npu_freq is None and unified is None:
        try:
            npu_freq = get_npu_frequency()
        except Exception:
            npu_freq = None
    if u_npu.get("type") is not None:
        npu_type = u_npu.get("type")
    if u_npu.get("tops") is not None:
        npu_tops = u_npu.get("tops")

    u_mem = u.get("memory")
    if isinstance(u_mem, dict):
        memory = u_mem
    else:
        memory = {
            "total_mb": mem.total // (1024 * 1024),
            "used_mb": mem.used // (1024 * 1024),
            "available_mb": mem.available // (1024 * 1024),
            "percent": mem.percent,
            "swap_total_mb": swap.total // (1024 * 1024),
            "swap_used_mb": swap.used // (1024 * 1024),
            "swap_percent": swap.percent,
        }

    try:
        gpu_load = get_gpu_load()
    except Exception:
        gpu_load = {}

    if unified is not None:
        thermal = u.get("thermal")
        net_rates = u.get("network")
        if thermal is None:
            thermal = []
        if net_rates is None:
            net_rates = []
    else:
        try:
            thermal = get_thermal_zones()
        except Exception:
            thermal = []
        if thermal is None:
            thermal = []
        try:
            net_rates = get_network_rates()
        except Exception:
            net_rates = []
        if net_rates is None:
            net_rates = []
    # This answer has always held numbers here; /api/activity/devices says "not known" for a first look.
    net_rates = [{**n, "rx_bps": n.get("rx_bps") or 0, "tx_bps": n.get("tx_bps") or 0} for n in net_rates]

    try:
        zram = get_zram_stats()
    except Exception:
        zram = {}

    try:
        procs = get_top_processes(limit=10)
    except Exception:
        procs = []

    gpus_response = []
    u_gpus = u.get("gpus") if isinstance(u.get("gpus"), list) else []
    if isinstance(gpus_block, list):
        for i, g in enumerate(gpus_block):
            if not isinstance(g, dict):
                continue
            load_info = u_gpus[i] if (unified is not None and i < len(u_gpus) and isinstance(u_gpus[i], dict)) else (gpu_loads[i] if i < len(gpu_loads) and isinstance(gpu_loads[i], dict) else {})
            load_percent = load_info.get("load") if unified is not None else load_info.get("load_percent")
            freq_hz = load_info.get("freq_hz")
            load_obj = None
            if load_percent is not None or freq_hz is not None:
                load_obj = {"load_percent": load_percent, "freq_hz": freq_hz}
                freq_max_hz = load_info.get("freq_max_hz")
                if freq_max_hz is not None:
                    load_obj["freq_max_hz"] = freq_max_hz
            vram = load_info.get("vram") if isinstance(load_info.get("vram"), dict) else {}
            gpus_response.append({
                "type": g.get("type"),
                "model": g.get("model"),
                "load": load_obj,
                "vram_percent": vram.get("percent") if unified is not None else load_info.get("vram_percent"),
                "vram_used_mb": vram.get("used_mb") if unified is not None else load_info.get("vram_used_mb"),
                "vram_total_mb": vram.get("total_mb") if unified is not None else load_info.get("vram_total_mb"),
                "shared_memory": load_info.get("shared_memory"),
            })

    return JSONResponse({
        **identity.controller_identity(request.app.state),  # whose numbers these are
        "timestamp": time.time(),
        "hardware": {
            "board": board,
            "cpu": cpu_block,
            "gpu": gpu_block,
            "gpus": gpus_block,
            "npu": npu_block,
            "ram_mb": hw_data.get("ram_mb") if isinstance(hw_data, dict) else None,
        },
        "cpu": {
            "cores": cpu_cores,
            "load_avg": load_avg,
            "overall_percent": overall_percent,
        },
        "memory": memory,
        "npu": {
            "cores": npu_cores,
            "freq_hz": npu_freq,
            "type": npu_type,
            "tops": npu_tops,
        },
        "gpu": {
            "load": gpu_load,
            "vram_percent": vram_pct,
            "vram_used_mb": vram_used_mb,
            "vram_total_mb": vram_total_mb,
            "type": gpu_name,
        },
        "gpus": gpus_response,
        "thermal": thermal,
        "zram": zram,
        "disk": disk_info,
        "network": net_rates,
        "processes": procs,
    })


@router.get("/api/activity")
async def activity(request: Request):
    return await asyncio.to_thread(_build_activity, request)
