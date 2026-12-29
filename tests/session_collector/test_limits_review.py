"""Edges of the collector's side of AI limits: what is sent of odd readings, and
what setting up and taking away must not lose."""
from __future__ import annotations

import asyncio
import json
import os
import threading
import time

import httpx
import pytest

from tinyagentos.coding_live import ai_limits
from tinyagentos.session_collector import limits_send, limits_setup, settings_write
from tinyagentos.session_collector.limits_send import Limits, read_folder
from tinyagentos.session_collector.run import Collector

from .limits_rig import our_command, share
from .test_limits_send import _file, _n
from .test_limits_setup import AGY, CLAUDE, THEIRS, _read, _write

pytestmark = pytest.mark.usefixtures("home")

DAY = 86400


def test_the_bound_on_a_reset_is_the_controllers():
    assert limits_send._MOST_AHEAD_S == ai_limits.MOST_AHEAD_S


def test_a_reset_too_far_ahead_costs_only_its_own_window(home):
    now = time.time()
    _file(home, _n(1), ("main", "week", 50, now + 9 * DAY), ("main", "5h", 60, now + 3600))
    _file(home, _n(2), ("main", "week", 20, now + 3 * DAY))
    windows = [w for e in read_folder(home, now) for w in e["windows"]]
    assert windows == [{"kind": "5h", "used": 60, "resets_at": now + 3600},
                       {"kind": "week", "used": 20, "resets_at": now + 3 * DAY}]


def test_a_reading_without_a_week_gets_none_in_the_fallback_either(home):
    now = time.time()
    week, five = now + DAY, now + 3600
    for p, (tool, bucket) in enumerate(
            [("antigravity", "gemini"), ("antigravity", "other"), ("claude", "main")]):
        for i in range(10):
            _file(home, _n(100 * p + i, tool), (bucket, "week", 1, week),
                  (bucket, "5h", 50 - i, five + 10 * i))
    _file(home, _n(999), ("main", "5h", 99, five))
    got = read_folder(home, now)
    assert len(got) <= 16
    claude = [e["windows"] for e in got if e["tool"] == "claude"]
    assert claude == [[{"kind": "5h", "used": 49, "resets_at": five + 90},
                       {"kind": "week", "used": 1, "resets_at": week}],
                      [{"kind": "5h", "used": 99, "resets_at": five}]]
    assert [e["tool"] for e in got[:3]] == ["antigravity", "antigravity", "claude"]


def test_the_same_reading_is_sent_again_after_off_and_on(home):
    now = time.time()
    _file(home, _n(1), ("main", "week", 1, now + DAY))
    limits = Limits(home)
    limits.accepted({}, ["limits"])
    first = {"full": False}
    limits.put(first)
    limits.accepted(first, ["limits"])
    unchanged = {"full": False}
    limits.put(unchanged)
    assert "limits" not in unchanged
    limits.accepted({}, [])
    limits.accepted({}, ["limits"])
    again = {"full": False}
    limits.put(again)
    assert again["limits"] == first["limits"]


def test_a_reading_is_parsed_once_until_its_file_changes(home, monkeypatch):
    now = time.time()
    path = _file(home, _n(1), ("main", "week", 1, now + DAY))
    real, seen = limits_send._load, []
    monkeypatch.setattr(limits_send, "_load", lambda p: seen.append(p) or real(p))
    assert read_folder(home, now) == read_folder(home, now)
    assert len(seen) == 1
    _file(home, path.name, ("main", "week", 22, now + DAY), age=5)
    got, = read_folder(home, now)
    assert got["windows"][0]["used"] == 22 and len(seen) == 2


@pytest.mark.asyncio
async def test_the_settings_are_written_off_the_event_loop(home, fake_tuiui, monkeypatch):
    from .conftest import READY, hello

    threads = []
    monkeypatch.setattr(limits_send, "set_up", lambda h: threads.append(threading.get_ident()))
    fake_tuiui.say(hello(), READY)

    def controller(request):
        return httpx.Response(200, json={"ok": True, "takes": ["limits"]})

    async with httpx.AsyncClient(transport=httpx.MockTransport(controller),
                                 base_url="http://testserver") as http:
        collector = Collector(http, tuiui=str(fake_tuiui.path), limits=Limits(home), min_gap=0.02)
        task = asyncio.ensure_future(collector.run())
        try:
            end = time.monotonic() + 10
            while not threads:
                assert time.monotonic() < end
                await asyncio.sleep(0.02)
        finally:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
    assert threading.get_ident() not in threads


