"""Worker service gate (tsk-ztgowx).

RED-first: these tests define the gate contract before implementation.
"""
from __future__ import annotations

import asyncio
import json
import os
import stat
from pathlib import Path

import httpx
import pytest

from tinyagentos.worker.service_manifest import (
    ServiceManifest,
    load_manifests,
    write_manifest,
)
from tinyagentos.worker.service_gate import ServiceGate, GateRequest, GateResponse
from tinyagentos.cluster.service_store import ClusterServiceStore
from tinyagentos.cluster.service_registry import (
    merge_worker_services,
    mark_worker_offline,
)
from tinyagentos.gpu_broker.adapters import ComfyUIAdapter, StrataCtlAdapter
from tinyagentos.gpu_broker.registry import EngineSpec
build_adapters_for_specs = None  # imported lazily in tests that need it


def _comfy_manifest(**overrides):
    base = {
        "id": "svc-comfy1",
        "label": "ComfyUI",
        "kind": "comfyui",
        "capabilities": ["image"],
        "cards": ["card0"],
        "local": {"url": "http://127.0.0.1:18188"},
        "ctl": None,
        "hold_grace_s": 60,
    }
    base.update(overrides)
    return base


def _ctl_manifest(tmp_path, **overrides):
    token = tmp_path / "ctl.token"
    token.write_text("secret-token", encoding="utf-8")
    os.chmod(token, 0o600)
    hold = overrides.pop("hold_grace_s", 60)
    base = {
        "id": "svc-ctl1",
        "label": "Comfy Ctl",
        "kind": "comfy-ctl",
        "capabilities": ["image"],
        "cards": ["card0"],
        "local": {"url": "http://127.0.0.1:18189"},
        "ctl": {"local": "http://127.0.0.1:18189", "token_file": str(token), "hold_grace_s": hold},
    }
    base.update(overrides)
    return base


class FakeEngine:
    def __init__(self):
        self.calls = []

    async def __call__(self, request: httpx.Request) -> httpx.Response:
        body = request.content
        self.calls.append({
            "method": request.method,
            "path": request.url.path,
            "query": request.url.query.decode("ascii"),
            "headers": {k.lower(): v for k, v in request.headers.items()},
            "body": body,
        })
        if request.url.path == "/engine/status":
            return httpx.Response(200, json={"state": "unloaded", "held": False, "holder": None})
        if request.url.path == "/engine/load":
            return httpx.Response(202, json={"state": "loading"})
        if request.url.path == "/engine/unload":
            return httpx.Response(200, json={"state": "unloaded"})
        if request.url.path == "/prompt":
            return httpx.Response(200, json={"prompt_id": "p1"})
        if request.url.path == "/history/1":
            return httpx.Response(200, json={"1": {}})
        return httpx.Response(200, json={"ok": True})


def _gate_request(method, service, path, body=b"", headers=None, query=""):
    return GateRequest(stream=1, method=method, service=service, path=path, query=query,
                       headers=[[k, v] for k, v in (headers or {}).items()], body=body)


@pytest.mark.asyncio
async def test_a_allowlisted_forwarded_and_non_allowlisted_403(tmp_path):
    eng = FakeEngine()
    transport = httpx.MockTransport(eng)
    m = ServiceManifest.from_dict(_comfy_manifest())
    gate = ServiceGate([m], worker_name="w1", controller_fingerprint="fp1", transport=transport)
    ok = await gate.handle(_gate_request("POST", "svc-comfy1", "/prompt", body=b"{}"))
    bad = await gate.handle(_gate_request("POST", "svc-comfy1", "/admin", body=b"{}"))
    assert ok.status == 200
    assert bad.status == 403
    assert eng.calls[-1]["path"] == "/prompt"


@pytest.mark.asyncio
async def test_b_ctl_call_gets_bearer_token_and_no_token_leaks(tmp_path):
    eng = FakeEngine()
    transport = httpx.MockTransport(eng)
    m = ServiceManifest.from_dict(_ctl_manifest(tmp_path))
    gate = ServiceGate([m], worker_name="w1", controller_fingerprint="fp1", transport=transport)
    resp = await gate.handle(_gate_request("POST", "svc-ctl1", "/engine/load", body=b'{"holder":"job1"}'))
    assert resp.status == 202
    assert eng.calls[0]["headers"].get("authorization") == "Bearer secret-token"
    # controller-side record/heartbeat representation must not contain token
    rec = m.heartbeat_record()
    assert "secret-token" not in json.dumps(rec)
    assert "token" not in json.dumps(rec).lower() or "token_file" not in json.dumps(rec)


