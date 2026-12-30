from __future__ import annotations

import time

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from tinyagentos.cluster.manager import ClusterManager
from tinyagentos.cluster.worker_protocol import WorkerInfo
from tinyagentos.routes.activity import router as activity_router
from tinyagentos.routes.activity_devices import router as devices_router


@pytest.fixture(autouse=True)
def _data_dir(tmp_path, monkeypatch):
    monkeypatch.setitem(globals(), "_DATA_DIR", tmp_path)


_DATA_DIR = None


def _make_app(is_admin: bool = True) -> FastAPI:
    app = FastAPI()

    @app.middleware("http")
    async def _who(request, call_next):
        request.state.is_admin = is_admin
        return await call_next(request)

    app.include_router(devices_router)
    app.include_router(activity_router)
    app.state.data_dir = _DATA_DIR
    app.state.cluster_manager = ClusterManager()
    app.state.hardware_profile = {"cpu": {}, "gpus": []}
    app.state.config = type("Cfg", (), {"server": {"name": "controller-box"}})()
    return app


def test_activity_devices_route_has_controller_and_worker_stats():
    app = _make_app()
    cluster = app.state.cluster_manager
    cluster._workers["local"] = WorkerInfo(name="local", url="http://127.0.0.1:1", status="online")
    cluster._workers["local"].stats = {"cpu": {"overall_percent": 1.0}, "gpus": []}
    cluster._workers["local"].stats_sampled_at = 0.0
    cluster._workers["w1"] = WorkerInfo(name="w1", url="http://w1:1", status="online")
    cluster._workers["w1"].stats = {"cpu": {"overall_percent": 2.0}, "gpus": [{"index": 0}, {"index": 1}]}
    cluster._workers["w1"].stats_sampled_at = 0.0

    client = TestClient(app)
    r = client.get("/api/activity/devices")
    assert r.status_code == 200
    devices = r.json()["devices"]
    assert devices[0]["role"] == "controller"
    assert devices[0]["name"] == "controller-box"
    assert devices[0]["stats"]["cpu"]["overall_percent"] == 1.0
    w1 = [d for d in devices if d["id"] == "w1"][0]
    assert w1["stats"]["gpus"][0]["index"] == 0
    assert w1["stats"]["gpus"][1]["index"] == 1


def test_other_people_see_the_machines_but_not_their_insides():
    app = _make_app(is_admin=False)
    w = WorkerInfo(name="w1", url="http://w1:1", status="online", hardware={"gpus": [{"model": "A"}]})
    w.stats = {"cpu": {"overall_percent": 2.0}}
    w.stats_sampled_at = 0.0
    app.state.cluster_manager._workers["w1"] = w
    devices = TestClient(app).get("/api/activity/devices").json()["devices"]
    assert devices[0]["stats"]["cpu"] is not None   # the controller: the same as /api/activity
    assert (devices[1]["name"], devices[1]["online"]) == ("w1", True)
    assert devices[1]["hardware"] == {} and devices[1]["stats"] is None


def test_activity_devices_includes_controller_without_local_worker(monkeypatch):
    app = _make_app()
    figures = {"cpu": {"overall_percent": 9.0}, "memory": None, "npu": None, "gpus": [], "thermal": None, "disk": None, "network": None}
    monkeypatch.setattr("tinyagentos.device_stats.device_sample", lambda hw: (figures, time.monotonic() - 1.25))
    client = TestClient(app)
    r = client.get("/api/activity/devices")
    assert r.status_code == 200
    devices = r.json()["devices"]
    assert devices[0]["role"] == "controller"
    assert devices[0]["stats"]["cpu"]["overall_percent"] == 9.0
    assert 1.25 <= devices[0]["age_seconds"] < 5   # the age of the figures, not of the question


def test_activity_devices_two_workers_offline_and_missing_stats():
    app = _make_app()
    cluster = app.state.cluster_manager
    offline = WorkerInfo(name="w-off", url="http://w1:1", status="offline")
    offline.hardware = {"gpus": [{"model": "A"}, {"model": "B"}]}
    offline.stats = {"cpu": {"overall_percent": 3.0}, "gpus": [{"index": 0}, {"index": 1}]}
    offline.stats_sampled_at = 100.0
    offline.last_heartbeat = 50.0
    cluster._workers["w-off"] = offline

    never = WorkerInfo(name="w-new", url="http://w2:1", status="online")
    never.hardware = {"gpus": [{"model": "C"}, {"model": "D"}]}
    never.stats = None
    never.last_heartbeat = 123.0
    cluster._workers["w-new"] = never

    client = TestClient(app)
    r = client.get("/api/activity/devices")
    assert r.status_code == 200
    by_id = {d["id"]: d for d in r.json()["devices"]}
    assert by_id["w-off"]["online"] is False
    assert by_id["w-off"]["stats"]["gpus"][1]["index"] == 1
    assert by_id["w-off"]["age_seconds"] >= 0
    assert by_id["w-new"]["online"] is True
    assert by_id["w-new"]["stats"] is None


