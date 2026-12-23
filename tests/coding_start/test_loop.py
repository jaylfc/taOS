"""The program at a place: what it does with what the controller says, or does not
say. The service, its sessions and their files are real, tuiui is a stand-in."""
from __future__ import annotations

import json
import threading
import time

import pytest

from .test_service import order, scopes_of_this_test, start, world  # noqa: F401 (a fixture)
from tinyagentos.coding_start import loop as loop_mod
from tinyagentos.coding_start.controller import Line, NoAnswer, NotUsable
from tinyagentos.coding_start.loop import ANSWER, Loop
from tinyagentos.coding_start.orders import Limits, NotAccepted
from tinyagentos.coding_start.service import Service

LINE = Line("taosplc_" + "a" * 43, "0" * 64, 6974, "p", "u")
DROPPED = (401, {"error": "place_dropped"})


class Place:
    """A loop whose controller is ``says``: the answers to come, or one for ever."""

    def __init__(self, s, monkeypatch):
        self.s, self.state, self.line, self.at = s, s.t / "state", LINE, 0.0
        self.says, self.answers, self.asked, self.answered = [], [], [], []
        monkeypatch.setattr(loop_mod, "_now", lambda: time.monotonic() + self.at)
        self.new()

    def new(self):
        """The program is started (again)."""
        self.loop = Loop(self.state, service_for=self.service, read_line=self.read, post=self.post)

    def service(self, place_id, owner):
        s = self.s
        return Service(s._place, self.state, Limits(), place_id=place_id, owner=owner, verify=lambda raw, sig: sig == "good",
                       tuiui=s._tuiui, launcher=s._launcher, scopes=scopes_of_this_test, launch_s=3, done_s=5)

    def read(self):
        if isinstance(self.line, Exception):
            raise self.line
        return self.line

    def post(self, line, path, body, timeout):
        if path == ANSWER:
            self.answered.append(body)
            got = self.answers.pop(0) if self.answers else (200, {"ok": True})
        else:
            self.asked.append((line, body))
            got = self.says.pop(0) if isinstance(self.says, list) and self.says else (204, None) if self.says == [] else self.says
        if isinstance(got, Exception):
            raise got
        return got

    def give(self, o):
        self.says = [(200, {"order": json.dumps(o), "signature": "good"})]
        self.loop.turn()

    def do(self, o):
        self.give(o)
        assert self.loop.carry_out(self.loop._ends if o["kind"].startswith("end") else self.loop._others, 0)
        assert self.loop.send_answers()
        return self.answered[-1]["answer"]

    def running(self):
        return {r["id"] for r in self.s.runs()}

    def both(self):
        careful, risky = start(), start(mode="no-checks")
        for o in (careful, risky):
            assert self.do(o)["result"] in ("started", "at-computer")
        return careful["id"], risky["id"]

    def minutes(self, n):
        self.at += n * 60
        self.says = self.says if not isinstance(self.says, list) else []
        return self.loop.turn()


@pytest.fixture
def place(world, monkeypatch):  # noqa: F811
    p = Place(world, monkeypatch)
    yield p
    p.loop.stop.set()


def test_an_order_and_its_answer(place):
    o = start()
    assert place.do(o)["result"] == "at-computer"
    assert place.answered == [{"id": o["id"], "answer": place.answered[0]["answer"]}]
    place.loop.turn()
    assert place.asked[-1][1] == {"running": [o["id"]], "version": loop_mod.VERSION}


# -- an End does not overtake its own start (M6) --------------------------------------


@pytest.mark.parametrize("kind", ["end", "end-all"])
def test_an_end_right_behind_its_start(place, kind):
    o = start()
    place.give(o)  # taken, and it waits for the worker
    first = place.do(order(kind, **({"run": o["id"]} if kind == "end" else {})))
    assert first["result"] == "still-running"  # never "not-ours": that would close it
    assert place.loop.carry_out(place.loop._others, 0)
    assert place.running() == set() and not (place.s.t / "asked").exists()
    assert place.do(order(kind, **({"run": o["id"]} if kind == "end" else {})))["result"] in ("not-ours", "ended")


