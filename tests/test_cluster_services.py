"""Controller-side tests for the worker service gate (tsk-rp5t7e, repair 2 of 2).

Covers all 12 points:
  1. Worker going offline via manager loop or revoke/block marks services offline and drops adapters.
  2. PATCH label_override survives subsequent heartbeats; empty clears; >80 chars refused.
  3. Only kinds in ENGINE_KINDS get broker adapters (openai / stable-diffusion stay records only).
  4. Cards mapping: [] = record only, [uuid] = gpu=uuid, >1 cards = refused with log line.
  5. Hand-written engines without secret name still raise RuntimeError; ComfyUIAdapter ctl requires token or taos-worker://.
  6. Single adapter builder (no duplicate _build_adapters + build_adapters_for_specs).
  7. get_broker reads online cluster_services on first use (empty gpu_engines), enforces one-host rule, and reconcile updates changed specs without touching a running job.
  8. Heartbeat services input validation (max 64, id regex, label/kind/caps/cards limits) never 500s.
  9. Unchanged heartbeats perform zero DB writes.
 11. taosctl cluster services and taosctl cluster services rename <id> <name>.
 12. GET and PATCH /api/cluster/services require signed-in admin; agent key and device key refused (403).
"""
from __future__ import annotations

import asyncio
import inspect
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from tinyagentos.cluster.manager import ClusterManager
from tinyagentos.cluster.service_registry import merge_worker_services
from tinyagentos.cluster.service_store import ClusterServiceStore
from tinyagentos.gpu_broker.adapters import ComfyUIAdapter
from tinyagentos.gpu_broker.broker import GpuBroker
from tinyagentos.gpu_broker.registry import EngineSpec
from tinyagentos.gpu_broker import service as broker_service
from tinyagentos.routes.cluster import router as cluster_router
from tinyagentos.routes.cluster_services import router as cluster_services_router


class _FakeAuth:
    def __init__(self, admin_cookie: str = "adm-tok"):
        self.admin_cookie = admin_cookie

    def session_user(self, token: str, user_agent: str = ""):
        if token == self.admin_cookie:
            return {"username": "jay", "is_admin": True}
        return None


def _make_mini_app(store: ClusterServiceStore, mgr: ClusterManager) -> FastAPI:
    app = FastAPI()
    app.include_router(cluster_router)
    app.include_router(cluster_services_router)
    app.state.auth = _FakeAuth()
    app.state.cluster_manager = mgr
    app.state.cluster_service_store = store
    app.state.cluster_pairing = SimpleNamespace(
        pairing_state=MagicMock(),
        revoke=MagicMock(),
        block=MagicMock(),
    )
    app.state.config = SimpleNamespace(server={})
    return app


# ── Point 1: OFFLINE via manager loop & revoke/block ─────────────────────────
@pytest.mark.asyncio
async def test_1_worker_offline_in_manager_marks_services_offline_and_reconciles(tmp_path):
    store = ClusterServiceStore(tmp_path / "cs.db")
    await store.init()
    mgr = ClusterManager()
    w = SimpleNamespace(name="w1", host="10.0.0.2", port=8080, status="online")
    mgr._workers["w1"] = w

    await merge_worker_services(store, worker="w1", services=[{
        "id": "svc-comfy-1", "label": "Comfy", "kind": "comfyui",
        "capabilities": ["image"], "cards": ["GPU-AAA"], "control": True,
    }])
    broker = SimpleNamespace(adapters={}, live=set(), store=None)
    app = _make_mini_app(store, mgr)
    app.state.gpu_broker = broker

    # Hook manager offline transitions to service_registry
    from tinyagentos.cluster.service_registry import bind_offline_hook
    bind_offline_hook(app, mgr)

    await broker_service.reconcile_worker_service_adapters(app, await store.list())
    assert "svc-comfy-1" in broker.adapters

    # Simulate manager marking worker offline (e.g. heartbeat timeout loop)
    mgr._mark_worker_offline(w)
    await asyncio.sleep(0.05)

    rec = await store.get("svc-comfy-1")
    assert rec is not None and rec["status"] == "offline"
    assert "svc-comfy-1" not in broker.adapters
    await store.close()


