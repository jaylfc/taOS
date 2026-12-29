"""Controller-side tests for the worker service gate (tsk-rp5t7e, repair 2 of 2).

Covers points 1-12 plus review regressions A-K on the real app and QueueStore.
"""
from __future__ import annotations

import asyncio
import json
import os
import sys
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__)))
from test_gpu_broker_worker_probe import FakeCluster, FakeWorker, World, _app, _engines

from tinyagentos.cluster.service_registry import merge_worker_services
from tinyagentos.cluster.service_store import ClusterServiceStore
from tinyagentos.gpu_broker import service as broker_service
from tinyagentos.gpu_broker.adapters import ComfyUIAdapter
from tinyagentos.gpu_broker.registry import EngineSpec

_BASE_SVC = {
    "id": "svc-c1", "label": "Comfy", "kind": "comfyui",
    "capabilities": ["image"], "cards": ["GPU-1"], "control": False,
}


async def _ensure_service_store(app) -> ClusterServiceStore:
    store = app.state.cluster_service_store
    if store._db is None:
        await store.init()
    return store


async def _pair_worker(client, app, pair_and_register_worker, name: str = "w1") -> bytes:
    reg = await pair_and_register_worker(
        client, app, {"name": name, "url": "http://localhost:9000", "platform": "linux"},
    )
    assert reg.status_code == 200, reg.text
    key = app.state.cluster_pairing.get_signing_key(name)
    if asyncio.iscoroutine(key):
        key = await key
    return bytes.fromhex(key) if isinstance(key, str) else key


async def _post_heartbeat(client, worker_request_signer, key: bytes, name: str, services):
    body = json.dumps({"name": name, "services": services}).encode()
    headers = {
        **worker_request_signer(key, name, "POST", "/api/cluster/heartbeat", body),
        "content-type": "application/json",
    }
    return await client.post("/api/cluster/heartbeat", content=body, headers=headers)


async def _seed_services(tmp_path, app, *hosts: str, svcs_by_host: dict | None = None) -> ClusterServiceStore:
    store = ClusterServiceStore(tmp_path / "cs.db")
    await store.init()
    app.state.cluster_service_store = store
    if svcs_by_host is not None:
        for host, svcs in svcs_by_host.items():
            await merge_worker_services(store, worker=host, services=svcs)
    else:
        for idx, host in enumerate(hosts, 1):
            await merge_worker_services(store, worker=host, services=[dict(_BASE_SVC, id=f"svc-c{idx}")])
    return store


# ── Point 1: OFFLINE via manager loop on real app ────────────────────────────
@pytest.mark.asyncio
async def test_1_worker_offline_in_manager_marks_services_offline_and_reconciles(
    client, app, pair_and_register_worker, worker_request_signer
):
    store = await _ensure_service_store(app)
    assert getattr(app.state.cluster_manager, "_offline_hook", None) is not None
    key = await _pair_worker(client, app, pair_and_register_worker, "w1")
    hb = await _post_heartbeat(client, worker_request_signer, key, "w1", [{
        "id": "svc-comfy-1", "label": "Comfy", "kind": "comfyui",
        "capabilities": ["image"], "cards": ["GPU-AAA"], "control": True,
    }])
    assert hb.status_code == 200, hb.text

    broker = SimpleNamespace(adapters={}, live=set(), store=None)
    app.state.gpu_broker = broker
    await broker_service.reconcile_worker_service_adapters(app, await store.list())
    assert "svc-comfy-1" in broker.adapters

    app.state.cluster_manager._mark_worker_offline(app.state.cluster_manager._workers["w1"])
    pending = list(getattr(app.state.cluster_manager, "_offline_tasks", ()))
    await (asyncio.gather(*pending) if pending else asyncio.sleep(0.05))
    rec = await store.get("svc-comfy-1")
    assert rec is not None and rec["status"] == "offline"
    assert "svc-comfy-1" not in broker.adapters