def test_an_id_is_on_its_way_until_its_start_is_through_on_every_path(place, monkeypatch):
    service = place.service("p", "u")

    def way(o, change=lambda: None):
        taken = service.take(json.dumps(o), "good")
        assert service._on_their_way == {o["id"]}
        change()
        try:
            got = service.carry_out(taken)
        except (NotAccepted, RuntimeError) as exc:
            got = exc
        assert service._on_their_way == set() and service._stopped == set()
        return got

    used = start()
    assert way(used)["result"] == "at-computer"
    assert "twice" in str(way(used))
    assert way(start("code/missing"))["result"] == "failed"
    before = start()
    assert way(before, lambda: service.carry_out(service.take(json.dumps(order("end-all")), "good")))["error"] == "stopped before it started"
    assert "before everything" in str(way(start(issued=before["issued"] - 1)))
    monkeypatch.setattr(service, "_launch", lambda o: (_ for _ in ()).throw(RuntimeError("x")))
    assert isinstance(way(start(issued=int(time.time()) + 2)), RuntimeError)


def test_an_end_does_not_wait_behind_a_slow_start(place):
    running = start()
    place.do(running)
    place.s._starting = None
    (place.s.t / "how").write_text("hang")  # the next one keeps its worker for three seconds
    threading.Thread(target=place.loop.run, daemon=True).start()
    place.says = [(200, {"order": json.dumps(o), "signature": "good"}) for o in (start(), order("end", run=running["id"]))]
    began = time.monotonic()
    while len(place.answered) < 2 and time.monotonic() - began < 10:
        time.sleep(0.05)
    assert time.monotonic() - began < 2.5 and place.answered[1]["answer"]["result"] == "ended"


# -- refused, and everything that is not (M1) -----------------------------------------


@pytest.mark.parametrize("says", [
    (401, {"error": "Authentication required"}), (401, {"error": "invalid_place_credential"}), (401, None),
    (401, {"error": "place_dropped", "x": 1}), (404, {"error": "place_dropped"}), (500, None), (503, {"error": "place_dropped"}),
    (302, None), NoAnswer("x"), NotUsable("no address")])
def test_no_other_answer_ends_anything(place, says):
    both = set(place.both())
    place.says = says
    for _ in range(7):
        assert 0 < place.minutes(10) <= 60
    assert place.running() == both


@pytest.mark.parametrize("why", ["dropped", "missing", "unusable"])
def test_refused_for_ten_minutes(place, why):
    careful, risky = place.both()
    if why == "dropped":
        place.says = DROPPED
    else:
        place.line = FileNotFoundError() if why == "missing" else NotUsable("x")
    place.minutes(0)
    place.minutes(9)
    assert place.running() == {careful, risky}
    place.minutes(1.1)
    assert place.running() == {careful}
    place.line, place.says = LINE, NoAnswer("x")
    place.loop.turn()  # a poll that is not accepted confirms nothing
    place.says = []
    place.loop.turn()
    place.loop.turn()
    ended = [body.get("ended") for _, body in place.asked[-3:]]
    assert ended == [[{"id": risky, "why": "refused"}]] * 2 + [None]


def test_a_file_that_is_being_replaced_is_no_refusal(place):
    """Ten minutes without a usable file, seen again and again, not two bad moments."""
    _careful, risky = place.both()
    good, bad = place.line, NotUsable("half a file")
    place.says = NoAnswer("x")  # so that nothing but the file says how things are
    place.line = bad
    place.minutes(0)
    place.line = good
    place.minutes(5)
    place.line = bad
    place.minutes(6)
    place.minutes(0.1)
    place.minutes(0.1)
    assert risky in place.running()
    place.line = good
    place.minutes(0)
    place.line = bad
    place.minutes(0)
    place.minutes(11)  # it slept: the second look since it was good
    assert risky in place.running()
    place.new()
    place.minutes(0)
    place.minutes(11)  # it slept: only the second look
    assert risky in place.running()
    place.minutes(0.1)
    assert risky not in place.running()


def test_dropped_and_a_missing_file_are_counted_apart(place):
    _careful, risky = place.both()
    good, place.says = place.line, DROPPED
    place.minutes(0)
    place.line = FileNotFoundError()
    for _ in range(4):
        place.minutes(2)
    assert risky in place.running()
    place.line = good
    place.minutes(3)  # eleven minutes since it was dropped, and nothing accepted since
    assert risky not in place.running()


def test_the_ten_minutes_begin_again_after_an_accepted_poll(place):
    both = set(place.both())
    for _ in range(3):
        place.says = DROPPED
        place.minutes(0)
        place.minutes(9)
        place.says = []
        place.loop.turn()
    assert place.running() == both


