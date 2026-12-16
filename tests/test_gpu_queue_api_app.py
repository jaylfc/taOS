"""GPU queue API for the taOStask app: jobs, SSE stream, bump/band, devices, queue config.

Drives the real routes (through the scheduler router the app mounts) with the
shared mock engines from gpu_queue_fakes. A tiny test middleware stamps the
caller onto ``request.state`` the way AuthMiddleware does in production
(user_id, is_admin, via, agent_name). Card names in the probe fixtures are only
fixtures: the product code must not assume any vendor, model or card count.
"""
from __future__ import annotations

import asyncio
import json
import sqlite3

import httpx
import pytest
from fastapi import FastAPI
from starlette.datastructures import State

from helpers.gpu_placement_helpers import FAST, make_broker
from helpers.gpu_queue_fakes import COMFY, COMFYCTL, GPU0, STRATA, World, install
from tinyagentos.gpu_probe import GpuDevice

RealClient = httpx.AsyncClient  # the fakes patch httpx.AsyncClient; keep the real one for the API

ALICE = {"x-user": "alice"}
BOB = {"x-user": "bob"}
ADMIN = {"x-user": "root", "x-admin": "1"}
ALICE_AGENT = {"x-user": "alice", "x-via": "agent_token", "x-agent": "ann"}
HOST_TOKEN = {"x-user": "root", "x-admin": "1", "x-via": "local_token"}


@pytest.fixture(autouse=True)
def _queue_on(monkeypatch):
    monkeypatch.setenv("TAOS_GPU_QUEUE", "on")


def _app(broker) -> FastAPI:
    from tinyagentos.routes.scheduler import router  # the router the controller mounts

    app = FastAPI()
    app.include_router(router)
    app.state.gpu_broker = broker

    @app.middleware("http")
    async def stamp(request, call_next):
        h = request.headers
        if h.get("x-user"):
            request.state.user_id = h["x-user"]
        request.state.is_admin = h.get("x-admin") == "1"
        request.state.via = h.get("x-via", "session")
        request.state.agent_name = h.get("x-agent")
        return await call_next(request)

    return app


def _client(app) -> httpx.AsyncClient:
    return RealClient(transport=httpx.ASGITransport(app=app), base_url="http://t")


async def _submit(broker, user, **kw):
    args = dict(prompt=kw.pop("prompt", "a fox"), size="512x512", chat_ref=kw.pop("chat_ref", "c1"),
                agent=kw.pop("agent", None), user_id=user)
    args.update(kw)
    return await broker.submit(**args)


async def _until(qs, job_id, want, tries=400):
    for _ in range(tries):
        job = await qs.get_job(job_id)
        if job["status"] in want:
            return job
        await asyncio.sleep(0.02)
    raise AssertionError(f"job stayed {job['status']}, wanted {want}")


# -- 1. list, scoped to the owner; admins see everyone's -----------------------------
@pytest.mark.asyncio
async def test_jobs_list_is_owner_scoped_and_admin_sees_all(tmp_path, monkeypatch):
    broker, _qs, _ps = await make_broker(tmp_path, monkeypatch, World())
    a = await _submit(broker, "alice", prompt="a red fox in snow", band=1)  # ahead of bob: same band, earlier
    b = await _submit(broker, "bob", agent="hermes")
    async with _client(_app(broker)) as c:
        mine = (await c.get("/api/gpu/jobs", headers=ALICE)).json()["jobs"]
        assert [j["id"] for j in mine] == [a]
        j = mine[0]
        assert j["mine"] is True and j["kind"] == "image" and j["status"] == "queued"
        for key in ("band", "priority", "position", "device", "engine", "model", "requester",
                    "created_at", "started_at", "finished_at", "updated_at", "aged", "title", "prompt"):
            assert key in j, key
        assert j["engine"] == "comfyui" and j["position"] == 1 and j["priority"] == 0
        assert j["requester"] == {"kind": "person", "id": "alice", "name": "alice"}

        everyone = (await c.get("/api/gpu/jobs", headers=ADMIN, params={"include_history": "true"})).json()["jobs"]
        assert {x["id"] for x in everyone} == {a, b}
        assert all(x["mine"] is False for x in everyone)
        assert next(x for x in everyone if x["id"] == b)["requester"]["kind"] == "agent"

        assert (await c.get("/api/gpu/jobs", headers=BOB, params={"state": "done"})).json()["jobs"] == []
        assert len((await c.get("/api/gpu/jobs", headers=ADMIN, params={"limit": 1})).json()["jobs"]) == 1
        assert (await c.get("/api/gpu/jobs")).status_code == 401