@pytest.mark.asyncio
async def test_c_unload_without_holder_409_and_holder_prefixed(tmp_path):
    eng = FakeEngine()
    transport = httpx.MockTransport(eng)
    m = ServiceManifest.from_dict(_ctl_manifest(tmp_path))
    gate = ServiceGate([m], worker_name="w1", controller_fingerprint="fp-abcd", transport=transport)
    no_holder = await gate.handle(_gate_request("POST", "svc-ctl1", "/engine/unload", body=b"{}"))
    assert no_holder.status == 409
    ok = await gate.handle(_gate_request("POST", "svc-ctl1", "/engine/load", body=b'{"holder":"job1"}'))
    assert ok.status == 202
    sent = json.loads(eng.calls[-1]["body"])
    assert sent["holder"].startswith("fp-abcd:")
    assert sent["holder"].endswith("job1")


@pytest.mark.asyncio
async def test_d_dead_man_switch_calls_unload_once(tmp_path):
    eng = FakeEngine()
    transport = httpx.MockTransport(eng)
    m = ServiceManifest.from_dict(_ctl_manifest(tmp_path, hold_grace_s=60))
    gate = ServiceGate([m], worker_name="w1", controller_fingerprint="fp1", transport=transport)
    await gate.handle(_gate_request("POST", "svc-ctl1", "/engine/load", body=b'{"holder":"job1"}'))
    await gate.on_link_down()
    await gate.on_link_down_for(61)
    await gate.on_link_down_for(61)
    unloads = [c for c in eng.calls if c["path"] == "/engine/unload"]
    assert len(unloads) == 1


@pytest.mark.asyncio
async def test_e_heartbeat_creates_record_and_absence_marks_offline(tmp_path):
    store = ClusterServiceStore(tmp_path / "svc.db")
    await store.init()
    try:
        rec = {
            "id": "svc-1", "label": "Svc", "kind": "comfyui",
            "capabilities": [], "cards": [], "control": None,
        }
        await merge_worker_services(store, worker="w1", services=[rec], now=100.0)
        rows = await store.list()
        assert len(rows) == 1
        assert rows[0]["host"] == "w1"
        assert rows[0]["url"] == "taos-worker://w1/svc-1"
        await merge_worker_services(store, worker="w1", services=[], now=110.0)
        await merge_worker_services(store, worker="w1", services=[], now=120.0)
        rows = await store.list()
        assert rows[0]["status"] == "online"  # only 2 misses
        await merge_worker_services(store, worker="w1", services=[], now=130.0)
        rows = await store.list()
        assert rows[0]["status"] == "offline"  # 3rd miss
    finally:
        await store.close()


@pytest.mark.asyncio
async def test_f_get_broker_builds_comfyui_adapter_for_worker_record(tmp_path):
    spec = EngineSpec(name="svc-1", kind="comfyui", url="taos-worker://w1/svc-1", ctl_url="taos-worker://w1/svc-1-ctl")
    from tinyagentos.gpu_broker.service import build_adapters
    adapters = await build_adapters(None, [spec], token_lookup=lambda name: None)
    assert "svc-1" in adapters
    assert isinstance(adapters["svc-1"], ComfyUIAdapter)


@pytest.mark.asyncio
async def test_g_existing_db_without_new_table_upgrades(tmp_path):
    # simulate existing db by creating empty sqlite file
    db = tmp_path / "svc.db"
    db.write_text("", encoding="utf-8")
    store = ClusterServiceStore(db)
    await store.init()
    rows = await store.list()
    assert rows == []
    await store.close()


@pytest.mark.asyncio
async def test_h_record_added_then_removed_updates_adapters(tmp_path):
    from tinyagentos.gpu_broker.service import reconcile_worker_service_adapters

    class FakeBroker:
        def __init__(self):
            self.adapters = {}
            self.placement = None
            self.store = None

    broker = FakeBroker()
    added = {"id": "svc-1", "label": "Svc", "kind": "comfyui", "capabilities": [], "cards": ["GPU-1"], "url": "taos-worker://w1/svc-1", "host": "w1", "status": "online", "control": True}
    await reconcile_worker_service_adapters(broker, [added], token_lookup=lambda name: None)
    assert "svc-1" in broker.adapters
    removed = dict(added)
    removed["status"] = "offline"
    await reconcile_worker_service_adapters(broker, [removed], token_lookup=lambda name: None)
    assert "svc-1" not in broker.adapters


@pytest.mark.asyncio
async def test_i_path_traversal_disallowed_method_and_auth_strip(tmp_path):
    eng = FakeEngine()
    transport = httpx.MockTransport(eng)
    m = ServiceManifest.from_dict(_comfy_manifest())
    gate = ServiceGate([m], worker_name="w1", controller_fingerprint="fp1", transport=transport)
    for path in ["/../x", "/%2e%2e/x", "/%2fetc/passwd"]:
        r = await gate.handle(_gate_request("GET", "svc-comfy1", path))
        assert r.status == 403
    bad_method = await gate.handle(_gate_request("DELETE", "svc-comfy1", "/prompt"))
    assert bad_method.status == 403
    ok = await gate.handle(_gate_request("GET", "svc-comfy1", "/history/1", headers={"Authorization": "Bearer evil"}))
    assert ok.status == 200
    assert "authorization" not in eng.calls[-1]["headers"]


