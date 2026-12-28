"""GET /api/gpu/subjects and POST /api/gpu/subjects/{kind}/{id}/restart, through the router the controller mounts.

Subjects: every configured engine, every installed app that uses a graphics card and
every known model, each with its placement ("any" when none is stored), its host and
which limits admission enforces for its kind. Restart: through the engine's ctl only,
holding the engine's card so the queue waits behind it. Card sets: none, one NVIDIA,
one AMD, two mixed.
"""
from __future__ import annotations

import json
from types import SimpleNamespace

import httpx
import pytest
from fastapi import FastAPI

from helpers.gpu_card_fixtures import CARD_SETS, WITH_CARDS, probe_for
from helpers.gpu_placement_helpers import FAST, Posted
from helpers.gpu_queue_fakes import COMFY, COMFYCTL, STRATA, World, install
from tinyagentos.gpu_broker.adapters import ComfyUIAdapter, StrataCtlAdapter
from tinyagentos.gpu_broker.broker import GpuBroker
from tinyagentos.gpu_broker.queue_store import QueueStore
from tinyagentos.gpu_broker.registry import EngineSpec
from tinyagentos.gpu_placement_store import GpuPlacementStore
from tinyagentos.registry import AppManifest

RealClient = httpx.AsyncClient
ADMIN = {"x-user": "root", "x-admin": "1"}
MEMBER = {"x-user": "alice"}

ENGINES = [
    {"name": "chat", "kind": "strata-ctl", "url": STRATA, "token_secret": "SECRET_NAME_CHAT", "gpu": "0",
     "exclusive": True, "default": True, "label": "Chat engine"},
    {"name": "img", "kind": "comfyui", "url": COMFY, "gpu": "0", "label": "Image maker"},
    {"name": "managed", "kind": "comfyui", "url": COMFY, "gpu": "0", "ctl_url": COMFYCTL,
     "ctl_token_secret": "SECRET_NAME_CTL", "worker": "gpu-box"},
]


@pytest.fixture(autouse=True)
def _queue_on(monkeypatch):
    monkeypatch.setenv("TAOS_GPU_QUEUE", "on")


class _Installed:
    def __init__(self, apps):
        self._apps = apps

    async def list_installed(self):
        return [{"app_id": a, "installed_at": 0, "version": "1", "metadata": {}} for a in self._apps]

    async def get_runtime_location(self, app_id):
        return None


class _Registry:
    def __init__(self, manifests):
        self._m = {m.id: m for m in manifests}

    def get(self, app_id):
        return self._m.get(app_id)

    def list_installed(self):
        return []


def _manifest(app_id, **kw) -> AppManifest:
    return AppManifest(id=app_id, name=app_id.title(), type="service", version="1", **kw)


async def _app(tmp_path, *, engines=ENGINES, cards="two_mixed", broker=None) -> FastAPI:
    from tinyagentos.routes.scheduler import router

    app = FastAPI()
    app.include_router(router)
    app.state.data_dir = tmp_path
    app.state.config = SimpleNamespace(server={"gpu_engines": engines})
    app.state.models_dir = tmp_path / "models"
    app.state.models_root = tmp_path / "models-root"
    app.state.installed_apps = _Installed(["studio", "notes", "render"])
    app.state.registry = _Registry([
        _manifest("studio", install={"method": "docker", "gpu": {"device": "any"}}),
        _manifest("render", install={"container": {"gpu": "required"}}),
        _manifest("notes"),  # no graphics card: not a subject
    ])
    qs = QueueStore(tmp_path / "q.db")
    await qs.init()
    app.state.gpu_queue_store = qs
    if broker is not None:
        app.state.gpu_broker = broker

    @app.middleware("http")
    async def stamp(request, call_next):
        request.state.user_id = request.headers.get("x-user", "anon")
        request.state.is_admin = request.headers.get("x-admin") == "1"
        request.state.via = "session"
        return await call_next(request)
    return app


