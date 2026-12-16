"""Placement for models: model -> engine -> app intersect for every queue job; API and taosctl round-trip."""
from __future__ import annotations

import httpx
import pytest
from fastapi import FastAPI, Request

from helpers.gpu_placement_helpers import adapter_calls, make_broker, two_card_probe
from helpers.gpu_queue_fakes import World
from tinyagentos.cli.taosctl import __main__ as cli_main
from tinyagentos.gpu_placement_store import GpuPlacementStore

RealClient = httpx.AsyncClient  # the fakes patch httpx.AsyncClient per test
S = dict(prompt="a fox", size="512x512", chat_ref="c1", agent="ann")


def _ckpt(w) -> str:
    return w.last_prompt["4"]["inputs"]["ckpt_name"]


@pytest.mark.asyncio
async def test_model_pinned_to_gpu1_never_loads_on_gpu0(tmp_path, monkeypatch):
    w = World(checkpoints=("pinned.safetensors", "free.safetensors"))
    broker, qs, ps = await make_broker(tmp_path, monkeypatch, w, engine_pin=None)
    await ps.set("model", "pinned.safetensors", ["1"])
    job_id = await broker.submit(**S)
    await broker.run_job(job_id)
    assert (await qs.get_job(job_id))["status"] == "done"
    assert _ckpt(w) == "free.safetensors"


@pytest.mark.asyncio
async def test_only_model_pinned_elsewhere_fails_with_reason_and_no_calls(tmp_path, monkeypatch):
    w = World(checkpoints=("pinned.safetensors",))
    broker, qs, ps = await make_broker(tmp_path, monkeypatch, w, engine_pin=None)
    await ps.set("model", "pinned.safetensors", ["1"])
    job_id = await broker.submit(**S)
    await broker.run_job(job_id)
    job = await qs.get_job(job_id)
    assert job["status"] == "failed"
    assert job["error"] == "model pinned.safetensors is limited to RTX 3060, but ComfyUI runs on RTX 3090"
    assert adapter_calls(w) == []


@pytest.mark.asyncio
async def test_model_and_engine_pins_intersect_and_empty_intersection_fails(tmp_path, monkeypatch):
    from tinyagentos.gpu_broker.placement_resolve import resolve

    w = World()
    broker, qs, ps = await make_broker(tmp_path, monkeypatch, w, engine_pin=("0", "1"))
    await ps.set("model", "sd15.safetensors", ["1"])  # engine allows both, model only the 3060
    devs = two_card_probe(w)()
    res = await resolve(ps, devs, engine="comfyui", model="sd15.safetensors")
    assert [d.index for d in res.devices] == [1] and res.reason is None
    await ps.set("engine", "comfyui", ["0"])
    res = await resolve(ps, devs, engine="comfyui", model="sd15.safetensors", label="ComfyUI")  # registry label
    assert res.devices == [] and res.reason == "ComfyUI is limited to RTX 3090, but model sd15.safetensors is limited to RTX 3060"
    job_id = await broker.submit(**S)
    await broker.run_job(job_id)
    job = await qs.get_job(job_id)
    assert job["status"] == "failed" and "sd15.safetensors is limited to RTX 3060" in job["error"]
    assert adapter_calls(w) == []


@pytest.mark.asyncio
async def test_app_layer_intersects_too(tmp_path):
    from tinyagentos.gpu_broker.placement_resolve import resolve

    ps = GpuPlacementStore(tmp_path / "p.db")
    await ps.init()
    await ps.set("app", "studio", ["1"])
    w = World()
    res = await resolve(ps, two_card_probe(w)(), engine="comfyui", model="m", app="studio", fixed_card="0")
    assert res.devices == [] and "app studio is limited to RTX 3060" in res.reason