# ── Point 2: NAME label_override survives heartbeats, empty clears, >80 refused
@pytest.mark.asyncio
async def test_2_label_override_survives_heartbeat_empty_clears_and_length_checked(
    client, app, pair_and_register_worker, worker_request_signer
):
    store = await _ensure_service_store(app)
    key = await _pair_worker(client, app, pair_and_register_worker, "w1")
    svc = [{"id": "svc-c1", "label": "Worker Name", "kind": "comfyui",
            "capabilities": [], "cards": ["GPU-1"], "control": False}]
    assert (await _post_heartbeat(client, worker_request_signer, key, "w1", svc)).status_code == 200

    r = await client.patch("/api/cluster/services/svc-c1", json={"label": "Studio Comfy"})
    assert r.status_code == 200 and r.json()["label"] == "Studio Comfy"

    assert (await _post_heartbeat(client, worker_request_signer, key, "w1", svc)).status_code == 200
    listed = await client.get("/api/cluster/services")
    assert {row["id"]: row for row in listed.json()}["svc-c1"]["label"] == "Studio Comfy"

    r2 = await client.patch("/api/cluster/services/svc-c1", json={"label": ""})
    assert r2.status_code == 200 and r2.json()["label"] == "Worker Name"

    assert (await client.patch("/api/cluster/services/svc-c1", json={"label": "x" * 81})).status_code == 400
    assert (await store.get("svc-c1"))["label"] == "Worker Name"


# ── Point 3: ADAPTERS BY KIND (only ENGINE_KINDS get adapters) ───────────────
@pytest.mark.asyncio
async def test_3_only_engine_kinds_get_adapters():
    broker = SimpleNamespace(adapters={}, live=set(), store=None)
    records = [
        {"id": "svc-oai", "host": "w1", "kind": "openai", "url": "taos-worker://w1/svc-oai",
         "cards": ["GPU-1"], "control": False, "status": "online"},
        {"id": "svc-sd", "host": "w1", "kind": "stable-diffusion", "url": "taos-worker://w1/svc-sd",
         "cards": ["GPU-1"], "control": False, "status": "online"},
        {"id": "svc-c", "host": "w1", "kind": "comfyui", "url": "taos-worker://w1/svc-c",
         "cards": ["GPU-1"], "control": True, "status": "online"},
    ]
    res = await broker_service.reconcile_worker_service_adapters(broker, records)
    assert res["added"] == ["svc-c"]
    assert "svc-c" in broker.adapters and "svc-oai" not in broker.adapters and "svc-sd" not in broker.adapters


# ── Point 4: CARDS ([] = record only, 1 = uuid, >1 = refused with log) ───────
@pytest.mark.asyncio
async def test_4_cards_mapping_empty_single_and_multi_card(caplog):
    broker = SimpleNamespace(adapters={}, live=set(), store=None)
    records = [
        {"id": "svc-nocard", "host": "w1", "kind": "comfyui", "url": "taos-worker://w1/svc-nocard",
         "cards": [], "control": False, "status": "online"},
        {"id": "svc-one", "host": "w1", "kind": "comfyui", "url": "taos-worker://w1/svc-one",
         "cards": ["GPU-1111"], "control": False, "status": "online"},
        {"id": "svc-two", "host": "w1", "kind": "comfyui", "url": "taos-worker://w1/svc-two",
         "cards": ["GPU-1111", "GPU-2222"], "control": False, "status": "online"},
    ]
    with caplog.at_level("WARNING"):
        res = await broker_service.reconcile_worker_service_adapters(broker, records)
    assert res["added"] == ["svc-one"]
    assert "svc-nocard" not in broker.adapters and "svc-two" not in broker.adapters
    assert broker.adapters["svc-one"].spec.gpu == "GPU-1111"
    assert any("svc-two" in m for m in caplog.messages)


# ── Point 5: HAND-WRITTEN ENGINES UNCHANGED ──────────────────────────────────
@pytest.mark.asyncio
async def test_5_handwritten_engine_without_secret_raises_and_comfy_ctl_guard():
    spec_strata = EngineSpec(name="llm", kind="strata-ctl", url="http://127.0.0.1:9001", gpu="0", token_secret=None)
    spec_comfy = EngineSpec(name="comfy", kind="comfyui", url="http://127.0.0.1:8188",
                            ctl_url="http://127.0.0.1:8189", gpu="0", ctl_token_secret=None)
    fake_app = SimpleNamespace(state=SimpleNamespace(secrets=SimpleNamespace(get=MagicMock())))
    with pytest.raises(RuntimeError, match="secret"):
        await broker_service.build_adapters(fake_app, [spec_strata])
    with pytest.raises(RuntimeError, match="secret"):
        await broker_service.build_adapters(fake_app, [spec_comfy])
    assert ComfyUIAdapter(spec_comfy, ctl_token=None).ctl is None
    spec_w = EngineSpec(name="svc-w", kind="comfyui", url="taos-worker://w1/svc-w",
                        ctl_url="taos-worker://w1/svc-w", gpu="GPU-1")
    assert ComfyUIAdapter(spec_w, ctl_token=None).ctl is not None


