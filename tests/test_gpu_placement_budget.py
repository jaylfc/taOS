"""VRAM budget per subject, strict placement bodies, and honest enforcement flags.

The budget is enforced where every image job is admitted (the broker's
``run_job`` through ``resolve``), so these tests drive the broker, not a helper.
Card sets cover one NVIDIA card, one AMD card and two mixed cards; the no-card
case is covered by the subjects and restart tests.
"""
from __future__ import annotations

import sqlite3

import httpx
import pytest
from fastapi import FastAPI

from helpers.gpu_card_fixtures import WITH_CARDS, probe_for
from helpers.gpu_placement_helpers import FAST, Posted
from helpers.gpu_queue_fakes import COMFY, World, install
from tinyagentos.gpu_broker.adapters import DEFAULT_COMFY_MEMORY_MIB, ComfyUIAdapter
from tinyagentos.gpu_broker.broker import GpuBroker
from tinyagentos.gpu_broker.queue_store import QueueStore
from tinyagentos.gpu_broker.registry import EngineSpec
from tinyagentos.gpu_placement_store import GpuPlacementStore

RealClient = httpx.AsyncClient
S = dict(prompt="a fox", size="512x512", chat_ref="c1", agent="ann")
NEED = DEFAULT_COMFY_MEMORY_MIB  # what the image engine says a job needs
ADMIN = {"x-user": "root", "x-admin": "1"}


async def _broker(tmp_path, monkeypatch, cards: str):
    w = World()
    install(monkeypatch, w)
    qs = QueueStore(tmp_path / "q.db")
    await qs.init()
    ps = GpuPlacementStore(tmp_path / "p.db")
    await ps.init()
    engine = ComfyUIAdapter(EngineSpec("img", "comfyui", COMFY, None, "0", label="Image maker"), poll_s=0.01)
    broker = GpuBroker(store=qs, placement=ps, adapters={"img": engine}, probe=probe_for(cards),
                       image_engine="img", default_engine=None, poster=Posted(), timings=FAST)
    return broker, qs, ps


async def _run(broker, qs, **kw) -> dict:
    job_id = await broker.submit(**S, **kw)
    await broker.run_job(job_id)
    return await qs.get_job(job_id)


@pytest.mark.asyncio
@pytest.mark.parametrize("cards", WITH_CARDS)
@pytest.mark.parametrize("kind,subject,submit", [("engine", "img", {}), ("model", "sd15.safetensors", {}),
                                                  ("app", "studio", {"app": "studio"})])
async def test_vram_budget_refuses_an_over_budget_job_with_a_plain_reason(tmp_path, monkeypatch, cards, kind,
                                                                          subject, submit):
    broker, qs, ps = await _broker(tmp_path, monkeypatch, cards)
    await ps.set(kind, subject, "any", None, vram_budget_mib=NEED - 1)
    job = await _run(broker, qs, **submit)
    assert job["status"] == "failed"
    assert f"graphics memory budget of {NEED - 1} MiB" in job["error"]
    assert f"needs {NEED} MiB" in job["error"]


@pytest.mark.asyncio
@pytest.mark.parametrize("cards", WITH_CARDS)
async def test_vram_budget_admits_an_under_budget_job(tmp_path, monkeypatch, cards):
    broker, qs, ps = await _broker(tmp_path, monkeypatch, cards)
    await ps.set("engine", "img", "any", None, vram_budget_mib=NEED)
    await ps.set("model", "sd15.safetensors", "any", None, vram_budget_mib=NEED + 1024)
    job = await _run(broker, qs)
    assert job["status"] == "done", job["error"]


@pytest.mark.asyncio
async def test_a_budget_with_an_unknown_estimate_refuses_rather_than_reading_it_as_zero(tmp_path):
    from tinyagentos.gpu_broker.placement_resolve import resolve

    ps = GpuPlacementStore(tmp_path / "p.db")
    await ps.init()
    await ps.set("engine", "img", "any", None, vram_budget_mib=4096)
    res = await resolve(ps, probe_for("one_amd")(), engine="img", need_mb=None, label="Image maker")
    assert res.devices == []
    assert res.reason == "Image maker has a graphics memory budget of 4096 MiB, but this job's memory need is unknown"


@pytest.mark.asyncio
@pytest.mark.parametrize("kind,subject,submit", [("engine", "img", {}), ("model", "sd15.safetensors", {}),
                                                  ("app", "studio", {"app": "studio"})])
async def test_ram_limit_flag_matches_what_admission_does(tmp_path, monkeypatch, kind, subject, submit):
    """The subjects list says which kinds' RAM cap is enforced; the broker must behave exactly so."""
    from tinyagentos.gpu_broker.placement_resolve import ENFORCED

    broker, qs, ps = await _broker(tmp_path, monkeypatch, "one_nvidia")
    await ps.set(kind, subject, "any", NEED - 1)
    job = await _run(broker, qs, **submit)
    refused = job["status"] == "failed" and "limited to" in (job["error"] or "")
    assert refused is ENFORCED[kind]["ram_limit"]
    assert ENFORCED[kind]["vram_budget"] is True and ENFORCED[kind]["gpus"] is True


