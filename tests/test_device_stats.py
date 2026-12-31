from __future__ import annotations

import ntpath
import threading
import time
from collections import namedtuple
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

from tinyagentos import cpu_loads
from tinyagentos import device_stats as ds
from tinyagentos.routes.cluster import HeartbeatBody


def test_real_device_stats_output_accepted_unchanged():
    sample = ds.device_stats({"cpu": {}, "gpus": []})
    assert isinstance(sample, dict)
    body = HeartbeatBody.model_validate({"name": "w", "stats": sample})
    assert body.stats is not None
    dumped = body.stats
    assert dumped["cpu"]["cores"] == sample["cpu"]["cores"]
    assert dumped["cpu"]["load_avg"] == sample["cpu"]["load_avg"]
    assert dumped["memory"] == sample["memory"]
    assert dumped["npu"]["cores"] == sample["npu"]["cores"]
    assert dumped["thermal"] == sample["thermal"]
    assert dumped["disk"] == sample["disk"]
    assert dumped["network"] == sample["network"]
    assert dumped["gpus"] == sample["gpus"]


def test_device_stats_cpu_cores_null_on_failure():
    with patch("tinyagentos.system_stats.get_cpu_per_core", side_effect=RuntimeError("boom")):
        out = ds.device_stats({"t": time.time()})
    assert out["cpu"]["cores"] is None


def test_device_stats_thermal_null_on_failure():
    with patch("tinyagentos.system_stats.get_thermal_zones", side_effect=RuntimeError("boom")):
        out = ds.device_stats({"t": time.time()})
    assert out["thermal"] is None


def test_device_stats_network_null_on_failure():
    with patch("tinyagentos.system_stats.get_network_rates", side_effect=RuntimeError("boom")):
        out = ds.device_stats({"t": time.time()})
    assert out["network"] is None


def test_device_stats_disk_name_uses_mount_not_device():
    class Part:
        device = "/dev/sda1"
        mountpoint = "/mnt/data"
        fstype = "ext4"

    class Usage:
        used = 10
        total = 20

    with patch("psutil.disk_partitions", return_value=[Part()]), \
         patch("psutil.disk_usage", return_value=Usage()):
        out = ds.device_stats({"t": time.time()})
    assert out["disk"][0]["name"] == "/mnt/data"
    assert not str(out["disk"][0]["name"]).startswith("/dev")


def test_device_stats_gpu_temp_watts_propagated():
    with patch("tinyagentos.system_stats.get_all_gpu_loads", return_value=[
        {"load_percent": 5, "vram_percent": None, "vram_used_mb": None,
         "vram_total_mb": None, "temperature": 42.0, "watts": 11.5}
    ]):
        hw = {"gpu": {"type": "nvidia", "model": "x", "vram_mb": 0, "pci_address": ""},
              "gpus": [{"type": "nvidia", "model": "x", "vram_mb": 0, "pci_address": ""}]}
        out = ds.device_stats(hw)
    assert out["gpus"][0]["temperature"] == 42.0
    assert out["gpus"][0]["watts"] == 11.5

def test_device_stats_disk_filters_dev_proc_sys_run_snap_bootefi_and_dedupes():
    class Part:
        def __init__(self, device, mountpoint, fstype="ext4"):
            self.device = device
            self.mountpoint = mountpoint
            self.fstype = fstype

    class Usage:
        used = 10
        total = 20

    parts = [
        Part("/dev/sda1", "/"),
        Part("/dev/sda1", "/mnt/bind"),
        Part("/dev/loop0", "/snap/core/1", "squashfs"),
        Part("/dev/sda2", "/boot/efi"),
        Part("/dev/net/tun", "/dev/net/tun"),
        Part("proc", "/proc", "proc"),
        Part("sys", "/sys", "sysfs"),
        Part("tmpfs", "/run", "tmpfs"),
    ]
    with patch("psutil.disk_partitions", return_value=parts),          patch("psutil.disk_usage", return_value=Usage()):
        out = ds.device_stats({"t": time.time()})
    names = [d["name"] for d in out["disk"]]
    assert names == ["/"]


def _empty_cache(monkeypatch):
    monkeypatch.setattr(ds, "_CACHE", dict.fromkeys(ds._CACHE, None) | {"expires": 0.0})
    monkeypatch.setattr(ds, "_INFLIGHT", {})


def test_device_stats_timeout_returns_none_and_keeps_no_fake_sample(monkeypatch):
    def slow(_hardware, _done):
        time.sleep(0.6)
        return {"cpu": {}}

    monkeypatch.setattr(ds, "_measure", slow)
    monkeypatch.setattr(ds, "_MEASURE_TIMEOUT", 0.2)
    _empty_cache(monkeypatch)
    out = ds.device_stats({"x": 1})
    assert out is None
    for attempt in list(ds._INFLIGHT.values()):
        attempt.thread.join(5)
    assert ds._CACHE["value"] is None   # what came too late is not kept