def _client(app) -> httpx.AsyncClient:
    return RealClient(transport=httpx.ASGITransport(app=app), base_url="http://t")


def _by(subjects, kind, sid):
    found = [s for s in subjects if s["kind"] == kind and s["id"] == sid]
    assert len(found) == 1, (kind, sid, [(s["kind"], s["id"]) for s in subjects])
    return found[0]


# -- the subjects list -------------------------------------------------------------------

@pytest.mark.asyncio
@pytest.mark.parametrize("cards", list(CARD_SETS))
async def test_subjects_list_has_an_unplaced_model_and_an_engine_with_no_stored_row(tmp_path, cards):
    app = await _app(tmp_path, cards=cards)
    (tmp_path / "models" / "image" / "sdxl").mkdir(parents=True)
    (tmp_path / "models" / "image" / "sdxl" / "never-placed.safetensors").write_bytes(b"x")
    await app.state.gpu_queue_store.create_job(prompt="p", size="1x1", chat_ref=None, agent=None, user_id="u",
                                               engine="img")
    job = (await app.state.gpu_queue_store.list_jobs(5))[0]
    await app.state.gpu_queue_store.update_job(job["id"], model="from-history.safetensors")
    async with _client(app) as c:
        await c.put("/api/gpu/placement/engine/chat", headers=ADMIN, json={"gpus": ["0"]})
        r = await c.get("/api/gpu/subjects", headers=MEMBER)
    assert r.status_code == 200, r.text
    body = r.json()
    subjects = body["subjects"]

    unplaced = _by(subjects, "model", "never-placed.safetensors")
    assert unplaced["placement"] == {"gpus": "any", "ram_limit_mib": None, "vram_budget_mib": None}
    assert unplaced["stored"] is False
    assert unplaced["host"] == {"kind": "controller", "name": None, "host_id": None}
    assert _by(subjects, "model", "from-history.safetensors")["host"] is None  # where it lives is not known

    img = _by(subjects, "engine", "img")
    assert img["stored"] is False and img["placement"]["gpus"] == "any"
    assert img["name"] == "Image maker"
    assert img["host"] == {"kind": "controller", "name": None, "host_id": None}
    assert img["restart"]["supported"] is False and img["restart"]["reason"]
    chat = _by(subjects, "engine", "chat")
    assert chat["stored"] is True and chat["placement"]["gpus"] == ["0"]
    assert chat["restart"] == {"supported": True, "reason": None}
    managed = _by(subjects, "engine", "managed")
    assert managed["host"] == {"kind": "worker", "name": "gpu-box", "host_id": None}
    assert managed["name"] == "managed"  # no label: the name

    assert {s["id"] for s in subjects if s["kind"] == "app"} == {"studio", "render"}

    # nothing that reaches an engine leaves the controller
    raw = json.dumps(body)
    for secret in (STRATA, COMFY, COMFYCTL, "SECRET_NAME_CHAT", "SECRET_NAME_CTL"):
        assert secret not in raw


@pytest.mark.asyncio
async def test_subjects_answer_with_the_queue_off_and_no_card(tmp_path, monkeypatch):
    monkeypatch.setenv("TAOS_GPU_QUEUE", "off")
    app = await _app(tmp_path, cards="no_cards")
    async with _client(app) as c:
        r = await c.get("/api/gpu/subjects?kind=engine", headers=MEMBER)
        assert r.status_code == 200, r.text
        assert [s["id"] for s in r.json()["subjects"]] == ["chat", "img", "managed"]
        restart = await c.post("/api/gpu/subjects/engine/chat/restart", headers=ADMIN)
    assert restart.status_code == 409 and "queue" in restart.json()["detail"]
    assert getattr(app.state, "gpu_broker", None) is None  # listing never built the queue


@pytest.mark.asyncio
async def test_an_app_whose_gpu_block_says_none_is_not_a_subject(tmp_path):
    app = await _app(tmp_path)
    app.state.registry = _Registry([_manifest("studio", install={"method": "docker", "gpu": {"device": "none"}}),
                                    _manifest("render", install={"container": {"gpu": "none"}}),
                                    _manifest("notes")])
    async with _client(app) as c:
        body = (await c.get("/api/gpu/subjects?kind=app", headers=MEMBER)).json()
    assert body["subjects"] == [] and body["unknown"] == {}