@pytest.mark.asyncio
@pytest.mark.parametrize("app_subject,submit_app", [("comfyui", None), ("studio", "studio")])
async def test_app_pin_blocks_broker_job_with_no_engine_calls(tmp_path, monkeypatch, app_subject, submit_app):
    w = World()
    broker, qs, ps = await make_broker(tmp_path, monkeypatch, w, engine_pin=("0",))
    await ps.set("app", app_subject, ["1"])
    job_id = await broker.submit(**S, app=submit_app)
    await broker.run_job(job_id)
    job = await qs.get_job(job_id)
    assert job["status"] == "failed"
    assert f"app {app_subject} is limited to RTX 3060" in job["error"]
    blocked = [e for e in await qs.events(job_id) if e["state"] == "blocked"]
    assert blocked and blocked[0]["detail"]["fatal"] is True and blocked[0]["detail"]["reason"] == job["error"]
    assert adapter_calls(w) == [] and w.object_info_calls == 0


@pytest.mark.asyncio
async def test_model_ram_limit_below_need_fails_before_loading(tmp_path, monkeypatch):
    w = World()
    broker, qs, ps = await make_broker(tmp_path, monkeypatch, w, engine_pin=None)
    await ps.set("model", "sd15.safetensors", "any", ram_limit_mib=4096)  # ComfyUI declares 8192 MiB
    job_id = await broker.submit(**S)
    await broker.run_job(job_id)
    job = await qs.get_job(job_id)
    assert job["status"] == "failed"
    assert job["error"] == "model sd15.safetensors needs 8192 MiB but is limited to 4096 MiB"
    assert adapter_calls(w) == []


@pytest.mark.asyncio
async def test_model_too_big_for_the_card_is_ruled_out(tmp_path):
    from tinyagentos.gpu_broker.placement_resolve import resolve

    ps = GpuPlacementStore(tmp_path / "p.db")
    await ps.init()
    res = await resolve(ps, two_card_probe(World())(), engine="comfyui", model="m", need_mb=20000)
    assert [d.index for d in res.devices] == [0]  # the 12 GiB 3060 cannot hold it


# -- API ----------------------------------------------------------------------
class _Broker:
    def __init__(self):
        self.notified = 0

    def notify_placement_changed(self):
        self.notified += 1


def _app(ps, broker, *, admin=True, user="u1"):
    from tinyagentos.routes import gpu_placement

    app = FastAPI()

    @app.middleware("http")
    async def _auth(request: Request, call_next):
        request.state.user_id, request.state.is_admin = user, admin
        return await call_next(request)

    app.include_router(gpu_placement.router)
    app.state.gpu_placement_store, app.state.gpu_broker = ps, broker
    return app


@pytest.mark.asyncio
async def test_api_round_trip_and_reevaluation(tmp_path):
    ps = GpuPlacementStore(tmp_path / "p.db")
    await ps.init()
    broker = _Broker()
    async with RealClient(transport=httpx.ASGITransport(app=_app(ps, broker)), base_url="http://t") as c:
        r = await c.put("/api/gpu/placement/model/org/sd15.safetensors", json={"gpus": ["1"], "ram_limit_mib": 4096})
        assert r.status_code == 200 and r.json() == {"kind": "model", "id": "org/sd15.safetensors", "gpus": ["1"], "ram_limit_mib": 4096,
                                                     "vram_budget_mib": None}
        assert (await c.get("/api/gpu/placement/model/org/sd15.safetensors")).json()["gpus"] == ["1"]
        await c.put("/api/gpu/placement/engine/comfyui", json={"gpus": "any"})
        listed = (await c.get("/api/gpu/placement")).json()["placements"]
        assert {(p["kind"], p["id"]) for p in listed} == {("model", "org/sd15.safetensors"), ("engine", "comfyui")}
        only = (await c.get("/api/gpu/placement", params={"kind": "engine"})).json()["placements"]
        assert [p["id"] for p in only] == ["comfyui"]
        assert (await c.delete("/api/gpu/placement/model/org/sd15.safetensors")).status_code == 200
        assert (await c.get("/api/gpu/placement/model/org/sd15.safetensors")).json()["gpus"] == "any"
        assert (await c.delete("/api/gpu/placement/model/org/sd15.safetensors")).status_code == 404
        assert (await c.put("/api/gpu/placement/widget/x", json={"gpus": "any"})).status_code == 400
        assert (await c.put("/api/gpu/placement/model/x", json={"gpus": []})).status_code == 400
        assert (await c.put("/api/gpu/placement/model/x", json={"ram_limit_mib": -5})).status_code == 400
    assert broker.notified == 3  # two PUTs and the one DELETE that removed a row