# ── Point 6: ONE BUILDER ─────────────────────────────────────────────────────
def test_6_single_adapter_builder():
    assert hasattr(broker_service, "build_adapters")
    assert not hasattr(broker_service, "build_adapters_for_specs")
    assert not hasattr(broker_service, "_build_adapters")


# ── Point 7: FIRST USE + real QueueStore + one-host rule + host failover ─────
@pytest.mark.asyncio
async def test_7a_running_job_with_real_queue_store_keeps_adapter(tmp_path, monkeypatch):
    world = World(loads_to_ready=1)
    app, qs = await _app(tmp_path, monkeypatch, world, FakeCluster(FakeWorker(world, "w1")), [])
    app.state.config.server.pop("gpu_image_engine")
    st = await _seed_services(tmp_path, app, "w1")
    b = await broker_service.get_broker(app)
    assert b is not None
    try:
        jid = await qs.create_job(prompt="x", size="1x1", chat_ref=None, agent=None, user_id=None, engine="svc-c1")
        b.engine_use[jid] = "svc-c1"
        before = b.adapters["svc-c1"]
        await merge_worker_services(st, worker="w1", services=[dict(_BASE_SVC, cards=["GPU-NEW"])])
        await broker_service.reconcile_worker_service_adapters(app, await st.list())
        assert b.adapters["svc-c1"] is before
        await st.mark_host_offline("w1")
        await broker_service.reconcile_worker_service_adapters(app, await st.list())
        assert "svc-c1" in b.adapters
        b.engine_use.clear()
        await merge_worker_services(st, worker="w1", services=[dict(_BASE_SVC, cards=["GPU-NEW"])])
        await broker_service.reconcile_worker_service_adapters(app, await st.list())
        assert b.adapters["svc-c1"].spec.gpu == "GPU-NEW"
    finally:
        await b.stop()
        await st.close()


@pytest.mark.asyncio
async def test_7b_local_engines_not_mixed_with_worker_at_start_or_reconcile(tmp_path, monkeypatch):
    world = World(loads_to_ready=1)
    app, _qs = await _app(tmp_path, monkeypatch, world, FakeCluster(FakeWorker(world, "w1")), _engines(None, None))
    st = await _seed_services(tmp_path, app, "w1")
    b = await broker_service.get_broker(app)
    assert b is not None
    try:
        assert set(b.adapters) == {"strata", "comfyui"}
        await broker_service.reconcile_worker_service_adapters(app, await st.list())
        assert set(b.adapters) == {"strata", "comfyui"}
    finally:
        await b.stop()
        await st.close()


@pytest.mark.asyncio
async def test_7c_host_change_moves_probe_source_and_image_engine(tmp_path, monkeypatch):
    world = World(loads_to_ready=1)
    app, _qs = await _app(
        tmp_path, monkeypatch, world, FakeCluster(FakeWorker(world, "w1"), FakeWorker(world, "w2")), [],
    )
    app.state.config.server.pop("gpu_image_engine")
    st = await _seed_services(tmp_path, app, "w1", "w2")
    b = await broker_service.get_broker(app)
    assert b is not None and set(b.adapters) == {"svc-c1"}
    try:
        await st.mark_host_offline("w1")
        for _ in range(3):
            await broker_service.reconcile_worker_service_adapters(app, await st.list())
        nb = await broker_service.get_broker(app)
        assert nb is not None
        try:
            assert set(nb.adapters) == {"svc-c2"}
            assert nb._probe.source == "w2"
            assert nb.image_engine in nb.adapters
        finally:
            await nb.stop()
    finally:
        await st.close()