# -- 2. SSE: one stream, job events and device snapshots, never another person's job --
async def _read_stream(app, headers: dict, until, act, timeout=5.0):
    scope = {
        "type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1", "method": "GET",
        "headers": [(b"accept", b"text/event-stream")] + [(k.encode(), v.encode()) for k, v in headers.items()],
        "scheme": "http", "path": "/api/gpu/stream", "raw_path": b"/api/gpu/stream", "query_string": b"",
        "server": ("testserver", 80), "client": ("127.0.0.1", 1234), "root_path": "", "state": State(),
    }
    frames: list[tuple[str, dict]] = []
    status: dict = {}
    done = asyncio.Event()
    buf = {"text": ""}

    async def receive():
        await done.wait()
        return {"type": "http.disconnect"}

    async def send(message):
        if message["type"] == "http.response.start":
            status["code"] = message["status"]
        if message["type"] != "http.response.body":
            return
        buf["text"] += message.get("body", b"").decode()
        while "\n\n" in buf["text"]:
            block, buf["text"] = buf["text"].split("\n\n", 1)
            name, data = "message", None
            for line in block.split("\n"):
                if line.startswith("event:"):
                    name = line[6:].strip()
                elif line.startswith("data:"):
                    data = json.loads(line[5:].strip())
            if data is not None:
                frames.append((name, data))
                if until(frames):
                    done.set()

    task = asyncio.create_task(app(scope, receive, send))
    await asyncio.sleep(0.2)
    await act()
    try:
        await asyncio.wait_for(done.wait(), timeout=timeout)
    finally:
        done.set()
        task.cancel()
        try:
            await task
        except (asyncio.CancelledError, Exception):
            pass
    return status.get("code"), frames


@pytest.mark.asyncio
async def test_sse_stream_yields_job_events_and_device_snapshots(tmp_path, monkeypatch):
    broker, _qs, _ps = await make_broker(tmp_path, monkeypatch, World())
    app = _app(broker)
    ids: dict = {}

    async def act():
        ids["bob"] = await _submit(broker, "bob")
        ids["alice"] = await _submit(broker, "alice")

    def until(frames):
        return (any(n == "event" and d.get("job_id") == ids.get("alice") for n, d in frames)
                and any(n == "job" and d["job"]["id"] == ids.get("alice") for n, d in frames))

    code, frames = await _read_stream(app, ALICE, until, act)
    assert code == 200
    names = [n for n, _ in frames]
    assert "devices" in names and isinstance(dict(frames)["devices"]["devices"], list)
    ev = next(d for n, d in frames if n == "event" and d.get("job_id") == ids["alice"])
    assert ev["state"] == "queued" and ev["id"] > 0 and ev["ts"] > 0
    assert any(n == "job" and d["job"]["id"] == ids["alice"] for n, d in frames)
    # the job frame comes before its event, so the app knows who asked when it draws the event
    first_job = next(i for i, (n, d) in enumerate(frames) if n == "job" and d["job"]["id"] == ids["alice"])
    first_ev = next(i for i, (n, d) in enumerate(frames) if n == "event" and d.get("job_id") == ids["alice"])
    assert first_job < first_ev
    assert ids["bob"] not in json.dumps(frames)  # another person's job never reaches this stream


