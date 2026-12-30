"""The collector as it runs, with the readings folder: the real controller app
on the other end."""
# ruff: noqa: F811  (the imported ``rig`` fixture is asked for by its name)
from __future__ import annotations

import asyncio
import itertools
import json
import os
import time
from typing import ClassVar

import httpx
import pytest

from tinyagentos.session_collector.limits_send import Limits, read_folder
from tinyagentos.session_collector.run import Collector

from .conftest import READY, app_line, hello
from .limits_rig import claude_input, our_command, readings, run_line, state
from .test_collector import rig  # noqa: F401

pytestmark = [pytest.mark.asyncio, pytest.mark.usefixtures("home")]


def _file(home, name, *windows, age=0):
    state(home).mkdir(parents=True, exist_ok=True)
    path = state(home) / name
    path.write_text(json.dumps({"tool": name.split("-")[0], "time": time.time(), "windows": [
        {"bucket": b, "kind": k, "used": u, "resets_at": r} for b, k, u, r in windows]}))
    os.utime(path, (time.time() - age, time.time() - age))
    return path


def _n(i, tool="claude"):
    return f"{tool}-{i:016x}.json"


async def test_many_sessions_become_one_entry_for_each_tool_and_bucket(home):
    now = time.time()
    week, five = now + 86400, now + 3600
    for i in range(30):
        _file(home, _n(i), ("main", "week", i, week + i), ("main", "5h", 1, five))
    _file(home, _n(90), ("main", "week", 99, week - 5000), ("main", "5h", 99, five + 900))
    _file(home, _n(91, "antigravity"), ("gemini", "week", 5, week), ("other", "week", 6, week))
    got = read_folder(home, now)
    assert [(e["tool"], e["bucket"]) for e in got] == [
        ("antigravity", "gemini"), ("antigravity", "other"), ("claude", "main")]
    assert got[2]["windows"] == [{"kind": "5h", "used": 1, "resets_at": five},
                                 {"kind": "week", "used": 29, "resets_at": week + 29}]


async def test_old_files_are_tidied_and_others_stay(home):
    now = time.time()
    gone = [_file(home, _n(1), ("main", "week", 1, now - 1), ("main", "5h", 1, now - 9)),
            _file(home, _n(2), ("main", "week", 1, now + 99), age=8 * 86400 + 60)]
    old_tmp = state(home) / ".tmp-limits-x"
    old_tmp.write_text("{")
    os.utime(old_tmp, (now - 7200, now - 7200))
    stay = [_file(home, _n(3), ("main", "week", 1, now - 1), ("main", "5h", 1, now + 99)),
            _file(home, "notes-of-mine.json", ("main", "week", 1, now - 1), age=30 * 86400),
            state(home) / ".tmp-limits-new"]
    stay[-1].write_text("{")
    (state(home) / _n(4)).write_text("{broken")
    read_folder(home, now)
    assert not any(p.exists() for p in [*gone, old_tmp])
    assert all(p.exists() for p in stay) and (state(home) / _n(4)).exists()


async def test_a_folder_that_cannot_be_read_gives_nothing(home):
    state(home).parent.mkdir(parents=True)
    state(home).write_text("a file")
    assert read_folder(home, time.time()) == []


def _limits_sent(rig):
    return [b["limits"] for b in rig.sent if "limits" in b]


async def _until(check, rig, seconds=30.0):
    end = time.monotonic() + seconds
    while not check():
        assert not rig.task.done(), rig.task
        assert time.monotonic() < end, rig.sent[-4:]
        await asyncio.sleep(0.03)


async def _switch(client, on):
    r = await client.put("/api/ai-limits/switch", json={"on": on})
    assert r.status_code == 200, r.text


def _claude(home):
    (home / ".claude").mkdir()
    return home / ".claude/settings.json"


def _session(rig):
    rig.tuiui.say(hello(), app_line(1), READY)


async def test_off_sends_nothing_and_touches_nothing(rig, home):
    settings = _claude(home)
    run_line(home)
    _session(rig)
    rig.start(limits=Limits(home))
    await _until(lambda: len(rig.sent) > 3, rig)
    assert not _limits_sent(rig) and not settings.exists()


