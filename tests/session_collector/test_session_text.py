"""A device reads a session: the real controller app, the real collector, a
stand-in for tuiui and a session file on the machine."""
from __future__ import annotations

import asyncio
import json
import time

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient

from tinyagentos.coding_live import pages
from tinyagentos.session_collector.run import Collector
from tinyagentos.session_collector.text import ANSWER_PATH, NEXT_PATH, TextAnswers

from .conftest import READY, app_line, hello
from .test_read_session import ID, said, tool, typed, write

CREDS = "/api/coding-sessions/collector/credentials"
SECRET = "hunter2-secret"


class Desk:
    def __init__(self, app, admin, made, fake, home):
        self.app, self.admin, self.made, self.fake, self.home = app, admin, made, fake, home
        self.uid = app.state.auth.find_user("admin")["id"]
        self.tasks: list = []
        self.sent: list[tuple[str, dict]] = []
        self.http = self.client({"Authorization": f"Bearer {made['credential']}"})
        self.http.event_hooks["request"].append(self._note)

    async def _note(self, request):
        self.sent.append((request.url.path, json.loads(request.content)))

    def client(self, headers=None):
        return AsyncClient(transport=ASGITransport(app=self.app), base_url="http://testserver", headers=headers)

    def start(self, *, text=True, steps=False, http=None):
        collector = Collector(http or self.http, tuiui=str(self.fake.path), min_gap=0.02, heartbeat=0.3,
                              retry_after=0.05, restart_after=0.05, silence=5.0, home=str(self.home))
        self.tasks.append(asyncio.ensure_future(collector.run()))
        if text:
            self.tasks.append(asyncio.ensure_future(TextAnswers(collector, home=str(self.home), steps=steps).run()))
        return collector

    async def device(self, *scopes, user_id=None):
        return await self.app.state.device_store.register(
            user_id=user_id or self.uid, platform="linux", scopes=set(scopes))

    async def get(self, device, path, **params):
        async with self.client({"Authorization": f"Bearer {device['scoped_token']}"}) as c:
            return await c.get("/api/device/v1/coding-sessions" + path, params=params)

    async def session(self, device, count=1):
        for _ in range(400):
            rows = (await self.get(device, "")).json()["sessions"]
            if len(rows) == count:
                return rows[0]["id"]
            await asyncio.sleep(0.02)
        raise AssertionError("no session came")

    async def until(self, device, sid, status=200, **params):
        for _ in range(200):
            r = await self.get(device, f"/{sid}/messages", **params)
            if r.status_code == status:
                return r
            await asyncio.sleep(0.02)
        raise AssertionError(r.text)


@pytest_asyncio.fixture
async def desk(app, client, fake_tuiui, tmp_path, monkeypatch):
    monkeypatch.setattr(pages, "HOLD_S", 0.5)
    await app.state.coding_live_store.init()
    await app.state.app_containers.init()
    app.state.device_tls_running = lambda: True
    made = (await client.post(CREDS, json={"machine": "workbench"})).json()
    await client.post(f"{CREDS}/{made['collector_id']}/approve")
    folder = tmp_path / "home" / ".claude" / "projects" / "-srv"
    folder.mkdir(parents=True)
    d = Desk(app, client, made, fake_tuiui, tmp_path / "home")
    d.file = folder / f"{ID}.jsonl"
    write(d.file, typed("Fix the door"), said("On it.", tool("t1", command=f"open {SECRET}", description="Open the door")))
    fake_tuiui.say(hello(), app_line(claude={"session_id": ID, "name": "n"}), READY)
    yield d
    for task in d.tasks:
        task.cancel()
    await asyncio.gather(*d.tasks, return_exceptions=True)
    await d.http.aclose()
    await app.state.app_containers.close()
    await app.state.coding_live_store.close()