@pytest.mark.asyncio
async def test_sse_stream_is_404_when_the_queue_is_off(tmp_path, monkeypatch):
    broker, _qs, _ps = await make_broker(tmp_path, monkeypatch, World())
    monkeypatch.setenv("TAOS_GPU_QUEUE", "off")
    async with _client(_app(broker)) as c:
        assert (await c.get("/api/gpu/stream", headers=ALICE)).status_code == 404
        assert (await c.get("/api/gpu/jobs", headers=ALICE)).status_code == 404


# -- 3. bump reorders the queue and the run order ------------------------------------
@pytest.mark.asyncio
async def test_bump_reorders_waiting_jobs_and_the_run_order(tmp_path, monkeypatch):
    broker, qs, _ps = await make_broker(tmp_path, monkeypatch, World())
    lock = broker.lock_for(GPU0)
    await lock.acquire()  # the card is busy with someone else
    broker.start()
    a = await _submit(broker, "alice")
    b = await _submit(broker, "alice")
    c_ = await _submit(broker, "alice")
    for j in (a, b, c_):
        await _until(qs, j, {"blocked"})
    async with _client(_app(broker)) as c:
        pos = {j["id"]: j["position"] for j in (await c.get("/api/gpu/jobs", headers=ALICE)).json()["jobs"]}
        assert [pos[a], pos[b], pos[c_]] == [1, 2, 3]
        r = await c.post(f"/api/gpu/jobs/{c_}/bump", json={"priority": -1}, headers=ALICE)
        assert r.status_code == 200, r.text
        assert r.json()["priority"] == -1 and r.json()["position"] == 1
        pos = {j["id"]: j["position"] for j in (await c.get("/api/gpu/jobs", headers=ALICE)).json()["jobs"]}
        assert [pos[c_], pos[a], pos[b]] == [1, 2, 3]
        assert (await c.post(f"/api/gpu/jobs/{a}/bump", json={"priority": -5}, headers=BOB)).status_code == 403
        assert (await c.post(f"/api/gpu/jobs/{a}/bump", json={}, headers=ALICE)).status_code == 400
        assert (await c.post("/api/gpu/jobs/nope/bump", json={"priority": 1}, headers=ADMIN)).status_code == 404
    bumped = [e for e in await qs.events(c_) if e["state"] == "bumped"]
    assert bumped and bumped[0]["detail"]["priority"] == {"from": 0, "to": -1}
    assert bumped[0]["detail"]["by"] == "alice"
    lock.release()
    broker.notify_placement_changed()
    for j in (a, b, c_):
        await _until(qs, j, {"done"})
    await broker.stop()
    running = sorted((e["id"], e["job_id"]) for e in await qs.events() if e["state"] == "running")
    assert [j for _, j in running] == [c_, a, b]
    async with _client(_app(broker)) as c:
        r = await c.post(f"/api/gpu/jobs/{a}/bump", json={"priority": -9}, headers=ALICE)
        assert r.status_code == 409  # already ran


# -- 4. band 0 is only for the live person; aging never reaches it -------------------
@pytest.mark.asyncio
async def test_band_zero_guard(tmp_path, monkeypatch):
    broker, qs, _ps = await make_broker(tmp_path, monkeypatch, World())
    a = await _submit(broker, "alice")
    async with _client(_app(broker)) as c:
        for who in (ALICE_AGENT, HOST_TOKEN, ADMIN, BOB):
            r = await c.post(f"/api/gpu/jobs/{a}/bump", json={"band": 0}, headers=who)
            assert r.status_code == 403, (who, r.text)
        assert (await c.post(f"/api/gpu/jobs/{a}/bump", json={"band": 7}, headers=ALICE)).status_code in (400, 422)
        r = await c.post(f"/api/gpu/jobs/{a}/bump", json={"band": 0}, headers=ALICE)
        assert r.status_code == 200 and r.json()["band"] == 0
        # an admin may move anyone's job between the other bands
        assert (await c.post(f"/api/gpu/jobs/{a}/bump", json={"band": 4}, headers=ADMIN)).json()["band"] == 4
        # submitting straight into band 0 is refused to an agent too
        r = await c.post("/api/images/jobs", json={"prompt": "x", "chat_ref": "c1", "band": 0}, headers=ALICE_AGENT)
        assert r.status_code == 403
        r = await c.post("/api/images/jobs", json={"prompt": "x", "chat_ref": "c1"}, headers=ALICE_AGENT)
        assert r.status_code == 202
        agent_job = (await c.get("/api/gpu/jobs", headers=ALICE)).json()["jobs"]
        # design section 8: agent work a person is watching (it answers in their chat) is band 1
        assert next(j for j in agent_job if j["id"] == r.json()["job_id"])["band"] == 1


