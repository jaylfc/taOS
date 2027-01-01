"""Regression tests for the 15 review points on #5156 (issuecomment-8138119993)."""
from __future__ import annotations

import asyncio
import json
import os
import sys
from types import SimpleNamespace
from unittest.mock import MagicMock

import httpx
import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__)))
from test_gpu_broker_worker_probe import FakeCluster, FakeWorker, World, _app

from tinyagentos.cluster.service_registry import (
    _service_lock,
    handle_heartbeat_services,
    handle_worker_offline,
    merge_worker_services,
)
from tinyagentos.cluster.service_store import ClusterServiceStore
from tinyagentos.gpu_broker import service as broker_service
from tinyagentos.gpu_broker.adapters import ComfyUIAdapter
from tinyagentos.gpu_broker.registry import EngineSpec
from tinyagentos.worker import service_manifest as manifest_mod
from tinyagentos.worker.service_gate import GateRequest, ServiceGate
from tinyagentos.worker.service_manifest import ManifestError, ServiceManifest

_SVC = {
    "id": "svc-c1", "label": "Comfy", "kind": "comfyui",
    "capabilities": ["image"], "cards": ["GPU-1"], "control": False,
}


async def _broker_with_svcs(tmp_path, monkeypatch, svcs, *, host="w1"):
    world = World(loads_to_ready=1)
    app, qs = await _app(tmp_path, monkeypatch, world, FakeCluster(FakeWorker(world, host)), [])
    app.state.config.server.pop("gpu_image_engine", None)
    st = ClusterServiceStore(tmp_path / "cs.db")
    await st.init()
    app.state.cluster_service_store = st
    await merge_worker_services(st, worker=host, services=svcs)
    b = await broker_service.get_broker(app)
    assert b is not None
    return app, qs, st, b


# 1. engine_use filled before first await in submit, cleared on exception & cancel
@pytest.mark.asyncio
async def test_01_engine_use_filled_before_submit_await_and_cleared_on_error_and_cancel(tmp_path, monkeypatch):
    app, qs, st, b = await _broker_with_svcs(tmp_path, monkeypatch, [_SVC])
    try:
        seen_in_create = []
        orig_create = qs.create_job

        async def spy_create(*args, **kwargs):
            seen_in_create.append(dict(b.engine_use))
            return await orig_create(*args, **kwargs)

        qs.create_job = spy_create
        jid = await b.submit(prompt="p", size="1x1", chat_ref=None)
        assert seen_in_create and "svc-c1" in seen_in_create[0].values()
        assert b.engine_use.get(jid) == "svc-c1"

        assert await b.cancel_job(jid) is True
        assert jid not in b.engine_use

        async def boom_create(*args, **kwargs):
            assert "svc-c1" in b.engine_use.values()
            raise RuntimeError("db boom")

        qs.create_job = boom_create
        with pytest.raises(RuntimeError, match="db boom"):
            await b.submit(prompt="p", size="1x1", chat_ref=None)
        assert not b.engine_use
    finally:
        await b.stop()
        await st.close()


# 2. Running job (after admit, live empty) protects adapter & broker without store lookup
@pytest.mark.asyncio
async def test_02_running_job_protects_adapter_and_broker_without_store_lookup(tmp_path, monkeypatch):
    app, qs, st, b = await _broker_with_svcs(tmp_path, monkeypatch, [_SVC])
    try:
        b.live.clear()
        b.engine_use["job-running"] = "svc-c1"
        qs.get_job = MagicMock(side_effect=AssertionError("must not query store"))
        before = b.adapters["svc-c1"]

        await st.mark_host_offline("w1")
        await broker_service.reconcile_worker_service_adapters(app, await st.list())
        assert b.adapters["svc-c1"] is before
        assert app.state.gpu_broker is b
    finally:
        await b.stop()
        await st.close()


# 3. Deferred reconcile runs when last job leaves an engine
@pytest.mark.asyncio
async def test_03_deferred_reconcile_runs_when_last_job_leaves_engine(tmp_path, monkeypatch):
    app, _qs, st, b = await _broker_with_svcs(tmp_path, monkeypatch, [_SVC])
    try:
        b.engine_use["j1"] = "svc-c1"
        await st.mark_host_offline("w1")
        await broker_service.reconcile_worker_service_adapters(app, await st.list())
        assert "svc-c1" in b.adapters and b._deferred_reconcile is True

        await b._release_engine_use("j1")
        assert "svc-c1" not in b.adapters
        assert app.state.gpu_broker is None
    finally:
        if app.state.gpu_broker is not None:
            await app.state.gpu_broker.stop()
        await st.close()