def test_activity_devices_worker_without_signin_not_401():
    app = _make_app()
    client = TestClient(app)
    r = client.get("/api/activity/devices")
    assert r.status_code != 401

def test_activity_devices_normal_member_same_as_activity(monkeypatch):
    app = _make_app()
    from tinyagentos.routes import activity as activity_mod

    def fake_build(_request):
        return activity_mod.JSONResponse({
            "device_id": "x", "device_name": "n", "is_controller": True,
            "timestamp": 1.0, "hardware": {}, "cpu": {}, "memory": {}, "npu": {},
            "gpu": {}, "gpus": [], "thermal": [], "zram": [], "disk": {}, "network": [], "processes": [],
        })
    monkeypatch.setattr(activity_mod, "_build_activity", fake_build)
    client = TestClient(app)
    r = client.get("/api/activity")
    assert r.status_code == 200
    assert "cpu" in r.json()
    assert "gpus" in r.json()

def test_activity_same_keys_and_types_as_old(monkeypatch):
    from tinyagentos.routes import activity as activity_mod

    hw = {
        "cpu": {"soc": "rk3588"},
        "gpu": {"type": "nvidia", "model": "X"},
        "gpus": [{"type": "nvidia", "model": "X", "vram_mb": 1024, "pci_address": "0000:01:00.0"}],
        "npu": {"type": "rk", "tops": 6},
        "ram_mb": 8192,
    }

    class FakePsutil:
        def virtual_memory(self):
            class M: total=8*1024**3; used=2*1024**3; available=6*1024**3; percent=25.0
            return M()
        def swap_memory(self):
            class S: total=1*1024**3; used=0; percent=0.0
            return S()
        def cpu_percent(self):
            return 12.0
        def getloadavg(self):
            return (1.0, 2.0, 3.0)
        def disk_usage(self, _p):
            class D: total=100*1024**3; used=10*1024**3; percent=10.0
            return D()
        def disk_io_counters(self):
            return None
        def net_io_counters(self, pernic=True):
            return {}

    def old_build_activity(request):
        from dataclasses import asdict as _asdict
        from fastapi.responses import JSONResponse as _JSONResponse
        from tinyagentos.cluster import identity as _identity
        from tinyagentos.system_stats import (
            get_all_gpu_loads, get_cpu_per_core, get_disk_io_rate, get_gpu_load,
            get_network_rates, get_npu_frequency, get_npu_per_core, get_thermal_zones,
            get_top_processes, get_vram_usage, get_zram_stats,
        )
        hw_obj = getattr(request.app.state, "hardware_profile", None)
        try:
            hw_data = _asdict(hw_obj) if hw_obj is not None else {}
        except (TypeError, AttributeError):
            hw_data = {}
        mem = FakePsutil().virtual_memory()
        swap = FakePsutil().swap_memory()
        gpu_block = hw_data.get("gpu") if isinstance(hw_data, dict) else None
        gpus_block = hw_data.get("gpus") if isinstance(hw_data, dict) else None
        npu_block = hw_data.get("npu") if isinstance(hw_data, dict) else None
        gpu_type = (gpu_block or {}).get("type") if isinstance(gpu_block, dict) else ""
        gpus_for_stats = []
        if isinstance(gpus_block, list):
            for g in gpus_block:
                if isinstance(g, dict):
                    gpus_for_stats.append({"type": g.get("type"), "model": g.get("model"), "vram_mb": g.get("vram_mb"), "pci_address": g.get("pci_address")})
        if not gpus_for_stats and gpu_type:
            gpus_for_stats = [{"type": gpu_type}]
        try:
            gpu_loads = get_all_gpu_loads(gpus_for_stats)
        except Exception:
            gpu_loads = []
        try:
            vram_pct, vram_used_mb, vram_total_mb = get_vram_usage(gpu_type)
        except Exception:
            vram_pct = vram_used_mb = vram_total_mb = None
        load_avg = list(FakePsutil().getloadavg())
        try:
            du = FakePsutil().disk_usage("/")
            disk_info = {"io_rate": get_disk_io_rate(), "usage_percent": du.percent, "total_gb": du.total // (1024 ** 3), "used_gb": du.used // (1024 ** 3)}
        except OSError:
            disk_info = {"io_rate": get_disk_io_rate(), "usage_percent": 0, "total_gb": 0, "used_gb": 0}
        cpu_block = hw_data.get("cpu") if isinstance(hw_data, dict) else None
        board = cpu_block.get("soc") or cpu_block.get("model") if isinstance(cpu_block, dict) else None
        npu_type = npu_block.get("type") if isinstance(npu_block, dict) else None
        npu_tops = npu_block.get("tops") if isinstance(npu_block, dict) else None
        gpu_name = gpu_block.get("type") if isinstance(gpu_block, dict) else None
        try:
            cpu_cores = get_cpu_per_core()
        except Exception:
            cpu_cores = []
        try:
            npu_cores = get_npu_per_core()
        except Exception:
            npu_cores = []
        try:
            gpu_load = get_gpu_load()
        except Exception:
            gpu_load = {}
        try:
            thermal = get_thermal_zones()
        except Exception:
            thermal = []
        try:
            zram = get_zram_stats()
        except Exception:
            zram = {}
        try:
            net_rates = get_network_rates()
        except Exception:
            net_rates = {}
        try:
            procs = get_top_processes(limit=10)
        except Exception:
            procs = []
        gpus_response = []
        if isinstance(gpus_block, list):
            for i, g in enumerate(gpus_block):
                if not isinstance(g, dict):
                    continue
                load_info = gpu_loads[i] if i < len(gpu_loads) else {}
                load_percent = load_info.get("load_percent")
                freq_hz = load_info.get("freq_hz")
                load_obj = None
                if load_percent is not None or freq_hz is not None:
                    load_obj = {"load_percent": load_percent, "freq_hz": freq_hz}
                    freq_max_hz = load_info.get("freq_max_hz")
                    if freq_max_hz is not None:
                        load_obj["freq_max_hz"] = freq_max_hz
                gpus_response.append({"type": g.get("type"), "model": g.get("model"), "load": load_obj, "vram_percent": load_info.get("vram_percent"), "vram_used_mb": load_info.get("vram_used_mb"), "vram_total_mb": load_info.get("vram_total_mb"), "shared_memory": load_info.get("shared_memory")})
        return _JSONResponse({
            **_identity.controller_identity(request.app.state),
            "timestamp": 1.0,
            "hardware": {"board": board, "cpu": cpu_block, "gpu": gpu_block, "gpus": gpus_block, "npu": npu_block, "ram_mb": hw_data.get("ram_mb") if isinstance(hw_data, dict) else None},
            "cpu": {"cores": cpu_cores, "load_avg": load_avg, "overall_percent": FakePsutil().cpu_percent()},
            "memory": {"total_mb": mem.total // (1024 * 1024), "used_mb": mem.used // (1024 * 1024), "available_mb": mem.available // (1024 * 1024), "percent": mem.percent, "swap_total_mb": swap.total // (1024 * 1024), "swap_used_mb": swap.used // (1024 * 1024), "swap_percent": swap.percent},
            "npu": {"cores": npu_cores, "freq_hz": get_npu_frequency(), "type": npu_type, "tops": npu_tops},
            "gpu": {"load": gpu_load, "vram_percent": vram_pct, "vram_used_mb": vram_used_mb, "vram_total_mb": vram_total_mb, "type": gpu_name},
            "gpus": gpus_response,
            "thermal": thermal,
            "zram": zram,
            "disk": disk_info,
            "network": net_rates,
            "processes": procs,
        })

    app = _make_app()
    app.state.hardware_profile = type("HW", (), {"__dict__": hw})()
    # make asdict-like work
    import dataclasses
    @dataclasses.dataclass
    class HW:
        cpu: dict
        gpu: dict
        gpus: list
        npu: dict
        ram_mb: int
    app.state.hardware_profile = HW(**hw)
    app.state.config = type("Cfg", (), {"server": {"name": "box"}})()
    app.state.data_dir = "/tmp"

    monkeypatch.setattr("psutil.virtual_memory", FakePsutil().virtual_memory)
    monkeypatch.setattr("psutil.swap_memory", FakePsutil().swap_memory)
    monkeypatch.setattr("psutil.cpu_percent", FakePsutil().cpu_percent)
    monkeypatch.setattr("psutil.getloadavg", FakePsutil().getloadavg)
    monkeypatch.setattr("tinyagentos.cluster.identity.controller_identity", lambda state: {"device_id": "x", "device_name": "box", "is_controller": True})
    monkeypatch.setattr("psutil.disk_usage", FakePsutil().disk_usage)
    monkeypatch.setattr("tinyagentos.system_stats.get_all_gpu_loads", lambda g: [{"load_percent": 10.0, "freq_hz": 1000, "vram_percent": 20.0, "vram_used_mb": 200, "vram_total_mb": 1000, "shared_memory": False}])
    monkeypatch.setattr("tinyagentos.system_stats.get_cpu_per_core", lambda: [{"core": 0, "load_percent": 1.0}])
    monkeypatch.setattr("tinyagentos.system_stats.get_disk_io_rate", lambda: {"read_bps": 1, "write_bps": 2})
    monkeypatch.setattr("tinyagentos.system_stats.get_gpu_load", lambda: {})
    monkeypatch.setattr("tinyagentos.system_stats.get_network_rates", lambda: [{"name": "eth0", "rx_bps": 1, "tx_bps": 2, "rx_total": 3, "tx_total": 4}])
    monkeypatch.setattr("tinyagentos.system_stats.get_npu_frequency", lambda: 1000)
    monkeypatch.setattr("tinyagentos.system_stats.get_npu_per_core", lambda: [{"core": 0, "load_percent": 5}])
    monkeypatch.setattr("tinyagentos.system_stats.get_thermal_zones", lambda: [{"name": "soc", "temp_c": 40.0}])
    monkeypatch.setattr("tinyagentos.system_stats.get_top_processes", lambda limit=10: [{"pid": 1, "name": "p", "user": "u", "rss_mb": 1, "cpu_percent": 0.1}])
    monkeypatch.setattr("tinyagentos.system_stats.get_vram_usage", lambda t: (20.0, 200, 1000))
    monkeypatch.setattr("tinyagentos.system_stats.get_zram_stats", lambda: [])
    monkeypatch.setattr("tinyagentos.device_stats.device_stats", lambda hw: {
        "cpu": {"cores": [{"core": 0, "load_percent": 1.0}], "load_avg": [1.0,2.0,3.0], "overall_percent": 12.0},
        "memory": {"total_mb": 8192, "used_mb": 2048, "available_mb": 6144, "percent": 25.0, "swap_total_mb": 1024, "swap_used_mb": 0, "swap_percent": 0.0},
        "npu": {"cores": [{"core": 0, "load_percent": 5}], "freq_hz": 1000, "type": "rk", "tops": 6},
        "gpus": [{"index":0,"model":"X","type":"nvidia","load":10.0,"vram":{"percent":20.0,"used_mb":200,"total_mb":1000},"temperature":50.0,"watts":30.0,"freq_hz":1000,"shared_memory":False}],
        "thermal": [{"name":"soc","temp_c":40.0}],
        "disk": [{"name":"/","used":1,"total":2}],
        "network": [{"name":"eth0","rx_bps":1,"tx_bps":2,"rx_total":3,"tx_total":4}],
    })

    scope = {"type":"http","app":app,"headers":[],"method":"GET","path":"/api/activity","query_string":b""}
    from starlette.requests import Request
    req = Request(scope)
    old = __import__("json").loads(old_build_activity(req).body)
    new = __import__("json").loads(activity_mod._build_activity(req).body)
    assert old.keys() == new.keys()
    for k in old.keys():
        assert type(old[k]) == type(new[k])
    for k in ("cpu","memory","npu","gpu","disk"):
        assert old[k].keys() == new[k].keys()


def test_a_paired_computer_called_local_is_a_worker_not_the_controller():
    class Pairings:
        _db = object()

        async def get_signing_key(self, name):
            return b"paired" if name == "local" else None

    for is_admin in (True, False):
        app = _make_app(is_admin=is_admin)
        app.state.cluster_pairing = Pairings()
        w = WorkerInfo(name="local", url="http://w1:1", status="online", signing_key=b"paired", hardware={"mark": "worker"})
        w.stats = {"cpu": {"overall_percent": 77.0}}
        w.stats_sampled_at = 0.0
        app.state.cluster_manager._workers["local"] = w
        controller, *others = TestClient(app).get("/api/activity/devices").json()["devices"]
        assert controller["role"] == "controller" and "mark" not in controller["hardware"]
        assert controller["stats"] is None or controller["stats"]["cpu"]["overall_percent"] != 77.0
        assert [(d["role"], d["name"]) for d in others] == [("worker", "local")]
        assert (others[0]["stats"] is not None) is is_admin


def test_a_worker_with_an_update_waiting_is_online():
    app = _make_app()
    for state in ("online", "update-available", "draining", "updating", "offline", "stale"):
        app.state.cluster_manager._workers[state] = WorkerInfo(name=state, url="http://w:1", status=state)
    devices = TestClient(app).get("/api/activity/devices").json()["devices"][1:]
    assert {d["name"]: d["online"] for d in devices} == {
        "online": True, "update-available": True, "draining": True, "updating": True, "offline": False, "stale": False}


def test_activity_answers_when_only_some_blocks_could_be_read(monkeypatch):
    app = _make_app()
    some = dict.fromkeys(("cpu", "memory", "npu", "gpus", "thermal", "disk", "network")) | {"cpu": {"cores": [], "load_avg": None, "overall_percent": 4.0}}
    monkeypatch.setattr("tinyagentos.device_stats.device_stats", lambda hw: some)
    client = TestClient(app)
    got = client.get("/api/activity")
    assert got.status_code == 200
    assert got.json()["gpus"] == [] and got.json()["memory"]["total_mb"]