@pytest.mark.asyncio
async def test_aging_moves_a_waiting_job_up_but_never_into_band_zero(tmp_path, monkeypatch):
    broker, qs, _ps = await make_broker(tmp_path, monkeypatch, World())
    old = await _submit(broker, "alice", band=4)
    fresh = await _submit(broker, "alice", band=3)
    db = sqlite3.connect(tmp_path / "q.db")
    db.execute("UPDATE gpu_queue_jobs SET created_at = created_at - 100000 WHERE id = ?", (old,))
    db.commit()
    db.close()
    async with _client(_app(broker)) as c:
        jobs = {j["id"]: j for j in (await c.get("/api/gpu/jobs", headers=ALICE)).json()["jobs"]}
    assert jobs[old]["band"] == 1 and jobs[old]["aged"] is True  # moved up, stopped at band 1
    assert jobs[fresh]["band"] == 3 and jobs[fresh]["aged"] is False
    assert jobs[old]["position"] == 1  # the aged job now runs first
    # the admission gate writes the aging decision as an event, once
    from tinyagentos.gpu_broker.queue_view import standing

    await standing(broker, old)
    await standing(broker, old)
    aged = [e for e in await qs.events(old) if e["state"] == "aged"]
    assert len(aged) == 1 and aged[0]["detail"] == {"from_band": 4, "band": 1}


# -- 5. queue config round trip (admin writes, applied live, recorded) --------------
@pytest.mark.asyncio
async def test_queue_config_round_trip(tmp_path, monkeypatch):
    broker, qs, _ps = await make_broker(tmp_path, monkeypatch, World())
    async with _client(_app(broker)) as c:
        cfg = (await c.get("/api/gpu/queue/config", headers=ALICE)).json()
        for key in ("aging_after_s", "aging_after_maintenance_s", "max_wait_s", "bundle_max_jobs",
                    "bundle_max_s", "baseline_margin_mb", "gpu_image_engine", "image_engines"):
            assert key in cfg, key
        assert cfg["gpu_image_engine"] == "comfyui" and cfg["image_engines"] == ["comfyui"]
        want = {"aging_after_s": 60, "aging_after_maintenance_s": 300, "max_wait_s": 400,
                "bundle_max_jobs": 3, "bundle_max_s": 30, "baseline_margin_mb": 400, "gpu_image_engine": "comfyui"}
        assert (await c.put("/api/gpu/queue/config", json=want, headers=ALICE)).status_code == 403
        r = await c.put("/api/gpu/queue/config", json=want, headers=ADMIN)
        assert r.status_code == 200, r.text
        got = (await c.get("/api/gpu/queue/config", headers=ALICE)).json()
        assert {k: got[k] for k in want} == want
        assert broker.t.baseline_margin_mb == 400  # applied to the running broker
        assert (await c.put("/api/gpu/queue/config", json={"gpu_image_engine": "nope"},
                            headers=ADMIN)).status_code == 400
        assert (await c.put("/api/gpu/queue/config", json={"aging_after_s": -1},
                            headers=ADMIN)).status_code in (400, 422)
        states = [e["state"] for e in (await c.get("/api/gpu/queue/events")).json()["events"]]
        assert states.count("config_changed") == 1
        # the same values again change nothing and write no event
        assert (await c.put("/api/gpu/queue/config", json=want, headers=ADMIN)).status_code == 200
        states = [e["state"] for e in (await c.get("/api/gpu/queue/events")).json()["events"]]
        assert states.count("config_changed") == 1
    # survives a restart: a fresh broker on the same store reads it back
    broker2, _qs2, _ps2 = await make_broker(tmp_path, monkeypatch, World())
    async with _client(_app(broker2)) as c:
        assert (await c.get("/api/gpu/queue/config", headers=ALICE)).json()["max_wait_s"] == 400