# 4. run_job fails cleanly when its recorded engine is gone (no fallback to another)
@pytest.mark.asyncio
async def test_04_run_job_fails_cleanly_when_recorded_engine_is_gone(tmp_path, monkeypatch):
    app, qs, st, b = await _broker_with_svcs(tmp_path, monkeypatch, [_SVC, dict(_SVC, id="svc-c2")])
    try:
        jid = await qs.create_job(prompt="x", size="1x1", chat_ref=None, agent=None, user_id=None, engine="svc-c1")
        b.adapters.pop("svc-c1")
        b.image_engine = "svc-c2"
        await b.run_job(jid)
        job = await qs.get_job(jid)
        assert job["status"] == "failed"
        assert "svc-c1" in (job.get("error") or "")
        assert jid not in b.engine_use
    finally:
        await b.stop()
        await st.close()


# 5. Hand-written engine named svc-* is never removed by reconcile
@pytest.mark.asyncio
async def test_05_handwritten_svc_named_engine_is_not_removed(tmp_path, monkeypatch):
    app, _qs, st, b = await _broker_with_svcs(tmp_path, monkeypatch, [_SVC])
    try:
        manual_spec = EngineSpec(name="svc-manual", kind="comfyui", url="http://127.0.0.1:8188", gpu="0")
        b.adapters["svc-manual"] = ComfyUIAdapter(manual_spec, ctl_token=None)
        assert "svc-c1" in b.service_adapters and "svc-manual" not in b.service_adapters

        await st.mark_host_offline("w1")
        await broker_service.reconcile_worker_service_adapters(app, await st.list())
        assert "svc-c1" not in b.adapters
        assert "svc-manual" in b.adapters
    finally:
        if app.state.gpu_broker is not None:
            await app.state.gpu_broker.stop()
        await st.close()


# 6. Rename updates adapter label in broker via _spec_signature + reconcile
@pytest.mark.asyncio
async def test_06_rename_reconciles_adapter_label(client, app, pair_and_register_worker, worker_request_signer):
    st = app.state.cluster_service_store
    if st._db is None:
        await st.init()
    reg = await pair_and_register_worker(client, app, {"name": "w1", "url": "http://localhost:9000", "platform": "linux"})
    assert reg.status_code == 200
    raw_k = await app.state.cluster_pairing.get_signing_key("w1")
    key = bytes.fromhex(raw_k) if isinstance(raw_k, str) else raw_k
    body = json.dumps({"name": "w1", "services": [_SVC]}).encode()
    hb = await client.post(
        "/api/cluster/heartbeat",
        content=body,
        headers={**worker_request_signer(key, "w1", "POST", "/api/cluster/heartbeat", body), "content-type": "application/json"},
    )
    assert hb.status_code == 200

    broker = SimpleNamespace(adapters={}, live=set(), engine_use={}, service_adapters=set())
    app.state.gpu_broker = broker
    await broker_service.reconcile_worker_service_adapters(app, await st.list())
    assert broker.adapters["svc-c1"].spec.display_label == "Comfy"

    r = await client.patch("/api/cluster/services/svc-c1", json={"label": "Studio Comfy"})
    assert r.status_code == 200
    assert broker.adapters["svc-c1"].spec.display_label == "Studio Comfy"


# 7. image_engine keeps qcfg choice while adapter exists, updates qcfg when gone
@pytest.mark.asyncio
async def test_07_image_engine_preserves_qcfg_choice_and_updates_qcfg_on_removal(tmp_path, monkeypatch):
    app, _qs, st, b = await _broker_with_svcs(tmp_path, monkeypatch, [_SVC, dict(_SVC, id="svc-c2")])
    try:
        app.state.config.server["gpu_image_engine"] = "svc-c1"
        b.image_engine = "svc-c2"
        b.qcfg.gpu_image_engine = "svc-c2"

        await broker_service.reconcile_worker_service_adapters(app, await st.list())
        assert b.image_engine == "svc-c2" and b.qcfg.gpu_image_engine == "svc-c2"

        await st.mark_offline("svc-c2")
        await broker_service.reconcile_worker_service_adapters(app, await st.list())
        assert b.image_engine == "svc-c1" and b.qcfg.gpu_image_engine == "svc-c1"
    finally:
        await b.stop()
        await st.close()