@pytest.mark.asyncio
async def test_subjects_report_which_limits_each_kind_enforces(tmp_path):
    from tinyagentos.gpu_broker.placement_resolve import ENFORCED

    app = await _app(tmp_path)
    async with _client(app) as c:
        body = (await c.get("/api/gpu/subjects", headers=MEMBER)).json()
    assert body["enforcement"] == {
        "app": {"gpus": True, "ram_limit": False, "vram_budget": True},
        "engine": {"gpus": True, "ram_limit": False, "vram_budget": True},
        "model": {"gpus": True, "ram_limit": True, "vram_budget": True},
    } == ENFORCED
    for s in body["subjects"]:
        if s["kind"] == "engine" and s["engine_kind"] == "strata-ctl":  # never runs a queue job
            assert s["enforced"] == {"gpus": False, "ram_limit": False, "vram_budget": False}
        else:
            assert s["enforced"] == ENFORCED[s["kind"]]


@pytest.mark.asyncio
async def test_a_malformed_engine_config_is_reported_not_shown_as_no_engines(tmp_path):
    app = await _app(tmp_path, engines=[{"name": "x", "kind": "comfyui", "url": "http://leak.test",
                                         "token_secret": "LEAKED"}, {"name": "bad"}])
    async with _client(app) as c:
        body = (await c.get("/api/gpu/subjects", headers=MEMBER)).json()
    assert body["unknown"]["engine"]
    assert not [s for s in body["subjects"] if s["kind"] == "engine"]
    assert "leak.test" not in json.dumps(body) and "LEAKED" not in json.dumps(body)


# -- restart -------------------------------------------------------------------------------

class _BusyStrata(World):
    """strata-ctl that answers 409 to the first unload while it is still loading."""

    def __init__(self, *, then_state="loading", **kw):
        super().__init__(**kw)
        self.strata, self.refusals, self._then = "loading", 0, then_state

    def strata_handler(self, req):
        if req.url.path == "/engine/unload" and self.refusals == 0:
            self.refusals += 1
            self.strata = self._then
            return httpx.Response(409, json={"error": "another operation is running"})
        if req.url.path == "/engine/status" and self.strata == "loading" and self.refusals:
            resp = super().strata_handler(req)
            self.strata = "ready"  # the load it was busy with finishes
            return resp
        return super().strata_handler(req)


async def _restart_rig(tmp_path, monkeypatch, cards="one_nvidia", world=None):
    w = world or World(managed=True)
    install(monkeypatch, w)
    qs = QueueStore(tmp_path / "bq.db")
    await qs.init()
    ps = GpuPlacementStore(tmp_path / "gpu_placement.db")
    await ps.init()
    specs = {e["name"]: e for e in ENGINES}
    chat = StrataCtlAdapter(EngineSpec("chat", "strata-ctl", STRATA, "SECRET_NAME_CHAT", "0", True, True,
                                       label="Chat engine"), token="tok-strata", poll_s=0.01)
    img = ComfyUIAdapter(EngineSpec("img", "comfyui", COMFY, None, "0", label="Image maker"), poll_s=0.01)
    managed = ComfyUIAdapter(EngineSpec("managed", "comfyui", COMFY, None, "0", ctl_url=COMFYCTL,
                                        ctl_token_secret="SECRET_NAME_CTL"), poll_s=0.01, ctl_token="tok-comfyctl")
    broker = GpuBroker(store=qs, placement=ps, adapters={"chat": chat, "img": img, "managed": managed},
                       probe=probe_for(cards), image_engine="img", default_engine="chat", poster=Posted(),
                       timings=FAST)
    app = await _app(tmp_path, engines=list(specs.values()), broker=broker)
    app.state.gpu_placement_store = ps
    return app, broker, w