async def test_on_sets_up_sends_and_off_takes_away(rig, client, home):
    settings = _claude(home)
    await _switch(client, True)
    _session(rig)
    rig.start(limits=Limits(home))
    await _until(settings.exists, rig)
    assert json.loads(settings.read_text())["statusLine"]["command"] == our_command(home, "claude")
    assert not _limits_sent(rig)  # no reading yet
    run_line(home, data=claude_input(week=(16, None), five=(9, None)))
    await _until(lambda: _limits_sent(rig), rig)
    sent = len(rig.sent)
    await _until(lambda: len(rig.sent) > sent + 3, rig)
    assert len(_limits_sent(rig)) == 1  # on change only
    plan, = (await client.get("/api/ai-limits")).json()["plans"]
    assert plan["left_percent"] == 84
    run_line(home, data=claude_input(week=(20, None), five=(9, None)))
    await _until(lambda: len(_limits_sent(rig)) == 2, rig)
    assert [b["full"] for b in rig.sent if "limits" in b] == [False, False]
    await _switch(client, False)
    await _until(lambda: json.loads(settings.read_text()) == {}, rig)
    await _until(lambda: readings(home) == [], rig)  # removed right after the settings


async def test_a_full_list_carries_the_readings(rig, client, home):
    await _switch(client, True)
    run_line(home)
    _session(rig)
    rig.start(limits=Limits(home))
    await _until(lambda: _limits_sent(rig), rig)
    seen = len(rig.sent)
    rig.tuiui.say({"exit": 0})  # tuiui starts again: a full list follows
    rig.tuiui.say(hello(pid=999), app_line(1), READY, run=2)
    await _until(lambda: any(b["full"] and "limits" in b for b in rig.sent[seen:]), rig)


async def test_after_a_refusal_they_are_said_again(rig, client, home):
    await _switch(client, True)
    run_line(home)
    _session(rig)
    rig.start(limits=Limits(home))
    await _until(lambda: _limits_sent(rig), rig)
    seen = len(rig.sent)
    end = time.monotonic() + 30
    while not any("limits" in b for b in rig.sent[seen:]):  # a refused mark: 409, then in full
        assert time.monotonic() < end, rig.sent[-4:]
        syncs = (await rig.store._read("SELECT syncs FROM coding_live_collectors"))[0][0]
        await rig.store.mark_refused(rig.collector_id, syncs)
        await asyncio.sleep(0.05)


@pytest.fixture
def set_back(monkeypatch):
    """The controller as it was: the real route, its message without the field."""
    from tinyagentos.coding_live import wire

    class Before(wire._Strict):
        full: bool
        sessions: list[wire.Row]
        gone: list[wire.Key] = []
        limits: ClassVar = None

    from tinyagentos.coding_live.store import CodingLiveStore

    async def knows_no_limits(self, user_id):
        return False

    def go_back():
        monkeypatch.setattr(wire, "Message", Before)
        monkeypatch.setattr(CodingLiveStore, "limits_on", knows_no_limits)  # nor names it

    return go_back


async def test_a_controller_set_back_gets_the_list_without_limits(rig, client, home, set_back):
    settings = _claude(home)
    await _switch(client, True)
    run_line(home)
    _session(rig)
    # No heartbeat in the way and a back-off would be seen: only news makes it send.
    rig.start(limits=Limits(home), retry_after=30.0, heartbeat=30.0)
    end = time.monotonic() + 30
    while not (await client.get("/api/ai-limits")).json()["plans"]:  # answered, not only sent
        assert time.monotonic() < end, rig.sent[-4:]
        await asyncio.sleep(0.05)
    await asyncio.sleep(0.2)
    set_back()
    seen = len(rig.sent)
    run_line(home, data=claude_input(week=(50, None)))
    rig.tuiui.say(app_line(1, state="idle"))
    await _until(lambda: len(rig.sent) > seen + 1, rig, 10)
    refused, again = rig.sent[seen:seen + 2]
    assert "limits" in refused and "limits" not in again and again["full"] is True
    assert [r["project"] for r in again["sessions"]] == ["website"]
    got = await rig.until(lambda r: r and r[0]["online"], 5)
    assert got[0]["project"] == "website"
    await _until(lambda: json.loads(settings.read_text()) == {}, rig)  # it asks for none: taken away


