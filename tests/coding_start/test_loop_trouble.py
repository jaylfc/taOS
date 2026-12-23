"""What the program at a place does when something is not as it should be: another
program beside it, answers nobody takes, cgroups that cannot be read, tuiui asleep."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
import time
import tracemalloc

import pytest

from .test_loop import DROPPED, LINE, place  # noqa: F401 (a fixture)
from .test_service import order, scopes_of_this_test, start, world  # noqa: F401 (a fixture)
from tinyagentos.coding_start import loop as loop_mod, runs, service as service_mod
from tinyagentos.coding_start.controller import Line
from tinyagentos.coding_start.runs import end_runs

HOLD = "import fcntl, sys, time; f = open(sys.argv[1], 'a+'); fcntl.flock(f, fcntl.LOCK_EX); print('held', flush=True); time.sleep(60)"


# -- another one holds the lock --------------------------------------------------------


@pytest.fixture
def held(place):  # noqa: F811
    """Any session of the person can do this, and it stays over restarts."""
    place.new()
    other = subprocess.Popen([sys.executable, "-c", HOLD, str(place.state / "running")], stdout=subprocess.PIPE, text=True)
    assert other.stdout.readline() == "held\n"
    yield other
    other.kill()
    other.wait()
    other.stdout.close()


def test_without_the_lock_everything_is_served_after_a_while(place, held, monkeypatch, caplog):  # noqa: F811
    monkeypatch.setattr(loop_mod, "LOCK_S", 1.0)
    o = start()
    place.says = [(200, {"order": json.dumps(o), "signature": "good"})]
    began = time.monotonic()
    threading.Thread(target=place.loop.run, daemon=True).start()
    while not place.answered and time.monotonic() < began + 20:
        time.sleep(0.05)
    assert place.answered[0]["answer"]["result"] == "at-computer" and time.monotonic() - began > 1
    assert len([r for r in caplog.records if "another program" in r.message]) == 1


def test_without_the_lock_nothing_uncertain_is_said(place, held):  # noqa: F811
    """The other program may have the start on its way that we do not know of."""
    o = start()
    assert place.do(o)["result"] == "at-computer"
    assert place.do(order("end", run="a" * 32)) == {"result": "unknown"}
    assert place.do(order("end", run=o["id"]))["result"] == "ended"  # this one we saw end
    assert place.do(order("end-all"))["result"] == "unknown"
    held.kill()
    held.wait()
    assert place.do(order("end", run="a" * 32)) == {"result": "not-ours"}
    assert place.do(order("end-all"))["result"] == "ended"


def test_the_ten_minutes_count_without_the_lock(place, held):  # noqa: F811
    careful, risky = place.both()
    place.says = DROPPED
    place.minutes(0)
    place.minutes(10.1)
    assert place.running() == {careful} and risky


def test_the_very_first_start(place):  # noqa: F811
    """There is no folder yet. What is started then outlives the next restart."""
    place.loop.let_go()
    place.state = place.s.t / "new/state"
    place.new()
    place.loop.turn()
    assert place.loop._is_alone and (place.state / "pair.json").exists()


def test_a_lock_that_cannot_be_opened_stops_nothing(place):  # noqa: F811
    place.new()
    (place.state / "running").unlink(missing_ok=True)
    (place.state / "running").symlink_to("/dev/null")
    assert place.do(order("end", run="a" * 32)) == {"result": "unknown"}


# -- answers and orders ----------------------------------------------------------------


def test_nothing_to_send_is_waited_for(place, monkeypatch):  # noqa: F811
    monkeypatch.setattr(loop_mod, "LOOK_S", 0.3)
    place.loop._to_send.set()  # and what it was set for is gone
    place.loop._answers_step()
    began = time.monotonic()
    place.loop._answers_step()
    assert time.monotonic() - began > 0.25


@pytest.mark.parametrize("got", [{}, {"order": "x"}, {"order": "{}", "signature": "good"}, {"order": json.dumps(start()), "signature": "bad"}])
def test_an_answer_without_a_good_order_is_not_asked_for_again_at_once(place, got):  # noqa: F811
    place.says = [(200, got)]
    assert place.loop.turn() >= 1


def test_an_answer_the_controller_does_not_take_holds_up_no_other(place):  # noqa: F811
    place.give(order("folders", root="home", path=""))
    place.loop.carry_out(place.loop._others, 0)
    place.give(end := order("end", run="a" * 32))
    place.loop.carry_out(place.loop._ends, 0)
    place.answers = [(400, {"error": "too long"})]
    assert place.loop.send_answers() and place.loop._answers == {}
    assert len(place.answered) == 2 and place.answered[-1]["id"] == end["id"]


# -- not everything could be looked at -------------------------------------------------


def test_a_slice_that_cannot_be_read_hides_none_of_the_others(tmp_path, monkeypatch):
    top = tmp_path / f"user.slice/user-{os.getuid()}.slice/user@{os.getuid()}.service"
    for n, name in enumerate(("a.slice", "b.slice", "c.slice")):
        scope = top / name / f"taos-session-{n:032x}.scope"
        scope.mkdir(parents=True)
        (scope / "cgroup.events").write_text("populated 1\n")
    monkeypatch.setattr(runs, "_CGROUPS", tmp_path)
    assert runs.person_scopes() == ({f"{n:032x}": f"/{top.relative_to(tmp_path)}/{c}.slice/taos-session-{n:032x}.scope" for n, c in enumerate("abc")}, True)
    real = runs.Path.iterdir

    def closed(self):
        if self.name == "b.slice":
            raise PermissionError
        return real(self)

    monkeypatch.setattr(runs.Path, "iterdir", closed)
    found, sure = runs.person_scopes()
    assert set(found) == {f"{0:032x}", f"{2:032x}"} and not sure


def test_not_certain_at_a_change_of_owner(place):  # noqa: F811
    place.both()
    note = (place.state / "pair.json").read_text()
    make = place.loop._make

    def unsure(place_id, owner):
        service = make(place_id, owner)
        service._scopes = lambda: (scopes_of_this_test()[0], False)
        return service

    place.loop._make = unsure
    place.line, polls, place.says = Line(LINE.credential, LINE.fingerprint, 6974, "p", "bob"), len(place.asked), []
    place.loop.turn()
    assert place.running() == set() and len(place.asked) == polls + 1  # it goes on
    assert (place.state / "pair.json").read_text() == note  # and a restart ends everything once more
    mine = start(owner="bob")
    assert place.do(mine)["result"] == "at-computer"
    place.loop._service._scopes = scopes_of_this_test
    place.loop.turn()
    assert (place.state / "pair.json").read_text() == note and place.running() == {mine["id"]}  # it may still be one of before
    place.do(order("end", run=mine["id"], owner="bob"))
    place.loop.turn()
    assert json.loads((place.state / "pair.json").read_text()) == {"place": "p", "owner": "bob"}  # now it is certain


def test_refused_and_not_certain_is_looked_at_again_soon(place):  # noqa: F811
    place.both()
    place.loop._service._scopes = lambda: (scopes_of_this_test()[0], False)
    place.says = DROPPED
    place.minutes(0)
    assert place.minutes(10.1) == loop_mod.LONGEST_S
    place.loop._service._scopes = scopes_of_this_test
    assert place.minutes(1) == loop_mod.REFUSED_S


# -- why a session is gone ------------------------------------------------------------


@pytest.mark.parametrize("why", ["services", "machine", None])
@pytest.mark.parametrize("again", [False, True])
def test_a_restart_is_named_as_the_reason(place, monkeypatch, why, again):  # noqa: F811
    """Only for what still ran at the last look, also when this program was restarted."""
    monkeypatch.setattr(loop_mod, "person_services", lambda: 1)
    before, after = start(), start()
    place.do(before)
    place.do(after)
    place.do(order("end", run=before["id"]))
    place.loop.turn()
    end_runs(place.s.runs(), grace_s=0.2)  # as a restart does it: nobody here ordered it
    if why == "services":
        monkeypatch.setattr(loop_mod, "person_services", lambda: 2)
    elif why == "machine":
        monkeypatch.setattr(loop_mod, "BOOT", "another")
    if again:
        place.new()
    place.loop.turn()
    assert place.asked[-1][1].get("ended") == ([{"id": after["id"], "why": why}] if why else None)
    place.loop.turn()
    assert "ended" not in place.asked[-1][1]


@pytest.mark.parametrize("text", ["x", '{"ids": 7}', '{"ids": [7, "../x", null], "boot": 1}', "[]"])
def test_a_note_of_what_ran_that_says_nothing(place, text):  # noqa: F811
    place.new()
    (place.state / "ran.json").write_text(text)
    (place.state / "ran.json").chmod(0o600)
    place.loop.turn()
    assert "ended" not in place.asked[-1][1]


# -- tuiui -----------------------------------------------------------------------------


@pytest.mark.parametrize("wakes", [True, False])
def test_a_tuiui_that_nobody_has_opened_is_woken(world, monkeypatch, wakes):  # noqa: F811
    monkeypatch.setattr(service_mod, "_WAKE_S", 1.5)
    (world.t / "how").write_text("asleep")
    asked = []
    world._wake = lambda tuiui, home: (asked.append((tuiui, home)), wakes and threading.Timer(0.5, (world.t / "awake").touch).start())
    got = world.do(start())
    assert asked == [(world._tuiui, world._place.home)]
    assert (got["result"], len(world.runs())) == (("at-computer", 1) if wakes else ("failed", 0))
    assert not list((world.t / "state/pending").iterdir())


SEAT = {"name": "s", "enabled": False}


@pytest.mark.parametrize("seats, wakes", [("[]", True), (json.dumps([SEAT]), True), (json.dumps([SEAT, {**SEAT, "enabled": True}]), False),
                                          ('[{"name": "s"}]', False), ("x", False), (None, False)])
def test_no_saved_seat_is_opened_by_a_start(world, monkeypatch, seats, wakes):  # noqa: F811
    """They may be sessions without checks, and a careful start asks for no PIN."""
    monkeypatch.setattr(service_mod, "_WAKE_S", 0.5)
    (world.t / "how").write_text("asleep")
    (world.t / "seats").unlink() if seats is None else (world.t / "seats").write_text(seats)
    asked = []
    world._wake = lambda *a: asked.append(a)
    got = world.do(start())
    assert got["result"] == "failed" and bool(asked) == wakes
    assert ("start it on that computer first" in got["error"]) != wakes


def test_only_the_beginning_of_what_tuiui_says_is_kept(world):  # noqa: F811
    (world.t / "how").write_text("flood")
    tracemalloc.start()
    try:
        code, asleep = world._ask_tuiui(start())
        assert (code, asleep) == (1, False) and tracemalloc.get_traced_memory()[1] < 1_000_000
    finally:
        tracemalloc.stop()