@pytest.mark.asyncio
async def test_a_new_credential_waits_to_be_asked_again(home):
    limits = Limits(home)
    limits.accepted({}, ["limits"])
    async with httpx.AsyncClient() as http:
        Collector(http, limits=limits).renewed()
    assert not limits.taken


# -- the settings file -----------------------------------------------------

def test_a_wrapper_of_theirs_in_a_home_with_a_quote_keeps_working(tmp_path):
    odd = tmp_path / "o'home"
    path = _write(odd, CLAUDE, {"statusLine": THEIRS})
    limits_setup.set_up(odd)
    wrapped = {"statusLine": {"command": "printf custom; " + our_command(odd, "claude")}}
    path.write_text(json.dumps(wrapped))
    limits_setup.set_up(odd)
    assert _read(share(odd) / "before-claude.json") == {"statusLine": THEIRS}
    limits_setup.take_away(odd)
    assert _read(path) == wrapped
    assert (share(odd) / "limits_line.py").exists()


@pytest.mark.parametrize("name,before,edit,after", [
    (CLAUDE, {"statusLine": THEIRS}, {"padding": 10},
     {"statusLine": {**THEIRS, "padding": 10}}),
    # Claude Code ignores a whole settings file whose statusLine has no command.
    (CLAUDE, {}, {"padding": 10}, {}),
    (CLAUDE, {"statusLine": None}, {"padding": 10}, {"statusLine": None}),
    (CLAUDE, {"statusLine": {"command": "printf x"}}, {"type": "other"},
     {"statusLine": {"command": "printf x", "type": "other"}}),
    (AGY, {}, {"stack_with_default": False}, {"statusLine": {"stack_with_default": False}}),
    (AGY, {"statusLine": {"command": "printf x", "enabled": False}}, {"enabled": False},
     {"statusLine": {"command": "printf x", "enabled": False}}),
])
def test_their_edits_made_while_on_stay(home, name, before, edit, after):
    path = _write(home, name, before)
    limits_setup.set_up(home)
    now = _read(path)
    now["statusLine"].update(edit)
    path.write_text(json.dumps(now))
    limits_setup.take_away(home)
    assert _read(path) == after


@pytest.mark.parametrize("how", ["renamed over", "written in place"])
def test_an_edit_between_the_check_and_the_replace_is_not_lost(home, monkeypatch, how):
    path = _write(home, CLAUDE, {"statusLine": THEIRS, "theme": "old"})
    real, done = settings_write._unchanged, []

    def check(target, stamp):
        same = real(target, stamp)
        if not done:
            done.append(1)
            data = json.dumps({"statusLine": THEIRS, "theme": "edited"})
            if how == "written in place":
                target.write_text(data)
            else:
                (target.parent / "new").write_text(data)
                os.replace(target.parent / "new", target)
        return same

    monkeypatch.setattr(settings_write, "_unchanged", check)
    limits_setup.set_up(home)
    now = _read(path)
    assert now["theme"] == "edited"
    assert now["statusLine"]["command"] == our_command(home, "claude")
    assert sorted(os.listdir(path.parent)) == ["settings.json"]


def test_the_tools_lock_is_taken_and_given_back(home, monkeypatch):
    path = _write(home, CLAUDE, {})
    lock = path.parent / "settings.json.lock"
    real, held = settings_write._unchanged, []
    monkeypatch.setattr(settings_write, "_unchanged",
                        lambda t, s: held.append(lock.is_dir()) or real(t, s))
    limits_setup.set_up(home)
    assert held == [True] and not lock.exists()


def test_while_the_tool_holds_its_lock_nothing_is_written(home):
    path = _write(home, CLAUDE, {})
    lock = path.parent / "settings.json.lock"
    lock.mkdir()
    limits_setup.set_up(home)
    assert _read(path) == {} and lock.is_dir()
    old = time.time() - 120  # left behind by a tool that was stopped
    os.utime(lock, (old, old))
    limits_setup.set_up(home)
    assert _read(path)["statusLine"]["command"] == our_command(home, "claude")
    assert not lock.exists()


def _counting_locks(monkeypatch):
    real, taken = limits_setup._locked, []
    monkeypatch.setattr(limits_setup, "_locked", lambda path: taken.append(path) or real(path))
    return taken