@pytest.mark.asyncio
async def test_an_engine_the_queue_never_runs_jobs_on_has_no_budget_applied(tmp_path, monkeypatch):
    """The subjects list says a non-image engine's settings are not applied; the broker must agree."""
    from helpers.gpu_placement_helpers import make_broker
    from tinyagentos.gpu_broker.subjects import SubjectList

    w = World()
    broker, qs, ps = await make_broker(tmp_path, monkeypatch, w, engine_pin=None)
    await ps.set("engine", "strata", ["1"], None, vram_budget_mib=1)
    job = await _run(broker, qs)
    assert job["status"] == "done", job["error"]
    rows = SubjectList([])
    rows.add_engine(broker.adapters["strata"].spec)
    assert rows.view({})["subjects"][0]["enforced"] == {"gpus": False, "ram_limit": False, "vram_budget": False}


# -- the API -------------------------------------------------------------------------

def _app(tmp_path) -> FastAPI:
    from tinyagentos.routes.scheduler import router

    app = FastAPI()
    app.include_router(router)
    app.state.data_dir = tmp_path

    @app.middleware("http")
    async def stamp(request, call_next):
        request.state.user_id = request.headers.get("x-user", "anon")
        request.state.is_admin = request.headers.get("x-admin") == "1"
        request.state.via = "session"
        return await call_next(request)
    return app


def _client(app) -> httpx.AsyncClient:
    return RealClient(transport=httpx.ASGITransport(app=app), base_url="http://t")


@pytest.mark.asyncio
@pytest.mark.parametrize("extra", [{"vram_budget": 4096}, {"exclusive": True}, {"combine_memory": True}])
async def test_unknown_placement_fields_are_rejected_and_nothing_is_stored(tmp_path, extra):
    app = _app(tmp_path)
    async with _client(app) as c:
        r = await c.put("/api/gpu/placement/engine/img", headers=ADMIN, json={"gpus": "any", **extra})
        assert r.status_code == 422, r.text
        assert (await c.get("/api/gpu/placement")).json() == {"placements": []}


@pytest.mark.asyncio
async def test_vram_budget_round_trips_and_bad_values_are_refused(tmp_path):
    app = _app(tmp_path)
    async with _client(app) as c:
        r = await c.put("/api/gpu/placement/model/sd15.safetensors", headers=ADMIN,
                        json={"gpus": ["GPU-amd-0001"], "ram_limit_mib": 8192, "vram_budget_mib": 6144})
        assert r.status_code == 200, r.text
        got = (await c.get("/api/gpu/placement/model/sd15.safetensors")).json()
        assert got == {"kind": "model", "id": "sd15.safetensors", "gpus": ["GPU-amd-0001"], "ram_limit_mib": 8192,
                       "vram_budget_mib": 6144}
        for bad, status in ((0, 400), (-1, 400), (True, 422), ("8g", 422)):
            r = await c.put("/api/gpu/placement/model/x", headers=ADMIN, json={"gpus": "any", "vram_budget_mib": bad})
            assert r.status_code == status, (bad, r.text)
        r = await c.put("/api/gpu/placement/model/x", headers=ADMIN, json={"gpus": "any", "ram_limit_mib": True})
        assert r.status_code == 422, r.text  # true is not 1 MiB for the RAM cap either
        # a client that predates the budget (gpus + ram_limit_mib only) keeps it; an explicit null lifts it
        await c.put("/api/gpu/placement/model/sd15.safetensors", headers=ADMIN, json={"gpus": "any",
                                                                                     "ram_limit_mib": None})
        got = (await c.get("/api/gpu/placement/model/sd15.safetensors")).json()
        assert (got["gpus"], got["ram_limit_mib"], got["vram_budget_mib"]) == ("any", None, 6144)
        await c.put("/api/gpu/placement/model/sd15.safetensors", headers=ADMIN,
                    json={"gpus": "any", "vram_budget_mib": None})
        assert (await c.get("/api/gpu/placement/model/sd15.safetensors")).json()["vram_budget_mib"] is None


@pytest.mark.asyncio
async def test_a_placement_db_from_before_the_budget_opens_and_keeps_its_rows(tmp_path):
    path = tmp_path / "gpu_placement.db"
    db = sqlite3.connect(path)  # the table exactly as it shipped before vram_budget_mib
    db.executescript("""
        CREATE TABLE gpu_placement (
            kind TEXT NOT NULL, subject_id TEXT NOT NULL, gpus TEXT NOT NULL DEFAULT '"any"',
            ram_limit_mib INTEGER, updated_at REAL NOT NULL, PRIMARY KEY (kind, subject_id));
        INSERT INTO gpu_placement VALUES ('model', 'old.safetensors', '["0"]', 4096, 1.0);
    """)
    db.commit()
    db.close()
    store = GpuPlacementStore(path)
    await store.init()
    try:
        old = await store.get("model", "old.safetensors")
        assert (old.gpus, old.ram_limit_mib, old.vram_budget_mib) == (("0",), 4096, None)
        await store.set("model", "old.safetensors", ["0"], 4096, vram_budget_mib=2048)
        assert (await store.get("model", "old.safetensors")).vram_budget_mib == 2048
    finally:
        await store.close()