# -- 6. devices: any vendor, any count, reserved_mb for the incoming task -----------
NVIDIA = GpuDevice(uuid="GPU-nv-1", index=0, name="NVIDIA Card", total_mb=16384, used_mb=1000)
AMD = GpuDevice(uuid="GPU-amd-1", index=0, name="AMD Radeon Card", total_mb=16368, used_mb=200)
AMD1 = GpuDevice(uuid="GPU-amd-1", index=1, name="AMD Radeon Card", total_mb=16368, used_mb=200)


@pytest.mark.parametrize("cards", [[], [NVIDIA], [AMD], [NVIDIA, AMD1]], ids=["0gpu", "1nvidia", "1amd", "2mixed"])
@pytest.mark.asyncio
async def test_devices_any_hardware(tmp_path, monkeypatch, cards):
    broker, _qs, _ps = await make_broker(tmp_path, monkeypatch, World())
    broker._probe = lambda: list(cards) or None
    async with _client(_app(broker)) as c:
        body = (await c.get("/api/gpu/devices", headers=ALICE)).json()
    assert len(body["devices"]) == len(cards)
    assert body["probe_available"] is bool(cards)  # no reading is unknown, never zero cards of memory
    for got, card in zip(body["devices"], cards):
        assert (got["uuid"], got["index"], got["name"]) == (card.uuid, card.index, card.name)
        assert (got["total_mb"], got["used_mb"], got["free_mb"]) == (card.total_mb, card.used_mb, card.free_mb)
        assert got["reserved_mb"] == 0 and got["holder_job_id"] is None
        assert isinstance(got["resident"], list)


@pytest.mark.asyncio
async def test_devices_carry_reserved_mb_while_a_task_moves_in(tmp_path, monkeypatch):
    broker, qs, _ps = await make_broker(tmp_path, monkeypatch, World())
    strata = broker.adapters["strata"]
    entered, go = asyncio.Event(), asyncio.Event()
    real_unload = strata.unload

    async def slow_unload(**kw):
        entered.set()
        await go.wait()
        return await real_unload(**kw)

    strata.unload = slow_unload
    job = await _submit(broker, "alice")
    run = asyncio.create_task(broker.run_job(job))
    await asyncio.wait_for(entered.wait(), 5)
    need = await broker.adapters["comfyui"].memory_needed(await qs.get_job(job))
    async with _client(_app(broker)) as c:
        devs = {d["uuid"]: d for d in (await c.get("/api/gpu/devices", headers=ALICE)).json()["devices"]}
        assert devs[GPU0]["reserved_mb"] == need and devs[GPU0]["holder_job_id"] == job
        res = {r["engine"]: r for r in devs[GPU0]["resident"]}
        assert res["strata"]["state"] == "held" and res["strata"]["held_by"] == job
        go.set()
        await asyncio.wait_for(run, 10)
        devs = {d["uuid"]: d for d in (await c.get("/api/gpu/devices", headers=ALICE)).json()["devices"]}
        assert devs[GPU0]["reserved_mb"] == 0 and devs[GPU0]["holder_job_id"] is None
    unloading = next(e for e in await qs.events(job) if e["state"] == "unloading")
    assert unloading["detail"]["reserved_mb"] == need and unloading["detail"]["device"] == GPU0
    assert any(v.get("reserved_mb") == need for v in unloading["vram"] if v["uuid"] == GPU0)