@pytest.mark.asyncio
async def test_a_device_reads_a_session_and_scrolls_back(desk):
    desk.start()
    device = await desk.device("sessions:read", "sessions:content")
    sid = await desk.session(device)
    r = await desk.until(device, sid)
    assert r.headers["cache-control"] == "no-store"
    got = r.json()
    assert [(e["kind"], e.get("text") or e.get("title")) for e in got["entries"]] == [
        ("user", "Fix the door"), ("agent", "On it."), ("tool", "Open the door")]
    with desk.file.open("a") as f:
        f.writelines(json.dumps(said(f"line {i}")) + "\n" for i in range(90))
    new = (await desk.get(device, f"/{sid}/messages", after=got["newest"])).json()
    assert new["gap"] is True and new["entries"][-1]["text"] == "line 89"
    older = (await desk.get(device, f"/{sid}/messages", before=new["older"])).json()
    assert older["entries"][-1]["text"] == "line 49"
    assert (await desk.get(device, f"/{sid}/messages", before="1-1")).json() == {"error": "moved"}
    # Neither a command, nor the tool's own session id, nor a path went out.
    everything = json.dumps(desk.sent)
    assert SECRET not in everything and ID not in everything and str(desk.home) not in everything


@pytest.mark.asyncio
@pytest.mark.parametrize("shares", [True, False])
async def test_a_tap_shows_one_step_where_the_machine_shares_steps(desk, shares):
    desk.start(steps=shares)
    device = await desk.device("sessions:read", "sessions:content", "sessions:steps")
    sid = await desk.session(device)
    got = (await desk.until(device, sid)).json()
    at = got["newest"].split("-")[0] + "-" + got["entries"][2]["id"]
    assert SECRET not in json.dumps(desk.sent)  # not before the tap
    r = await desk.get(device, f"/{sid}/step", at=at)
    if shares:
        assert r.status_code == 200 and r.json()["command"] == f"open {SECRET}" and r.json()["output"] is None
        assert r.headers["cache-control"] == "no-store"
        assert (await desk.get(device, f"/{sid}/step", at="1-0.0")).json() == {"error": "moved"}
    else:
        assert (r.status_code, r.json()) == (409, {"error": "not_shared"}) and SECRET not in json.dumps(desk.sent)
    assert (await desk.get(device, f"/{sid}/step", at="../x")).status_code == 422
    assert (await desk.get(device, f"/{'0' * 32}/step", at=at)).status_code == 404
    # The pages stay as they are: without commands.
    assert SECRET not in (await desk.get(device, f"/{sid}/messages")).text


@pytest.mark.asyncio
@pytest.mark.parametrize("held, missing", [
    (("sessions:content",), "sessions:steps"),
    (("sessions:steps",), "sessions:content"),
])
async def test_a_step_needs_its_own_right_and_the_one_for_the_text(desk, held, missing):
    desk.start(steps=True)
    device = await desk.device("sessions:read", *held)
    sid = await desk.session(device)
    r = await desk.get(device, f"/{sid}/step", at="1f3a-0.2")
    assert r.status_code == 403 and r.json()["detail"]["scope"] == missing
    assert SECRET not in json.dumps(desk.sent)


@pytest.mark.asyncio
async def test_the_owner_switches_steps_on_and_off_for_one_device(desk):
    desk.start(steps=True)
    device = await desk.device("sessions:read", "sessions:content")
    sid = await desk.session(device)
    got = (await desk.until(device, sid)).json()
    at = got["newest"].split("-")[0] + "-" + got["entries"][2]["id"]
    for enabled, status in ((True, 200), (False, 403)):
        r = await desk.admin.put(f"/api/devices/{device['device_id']}/rights",
                                 json={"right": "sessions:steps", "enabled": enabled})
        assert r.status_code == 200, r.text
        assert (await desk.get(device, f"/{sid}/step", at=at)).status_code == status


@pytest.mark.asyncio
async def test_a_machine_that_did_not_agree_answers_nothing(desk):
    desk.start(text=False)
    device = await desk.device("sessions:read", "sessions:content")
    r = await desk.get(device, f"/{await desk.session(device)}/messages")
    assert (r.status_code, r.json()) == (504, {"error": "not_reachable"})
    assert not any(path in (NEXT_PATH, ANSWER_PATH) for path, _ in desk.sent)