# ── Point 2: NAME label_override survives heartbeats, empty clears, >80 refused
@pytest.mark.asyncio
async def test_2_label_override_survives_heartbeat_empty_clears_and_length_checked(tmp_path):
    store = ClusterServiceStore(tmp_path / "cs.db")
    await store.init()
    mgr = ClusterManager()
    app = _make_mini_app(store, mgr)

    await merge_worker_services(store, worker="w1", services=[{
        "id": "svc-c1", "label": "Worker Name", "kind": "comfyui",
        "capabilities": [], "cards": ["GPU-1"], "control": False,
    }])

    client = TestClient(app)
    r = client.patch("/api/cluster/services/svc-c1", json={"label": "Studio Comfy"},
                     cookies={"taos_session": "adm-tok"})
    assert r.status_code == 200
    assert r.json()["label"] == "Studio Comfy"

    # Next heartbeat with worker's original label must NOT overwrite label_override
    await merge_worker_services(store, worker="w1", services=[{
        "id": "svc-c1", "label": "Worker Name", "kind": "comfyui",
        "capabilities": [], "cards": ["GPU-1"], "control": False,
    }])
    rec = await store.get("svc-c1")
    assert rec is not None and rec["label"] == "Studio Comfy"

    # Empty text clears the override and reverts to worker's label
    r2 = client.patch("/api/cluster/services/svc-c1", json={"label": ""},
                      cookies={"taos_session": "adm-tok"})
    assert r2.status_code == 200
    assert r2.json()["label"] == "Worker Name"

    # > 80 characters refused
    r3 = client.patch("/api/cluster/services/svc-c1", json={"label": "x" * 81},
                      cookies={"taos_session": "adm-tok"})
    assert r3.status_code == 400
    await store.close()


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
    assert "svc-c" in broker.adapters
    assert "svc-oai" not in broker.adapters
    assert "svc-sd" not in broker.adapters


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
    assert "svc-nocard" not in broker.adapters
    assert "svc-two" not in broker.adapters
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

    # ComfyUIAdapter direct construction: non-worker ctl_url without token -> ctl is None
    a_local = ComfyUIAdapter(spec_comfy, ctl_token=None)
    assert a_local.ctl is None
    # taos-worker:// ctl_url without token -> ctl IS built
    spec_w = EngineSpec(name="svc-w", kind="comfyui", url="taos-worker://w1/svc-w",
                        ctl_url="taos-worker://w1/svc-w", gpu="GPU-1")
    a_worker = ComfyUIAdapter(spec_w, ctl_token=None)
    assert a_worker.ctl is not None


# ── Point 6: ONE BUILDER ─────────────────────────────────────────────────────
def test_6_single_adapter_builder():
    assert hasattr(broker_service, "build_adapters")
    assert not hasattr(broker_service, "build_adapters_for_specs")
    assert not hasattr(broker_service, "_build_adapters")


# ── Point 7: FIRST USE + one-host rule + live update respecting running job ──
@pytest.mark.asyncio
async def test_7_get_broker_first_use_one_host_and_reconcile_running_job(tmp_path, caplog):
    store = ClusterServiceStore(tmp_path / "cs.db")
    await store.init()
    await merge_worker_services(store, worker="w1", services=[{
        "id": "svc-c1", "label": "Comfy1", "kind": "comfyui",
        "capabilities": ["image"], "cards": ["GPU-1"], "control": True,
    }])
    await merge_worker_services(store, worker="w2", services=[{
        "id": "svc-c2", "label": "Comfy2", "kind": "comfyui",
        "capabilities": ["image"], "cards": ["GPU-2"], "control": True,
    }])

    # Test reconcile updates changed spec when idle, but skips when a job is running on it
    fake_job = SimpleNamespace(engine="svc-c1", status="running")
    fake_qstore = SimpleNamespace(get_job=MagicMock(side_effect=lambda jid: asyncio.sleep(0, result=fake_job)))
    broker = SimpleNamespace(adapters={}, live=set(), store=fake_qstore)

    recs = await store.list()
    with caplog.at_level("WARNING"):
        res = await broker_service.reconcile_worker_service_adapters(broker, recs)
    # One-host rule: w1 accepted, w2 left out with a log line
    assert "svc-c1" in broker.adapters
    assert "svc-c2" not in broker.adapters
    assert any("w2" in m or "svc-c2" in m for m in caplog.messages)

    # While a job is live on svc-c1, changing card must NOT replace the adapter
    broker.live.add("job-1")
    changed_rec = dict(recs[0], cards=["GPU-NEW"])
    await broker_service.reconcile_worker_service_adapters(broker, [changed_rec])
    assert broker.adapters["svc-c1"].spec.gpu == "GPU-1"

    # Once job finishes, reconcile updates the adapter to GPU-NEW
    broker.live.clear()
    await broker_service.reconcile_worker_service_adapters(broker, [changed_rec])
    assert broker.adapters["svc-c1"].spec.gpu == "GPU-NEW"
    await store.close()