# -- 7. an image job emits generic engine_* states, labelled from the registry -------
@pytest.mark.asyncio
async def test_image_job_emits_engine_states_with_registry_label(tmp_path, monkeypatch):
    from tinyagentos.gpu_broker.adapters import ComfyUIAdapter, StrataCtlAdapter
    from tinyagentos.gpu_broker.broker import GpuBroker
    from tinyagentos.gpu_broker.queue_store import QueueStore
    from tinyagentos.gpu_broker.registry import EngineSpec
    from tinyagentos.gpu_placement_store import GpuPlacementStore

    w = World(managed=True)
    install(monkeypatch, w)
    qs = QueueStore(tmp_path / "q.db")
    await qs.init()
    ps = GpuPlacementStore(tmp_path / "p.db")
    await ps.init()
    big = StrataCtlAdapter(EngineSpec("chat", "strata-ctl", STRATA, "S", "0", True, True, label="Big Chat Model"),
                           token="tok-strata", poll_s=0.01)
    pics = ComfyUIAdapter(EngineSpec("pics", "comfyui", COMFY, None, "0", False, False, ctl_url=COMFYCTL,
                                     ctl_token_secret="C", label="Picture Engine"),
                          ctl_token="tok-comfyctl", poll_s=0.01)

    async def poster(job, image):
        return None

    broker = GpuBroker(store=qs, placement=ps, adapters={"chat": big, "pics": pics}, probe=w.probe,
                       image_engine="pics", default_engine="chat", poster=poster, timings=FAST)
    job = await broker.submit(prompt="x", size="512x512", chat_ref="c", agent="ann", user_id="alice")
    await broker.run_job(job)
    assert (await qs.get_job(job))["status"] == "done"
    evs = await qs.events(job)
    by_state = {e["state"]: e for e in evs}
    for s in ("engine_starting", "engine_ready", "engine_stopping", "engine_stopped"):
        assert s in by_state, [e["state"] for e in evs]
        assert by_state[s]["detail"]["engine"] == "pics" and by_state[s]["detail"]["label"] == "Picture Engine"
    assert not [e for e in evs if e["state"].startswith("comfy_")]
    assert by_state["unloading"]["detail"]["label"] == "Big Chat Model"
    assert by_state["reloading"]["detail"]["label"] == "Big Chat Model"


# -- existing installs: an old-shape queue database upgrades in place ----------------
@pytest.mark.asyncio
async def test_existing_queue_db_upgrades_and_old_jobs_list(tmp_path, monkeypatch):
    db = sqlite3.connect(tmp_path / "q.db")
    db.executescript("""
        CREATE TABLE gpu_queue_jobs (id TEXT PRIMARY KEY, status TEXT NOT NULL, prompt TEXT NOT NULL,
            size TEXT NOT NULL, chat_ref TEXT, agent TEXT, user_id TEXT, engine TEXT, app TEXT, error TEXT,
            result_path TEXT, created_at REAL NOT NULL, updated_at REAL NOT NULL);
        CREATE TABLE gpu_queue_events (id INTEGER PRIMARY KEY AUTOINCREMENT, job_id TEXT NOT NULL, ts REAL NOT NULL,
            state TEXT NOT NULL, detail TEXT NOT NULL DEFAULT '{}', vram TEXT NOT NULL DEFAULT 'null');
        INSERT INTO gpu_queue_jobs VALUES ('old1','done','a cat','512x512',NULL,NULL,'alice','comfyui',NULL,NULL,
            '/x.png', 1000.0, 1010.0);
    """)
    db.commit()
    db.close()
    broker, _qs, _ps = await make_broker(tmp_path, monkeypatch, World())
    async with _client(_app(broker)) as c:
        jobs = (await c.get("/api/gpu/jobs", headers=ALICE, params={"include_history": "true"})).json()["jobs"]
    assert [j["id"] for j in jobs] == ["old1"]
    assert jobs[0]["status"] == "done" and jobs[0]["priority"] == 0 and jobs[0]["band"] >= 1