@pytest.mark.asyncio
async def test_the_list_right_is_not_enough_and_a_taken_right_ends_it(desk):
    desk.start()
    lister, reader = await desk.device("sessions:read"), await desk.device("sessions:read", "sessions:content")
    sid = await desk.session(lister)
    r = await desk.get(lister, f"/{sid}/messages")
    assert r.status_code == 403 and r.json()["detail"]["scope"] == "sessions:content"
    await desk.until(reader, sid)
    r = await desk.admin.put(f"/api/devices/{reader['device_id']}/rights",
                             json={"right": "sessions:content", "enabled": False})
    assert r.status_code == 200, r.text
    assert (await desk.get(reader, f"/{sid}/messages")).status_code == 403


@pytest.mark.asyncio
async def test_another_persons_session_does_not_exist(desk):
    desk.start()
    mine = await desk.device("sessions:read", "sessions:content")
    sid = await desk.session(mine)
    await desk.until(mine, sid)
    auth = desk.app.state.auth
    auth.complete_invite("bob", auth.add_user_invite("bob", "admin"), "Bob", "", "testpass123")
    bobs = await desk.device("sessions:read", "sessions:content", user_id=auth.find_user("bob")["id"])
    asked = len([1 for path, _ in desk.sent if path == ANSWER_PATH])
    assert (await desk.get(bobs, f"/{sid}/messages")).status_code == 404
    assert len([1 for path, _ in desk.sent if path == ANSWER_PATH]) == asked


@pytest.mark.asyncio
async def test_a_removed_machine_answers_no_more(desk):
    desk.start()
    device = await desk.device("sessions:read", "sessions:content")
    sid = await desk.session(device)
    await desk.until(device, sid)
    assert (await desk.admin.delete(f"{CREDS}/{desk.made['collector_id']}")).status_code == 200
    assert (await desk.get(device, f"/{sid}/messages")).status_code == 404
    assert (await desk.http.post(NEXT_PATH, json={})).status_code == 401


@pytest.mark.asyncio
async def test_other_tools_and_a_missing_file_say_so(desk, caplog):
    desk.fake.say(app_line(2, tool="codex", claude=None))
    desk.start()
    device = await desk.device("sessions:read", "sessions:content")
    await desk.session(device, 2)
    rows = {r["tool"]: r["id"] for r in (await desk.get(device, "")).json()["sessions"]}
    assert (await desk.until(device, rows["codex"], 409)).json() == {"error": "cannot_show"}
    # A session that was moved to another folder leaves a second file. The log on the machine says it, once, without the path.
    second = desk.file.parent.parent / "-moved" / desk.file.name
    second.parent.mkdir()
    second.write_bytes(desk.file.read_bytes())
    for _ in range(2):
        assert (await desk.get(device, f"/{rows['claude']}/messages")).json() == {"error": "cannot_show"}
    second.unlink()
    desk.file.unlink()
    assert (await desk.get(device, f"/{rows['claude']}/messages")).json() == {"error": "cannot_show"}
    said = [r.getMessage() for r in caplog.records if r.name == "tinyagentos.session_collector.text"]
    assert said == [f"a session cannot be shown: {why}" for why in (
        "no reader", "the session has more than one file", "the session's file was not found")]


@pytest.mark.asyncio
async def test_an_ended_session_is_not_read(desk):
    collector = desk.start()
    device = await desk.device("sessions:read", "sessions:content")
    await desk.until(device, await desk.session(device))
    row = next(iter(collector.instances[0].rows.values()))
    key = (row["instance"], row["run"], row["id"])
    assert collector.session_of(*key) == ("claude", ID)
    assert collector.session_of(key[0], "another-run", key[2]) == (None, None)
    desk.fake.say({"event": "gone", "id": 1})
    for _ in range(200):
        if collector.session_of(*key) == (None, None):
            break
        await asyncio.sleep(0.02)
    assert collector.session_of(*key) == (None, None)