@pytest.mark.asyncio
async def test_j_dead_man_unload_uses_last_holder_and_grace_validation(tmp_path):
    eng = FakeEngine()
    transport = httpx.MockTransport(eng)
    m = ServiceManifest.from_dict(_ctl_manifest(tmp_path, hold_grace_s=60))
    gate = ServiceGate([m], worker_name="w1", controller_fingerprint="fp1", transport=transport, reconnect_grace_s=25)
    await gate.handle(_gate_request("POST", "svc-ctl1", "/engine/load", body=b'{"holder":"job77"}'))
    await gate.on_link_down()
    await gate.on_link_down_for(61)
    unloads = [c for c in eng.calls if c["path"] == "/engine/unload"]
    assert len(unloads) == 1
    sent = json.loads(unloads[0]["body"])
    assert sent["holder"].endswith("job77")
    bad = _ctl_manifest(tmp_path, id="svc-bad", hold_grace_s=25)
    with pytest.raises(ValueError):
        ServiceManifest.from_dict(bad, reconnect_grace_s=25)


@pytest.mark.asyncio
async def test_k_worker_b_cannot_overwrite_worker_a_id(tmp_path):
    store = ClusterServiceStore(tmp_path / "svc.db")
    await store.init()
    try:
        rec = {"id": "svc-1", "label": "Svc", "kind": "comfyui", "capabilities": [], "cards": [], "control": None}
        await merge_worker_services(store, worker="w1", services=[rec], now=100.0)
        await merge_worker_services(store, worker="w2", services=[rec], now=101.0)
        rows = await store.list()
        assert len(rows) == 1
        assert rows[0]["host"] == "w1"
    finally:
        await store.close()


@pytest.mark.asyncio
async def test_l_worker_offline_marks_all_its_records_offline(tmp_path):
    store = ClusterServiceStore(tmp_path / "svc.db")
    await store.init()
    try:
        recs = [
            {"id": "svc-1", "label": "Svc1", "kind": "comfyui", "capabilities": [], "cards": [], "control": None},
            {"id": "svc-2", "label": "Svc2", "kind": "comfyui", "capabilities": [], "cards": [], "control": None},
        ]
        await merge_worker_services(store, worker="w1", services=recs, now=100.0)
        await mark_worker_offline(store, worker="w1")
        rows = await store.list()
        assert all(r["status"] == "offline" for r in rows)
    finally:
        await store.close()


@pytest.mark.asyncio
async def test_m_comfyui_taos_worker_url_builds_ctl_without_auth_header(tmp_path):
    seen = []

    async def handler(request: httpx.Request) -> httpx.Response:
        seen.append({k.lower(): v for k, v in request.headers.items()})
        return httpx.Response(200, json={"state": "unloaded", "held": False, "holder": None})

    transport = httpx.MockTransport(handler)
    spec = EngineSpec(name="svc-1", kind="comfyui", url="taos-worker://w1/svc-1", ctl_url="taos-worker://w1/svc-1-ctl")
    adapter = ComfyUIAdapter(spec, ctl_token=None)
    # inject transport by monkeypatching make_http_client usage via adapter.ctl.client path is internal;
    # call status through ctl with transport-backed client
    assert adapter.ctl is not None
    # Use the ctl _call with a patched make_http_client
    from tinyagentos.gpu_broker import comfy_ctl_client as mod
    orig = mod.make_http_client
    mod.make_http_client = lambda **kw: httpx.AsyncClient(transport=transport, **kw)
    try:
        await adapter.ctl.status()
    finally:
        mod.make_http_client = orig
    assert seen
    assert "authorization" not in seen[0]


@pytest.mark.asyncio
async def test_n_proxy_socket_created_0600_in_0700_dir(tmp_path):
    from tinyagentos.worker.service_proxy import proxy_device_settings

    base = tmp_path / "proxies"
    settings = proxy_device_settings(
        base, service_id="svc-1", uid=os.getuid(), gid=os.getgid(), connect="tcp:127.0.0.1:8188")
    st = os.stat(base)
    assert stat.S_IMODE(st.st_mode) == 0o700
    assert not (base / "svc-1.sock").exists()
    assert settings["listen"] == f"unix:{base / 'svc-1.sock'}"
    assert settings["connect"] == "tcp:127.0.0.1:8188"
    assert settings["bind"] == "host" and settings["mode"] == "0600"
    assert settings["uid"] == str(os.getuid()) and settings["gid"] == str(os.getgid())