@pytest.mark.parametrize("status", [400, 422])
async def test_one_more_send_only(home, status, fake_tuiui):
    bodies = []

    def controller(request):
        bodies.append(body := json.loads(request.content))
        if "limits" in body:
            return httpx.Response(status, json={"error": "invalid_message"})
        return httpx.Response(200, json={"ok": True, "takes": ["limits"]})

    run_line(home)
    fake_tuiui.say(hello(), app_line(1), READY)
    async with httpx.AsyncClient(transport=httpx.MockTransport(controller),
                                 base_url="http://testserver") as http:
        collector = Collector(http, tuiui=str(fake_tuiui.path), limits=Limits(home),
                              heartbeat=30.0, min_gap=0.02, retry_after=30.0)
        task = asyncio.ensure_future(collector.run())
        try:
            end = time.monotonic() + 10
            while len(bodies) < 3:
                assert time.monotonic() < end, bodies
                await asyncio.sleep(0.02)
            await asyncio.sleep(0.5)  # then it waits for the next round: no hammering
            assert len(bodies) == 3, len(bodies)
        finally:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
    assert ["limits" in b for b in bodies[:3]] == [False, True, False]


@pytest.mark.parametrize("answer", [
    httpx.Response(500, json={"takes": []}), httpx.Response(401),
    httpx.Response(200, text="not json"), httpx.Response(200, json=[1]), None,
])
async def test_only_an_accepted_answer_changes_the_disk(home, answer, fake_tuiui):
    settings = _claude(home)
    Limits(home).accepted({}, ["limits"])
    before = settings.read_text()
    tries = []

    def controller(request):
        tries.append(1)
        if answer is None:
            raise httpx.ConnectError("no")
        return answer

    fake_tuiui.say(hello(), READY)
    fake_tuiui.say(hello(), READY, run=2)  # the second collector starts it anew
    async with httpx.AsyncClient(transport=httpx.MockTransport(controller),
                                 base_url="http://testserver") as http:
        for _ in range(2):  # a restart too
            collector = Collector(http, tuiui=str(fake_tuiui.path), limits=Limits(home),
                                  heartbeat=0.05, min_gap=0.02, retry_after=0.05)
            task = asyncio.ensure_future(collector.run())
            start = len(tries)
            end = time.monotonic() + 10
            while len(tries) < start + (1 if answer is not None and answer.status_code == 401 else 2):
                assert time.monotonic() < end
                await asyncio.sleep(0.02)
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
    assert settings.read_text() == before


async def test_a_broken_folder_keeps_the_session_list(rig, client, home):
    _claude(home)
    (home / ".local").write_text("a file")
    await _switch(client, True)
    _session(rig)
    rig.start(limits=Limits(home))
    await rig.until(lambda r: len(r) == 1)
    seen = len(rig.sent)
    await _until(lambda: len(rig.sent) > seen + 3, rig)
    assert (await rig.until(lambda r: r))[0]["online"]


async def test_a_fault_in_limits_keeps_the_session_list(rig, client, home, monkeypatch):
    from tinyagentos.session_collector import limits_send

    def broken(*a, **k):
        raise RuntimeError("SENTINEL")

    for name in ("read_folder", "set_up", "take_away"):
        monkeypatch.setattr(limits_send, name, broken)
    await _switch(client, True)
    _session(rig)
    rig.start(limits=Limits(home))
    seen = 0
    await _until(lambda: len(rig.sent) > seen + 3, rig)
    assert len(await rig.until(lambda r: len(r) == 1)) == 1


async def test_the_program_gives_the_collector_its_limits(home, tmp_path, monkeypatch):
    import argparse

    from tinyagentos.session_collector import __main__ as program

    class Seen(Exception):
        pass

    def collector(*args, **kw):
        assert kw["limits"].home == home
        raise Seen

    monkeypatch.setattr(program, "Collector", collector)
    cred = tmp_path / "cred"
    cred.write_text("taoscol_x\n")
    cred.chmod(0o600)
    with pytest.raises(Seen):
        await program._run(argparse.Namespace(
            credential_file=cred, controller="http://127.0.0.1:1", controller_file=None,
            allow_http=True, instance=None, tuiui="tuiui"))