def _ctl_calls(w):
    return [c[:2] for c in w.calls if c[0] in ("strata", "comfyctl")]


@pytest.mark.asyncio
@pytest.mark.parametrize("cards", WITH_CARDS)
async def test_restart_409s_for_an_engine_without_unload_support(tmp_path, monkeypatch, cards):
    app, broker, w = await _restart_rig(tmp_path, monkeypatch, cards)
    async with _client(app) as c:
        r = await c.post("/api/gpu/subjects/engine/img/restart", headers=ADMIN)
    assert r.status_code == 409, r.text
    assert "Image maker" in r.json()["detail"]
    assert _ctl_calls(w) == []


@pytest.mark.asyncio
@pytest.mark.parametrize("cards", WITH_CARDS)
async def test_restart_goes_through_the_ctl_unload_then_load(tmp_path, monkeypatch, cards):
    app, broker, w = await _restart_rig(tmp_path, monkeypatch, cards)
    async with _client(app) as c:
        r = await c.post("/api/gpu/subjects/engine/chat/restart", headers=ADMIN)
    assert r.status_code == 200, r.text
    assert r.json()["ready"] is True and r.json()["restarted"] is True
    assert _ctl_calls(w)[:2] == [("strata", "unload"), ("strata", "load")]
    holders = {c[2] for c in w.calls if c[:2] in (("strata", "unload"), ("strata", "load"))}
    assert len(holders) == 1 and None not in holders  # one holder, never a holder-less override
    assert not any(lock.locked() for lock in broker._locks.values())  # the card is given back


@pytest.mark.asyncio
async def test_a_409_while_the_ctl_is_loading_means_wait_not_failure(tmp_path, monkeypatch):
    app, broker, w = await _restart_rig(tmp_path, monkeypatch, world=_BusyStrata())
    async with _client(app) as c:
        r = await c.post("/api/gpu/subjects/engine/chat/restart", headers=ADMIN)
    assert r.status_code == 200, r.text
    assert w.refusals == 1 and ("strata", "unload") in _ctl_calls(w)


@pytest.mark.asyncio
async def test_a_409_from_the_ctl_that_is_not_loading_is_a_409_with_its_reason(tmp_path, monkeypatch):
    app, broker, w = await _restart_rig(tmp_path, monkeypatch, world=_BusyStrata(then_state="ready"))
    async with _client(app) as c:
        r = await c.post("/api/gpu/subjects/engine/chat/restart", headers=ADMIN)
    assert r.status_code == 409, r.text
    assert "another operation is running" in r.json()["detail"]
    assert ("strata", "load") not in _ctl_calls(w)


@pytest.mark.asyncio
async def test_restart_waits_for_no_job_it_refuses_while_a_job_holds_the_card(tmp_path, monkeypatch):
    app, broker, w = await _restart_rig(tmp_path, monkeypatch)
    lock = broker.lock_for(probe_for("one_nvidia")()[0].uuid)
    await lock.acquire()
    try:
        async with _client(app) as c:
            r = await c.post("/api/gpu/subjects/engine/chat/restart", headers=ADMIN)
    finally:
        lock.release()
    assert r.status_code == 409 and "NVIDIA Card A" in r.json()["detail"]
    assert _ctl_calls(w) == []


@pytest.mark.asyncio
async def test_a_stopped_managed_engine_is_not_started_by_restart(tmp_path, monkeypatch):
    app, broker, w = await _restart_rig(tmp_path, monkeypatch)  # managed: its server is not running
    async with _client(app) as c:
        r = await c.post("/api/gpu/subjects/engine/managed/restart", headers=ADMIN)
    assert r.status_code == 200, r.text
    assert r.json()["restarted"] is False and r.json()["state"] == "unloaded"
    assert ("comfyctl", "load") not in _ctl_calls(w)