def test_a_slow_graphics_card_does_not_take_the_other_figures_along(monkeypatch):
    monkeypatch.setattr(ds, "_MEASURE_TIMEOUT", 0.6)
    _empty_cache(monkeypatch)
    answer = threading.Event()
    monkeypatch.setattr("tinyagentos.system_stats.get_all_gpu_loads", lambda _g: answer.wait(10) and [{"load_percent": 9}])
    try:
        out = ds.device_stats({"gpus": [{"type": "nvidia", "model": "x"}]})
    finally:   # its thread ends inside this test, else it writes into the next one's cache
        running = [a.thread for a in ds._INFLIGHT.values()]
        answer.set()
        for thread in running:
            thread.join(5)
    assert running and not any(t.is_alive() for t in running)
    assert out["cpu"]["cores"] and out["memory"]["total_mb"]
    assert out["disk"] is not None and "network" in out and "thermal" in out
    assert [(g["model"], g["load"], g["watts"]) for g in out["gpus"]] == [("x", None, None)]


def test_a_card_that_answers_in_its_own_time_limit_is_shown():
    from tinyagentos import system_stats

    assert system_stats.GPU_TOOL_TIMEOUT < ds._MEASURE_TIMEOUT


def test_a_failed_look_is_not_answered_with_old_figures(monkeypatch):
    _empty_cache(monkeypatch)
    monkeypatch.setattr(ds, "_measure", lambda _h, _d: {"cpu": {"overall_percent": 1.0}})
    assert ds.device_stats({"k": 1}) == {"cpu": {"overall_percent": 1.0}}
    ds._CACHE["expires"] = 0.0

    def broken(_hardware, _done):
        raise RuntimeError("boom")

    monkeypatch.setattr(ds, "_measure", broken)
    assert ds.device_stats({"k": 1}) is None


def test_figures_from_the_cache_keep_the_time_they_were_measured(monkeypatch):
    _empty_cache(monkeypatch)
    monkeypatch.setattr(ds, "_measure", lambda _h, _d: {"cpu": {}})
    _, first = ds.device_sample({"k": 2})
    time.sleep(0.05)
    value, second = ds.device_sample({"k": 2})
    assert value == {"cpu": {}} and first is not None and second == first


def test_the_one_card_of_an_older_profile_keeps_its_figures(monkeypatch):
    monkeypatch.setattr("tinyagentos.system_stats.get_all_gpu_loads",
                        lambda gpus: [{"load_percent": 7, "watts": 30.0} for _ in gpus])
    for number, more in enumerate(({}, {"gpus": []}, {"gpus": None})):
        out = ds.device_stats({"gpu": {"type": "nvidia", "model": "old"}, "n": number, **more})
        assert [(g["index"], g["model"], g["load"], g["watts"]) for g in out["gpus"]] == [(0, "old", 7, 30.0)], more


def test_heartbeat_body_caps_lists_are_cut_not_dropped():
    cores = [{"core": i, "load_percent": 1.0} for i in range(600)]
    gpus = [{"index": i} for i in range(20)]
    body = HeartbeatBody.model_validate({
        "name": "w",
        "stats": {"cpu": {"cores": cores, "load_avg": [1, 2, 3, 4], "overall_percent": 50}, "gpus": gpus},
    })
    assert body.stats is not None
    dumped = body.stats
    assert len(dumped["cpu"]["cores"]) == 512
    assert len(dumped["gpus"]) == 16
    assert dumped["cpu"]["load_avg"] == [1.0, 2.0, 3.0]


def test_heartbeat_body_bad_block_does_not_drop_other_blocks():
    body = HeartbeatBody.model_validate({
        "name": "w",
        "stats": {
            "cpu": {"cores": None, "load_avg": [1], "overall_percent": 10},
            "memory": "bad",
            "npu": {"cores": None, "freq_hz": None, "type": "rk", "tops": 6},
            "gpus": [],
            "thermal": None,
            "disk": None,
            "network": None,
        },
    })
    assert body.stats is not None
    dumped = body.stats
    assert dumped["cpu"]["overall_percent"] == 10.0
    assert dumped["memory"] is None
    assert dumped["npu"]["type"] == "rk"