# ── Point 8: INPUT validation through real heartbeat route ───────────────────
@pytest.mark.asyncio
async def test_8_heartbeat_services_input_validation_on_real_app(
    client, app, pair_and_register_worker, worker_request_signer
):
    store = await _ensure_service_store(app)
    key = await _pair_worker(client, app, pair_and_register_worker, "w1")
    bad_and_good = [
        "nonsense", 42,
        {"id": "bad-prefix", "label": "x", "kind": "comfyui"},
        {"id": "svc-UPPER", "label": "x", "kind": "comfyui"},
        {"id": "svc-nl\n", "label": "ok", "kind": "comfyui"},
        {"id": "svc-toolonglabel", "label": "a" * 81, "kind": "comfyui"},
        {"id": "svc-toolongkind", "label": "ok", "kind": "k" * 41},
        {"id": "svc-toomanycaps", "label": "ok", "kind": "comfyui", "capabilities": ["c"] * 17},
        {"id": "svc-toomanycards", "label": "ok", "kind": "comfyui", "cards": ["g"] * 17},
        {"id": "svc-good-1", "label": "Good", "kind": "comfyui", "capabilities": ["image"], "cards": ["GPU-1"]},
    ]
    r = await _post_heartbeat(client, worker_request_signer, key, "w1", bad_and_good)
    assert r.status_code == 200, (r.status_code, r.text[:200])
    assert [row["id"] for row in await store.list()] == ["svc-good-1"]

    await merge_worker_services(
        store, worker="w1", services=[dict(_BASE_SVC, id="svc-surr", label="\ud800"), dict(_BASE_SVC, id="svc-good-1")],
    )
    assert [row["id"] for row in await store.list()] == ["svc-good-1"]

    many = [{"id": f"svc-n-{i}", "label": f"S{i}", "kind": "comfyui"} for i in range(70)]
    r2 = await _post_heartbeat(client, worker_request_signer, key, "w1", many)
    assert r2.status_code == 200
    assert len([row for row in await store.list() if row["id"].startswith("svc-n-")]) == 64


# ── Point 9: WRITES (zero DB writes on unchanged heartbeat) ──────────────────
@pytest.mark.asyncio
async def test_9_unchanged_heartbeat_does_not_write_db(tmp_path):
    store = ClusterServiceStore(tmp_path / "cs.db")
    await store.init()
    svc = [{"id": "svc-s1", "label": "Comfy", "kind": "comfyui",
            "capabilities": ["image"], "cards": ["GPU-1"], "control": True}]
    await merge_worker_services(store, worker="w1", services=svc, now=100.0)
    assert (await store.get("svc-s1"))["updated_at"] == 100.0
    orig_upsert, writes = store.upsert, 0

    async def counting_upsert(*args, **kwargs):
        nonlocal writes
        writes += 1
        return await orig_upsert(*args, **kwargs)

    store.upsert = counting_upsert  # type: ignore[method-assign]
    await merge_worker_services(store, worker="w1", services=svc, now=200.0)
    assert writes == 0 and (await store.get("svc-s1"))["updated_at"] == 100.0
    await store.close()


# ── Point 11: TAOSCTL cluster services + services rename ─────────────────────
def test_11_taosctl_cluster_services_and_rename():
    import argparse
    from tinyagentos.cli.taosctl.commands import cluster as cluster_cmd

    parser = argparse.ArgumentParser()
    cluster_cmd.register(parser.add_subparsers(dest="noun"))
    args_list = parser.parse_args(["cluster", "services"])
    args_ren = parser.parse_args(["cluster", "services", "rename", "svc-c1", "My Comfy"])
    fake_client = MagicMock()
    fake_client.get.return_value = [{"id": "svc-c1", "label": "My Comfy", "host": "w1", "kind": "comfyui", "status": "online"}]
    fake_client.patch.return_value = {"id": "svc-c1", "label": "My Comfy"}
    assert args_list.func(args_list, fake_client)[0]["id"] == "svc-c1"
    fake_client.get.assert_called_once_with("/api/cluster/services")
    assert args_ren.func(args_ren, fake_client)["label"] == "My Comfy"
    fake_client.patch.assert_called_once_with("/api/cluster/services/svc-c1", body={"label": "My Comfy"})


# ── Point 12: Real auth boundaries (admin, taosctl local token, agent & device)
@pytest.mark.asyncio
async def test_12_get_and_patch_refuse_real_agent_and_device_keys_allow_admin_and_local_token(client, app):
    store = await _ensure_service_store(app)
    await merge_worker_services(store, worker="w1", services=[{
        "id": "svc-auth", "label": "A", "kind": "comfyui", "capabilities": [], "cards": [], "control": False,
    }])
    assert (await client.get("/api/cluster/services")).status_code == 200
    assert (await client.patch("/api/cluster/services/svc-auth", json={"label": "Admin Label"})).status_code == 200

    agent_token = app.state.auth.mint_agent_local_token("agent-test")
    device = await app.state.device_store.register(
        user_id=getattr(client, "_test_admin_uid", "admin"), platform="test", scopes=["agents:read"],
    )
    local_token = app.state.auth.get_local_token()
    client.cookies.clear()

    for tok in (agent_token, device["scoped_token"]):
        hdr = {"Authorization": f"Bearer {tok}"}
        assert (await client.get("/api/cluster/services", headers=hdr)).status_code in (401, 403)
        assert (await client.patch("/api/cluster/services/svc-auth", json={"label": "Hack"}, headers=hdr)).status_code in (401, 403)
    assert (await store.get("svc-auth"))["label"] == "Admin Label"

    hdr = {"Authorization": f"Bearer {local_token}"}
    assert (await client.get("/api/cluster/services", headers=hdr)).status_code == 200
    assert (await client.patch("/api/cluster/services/svc-auth", json={"label": "CLI Label"}, headers=hdr)).status_code == 200