@pytest.mark.asyncio
async def test_a_running_managed_engine_is_stopped_and_left_for_its_next_job(tmp_path, monkeypatch):
    app, broker, w = await _restart_rig(tmp_path, monkeypatch)
    w.comfy_running = True  # left running outside a job, by no holder
    async with _client(app) as c:
        r = await c.post("/api/gpu/subjects/engine/managed/restart", headers=ADMIN)
    assert r.status_code == 200, r.text
    assert r.json()["restarted"] is True and r.json()["state"] == "unloaded"
    assert _ctl_calls(w) == [("comfyctl", "unload")]
    assert w.comfy_running is False


@pytest.mark.asyncio
@pytest.mark.parametrize("engine", ["chat", "managed"])
async def test_a_hold_this_controller_did_not_take_is_never_overridden(tmp_path, monkeypatch, engine):
    app, broker, w = await _restart_rig(tmp_path, monkeypatch)
    w.holder = "other-controller-job"  # strata-ctl: held by someone this queue has no record of
    w.comfy_running, w.comfyctl_holder = True, "other-controller-job"
    async with _client(app) as c:
        r = await c.post(f"/api/gpu/subjects/engine/{engine}/restart", headers=ADMIN)
    assert r.status_code == 409, r.text
    assert "other-controller-job" in r.json()["detail"] and "did not start" in r.json()["detail"]
    assert _ctl_calls(w) == []


@pytest.mark.asyncio
async def test_a_server_left_by_a_finished_job_of_this_queue_is_stopped_with_its_holder(tmp_path, monkeypatch):
    app, broker, w = await _restart_rig(tmp_path, monkeypatch)
    job_id = await broker.store.create_job(prompt="p", size="1x1", chat_ref=None, agent=None, user_id="u",
                                           engine="managed")
    await broker.store.update_job(job_id, status="failed")
    w.comfy_running, w.comfyctl_holder = True, job_id
    async with _client(app) as c:
        r = await c.post("/api/gpu/subjects/engine/managed/restart", headers=ADMIN)
    assert r.status_code == 200, r.text
    assert [c for c in w.calls if c[:2] == ("comfyctl", "unload")] == [("comfyctl", "unload", job_id)]


@pytest.mark.asyncio
async def test_an_unreachable_ctl_is_a_502_and_the_card_is_given_back(tmp_path, monkeypatch):
    class _Down(World):
        def strata_handler(self, req):
            raise httpx.ConnectError("ctl down", request=req)

    app, broker, w = await _restart_rig(tmp_path, monkeypatch, world=_Down(managed=True))
    async with _client(app) as c:
        r = await c.post("/api/gpu/subjects/engine/chat/restart", headers=ADMIN)
    assert r.status_code == 502 and "Chat engine" in r.json()["detail"]
    assert not any(lock.locked() for lock in broker._locks.values())


@pytest.mark.asyncio
async def test_restart_with_no_readable_card_is_a_409_naming_why(tmp_path, monkeypatch):
    app, broker, w = await _restart_rig(tmp_path, monkeypatch, cards="no_cards")
    async with _client(app) as c:
        r = await c.post("/api/gpu/subjects/engine/chat/restart", headers=ADMIN)
    assert r.status_code == 409 and r.json()["detail"]
    assert _ctl_calls(w) == []


@pytest.mark.asyncio
@pytest.mark.parametrize("path,headers,status", [
    ("/api/gpu/subjects/engine/chat/restart", MEMBER, 403),
    ("/api/gpu/subjects/engine/nope/restart", ADMIN, 404),
    ("/api/gpu/subjects/model/sd15.safetensors/restart", ADMIN, 409),
    ("/api/gpu/subjects/app/studio/restart", ADMIN, 409),
])
async def test_restart_refusals(tmp_path, monkeypatch, path, headers, status):
    app, broker, w = await _restart_rig(tmp_path, monkeypatch)
    async with _client(app) as c:
        r = await c.post(path, headers=headers)
    assert r.status_code == status, r.text
    if status == 404:  # the route's own answer, not a missing route's "Not Found"
        assert "nope" in r.json()["detail"]
    assert _ctl_calls(w) == []