def test_without_a_file_after_a_restart_the_sessions_are_found(place):
    careful, risky = place.both()
    place.new()
    place.line = FileNotFoundError()
    for minutes in (0, 5, 5.1):
        place.minutes(minutes)
    assert place.running() == {careful}
    place.line = LINE
    place.loop.turn()
    assert place.running() == {careful}  # the same place and owner again
    assert place.asked[-1][1]["ended"] == [{"id": risky, "why": "refused"}]


def test_a_session_without_a_note_counts_as_one_without_checks(place):
    careful = place.both()[0]
    if not place.s.last_scope(careful) and not scopes_of_this_test():
        pytest.skip("no cgroups of the person's own here")
    (place.state / "runs" / careful).unlink()
    place.new()
    place.says = DROPPED
    place.minutes(0)
    place.minutes(10.1)
    assert place.running() == set()


def test_a_new_file_is_taken_up_at_once(place):
    place.says = DROPPED
    place.minutes(0)
    assert place.minutes(10.1) == loop_mod.REFUSED_S
    new = Line("taosplc_" + "b" * 43, "1" * 64, 6975, "p", "u")
    threading.Timer(0.5, lambda: setattr(place, "line", new)).start()
    began = time.monotonic()
    place.loop.rest(3 * loop_mod.LOOK_S)
    assert time.monotonic() - began < 2 * loop_mod.LOOK_S
    place.says = []
    place.loop.turn()
    assert place.asked[-1][0] == new


# -- another place or owner (P2, B1) ----------------------------------------------------


@pytest.mark.parametrize("how", ["owner", "place", "note gone", "note spoiled", "note changed", "while it runs"])
def test_another_one_ends_everything_before_anything_is_asked(place, how):
    both = set(place.both())
    note = place.state / "pair.json"
    if how != "while it runs":
        place.new()
    if how in ("owner", "while it runs"):
        place.line = Line(LINE.credential, LINE.fingerprint, 6974, "p", "bob")
        if how == "while it runs":  # a session has seen it coming
            note.write_text('{"place": "p", "owner": "bob"}')
    elif how == "place":
        place.line = Line(LINE.credential, LINE.fingerprint, 6974, "q", "u")
    elif how == "note gone":
        note.unlink()
    else:
        note.write_text("{" if how == "note spoiled" else '{"place": "p", "owner": "x"}')
    polls = len(place.asked)
    seen = []
    post = place.loop._post
    place.loop._post = lambda *a: (seen.append(place.running()), post(*a))[1]
    place.loop.turn()
    assert seen == [set()] and len(place.asked) == polls + 1
    assert {(e["id"], e["why"]) for e in place.asked[-1][1]["ended"]} == {(i, "other-owner") for i in both}
    assert json.loads(note.read_text()) == {"place": place.line.place, "owner": place.line.owner}


def test_the_same_one_after_a_restart_ends_nothing(place):
    both = set(place.both())
    place.new()
    place.line = Line("taosplc_" + "b" * 43, "1" * 64, 6975, "p", "u")  # renewed meanwhile
    place.loop.turn()
    assert place.running() == both and "ended" not in place.asked[-1][1]


def test_not_asked_while_one_of_another_owner_still_runs(place, monkeypatch):
    place.both()
    polls = len(place.asked)
    place.line = Line(LINE.credential, LINE.fingerprint, 6974, "p", "bob")
    with monkeypatch.context() as m:
        m.setattr("tinyagentos.coding_start.service.end_runs", lambda runs, **kw: [False] * len(runs))
        assert place.loop.turn() == loop_mod.LOOK_S
    assert len(place.asked) == polls and len(place.running()) == 2
    place.loop.turn()
    assert len(place.asked) == polls + 1 and place.running() == set()


def test_not_asked_while_a_start_for_another_owner_is_on_its_way(place):
    place.give(start())  # taken for u, and its worker is slow
    polls = len(place.asked)
    place.line, place.says = Line(LINE.credential, LINE.fingerprint, 6974, "p", "bob"), []
    assert place.loop.turn() == loop_mod.LOOK_S and len(place.asked) == polls
    place.loop.carry_out(place.loop._others, 0)
    place.loop.turn()
    assert len(place.asked) == polls + 1 and place.running() == set()
    assert not (place.s.t / "asked").exists()