# 8. Single per-app asyncio.Lock serialises heartbeats and offline transitions
@pytest.mark.asyncio
async def test_08_service_lock_serialises_heartbeat_and_offline(tmp_path):
    st = ClusterServiceStore(tmp_path / "cs.db")
    await st.init()
    app = SimpleNamespace(state=SimpleNamespace(cluster_service_store=st, cluster_manager=None))
    assert _service_lock(app) is _service_lock(app)

    active = 0
    max_active = 0
    orig_upsert = st.upsert

    async def slow_upsert(rec, *, now=None):
        nonlocal active, max_active
        active += 1
        max_active = max(max_active, active)
        await asyncio.sleep(0.02)
        try:
            return await orig_upsert(rec, now=now)
        finally:
            active -= 1

    st.upsert = slow_upsert
    await asyncio.gather(
        handle_heartbeat_services(app, "w1", "online", [_SVC]),
        handle_heartbeat_services(app, "w1", "online", [dict(_SVC, label="B")]),
        handle_worker_offline(app, "w1"),
    )
    assert max_active == 1
    await st.close()


# 9. SQL owner check refuses overwrite from another host and does not count as accepted
@pytest.mark.asyncio
async def test_09_sql_owner_check_refuses_other_host_and_does_not_count(tmp_path, caplog):
    st = ClusterServiceStore(tmp_path / "cs.db")
    await st.init()
    try:
        assert await st.upsert({
            "id": "svc-c1", "host": "w1", "label": "W1", "kind": "comfyui",
            "capabilities": [], "cards": ["GPU-1"], "control": False,
            "url": "taos-worker://w1/svc-c1", "status": "online", "missing_heartbeats": 0,
        }) is True
        assert await st.upsert({
            "id": "svc-c1", "host": "w2", "label": "Hijack", "kind": "comfyui",
            "capabilities": [], "cards": ["GPU-2"], "control": False,
            "url": "taos-worker://w2/svc-c1", "status": "online", "missing_heartbeats": 0,
        }) is False
        rec = await st.get("svc-c1")
        assert rec is not None and rec["host"] == "w1" and rec["label"] == "W1"

        # Even if store.list() missed a racing insert, merge_worker_services respects upsert()==False
        orig_list = st.list
        st.list = lambda: asyncio.sleep(0, result=[])
        with caplog.at_level("WARNING"):
            res = await merge_worker_services(st, worker="w2", services=[_SVC])
        st.list = orig_list
        assert res["accepted"] == 0 and res["seen"] == 0
        assert any("refused" in m for m in caplog.messages)
    finally:
        await st.close()


# 10. Heartbeat reads live manager status: offline stays offline; draining/yielded blocks new jobs only
@pytest.mark.asyncio
async def test_10_heartbeat_respects_live_manager_offline_and_draining_yielded(tmp_path, monkeypatch):
    app, _qs, st, b = await _broker_with_svcs(tmp_path, monkeypatch, [_SVC, dict(_SVC, id="svc-c2")])
    try:
        worker_obj = SimpleNamespace(status="offline")
        app.state.cluster_manager = SimpleNamespace(get_worker=lambda name: worker_obj, lease_for_card_uuid=lambda uuid: None)

        # Stale heartbeat claiming online while manager says offline -> stays offline
        await handle_heartbeat_services(app, "w1", "online", [_SVC])
        assert (await st.get("svc-c1"))["status"] == "offline"

        # Bring online, rebuild broker on first use, put a running job on svc-c1, then drain
        worker_obj.status = "online"
        await handle_heartbeat_services(app, "w1", "online", [_SVC, dict(_SVC, id="svc-c2")])
        b = await broker_service.get_broker(app)
        assert b is not None and set(b.adapters) == {"svc-c1", "svc-c2"}

        b.engine_use["job-1"] = "svc-c1"
        worker_obj.status = "draining"
        await handle_heartbeat_services(app, "w1", "online", [_SVC, dict(_SVC, id="svc-c2")])
        assert "svc-c1" in b.adapters  # running job left alone
        assert "svc-c2" not in b.adapters  # idle adapter removed so no new jobs go to it

        # Yielded behaves the same
        worker_obj.status = "yielded"
        await handle_heartbeat_services(app, "w1", "online", [_SVC, dict(_SVC, id="svc-c2")])
        assert "svc-c1" in b.adapters and "svc-c2" not in b.adapters
    finally:
        await b.stop()
        await st.close()