@pytest.mark.asyncio
async def test_a_silent_collector_costs_two_seconds_and_a_late_answer_is_dropped():
    relay = pages.PageRelay()
    with pytest.raises(pages.NotReachable):  # never seen: at once
        await asyncio.wait_for(relay.ask("c", {"id": "1"}), 0.2)
    work = asyncio.ensure_future(relay.next("c"))
    await asyncio.sleep(0)
    begun = time.monotonic()
    asking = asyncio.ensure_future(relay.ask("c", {"id": "1"}, within=0.2))
    ask = (await work)["ask"]
    late = pages.Answer(ask=ask, error="moved")
    assert relay.answer("another", late) is False
    with pytest.raises(pages.NotReachable):
        await asking
    assert time.monotonic() - begun < 1 and pages.ANSWER_S == 2.0
    assert relay.answer("c", late) is False


@pytest.mark.asyncio
async def test_a_newer_question_for_work_ends_the_older(monkeypatch):
    relay = pages.PageRelay()
    first = asyncio.ensure_future(relay.next("c"))
    await asyncio.sleep(0)
    second = asyncio.ensure_future(relay.next("c"))
    assert await asyncio.wait_for(first, 1) is None
    asking = asyncio.ensure_future(relay.ask("c", {"id": "7"}))
    got = await asyncio.wait_for(second, 1)
    assert got["id"] == "7" and relay.answer("c", pages.Answer(ask=got["ask"], error="cannot_show"))
    assert (await asking).error == "cannot_show"


@pytest.mark.asyncio
async def test_a_held_question_does_not_delay_the_end_of_the_server():
    going = [True]
    held = asyncio.ensure_future(pages.PageRelay().next("c", lambda: going[0]))
    await asyncio.sleep(0.05)
    assert not held.done()
    going[0] = False
    assert await asyncio.wait_for(held, 2) is None


@pytest.mark.asyncio
async def test_a_listener_that_never_ran_does_not_end_the_waiting(desk):
    desk.app.state.device_tls_running = lambda: False
    begun = time.monotonic()
    assert (await desk.http.post(NEXT_PATH, json={})).json() == {"ask": None}
    assert time.monotonic() - begun >= 0.4  # HOLD_S is 0.5 here


GOOD = {"entries": [{"id": "0.0", "kind": "user", "text": "hi"}], "older": None, "newest": "a-1", "gap": False,
        "finished": {}, "left_out": 0}


@pytest.mark.parametrize("page", [
    {**GOOD, "path": SECRET}, {**GOOD, "older": SECRET}, {**GOOD, "entries": GOOD["entries"] * 41},
    {**GOOD, "entries": [{"id": "0.0", "kind": "tool", "tool": "Bash", "command": SECRET}]},
    {**GOOD, "entries": [{"id": "0.0", "kind": "user", "text": SECRET + "\x1b[2J"}]},
    {**GOOD, "entries": [{"id": "0.0", "kind": "user", "text": SECRET * 400}]},
    {**GOOD, "entries": [{"id": "0.0", "kind": "guess", "text": SECRET}]}, None,
])
@pytest.mark.asyncio
async def test_a_page_of_another_shape_is_refused_without_its_words(desk, page):
    pages.parse_answer(json.dumps({"ask": "0" * 32, "page": GOOD}).encode())
    r = await desk.http.post(ANSWER_PATH, json={"ask": "0" * 32, "page": page})
    assert (r.status_code, r.json()) == (422, {"error": "invalid_answer"})


@pytest.mark.asyncio
async def test_only_a_collector_gets_the_questions(desk):
    device = await desk.device("sessions:read", "sessions:content")
    async with desk.client() as nobody, desk.client({"Authorization": f"Bearer {device['scoped_token']}"}) as other:
        for c in (nobody, other):
            for path in (NEXT_PATH, ANSWER_PATH):
                assert (await c.post(path, json={})).status_code in (401, 403)
    big = await desk.http.post(ANSWER_PATH, json={"x": "y" * pages.MAX_BODY_BYTES})
    assert big.status_code == 413