def test_the_lock_is_taken_only_to_write_claudes_file(home, monkeypatch):
    _write(home, CLAUDE, {})
    agy = _write(home, AGY, {})
    (agy.parent / "settings.json.lock").write_text("the tool's own, a file")
    taken = _counting_locks(monkeypatch)
    limits_setup.set_up(home)
    limits_setup.set_up(home)  # nothing to change: nothing is locked
    assert taken == [home / CLAUDE]
    assert _read(agy)["statusLine"]["command"] == our_command(home, "antigravity")
    limits_setup.take_away(home)
    assert taken == [home / CLAUDE] * 2 and _read(agy) == {}


@pytest.mark.asyncio
async def test_what_an_answer_says_is_noted_on_the_event_loop(home, fake_tuiui, monkeypatch):
    from .conftest import READY, hello

    events = []

    class Watched(Limits):
        def __setattr__(self, name, value):
            if name in ("taken", "_sent"):
                events.append(threading.get_ident())
            super().__setattr__(name, value)

    monkeypatch.setattr(limits_send, "set_up", lambda h: events.append("disk"))
    fake_tuiui.say(hello(), READY)

    def controller(request):
        return httpx.Response(200, json={"ok": True, "takes": ["limits"]})

    async with httpx.AsyncClient(transport=httpx.MockTransport(controller),
                                 base_url="http://testserver") as http:
        collector = Collector(http, tuiui=str(fake_tuiui.path), limits=Watched(home), min_gap=0.02)
        task = asyncio.ensure_future(collector.run())
        try:
            end = time.monotonic() + 10
            while "disk" not in events:
                assert time.monotonic() < end, events
                await asyncio.sleep(0.02)
        finally:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
    assert set(events) - {"disk"} == {threading.get_ident()}


def test_the_short_form_keeps_the_week_of_a_week_tagged_reading(home, monkeypatch):
    now = time.time()
    week, five = now + DAY, now + 3600
    _file(home, _n(1), ("main", "5h", 10, five))
    _file(home, _n(2), ("main", "5h", 80, five), ("main", "week", 20, week))
    _file(home, _n(3), ("main", "5h", 70, five + 100), ("main", "week", 20, week))
    monkeypatch.setattr(limits_send, "_MOST_ENTRIES", 2)  # no room: the short form
    sent = read_folder(home, now)
    assert len(sent) == 2
    entries = [(e["tool"], e["bucket"],
                {w["kind"]: (w["used"], w["resets_at"]) for w in e["windows"]}) for e in sent]
    sessions, = ai_limits._by_plan(entries, now).values()
    # The controller already holds a newer week: only the reading with none counts.
    assert ai_limits._current(sessions, week + 600, now) == {"5h": [(10, five, now)]}


@pytest.mark.asyncio
@pytest.mark.parametrize("status", [200, 400])
async def test_an_answer_to_the_old_credential_says_nothing_of_limits(
        home, fake_tuiui, monkeypatch, status):
    from .conftest import READY, hello

    applied, bodies = [], []
    monkeypatch.setattr(limits_send, "set_up", lambda h: applied.append("set_up"))
    monkeypatch.setattr(limits_send, "take_away", lambda h: applied.append("take_away"))
    _file(home, _n(1), ("main", "week", 1, time.time() + DAY))
    fake_tuiui.say(hello(), READY)
    held, release = asyncio.Event(), asyncio.Event()

    async def controller(request):
        bodies.append(json.loads(request.content))
        if len(bodies) == 1:
            held.set()
            await release.wait()
            return httpx.Response(status, json={"ok": True, "takes": ["limits"]})
        return httpx.Response(200, json={"ok": True, "takes": []})

    limits = Limits(home)
    refused = []
    monkeypatch.setattr(limits, "refused", lambda: refused.append(1))
    if status == 400:
        limits.accepted({}, ["limits"])  # so the held message carries them
        applied.clear()
    async with httpx.AsyncClient(transport=httpx.MockTransport(controller),
                                 base_url="http://testserver") as http:
        collector = Collector(http, tuiui=str(fake_tuiui.path), limits=limits,
                              min_gap=0.02, heartbeat=0.05, retry_after=0.05)
        task = asyncio.ensure_future(collector.run())
        try:
            await asyncio.wait_for(held.wait(), 10)
            collector.renewed()
            release.set()
            end = time.monotonic() + 10
            while len(bodies) < 2:
                assert time.monotonic() < end
                await asyncio.sleep(0.02)
        finally:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
    assert "limits" not in bodies[1] and not refused
    assert "set_up" not in applied