# 11. Startup init marks persisted records offline while keeping label_override
@pytest.mark.asyncio
async def test_11_startup_init_marks_records_offline_and_keeps_label_override(tmp_path):
    db = tmp_path / "cs.db"
    st1 = ClusterServiceStore(db)
    await st1.init()
    await merge_worker_services(st1, worker="w1", services=[_SVC])
    await st1.rename("svc-c1", "My Studio")
    assert (await st1.get("svc-c1"))["status"] == "online"
    await st1.close()

    st2 = ClusterServiceStore(db)
    await st2.init()
    rec = await st2.get("svc-c1")
    assert rec is not None
    assert rec["status"] == "offline"
    assert rec["label_override"] == "My Studio" and rec["label"] == "My Studio"
    await st2.close()


# 12. Revoke and block clean up services regardless of worker status
@pytest.mark.asyncio
async def test_12_revoke_and_block_clean_up_services_for_non_online_workers(
    client, app, pair_and_register_worker, worker_request_signer
):
    st = app.state.cluster_service_store
    if st._db is None:
        await st.init()
    broker = SimpleNamespace(adapters={}, live=set(), engine_use={}, service_adapters=set())
    app.state.gpu_broker = broker

    for name, status, endpoint in (("w-rev", "draining", "revoke"), ("w-blk", "yielded", "block")):
        reg = await pair_and_register_worker(client, app, {"name": name, "url": "http://localhost:9000", "platform": "linux"})
        assert reg.status_code == 200
        raw_k = await app.state.cluster_pairing.get_signing_key(name)
        key = bytes.fromhex(raw_k) if isinstance(raw_k, str) else raw_k
        sid = f"svc-{name}"
        body = json.dumps({"name": name, "services": [dict(_SVC, id=sid)]}).encode()
        hb = await client.post(
            "/api/cluster/heartbeat",
            content=body,
            headers={**worker_request_signer(key, name, "POST", "/api/cluster/heartbeat", body), "content-type": "application/json"},
        )
        assert hb.status_code == 200
        assert (await st.get(sid))["status"] == "online"

        app.state.cluster_manager._workers[name].status = status
        resp = await client.post(f"/api/cluster/workers/{name}/{endpoint}")
        assert resp.status_code == 200, resp.text
        assert (await st.get(sid))["status"] == "offline"
        assert sid not in broker.adapters


# 13. ServiceGate clears remembered holder on comfy-ctl unload (KIND_RULES[kind][2])
def test_13_service_gate_clears_holder_on_comfy_ctl_unload(tmp_path):
    tok = tmp_path / "tok"
    tok.write_text("secret", encoding="utf-8")
    manifest = ServiceManifest.from_dict({
        "id": "svc-ctl", "label": "ComfyCtl", "kind": "comfy-ctl",
        "local": {"url": "http://127.0.0.1:18000"},
        "ctl": {"local": "http://127.0.0.1:18001", "token_file": str(tok), "hold_grace_s": 60},
    })
    gate = ServiceGate(
        [manifest], worker_name="w1", controller_fingerprint="ab" * 32,
        transport=httpx.MockTransport(lambda req: httpx.Response(200, json={"ok": True})),
    )
    load_body = json.dumps({"holder": "job-1"}).encode()
    r1 = asyncio.run(gate.handle(GateRequest(1, "POST", "svc-ctl", "/engine/load", body=load_body)))
    assert r1.status == 200 and "svc-ctl" in gate._last_holder
    r2 = asyncio.run(gate.handle(GateRequest(2, "POST", "svc-ctl", "/engine/unload", body=load_body)))
    assert r2.status == 200 and "svc-ctl" not in gate._last_holder