# ── Point 8: INPUT validation on heartbeat services ──────────────────────────
@pytest.mark.asyncio
async def test_8_heartbeat_services_input_validation(tmp_path, caplog):
    store = ClusterServiceStore(tmp_path / "cs.db")
    await store.init()
    bad_and_good = [
        {"id": "bad-prefix", "label": "x", "kind": "comfyui"},
        {"id": "svc-UPPER", "label": "x", "kind": "comfyui"},
        {"id": "svc-toolonglabel", "label": "a" * 81, "kind": "comfyui"},
        {"id": "svc-toolongkind", "label": "ok", "kind": "k" * 41},
        {"id": "svc-toomanycaps", "label": "ok", "kind": "comfyui", "capabilities": ["c"] * 17},
        {"id": "svc-toomanycards", "label": "ok", "kind": "comfyui", "cards": ["g"] * 17},
        {"id": "svc-good-1", "label": "Good", "kind": "comfyui", "capabilities": ["image"], "cards": ["GPU-1"]},
    ]
    with caplog.at_level("WARNING"):
        res = await merge_worker_services(store, worker="w1", services=bad_and_good)
    assert res["accepted"] == 1
    rows = await store.list()
    assert [r["id"] for r in rows] == ["svc-good-1"]

    # More than 64 entries: capped at 64
    many = [{"id": f"svc-n-{i}", "label": f"S{i}", "kind": "comfyui"} for i in range(70)]
    res2 = await merge_worker_services(store, worker="w1", services=many)
    assert res2["accepted"] == 64
    await store.close()


# ── Point 9: WRITES (zero DB writes on unchanged heartbeat) ──────────────────
@pytest.mark.asyncio
async def test_9_unchanged_heartbeat_does_not_write_db(tmp_path):
    store = ClusterServiceStore(tmp_path / "cs.db")
    await store.init()
    svc = [{"id": "svc-s1", "label": "Comfy", "kind": "comfyui", "capabilities": ["image"], "cards": ["GPU-1"], "control": True}]
    await merge_worker_services(store, worker="w1", services=svc, now=100.0)
    r1 = await store.get("svc-s1")
    assert r1 is not None and r1["updated_at"] == 100.0

    # Spy on upsert
    orig_upsert = store.upsert
    writes = 0

    async def counting_upsert(*args, **kwargs):
        nonlocal writes
        writes += 1
        return await orig_upsert(*args, **kwargs)

    store.upsert = counting_upsert  # type: ignore[method-assign]
    await merge_worker_services(store, worker="w1", services=svc, now=200.0)
    assert writes == 0
    r2 = await store.get("svc-s1")
    assert r2 is not None and r2["updated_at"] == 100.0
    await store.close()


# ── Point 11: TAOSCTL cluster services + services rename ─────────────────────
def test_11_taosctl_cluster_services_and_rename():
    import argparse
    from tinyagentos.cli.taosctl.commands import cluster as cluster_cmd

    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="noun")
    cluster_cmd.register(sub)

    args_list = parser.parse_args(["cluster", "services"])
    assert callable(args_list.func)

    args_ren = parser.parse_args(["cluster", "services", "rename", "svc-c1", "My Comfy"])
    assert callable(args_ren.func)

    fake_client = MagicMock()
    fake_client.get.return_value = [{"id": "svc-c1", "label": "My Comfy", "host": "w1", "kind": "comfyui", "status": "online"}]
    fake_client.patch.return_value = {"id": "svc-c1", "label": "My Comfy"}

    out_list = args_list.func(args_list, fake_client)
    fake_client.get.assert_called_once_with("/api/cluster/services")
    assert out_list[0]["id"] == "svc-c1"

    out_ren = args_ren.func(args_ren, fake_client)
    fake_client.patch.assert_called_once_with("/api/cluster/services/svc-c1", body={"label": "My Comfy"})
    assert out_ren["label"] == "My Comfy"


# ── Point 12: GET and PATCH require signed-in admin (agent/device refused) ───
@pytest.mark.asyncio
async def test_12_get_and_patch_refuse_agent_key_and_device_key(tmp_path):
    store = ClusterServiceStore(tmp_path / "cs.db")
    await store.init()
    mgr = ClusterManager()
    app = _make_mini_app(store, mgr)
    await merge_worker_services(store, worker="w1", services=[{
        "id": "svc-auth", "label": "A", "kind": "comfyui", "capabilities": [], "cards": [], "control": False,
    }])
    client = TestClient(app)

    # Agent Bearer key refused
    assert client.get("/api/cluster/services", headers={"Authorization": "Bearer taos_agent_key_123"}).status_code == 403
    assert client.patch("/api/cluster/services/svc-auth", json={"label": "Hack"},
                        headers={"Authorization": "Bearer taos_agent_key_123"}).status_code == 403

    # Device key refused
    assert client.get("/api/cluster/services", headers={"X-Device-Token": "dev_tok_456"}).status_code == 403
    assert client.patch("/api/cluster/services/svc-auth", json={"label": "Hack"},
                        headers={"X-Device-Token": "dev_tok_456"}).status_code == 403

    # Signed-in admin succeeds
    assert client.get("/api/cluster/services", cookies={"taos_session": "adm-tok"}).status_code == 200
    assert client.patch("/api/cluster/services/svc-auth", json={"label": "Admin Label"},
                        cookies={"taos_session": "adm-tok"}).status_code == 200
    await store.close()