@pytest.mark.asyncio
async def test_api_writes_need_admin_reads_do_not(tmp_path):
    ps = GpuPlacementStore(tmp_path / "p.db")
    await ps.init()
    async with RealClient(transport=httpx.ASGITransport(app=_app(ps, _Broker(), admin=False)), base_url="http://t") as c:
        assert (await c.put("/api/gpu/placement/engine/comfyui", json={"gpus": ["1"]})).status_code == 403
        assert (await c.put("/api/gpu/placement/model/m", json={"gpus": ["1"]})).status_code == 403
        assert (await c.delete("/api/gpu/placement/app/a")).status_code == 403
        assert (await c.get("/api/gpu/placement/engine/comfyui")).status_code == 200
    assert await ps.list() == []


# -- taosctl --------------------------------------------------------------------
class _FakeClient:
    def __init__(self):
        self.calls, self.base_url, self.token = [], "http://x", "t"

    def get(self, path, params=None):
        self.calls.append(("GET", path, params))
        return {"ok": True}

    def put(self, path, body=None, json=None):
        self.calls.append(("PUT", path, body if body is not None else json))
        return {"ok": True}

    def delete(self, path, params=None):
        self.calls.append(("DELETE", path, params))
        return {"ok": True}

    def post(self, path, body=None, params=None, json=None):
        self.calls.append(("POST", path, body if body is not None else json))
        return {"ok": True}


def _run(monkeypatch, argv):
    fake = _FakeClient()
    monkeypatch.setattr(cli_main, "TaosClient", lambda **k: fake)
    assert cli_main.main(argv) == 0
    return fake.calls


def test_taosctl_gpu_placement(monkeypatch):
    assert _run(monkeypatch, ["gpu", "placement", "get", "comfyui", "--kind", "engine"]) == \
        [("GET", "/api/gpu/placement/engine/comfyui", None)]
    assert _run(monkeypatch, ["gpu", "placement", "set", "org/sd15", "--kind", "model", "--gpus", "0,1",
                              "--ram-limit-mib", "4096"]) == \
        [("PUT", "/api/gpu/placement/model/org/sd15", {"gpus": ["0", "1"], "ram_limit_mib": 4096,
                                                       "vram_budget_mib": None})]
    assert _run(monkeypatch, ["gpu", "placement", "set", "comfyui", "--kind", "engine", "--gpus", "any"]) == \
        [("PUT", "/api/gpu/placement/engine/comfyui", {"gpus": "any", "ram_limit_mib": None,
                                                       "vram_budget_mib": None})]
    assert _run(monkeypatch, ["gpu", "placement", "set", "img", "--kind", "engine", "--vram-budget-mib", "6144"]) == \
        [("PUT", "/api/gpu/placement/engine/img", {"gpus": "any", "ram_limit_mib": None, "vram_budget_mib": 6144})]
    assert _run(monkeypatch, ["gpu", "subjects", "--kind", "model"]) == [("GET", "/api/gpu/subjects", {"kind": "model"})]
    assert _run(monkeypatch, ["gpu", "restart", "img"]) == [("POST", "/api/gpu/subjects/engine/img/restart", None)]
    assert _run(monkeypatch, ["gpu", "placement", "clear", "studio", "--kind", "app"]) == \
        [("DELETE", "/api/gpu/placement/app/studio", None)]
    assert _run(monkeypatch, ["gpu", "placement", "list", "--kind", "model"]) == \
        [("GET", "/api/gpu/placement", {"kind": "model"})]
