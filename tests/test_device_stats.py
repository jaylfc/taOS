from __future__ import annotations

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


def test_device_stats_timeout_returns_none_and_keeps_no_fake_sample(monkeypatch):
    def slow(_hardware):
        time.sleep(3)
        return {"cpu": {}}

    monkeypatch.setattr(ds, "_measure", slow)
    monkeypatch.setattr(ds, "_CACHE", {"key": None, "value": None, "expires": 0.0, "inflight": None, "inflight_key": None, "sampled_at": None})
    out = ds.device_stats({"x": 1})
    assert out is None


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

    def slow(_hardware):
        calls.append(1)
        time.sleep(0.3)
        return {"cpu": {}}

    monkeypatch.setattr(ds, "_measure", slow)
    monkeypatch.setattr(ds, "_CACHE", dict.fromkeys(ds._CACHE, None) | {"expires": 0.0})
    with ThreadPoolExecutor(4) as pool:
        got = list(pool.map(lambda _: ds.device_stats({"same": 1}), range(4)))
    assert got == [{"cpu": {}}] * 4
    assert len(calls) == 1


def test_load_is_measured_between_calls_of_any_thread(monkeypatch):
    cpu = namedtuple("cpu", "user nice system idle iowait")
    looks = iter([[cpu(0, 0, 0, 0, 0)], [cpu(3, 0, 0, 1, 0)], [cpu(3, 0, 0, 4, 1)]])
    monkeypatch.setattr(cpu_loads.psutil, "cpu_times", lambda percpu: next(looks))
    monkeypatch.setattr(cpu_loads, "_LAST", None)
    got = []
    for _ in range(2):
        t = threading.Thread(target=lambda: got.append(cpu_loads.cpu_loads()))
        t.start()
        t.join()
    assert got == [[75.0], [0.0]]   # the first answer is a real one, the second counts from the first


def test_only_real_drives_are_shown(tmp_path):
    part = namedtuple("part", "device mountpoint fstype")
    one_file = tmp_path / "hosts"   # what a container gets from its host
    one_file.write_text("")
    assert ds._real_drive(part("/dev/sda1", "/", "ext4"))
    for mount in (str(one_file), "/boot/efi", "/boot/efi/x", "/snap", "/snap/core/1", "/run/x"):
        assert not ds._real_drive(part("/dev/sda1", mount, "ext4")), mount