def test_old_worker_heartbeat_without_stats_keeps_last_stats():
    from tinyagentos.cluster.manager import ClusterManager
    from tinyagentos.cluster.worker_protocol import WorkerInfo

    m = ClusterManager()
    w = WorkerInfo(name="w1", url="http://w1:1")
    w.stats = {"cpu": {"overall_percent": 1.0}}
    w.stats_sampled_at = 123.0
    m._workers["w1"] = w

    ok = m.heartbeat("w1", load=0.0, models=None)
    assert ok is True
    assert m._workers["w1"].stats == {"cpu": {"overall_percent": 1.0}}
    assert m._workers["w1"].stats_sampled_at == 123.0


def test_unknown_fields_and_nonsense_are_left_out():
    body = HeartbeatBody.model_validate({"name": "w", "stats": {
        "cpu": {"overall_percent": 250, "load_avg": ["x"], "junk": "y" * 9999},
        "gpus": [{"index": 0, "load": float("nan"), "vram": {"used_mb": 10**400}, "secret": 1}, "no card"],
        "disk": [{"name": "d" * 999, "used": -1, "total": True}],
        "anything": {"deep": [1]},
    }})
    assert body.stats["cpu"] == {"overall_percent": 100, "load_avg": None}
    assert body.stats["gpus"] == [{"index": 0, "load": None, "vram": {"used_mb": None}}]
    assert body.stats["disk"] == [{"name": "d" * 256, "used": None, "total": None}]
    assert "anything" not in body.stats


def test_callers_at_the_same_moment_share_one_measurement(monkeypatch):
    calls = []

    def slow(_hardware, _done):
        calls.append(1)
        time.sleep(0.3)
        return {"cpu": {}}

    monkeypatch.setattr(ds, "_measure", slow)
    _empty_cache(monkeypatch)
    with ThreadPoolExecutor(4) as pool:
        got = list(pool.map(lambda _: ds.device_stats({"same": 1}), range(4)))
    assert got == [{"cpu": {}}] * 4
    assert len(calls) == 1


def test_load_is_measured_between_calls_of_any_thread(monkeypatch):
    cpu = namedtuple("cpu", "user nice system idle iowait")
    looks = iter([[cpu(0, 0, 0, 0, 0)], [cpu(3, 0, 0, 1, 0)], [cpu(3, 0, 0, 4, 1)]])
    monkeypatch.setattr(cpu_loads.psutil, "cpu_times", lambda percpu: next(looks))
    monkeypatch.setattr(cpu_loads, "_LAST", None)
    monkeypatch.setattr(cpu_loads, "_SHOWN", [])
    got = []
    for _ in range(2):
        t = threading.Thread(target=lambda: got.append(cpu_loads.cpu_loads()))
        t.start()
        t.join()
    assert got == [[75.0], [0.0]]   # the first answer is a real one, the second counts from the first


def test_asked_again_at_once_the_last_load_stays(monkeypatch):
    """The counters have not moved yet: no time passed is not a load of 0."""
    cpu = namedtuple("cpu", "user nice system idle iowait")
    looks = iter([[cpu(0, 0, 0, 0, 0)], [cpu(3, 0, 0, 1, 0)], [cpu(3, 0, 0, 1, 0)], [cpu(4, 0, 0, 4, 0)]])
    monkeypatch.setattr(cpu_loads.psutil, "cpu_times", lambda percpu: next(looks))
    monkeypatch.setattr(cpu_loads, "_LAST", None)
    monkeypatch.setattr(cpu_loads, "_SHOWN", [])
    assert [cpu_loads.cpu_loads() for _ in range(3)] == [[75.0], [75.0], [25.0]]


def test_only_real_drives_are_shown(tmp_path):
    part = namedtuple("part", "device mountpoint fstype")
    one_file = tmp_path / "hosts"   # what a container gets from its host
    one_file.write_text("")
    assert ds._real_drive(part("/dev/sda1", "/", "ext4"))
    for mount in (str(one_file), "/boot/efi", "/boot/efi/x", "/snap", "/snap/core/1", "/run/x"):
        assert not ds._real_drive(part("/dev/sda1", mount, "ext4")), mount


def test_the_drives_of_a_windows_worker_are_shown(monkeypatch):
    part = namedtuple("part", "device mountpoint fstype")
    monkeypatch.setattr(ds, "_is_absolute", ntpath.isabs)
    assert ds._real_drive(part("C:", "C:\\", "NTFS"))
    assert not ds._real_drive(part("x", "relative", "NTFS"))


def test_a_first_look_at_the_network_is_not_known_and_not_zero(monkeypatch):
    from tinyagentos import system_stats

    monkeypatch.setattr(system_stats, "_NET_IO_LAST", {})
    _empty_cache(monkeypatch)
    rows = ds.device_stats({"n": 1})["network"]
    assert all(r["rx_bps"] is None and r["tx_bps"] is None for r in rows)
