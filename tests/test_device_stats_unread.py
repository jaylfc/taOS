"""What a graphics tool does not say stays empty, and a sample is as old as its first figure."""
from __future__ import annotations

import json
import subprocess
import threading
import time

import pytest

from tinyagentos import device_stats as ds
from tinyagentos import system_stats


def _tool_says(monkeypatch, text):
    monkeypatch.setattr(system_stats.shutil, "which", lambda name: "/usr/bin/" + name)
    monkeypatch.setattr(system_stats.subprocess, "run",
                        lambda *a, **k: subprocess.CompletedProcess(a, 0, stdout=text, stderr=""))


@pytest.fixture
def fresh(monkeypatch):
    monkeypatch.setattr(ds, "_CACHE", dict.fromkeys(ds._CACHE, None) | {"expires": 0.0})
    monkeypatch.setattr(ds, "_INFLIGHT", {}, raising=False)


@pytest.mark.parametrize("missing", ["[N/A]", ""])
def test_one_unread_nvidia_figure_keeps_the_others(monkeypatch, missing):
    _tool_says(monkeypatch, f"0, Card, {missing}, 900, 10, 100, 45, 30.5, 00000000:01:00.0\n")
    card = system_stats.read_all_nvidia_gpus()[0]
    assert card["util_percent"] is None
    assert (card["temp_c"], card["power_w"], card["freq_hz"], card["mem_used_mb"]) == (45.0, 30.5, 900_000_000, 10)


def test_nvidia_card_without_clock_and_memory_says_so_and_a_real_zero_stays(monkeypatch):
    _tool_says(monkeypatch, "0, Card, 0, [N/A], [N/A], [N/A], 45, 30.5, 00000000:01:00.0\n")
    card = system_stats.read_all_nvidia_gpus()[0]
    assert card["util_percent"] == 0.0
    assert card["freq_hz"] is card["mem_used_mb"] is card["mem_total_mb"] is None


def test_amd_tool_leaves_open_what_it_does_not_say(monkeypatch):
    _tool_says(monkeypatch, json.dumps({"card0": {"Card series": "Radeon"}}))
    card = system_stats.read_all_amd_gpus()[0]
    assert card["util_percent"] is card["freq_hz"] is card["mem_used_mb"] is card["mem_total_mb"] is None
    _tool_says(monkeypatch, json.dumps({"card0": {"GPU use (%)": "0", "VRAM Total Memory (B)": str(2**30),
                                                  "VRAM Total Used Memory (B)": "0"}}))
    card = system_stats.read_all_amd_gpus()[0]
    assert (card["util_percent"], card["mem_used_mb"], card["mem_total_mb"]) == (0.0, 0, 1024)


def test_amd_clock_and_load_of_the_kernel_are_used_when_the_tool_has_none(monkeypatch):
    _tool_says(monkeypatch, json.dumps({"card0": {"Card series": "Radeon", "VRAM Total Memory (B)": str(2**30)}}))
    monkeypatch.setattr(system_stats, "read_amd_sysfs_loads", lambda: [
        {"index": 0, "pci_address": "", "load_percent": 12, "freq_hz": 900_000_000}])
    load = system_stats.get_all_gpu_loads([{"type": "amd", "model": "Radeon"}])[0]
    assert (load["load_percent"], load["freq_hz"], load["vram_total_mb"]) == (12, 900_000_000, 1024)
    assert load["vram_used_mb"] is load["vram_percent"] is None


def test_a_sample_is_dated_from_its_first_figure(monkeypatch, fresh):
    monkeypatch.setattr(ds, "_measure", lambda _h, _d: time.sleep(0.2) or {"cpu": {}})
    before = time.monotonic()
    _, taken = ds.device_sample({"k": "slow"})
    assert taken - before < 0.1
    assert ds._CACHE["expires"] - time.monotonic() > ds._CACHE_TTL - 0.1   # and is still kept for its full time


def test_a_sample_cut_off_by_the_limit_is_dated_from_its_first_figure(monkeypatch, fresh):
    release = threading.Event()
    monkeypatch.setattr(ds, "_measure", lambda _h, done: done.update(cpu={}) or release.wait(5))
    monkeypatch.setattr(ds, "_MEASURE_TIMEOUT", 0.3)
    before = time.monotonic()
    value, taken = ds.device_sample({"k": "stuck"})
    release.set()
    assert value["cpu"] == {} and taken - before < 0.1


def test_two_kinds_of_hardware_share_one_measurement_each(monkeypatch, fresh):
    release, started = threading.Event(), []
    monkeypatch.setattr(ds, "_measure", lambda h, _d: started.append(h["k"]) or release.wait(5) and {"cpu": {}})
    callers = []
    for k in ("a", "b", "a", "b", "a"):
        callers.append(threading.Thread(target=ds.device_sample, args=({"k": k},)))
        callers[-1].start()
        time.sleep(0.03)
    release.set()
    for c in callers:
        c.join(5)
    assert sorted(started) == ["a", "b"]
    assert not ds._INFLIGHT