# ── Follow-up review checks (I, J, K) ────────────────────────────────────────
@pytest.mark.asyncio
async def test_13_image_engine_and_default_engine_rebind_on_adapter_removal(tmp_path, monkeypatch):
    world = World(loads_to_ready=1)
    app, _qs = await _app(tmp_path, monkeypatch, world, FakeCluster(FakeWorker(world, "w1")), [])
    app.state.config.server.pop("gpu_image_engine")
    st = await _seed_services(tmp_path, app, svcs_by_host={"w1": [_BASE_SVC, dict(_BASE_SVC, id="svc-c2")]})
    b = await broker_service.get_broker(app)
    assert b is not None
    try:
        assert b.image_engine == "svc-c1"
        b.default_engine = "svc-c1"
        await st.mark_offline("svc-c1")
        await broker_service.reconcile_worker_service_adapters(app, await st.list())
        b = await broker_service.get_broker(app)
        assert b is not None and set(b.adapters) == {"svc-c2"}
        assert b.image_engine == "svc-c2" and b.default_engine == "svc-c2"
        await st.mark_offline("svc-c2")
        await broker_service.reconcile_worker_service_adapters(app, await st.list())
        assert app.state.gpu_broker is None
    finally:
        if app.state.gpu_broker is not None:
            await app.state.gpu_broker.stop()
        await st.close()


@pytest.mark.asyncio
async def test_14_worker_name_matching_is_case_insensitive(tmp_path, monkeypatch):
    world = World(loads_to_ready=1)
    app, _qs = await _app(
        tmp_path, monkeypatch, world, FakeCluster(FakeWorker(world, "gpu-box")), _engines("GPU-Box", "GPU-Box"),
    )
    st = await _seed_services(tmp_path, app, svcs_by_host={"gpu-box": [_BASE_SVC]})
    b = await broker_service.get_broker(app)
    assert b is not None
    try:
        assert "svc-c1" in b.adapters
        await broker_service.reconcile_worker_service_adapters(app, await st.list())
        assert "svc-c1" in b.adapters
    finally:
        await b.stop()
        await st.close()


@pytest.mark.asyncio
async def test_15_service_warnings_deduplicated_across_heartbeats_and_reset_when_cleared(
    tmp_path, monkeypatch, caplog
):
    world = World(loads_to_ready=1)
    app, _qs = await _app(tmp_path, monkeypatch, world, FakeCluster(FakeWorker(world, "w1")), [])
    app.state.config.server.pop("gpu_image_engine")
    st = await _seed_services(
        tmp_path, app, svcs_by_host={"w1": [_BASE_SVC, dict(_BASE_SVC, id="svc-two", cards=["a", "b"])]},
    )
    b = await broker_service.get_broker(app)
    assert b is not None
    try:
        caplog.clear()
        with caplog.at_level("WARNING"):
            for _ in range(10):
                await broker_service.reconcile_worker_service_adapters(app, await st.list())
        assert sum("svc-two" in m for m in caplog.messages) == 0

        await merge_worker_services(st, worker="w1", services=[_BASE_SVC, dict(_BASE_SVC, id="svc-two", cards=["a"])])
        await broker_service.reconcile_worker_service_adapters(app, await st.list())
        await merge_worker_services(st, worker="w1", services=[_BASE_SVC, dict(_BASE_SVC, id="svc-two", cards=["a", "b"])])
        caplog.clear()
        with caplog.at_level("WARNING"):
            for _ in range(5):
                await broker_service.reconcile_worker_service_adapters(app, await st.list())
        assert sum("svc-two" in m for m in caplog.messages) == 1
    finally:
        await b.stop()
        await st.close()