# -- taosctl -------------------------------------------------------------------------
class _FakeClient:
    def __init__(self):
        self.calls, self.base_url, self.token = [], "http://x", "t"

    def get(self, path, params=None):
        self.calls.append(("GET", path, params))
        return {"ok": True}

    def post(self, path, body=None, params=None, **kw):
        self.calls.append(("POST", path, body))
        return {"ok": True}

    def put(self, path, body=None, json=None):
        self.calls.append(("PUT", path, body if body is not None else json))
        return {"ok": True}


def test_taosctl_gpu_queue_commands(monkeypatch):
    from tinyagentos.cli.taosctl import __main__ as cli_main

    def run(argv):
        fake = _FakeClient()
        monkeypatch.setattr(cli_main, "TaosClient", lambda **k: fake)
        assert cli_main.main(argv) == 0
        return fake.calls

    assert run(["gpu", "jobs", "--state", "queued", "--limit", "5"]) == \
        [("GET", "/api/gpu/jobs", {"state": "queued", "limit": 5})]
    assert run(["gpu", "bump", "abc", "--priority", "-2"]) == [("POST", "/api/gpu/jobs/abc/bump", {"priority": -2})]
    assert run(["gpu", "bump", "abc", "--band", "3"]) == [("POST", "/api/gpu/jobs/abc/bump", {"band": 3})]
    assert run(["gpu", "devices"]) == [("GET", "/api/gpu/devices", None)]
    assert run(["gpu", "config", "get"]) == [("GET", "/api/gpu/queue/config", None)]
    assert run(["gpu", "config", "set", "--max-wait-s", "600"]) == \
        [("PUT", "/api/gpu/queue/config", {"max_wait_s": 600})]


# -- cancel: the line moves up on open streams at once ------------------------------
@pytest.mark.asyncio
async def test_cancel_moves_the_line_up_on_the_stream(tmp_path, monkeypatch):
    broker, qs, _ps = await make_broker(tmp_path, monkeypatch, World())
    lock = broker.lock_for(GPU0)
    await lock.acquire()  # the card is busy, both jobs wait
    broker.start()
    first = await _submit(broker, "alice")
    second = await _submit(broker, "alice")
    for j in (first, second):
        await _until(qs, j, {"blocked"})
    app = _app(broker)

    async def act():
        async with _client(app) as c:
            assert (await c.delete(f"/api/gpu/jobs/{first}", headers=ALICE)).status_code == 200

    def until(frames):
        return any(n == "job" and d["job"]["id"] == second and d["job"]["position"] == 1 for n, d in frames)

    code, frames = await _read_stream(app, ALICE, until, act)
    assert code == 200 and until(frames)
    assert first not in broker.ledger.wanting
    lock.release()
    broker.notify_placement_changed()
    await _until(qs, second, {"done"})
    await broker.stop()


# -- the live path: get_broker builds the broker from config, labels and stored settings
@pytest.mark.asyncio
async def test_get_broker_from_config_uses_registry_and_stored_settings(tmp_path, monkeypatch):
    from types import SimpleNamespace

    from tinyagentos.gpu_broker.queue_store import QueueStore
    from tinyagentos.gpu_broker.service import get_broker

    qs = QueueStore(tmp_path / "q.db")
    await qs.init()
    await qs.set_config({"max_wait_s": 321, "baseline_margin_mb": 111})
    server = {"gpu_engines": [{"name": "pics", "kind": "comfyui", "url": COMFY, "gpu": "0", "label": "Pictures"}]}
    state = SimpleNamespace(config=SimpleNamespace(server=server), gpu_queue_store=qs, data_dir=tmp_path,
                            chat_messages=None, chat_channels=None, chat_hub=None, secrets=None)
    app = SimpleNamespace(state=state)
    broker = await get_broker(app)
    try:
        assert broker is not None and broker.image_engine == "pics"  # no engine name assumed
        assert broker.label_for("pics") == "Pictures"
        assert broker.qcfg.max_wait_s == 321 and broker.t.baseline_margin_mb == 111
    finally:
        await broker.stop()