async def test_the_newest_500_files_count_and_old_ones_beyond_are_still_tidied(home):
    now = time.time()
    week = now + 86400
    for i in range(3):  # first by name, oldest by time
        _file(home, _n(i), ("main", "week", 90, week), age=7200)
    for i in range(3, 503):
        _file(home, _n(i), ("main", "week", 1, week), age=60)
    passed = _file(home, _n(900), ("main", "week", 1, now - 1), age=9000)
    ancient = _file(home, _n(901), ("main", "week", 1, week), age=9 * 86400)
    got, = read_folder(home, now)
    assert got["windows"] == [{"kind": "week", "used": 1, "resets_at": week}]
    assert not passed.exists() and not ancient.exists()
    assert len(readings(home)) == 503  # beyond the cap: not counted, not removed


def _chain(home, order, week, five):
    """(80, R), (60, R+200), (40, R+400), one file each, oldest first in *order*."""
    for age, i in enumerate(reversed(order)):
        used, later = ((80, 0), (60, 200), (40, 400))[i]
        _file(home, _n(i), ("main", "week", 1, week), ("main", "5h", used, five + later),
              age=60 * age)


async def test_a_chain_of_readings_gives_the_same_message_in_every_file_order(home):
    now = time.time()
    week, five = now + 86400, now + 3600
    seen = []
    for order in itertools.permutations(range(3)):
        _chain(home, order, week, five)
        seen.append(read_folder(home, now))
    w = {"kind": "week", "used": 1, "resets_at": week}
    # (80, R) is more than 5 minutes behind the newest reset. The other two both
    # still count, so both are sent: the newest reset first.
    assert seen == [[
        {"tool": "claude", "bucket": "main",
         "windows": [{"kind": "5h", "used": 40, "resets_at": five + 400}, w]},
        {"tool": "claude", "bucket": "main",
         "windows": [{"kind": "5h", "used": 60, "resets_at": five + 200}, w]},
    ]] * 6


async def test_two_weeks_that_both_still_count_are_both_sent(home):
    now = time.time()
    week = now + 86400
    _file(home, _n(1), ("main", "week", 70, week))
    _file(home, _n(2), ("main", "week", 20, week + 200))
    assert read_folder(home, now) == [
        {"tool": "claude", "bucket": "main",
         "windows": [{"kind": "week", "used": 20, "resets_at": week + 200}]},
        {"tool": "claude", "bucket": "main",
         "windows": [{"kind": "week", "used": 70, "resets_at": week}]},
    ]


async def test_a_running_reading_goes_before_an_expired_one(home):
    now = time.time()
    week = now + 86400
    _file(home, _n(1), ("main", "week", 1, week), ("main", "5h", 90, now - 50))
    _file(home, _n(2), ("main", "week", 1, week), ("main", "5h", 10, now + 100))
    got, = read_folder(home, now)
    assert got["windows"][0] == {"kind": "5h", "used": 10, "resets_at": now + 100}


async def test_more_than_the_controller_reads_every_plan_keeps_a_place(home):
    now = time.time()
    week, five = now + 86400, now + 3600
    plans = [("antigravity", "gemini"), ("antigravity", "other"), ("claude", "main")]
    for p, (tool, bucket) in enumerate(plans):
        for i in range(10):  # all ten can still count: less use, a later reset
            _file(home, _n(100 * p + i, tool), (bucket, "week", 1, week),
                  (bucket, "5h", 50 - i, five + 10 * i))
    got = read_folder(home, now)
    assert len(got) <= 16
    assert [(e["tool"], e["bucket"]) for e in got[:3]] == plans
    by_plan = {plan: [e for e in got if (e["tool"], e["bucket"]) == plan] for plan in plans}
    assert [len(by_plan[p]) for p in plans] == [10, 1, 1]
    for plan in plans[1:]:  # no room: one entry, the highest use until the newest reset
        assert by_plan[plan][0]["windows"][0] == {
            "kind": "5h", "used": 50, "resets_at": five + 90}