# 14. ServiceManifest enforces shared controller limits
@pytest.mark.parametrize("patch", [
    {"label": "x" * 81},
    {"label": "\ud800"},
    {"kind": "k" * 41},
    {"capabilities": ["c"] * 17},
    {"cards": ["g"] * 17},
    {"capabilities": ["x" * 81]},
    {"cards": ["\ud800"]},
])
def test_14_service_manifest_enforces_shared_limits(patch):
    raw = {
        "id": "svc-lim", "label": "Ok", "kind": "comfyui",
        "capabilities": ["image"], "cards": ["GPU-1"],
        "local": {"url": "http://127.0.0.1:18000"},
    }
    raw.update(patch)
    with pytest.raises(ManifestError):
        ServiceManifest.from_dict(raw)


# 15. write_manifest uses atomic_write_bytes(path, data, mode=0o600)
def test_15_write_manifest_uses_atomic_write_bytes(tmp_path, monkeypatch):
    calls = []

    def spy_atomic(path, data, *, mode=None):
        calls.append((path, data, mode))
        path.write_bytes(data)

    monkeypatch.setattr(manifest_mod, "atomic_write_bytes", spy_atomic)
    out = manifest_mod.write_manifest(tmp_path, {"id": "svc-atom", "label": "A"})
    assert len(calls) == 1
    assert calls[0][0] == out and calls[0][2] == 0o600


# 16. Draining/yielded worker refuses new submit (no row written) while active job finishes,
#     and accepts again if the worker returns online before the job ends.
@pytest.mark.asyncio
async def test_16_draining_refuses_new_submit_and_recovers_if_worker_returns_online(tmp_path, monkeypatch):
    from tinyagentos.gpu_broker.broker import JobError

    app, qs, st, b = await _broker_with_svcs(tmp_path, monkeypatch, [_SVC])
    try:
        worker_obj = SimpleNamespace(status="online")
        app.state.cluster_manager = SimpleNamespace(get_worker=lambda name: worker_obj)

        # the first job stays running until the end of the test (stop() cancels it)
        started = asyncio.Event()

        async def still_running(_job_id):
            started.set()
            await asyncio.Event().wait()

        monkeypatch.setattr(b, "run_job", still_running)
        jid1 = await b.submit(prompt="first", size="1x1", chat_ref=None)
        await asyncio.wait_for(started.wait(), 5)
        assert jid1 in b.engine_use

        worker_obj.status = "draining"
        await handle_heartbeat_services(app, "w1", "online", [_SVC])
        assert "svc-c1" in b.adapters and "svc-c1" in b.retiring
        assert b.image_engine is None

        b2 = await broker_service.get_broker(app)
        assert b2 is b
        before_jobs = len(await qs.list_jobs())
        with pytest.raises(JobError, match="no image engine"):
            await b2.submit(prompt="second", size="1x1", chat_ref=None)
        assert len(await qs.list_jobs()) == before_jobs

        # Worker returns online while jid1 is still running -> accepts jobs again
        worker_obj.status = "online"
        await handle_heartbeat_services(app, "w1", "online", [_SVC])
        assert "svc-c1" not in b.retiring and b.image_engine == "svc-c1"
        jid2 = await b.submit(prompt="third", size="1x1", chat_ref=None)
        assert jid2 != jid1 and jid2 in b.engine_use
    finally:
        await b.stop()
        await st.close()


# 17. Cancelling a job before admit clears broker.live so offline worker retires the broker.
@pytest.mark.asyncio
async def test_17_cancel_before_admit_clears_live_and_allows_broker_retirement(tmp_path, monkeypatch):
    app, _qs, st, b = await _broker_with_svcs(tmp_path, monkeypatch, [_SVC])
    try:
        jid = await b.submit(prompt="cancel me", size="1x1", chat_ref=None)
        assert await b.cancel_job(jid) is True
        await b.run_job(jid)
        assert not b.live and not b.engine_use

        await st.mark_host_offline("w1")
        await broker_service.reconcile_worker_service_adapters(app, await st.list())
        assert app.state.gpu_broker is None
    finally:
        if app.state.gpu_broker is not None:
            await app.state.gpu_broker.stop()
        await st.close()


# 18. Revoke and block call this after the key is gone, so a failing service store must not raise.
@pytest.mark.asyncio
async def test_18_offline_handling_logs_a_failing_store_and_does_not_raise(tmp_path, caplog):
    store = ClusterServiceStore(tmp_path / "never-opened.db")
    app = SimpleNamespace(state=SimpleNamespace(cluster_service_store=store))
    await handle_worker_offline(app, "w1")
    assert "marking the services of w1 offline failed" in caplog.text