def test_an_answer_of_the_one_before_holds_up_no_other(place):
    place.give(order("tools"))
    place.loop._answers["a" * 32] = (place.service("p", "x"), {"result": "ended"})
    place.loop.carry_out(place.loop._others, 0)
    assert place.loop.send_answers() and place.loop._answers == {}
    assert [a["id"] for a in place.answered] != ["a" * 32] and len(place.answered) == 1


def test_a_note_that_cannot_be_written_does_not_stop_the_ends(place):
    o = start()
    (place.state / "pair.json").mkdir()
    place.do(o)
    assert place.do(order("end", run=o["id"]))["result"] == "ended"


def test_an_answer_for_the_owner_before_is_not_sent_to_the_next(place):
    place.give(order("folders", root="home", path=""))
    place.line = Line(LINE.credential, LINE.fingerprint, 6974, "p", "bob")
    place.says = []
    place.loop.turn()
    place.loop.carry_out(place.loop._others, 0)
    place.loop.send_answers()
    assert place.answered == []


# -- answers ------------------------------------------------------------------------------


def test_an_answer_is_repeated_until_it_has_arrived(place):
    place.answers = [NoAnswer("x"), (500, None), (401, None), (200, {"ok": True})]
    place.give(order("tools"))
    place.loop.carry_out(place.loop._others, 0)
    assert [place.loop.send_answers() for _ in range(5)] == [False, False, False, True, True]
    assert len(place.answered) == 4 and len({json.dumps(a) for a in place.answered}) == 1
    place.answers = [(404, None)]
    place.do(order("tools"))
    assert place.loop.send_answers() and len(place.answered) == 5  # no such order there: not again


# -- the program is killed, or runs twice ----------------------------------------------


@pytest.mark.parametrize("kind", ["start", "end"])
def test_killed_before_its_answer(place, kind):
    o = start()
    if kind == "end":
        assert place.do(o)["result"] == "at-computer"
        o = order("end", run=o["id"])
    place.give(o)
    assert place.loop.carry_out(place.loop._ends if kind == "end" else place.loop._others, 0)
    place.new()  # what it had to answer went with it
    ran, answered = place.running(), len(place.answered)
    assert ran == ({o["id"]} if kind == "start" else set())
    place.loop.turn()
    assert set(place.asked[-1][1]["running"]) == ran  # so the controller learns it all the same
    if kind == "start":
        assert "twice" in place.do(o)["error"] and place.running() == ran and len(place.answered) == answered + 1


def test_killed_before_it_began(place):
    place.give(start())
    place.new()
    place.loop.turn()
    assert place.asked[-1][1]["running"] == [] and not (place.s.t / "asked").exists()


def test_a_second_program_does_nothing_while_the_first_runs(place):
    """Only the first knows which starts are on their way: the second would call one
    of them "not-ours", and the controller would take it for ended."""
    first, asked = place.loop, place.asked
    threading.Thread(target=first.run, daemon=True).start()
    until = time.monotonic() + 5
    while not asked and time.monotonic() < until:
        time.sleep(0.02)
    place.new()
    second, by_second = place.loop, []
    second._post = lambda *a: (by_second.append(a), (204, None))[1]
    threading.Thread(target=second.run, daemon=True).start()
    time.sleep(1.0)
    assert asked and by_second == []
    first.stop.set()
    until = time.monotonic() + 10
    while not by_second and time.monotonic() < until:
        time.sleep(0.05)
    assert by_second


def test_an_order_that_is_not_ours_is_refused_and_said(place):
    o = start()
    place.says = [(200, {"order": json.dumps(o), "signature": "bad"})]
    place.loop.turn()
    assert place.loop.send_answers() and place.answered[-1]["answer"]["result"] == "refused"
    assert place.loop._others.empty() and place.running() == set()


def test_only_what_is_ours_is_read_from_the_note_of_ended_ones(place):
    (place.state / "ended.json").write_text(json.dumps({"a" * 32: "refused", "b" * 32: "x", "../x": "refused", "c" * 32: 7}))
    place.new()
    place.loop.turn()
    assert place.asked[-1][1]["ended"] == [{"id": "a" * 32, "why": "refused"}]


def test_a_controller_that_answers_at_once_is_not_asked_in_a_circle(place):
    assert place.loop.turn() >= 1
