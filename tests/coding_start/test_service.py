"""The service of a place carries out accepted orders through tuiui."""
from __future__ import annotations

import json
import os
import sys
import threading
import time

import pytest

from tinyagentos.coding_start.launch import Place
from tinyagentos.coding_start.orders import Limits, NotAccepted
from tinyagentos.coding_start.service import BOOT, Service, end_runs, person_scopes, run_alive

VERSION = "2.1.356"
FAKE_TUIUI = """#!%s -I
import json, os, subprocess, sys, time
how = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'how')).read()
if (a := sys.argv[1:])[:2] == ['seat', 'list']: sys.exit(print(open(os.path.dirname(os.path.abspath(__file__)) + '/seats').read()))
open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'asked'), 'a').write(json.dumps(a) + '\\n')
if how == 'refuse': sys.exit(1)
if how == 'asleep' and not os.path.exists(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'awake')): sys.exit('tuiui: no daemon running (start it with `tuiui`)')
if how == 'flood': sys.exit([sys.stderr.write('x' * 100_000) for _ in range(400)] and 1)
if how == 'hang': time.sleep(60)
cut = a.index('--name') + 2
if how != 'lost':
    p = subprocess.Popen(a[cut:], cwd=a[a.index('--cwd') + 1], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    if how == 'late': sys.exit(1)
print(json.dumps({'app': 7, 'name': a[cut - 1], 'pid': 1}))
"""


def scopes_of_this_test():
    """Never the ones of another test run or of real sessions on this machine."""
    found, sure = person_scopes()
    return {i: path for i, path in found.items() if int(i, 16) // 1000 == os.getpid()}, sure


def service_of(place, state, **kw):
    s = Service(place, state, Limits(), place_id="p", owner="u", verify=lambda raw, sig: sig == "good",
                **{"scopes": scopes_of_this_test, "env": lambda home: {"HOME": home}, **kw})
    s.do = lambda o: s.accept(json.dumps(o), "good")
    return s


@pytest.fixture
def world(tmp_path):
    home = tmp_path / "home"
    (home / "code/app").mkdir(parents=True)
    (home / ".claude.json").write_text(json.dumps({"projects": {}}))
    tool = home / ".local/share/claude/versions" / VERSION
    tool.parent.mkdir(parents=True)
    tool.write_text(f"#!{sys.executable} -I\nimport time\nopen({str(tmp_path / 'ran')!r}, 'w')\ntime.sleep(60)\n")
    tool.chmod(0o755)
    fixed = tmp_path / "place.json"
    fixed.write_text(json.dumps({"home": str(home), "roots": {"home": str(home)}}))
    fixed.chmod(0o644)
    tuiui = tmp_path / "tuiui"
    tuiui.write_text(FAKE_TUIUI % sys.executable)
    tuiui.chmod(0o755)
    _ = (tmp_path / "how").write_text("ok"), (tmp_path / "seats").write_text("[]")
    state = tmp_path / "state"
    launcher = [sys.executable, "-c", "import os, sys; sys.path.insert(0, sys.argv[1]); from pathlib import Path; from tinyagentos.coding_start import launch; "
                "launch.main(sys.argv[4], fixed=Path(sys.argv[2]), pending=Path(sys.argv[3]), owner=os.getuid())", os.getcwd(), str(fixed), str(state / "pending")]
    s = service_of(Place.read(fixed, owner=os.getuid()), state, tuiui=str(tuiui), launcher=launcher, launch_s=3, done_s=5)
    s.t = tmp_path
    yield s
    s._guard, s._starting = threading.Lock(), threading.Lock()
    s._look()
    end_runs(s._all(), grace_s=0.2)


N = iter(range(os.getpid() * 1000, 2**60))  # the name of a cgroup, so not the same in two test runs


def ended(got, **more):
    """Without a cgroup of its own the answer has to say that something may be left."""
    return got.pop("others_may_run", None) in (None, True) and got == {"result": "ended", **more}


def order(kind, **kw):
    return {"purpose": "session-start", "kind": kind, "id": f"{next(N):032x}", "place": "p", "owner": "u", "device": "d1",
            "device_name": "Slate", "issued": int(time.time()), **kw}


def start(path="code/app", mode="ask", trust=False, **kw):
    return order("start", root="home", path=path, tool="claude-code", mode=mode, trust=trust, **{"trusts": "", **kw})


def test_folders_and_a_new_one(world):
    assert world.do(order("folders", root="home", path="")) == {"folders": ["code"], "more": False, "trust": "computer", "trusts": ""}
    got = world.do(order("make-folder", root="home", path="code", name="new"))
    assert got == {"path": "code/new", "trust": "new", "trusts": "code/new"}
    assert world.do(order("make-folder", root="home", path="code", name="new")) == {"error": "exists already"}
    assert world.do(order("folders", root="home", path="..")) == {"error": "not a folder a device can choose"}


def test_tools(world):
    got = world.do(order("tools"))["tools"]
    assert got[0]["id"] == "claude-code" and got[0]["version"] == VERSION and [m["id"] for m in got[0]["modes"]] == ["plan", "ask", "edits", "auto", "no-checks"]
    assert [m["risky"] for m in got[0]["modes"]] == [False] * 4 + [True]
    assert len(got) == 14 and all(t["version"] == "" and t["modes"] == [] for t in got[1:])


def test_starts_once(world):
    o = start()
    got = world.do(o)
    assert got.pop("pid") == world.runs()[0]["pid"]  # by this number the live list knows it
    assert got == {"result": "at-computer", "run": o["id"]}  # nobody said yes to the folder
    with pytest.raises(NotAccepted, match="twice"):
        world.do(o)
    asked = json.loads((world.t / "asked").read_text())
    assert asked[:2] == ["launch", "--json"] and "--place" not in asked and asked[asked.index("--name") + 1] == f"claude-code-{o['id'][-6:]}"
    assert not any("code/app" in a for a in asked)  # the folder is no argument


def test_a_new_folder_starts_straight_away(world):
    world.do(order("make-folder", root="home", path="code", name="new"))
    assert world.do(start("code/new"))["result"] == "started"


def test_a_yes(world):
    assert world.do(start(trust=True, trusts="code/app"))["result"] == "started"
    assert world.do(start())["result"] == "started"  # known from now on


def test_without_checks_is_confirmed_by_the_pin_and_changes_no_settings(world):
    world.do(start(trust=True, trusts="code/app"))
    assert world.do(start(mode="no-checks"))["result"] == "started"
    assert not (world.place_home / ".claude").exists()


def test_a_refusal_leaves_nothing_that_could_start_later(world):
    (world.t / "how").write_text("refuse")
    assert world.do(start()) == {"result": "failed", "error": "tuiui did not start it"}
    assert not list((world.t / "state/pending").iterdir())


def test_no_answer_but_nothing_taken_is_a_failure(world):
    (world.t / "how").write_text("hang")
    assert world.do(start())["result"] == "failed"


@pytest.mark.parametrize("head_start", [0, 1.0])
def test_a_no_from_tuiui_while_the_program_comes_up(world, head_start):
    """tuiui can say no and start it all the same. Whoever is first wins, and the answer is true either way."""
    how = world.t / "how"
    how.write_text("late")
    if head_start:
        fake = world.t / "tuiui"
        fake.write_text(fake.read_text().replace("sys.exit(1)\nprint", f"(time.sleep({head_start}), sys.exit(1))\nprint"))
    got = world.do(start())["result"]
    time.sleep(0.6)
    assert (got, len(world.runs())) == (("at-computer", 1) if head_start else ("failed", 0))


def slow(world, before="", after=""):
    """A start program that is slow after taking the order, or just before it becomes the tool."""
    code = world._launcher[2]
    world._launcher[2] = code.replace("launch.main(", f"""
import time
real_enter, real_write = launch._enter, launch.write_once
launch._enter = lambda *a: ({before or 'None'}, real_enter(*a))[1]
launch.write_once = lambda *a: (real_write(*a), {after or 'None'})[0]
launch.main(""")
    world._done_s = 0.3


def test_a_late_start_can_still_be_ended(world):
    slow(world, before="time.sleep(1.5)")
    o = start()
    assert world.do(o) == {"result": "unknown", "run": o["id"]}
    time.sleep(2)
    assert [r["id"] for r in world.runs()] == [o["id"]]
    assert ended(world.do(order("end", run=o["id"])))
    assert world.runs() == []


@pytest.mark.parametrize("kind", ["end", "end-all"])
def test_ending_a_start_that_is_still_on_its_way(world, kind):
    slow(world, before="time.sleep(1.5)")
    o = start()
    world.do(o)
    assert world.do(order(kind, **({"run": o["id"]} if kind == "end" else {})))["result"] == "ended"
    time.sleep(2)
    assert world.runs() == [] and not (world.t / "ran").exists()


def test_ending_all_ends_a_late_one_too(world):
    slow(world, before="time.sleep(1.5)")
    world.do(start())
    time.sleep(2)
    assert ended(world.do(order("end-all")), count=1)
    assert world.runs() == []


def test_starts_on_their_way_count_towards_five(world):
    slow(world, before="time.sleep(8)")
    for _ in range(5):
        assert world.do(start())["result"] == "unknown"
    assert world.do(start())["error"].startswith("five sessions")
    world.do(order("end-all"))


def test_said_yes_but_never_came(world):
    (world.t / "how").write_text("lost")
    assert world.do(start())["result"] == "failed"  # taken back before anybody used it


def test_the_program_said_no(world):
    assert world.do(start("code/missing")) == {"result": "failed", "error": "no such folder"}
    (world.place_home / ".local/share/claude/versions" / VERSION).unlink()
    assert world.do(start()) == {"result": "failed", "error": "no tested version is installed"}
    assert not list((world.t / "state/pending").iterdir())


def test_five_at_once(world):
    for _ in range(5):
        assert world.do(start())["result"] == "at-computer"
    assert world.do(start()) == {"result": "failed", "error": "five sessions started from devices are running"}


def test_end_one(world):
    first, second = start(), start()
    world.do(first), world.do(second)
    assert ended(world.do(order("end", run=first["id"])))
    assert [r["id"] for r in world.runs()] == [second["id"]]
    assert ended(world.do(order("end", run=first["id"])))  # said again: still true
    assert world.do(order("end", run="f" * 32)) == {"result": "not-ours"}


@pytest.mark.parametrize("trouble", ["broken", "held", "gone"])
def test_ending_needs_no_book(world, trouble, monkeypatch):
    """A session runs as the same user: it must not be able to switch off its own stop button."""
    import fcntl
    from tinyagentos.coding_start import orders
    monkeypatch.setattr(orders, "LOCK_WAIT_S", 0.2)
    first, second = start(), start()
    world.do(first), world.do(second)
    book = world.t / "state/book.json"
    held = open(f"{book}.lock", "w")
    if trouble == "broken":
        book.write_text("{")
    if trouble == "held":
        fcntl.flock(held, fcntl.LOCK_EX)
    if trouble == "gone":
        book.unlink()
        book.mkdir()
    end = order("end", run=first["id"])
    assert ended(world.do(end)) and ended(world.do(end))
    assert ended(world.do(order("end-all")), count=1)
    with pytest.raises(NotAccepted):
        world.do(start())
    held.close()


def test_a_tool_that_ends_at_once_has_not_started(world):
    tool = world.place_home / ".local/share/claude/versions" / VERSION
    tool.write_text("#!/bin/sh\nexit 3\n")
    assert world.do(start()) == {"result": "failed", "error": "the tool ended at once"}
    assert world.runs() == []


def test_a_tool_that_becomes_another_program_runs(world):
    tool = world.place_home / ".local/share/claude/versions" / VERSION
    tool.write_text("#!/bin/sh\nexec sleep 60\n")
    assert world.do(start())["result"] == "at-computer"
    assert len(world.runs()) == 1


def test_running_but_not_seen_to_become_the_tool_is_not_called_a_failure(world, monkeypatch):
    from tinyagentos.coding_start import service
    monkeypatch.setattr(service, "became", lambda run: False)
    monkeypatch.setattr(service, "_BECOME_S", 0.2)
    assert world.do(start())["result"] == "unknown"
    assert len(world.runs()) == 1  # and it can still be ended


def test_without_checks_and_never_used_it_ends(world, monkeypatch):
    from tinyagentos.coding_start import service
    risky, careful = start(mode="no-checks"), start()
    world.do(risky), world.do(careful)
    began = time.time()
    typed = {"at": began + 5, "out": began + 20}  # the tool's own questions to the terminal at the start
    monkeypatch.setattr(service, "terminal_times", lambda run: typed["at"] and (typed["at"], typed["out"]))
    assert world.end_unused(now=began + 1700) == []
    typed["at"] = began + 1000
    assert world.end_unused(now=began + 5000) == []  # somebody uses it: never ended
    typed["at"] = None
    assert world.end_unused(now=began + 5000) == []  # cannot tell
    typed.update(at=began + 5, out=began + 1500)  # given a task in the first minute, it still works
    assert world.end_unused(now=began + 1900) == []
    typed["out"] = began + 1200
    assert world.end_unused(now=began + 1900) == [risky["id"]]
    assert [r["id"] for r in world.runs()] == [careful["id"]]


def test_the_last_input_is_read_from_the_terminal():
    import pty
    from tinyagentos.coding_start.launch import started_at
    from tinyagentos.coding_start.service import terminal_times
    pid, fd = pty.fork()
    if pid == 0:
        os.execv("/bin/cat", ["cat"])
    try:
        time.sleep(0.2)
        run = {"id": "a", "pid": pid, "start": started_at(pid), "boot": BOOT}
        os.utime(f"/proc/{pid}/fd/0", (1000, 2000))
        assert terminal_times(run) == (1000, 2000)
        os.write(fd, b"x\n")
        time.sleep(0.3)
        assert all(time.time() - at < 20 for at in terminal_times(run))
        assert terminal_times({**run, "start": 1}) is None
    finally:
        os.kill(pid, 9)
        os.waitpid(pid, 0)
        os.close(fd)


def test_end_all_also_takes_back_what_waits(world):
    world.do(start()), world.do(start())
    (world.t / "state/pending" / ("e" * 32)).write_text("{}")
    assert ended(world.do(order("end-all")), count=2)
    assert world.runs() == [] and not list((world.t / "state/pending").iterdir())


def test_a_program_that_does_not_listen_is_ended_too(world):
    tool = world.place_home / ".local/share/claude/versions" / VERSION
    tool.write_text(f"#!{sys.executable} -I\nimport signal, time\nsignal.signal(15, 1); signal.signal(1, 1)\ntime.sleep(60)\n")
    o = start()
    world.do(o)
    time.sleep(0.3)
    assert ended(world.do(order("end", run=o["id"])))
    assert world.runs() == []


def test_never_ends_a_program_that_has_the_number_now(world):
    me = {"id": "a", "pid": os.getpid(), "start": 1, "boot": BOOT}
    assert not run_alive(me) and end_runs([me], grace_s=0.1) == [True]  # the old one is gone, and we still live


def test_a_later_service_knows_them_still(world):
    o = start()
    world.do(o)
    again = service_of(world._place, world.t / "state", tuiui="/x", launcher=["/x"])
    assert [r["id"] for r in again.runs()] == [o["id"]] and again.runs()[0]["device"] == "d1"
    assert ended(again.do(order("end", run=o["id"])))


def test_only_signed_orders_for_this_place(world):
    o = start()
    for body, sig in ((o, "bad"), ({**o, "place": "q"}, "good"), ({**o, "owner": "v"}, "good"), ({**o, "extra": 1}, "good")):
        with pytest.raises(NotAccepted):
            world.accept(json.dumps(body), sig)
    with pytest.raises(NotAccepted):
        world.accept(json.dumps({**order("end-all"), "place": "q"}), "good")
    assert not (world.t / "asked").exists()


def nested():
    return "[" * 100_000


@pytest.mark.parametrize("damage", ["gone", "nested", "empty", "fifo", "folder", "link"])
def test_a_damaged_note_does_not_hide_a_session(world, damage):
    first, second = start(), start()
    world.do(first), world.do(second)
    note = world.t / "state/runs" / first["id"]
    note.unlink()
    {"gone": lambda: None, "nested": lambda: note.write_text(nested()), "empty": lambda: note.write_text("{}"), "fifo": lambda: os.mkfifo(note),
     "folder": note.mkdir, "link": lambda: note.symlink_to("/dev/zero")}[damage]()
    assert {r["id"] for r in world.runs()} == {first["id"], second["id"]}
    assert ended(world.do(order("end-all")), count=2)
    assert world.runs() == []


def test_a_note_nobody_can_read_is_never_called_ended(world):
    """After a restart only the notes are left."""
    o = start()
    world.do(o)
    (world.t / "state/runs" / o["id"]).write_text("{}")
    again = service_of(world._place, world.t / "state", tuiui="/x", launcher=["/x"], scopes=lambda: ({}, True))
    assert again.do(order("end", run=o["id"])) == {"result": "unknown"}
    assert again.do(order("end-all")) == {"result": "unknown", "count": 0}


def test_rubbish_between_the_waiting_orders_stops_nothing(world):
    world.do(start())
    (world.t / "state/pending/x").mkdir()
    (world.t / "state/pending" / ("d" * 32)).mkdir()
    assert world.do(order("end-all")) == {"result": "unknown", "count": 1}  # one that looks like an order could not be taken back
    assert world.runs() == []


@pytest.mark.parametrize("damage", ["nested", "fifo"])
def test_a_book_that_would_hang_or_overflow(world, damage):
    o = start()
    world.do(o)
    book = world.t / "state/book.json"
    book.unlink()
    book.write_text(nested()) if damage == "nested" else os.mkfifo(book)
    assert ended(world.do(order("end", run=o["id"])))
    with pytest.raises(NotAccepted, match="book"):
        world.do(start())


def test_a_service_that_was_restarted_during_a_start(world):
    slow(world, before="time.sleep(1.5)")
    o = start()
    world.do(o)
    again = service_of(world._place, world.t / "state", tuiui="/x", launcher=["/x"])
    time.sleep(2)
    assert [r["id"] for r in again.runs()] == [o["id"]]
    assert ended(again.do(order("end", run=o["id"])))


def test_a_note_from_before_a_restart_of_the_machine(world):
    o = start()
    world.do(o)
    note = world.t / "state/runs" / o["id"]
    note.write_text(json.dumps({**json.loads(note.read_text()), "boot": "another"}))
    again = service_of(world._place, world.t / "state", tuiui="/x", launcher=["/x"], scopes=lambda: ({}, True))  # no cgroup outlives a restart
    assert again.runs() == [] and ended(again.do(order("end", run=o["id"])))
    assert len(world.runs()) == 1  # not touched: it is a number from another time


def test_old_notes_go_away(world):
    first, second, rubbish = start(), start(), world.t / "state/runs" / ("c" * 32)
    world.do(first), world.do(second)
    world.do(order("end", run=first["id"]))
    rubbish.write_text("{}")
    long_ago = time.time() - 2 * 86400
    for note in (world.t / "state/runs").iterdir():
        os.utime(note, (long_ago, long_ago))
    os.utime(rubbish, (1000, 1000))  # from before the machine started
    again = service_of(world._place, world.t / "state", tuiui="/x", launcher=["/x"])
    assert [r["id"] for r in again.runs()] == [second["id"]]
    assert [n.name for n in (world.t / "state/runs").iterdir()] == [second["id"]]


def in_background(*calls):
    out = [None] * len(calls)
    threads = [threading.Thread(target=lambda n=n, c=c: out.__setitem__(n, c())) for n, c in enumerate(calls)]
    for t in threads:
        t.start()
    return threads, out


def test_starts_run_one_after_the_other(world):
    threads, out = in_background(*[lambda o=start(): world.do(o) for _ in range(7)])
    [t.join() for t in threads]
    assert sorted(o["result"] for o in out) == ["at-computer"] * 5 + ["failed"] * 2
    assert len(world.runs()) == 5


def test_ending_all_does_not_wait_and_nothing_comes_after_it(world):
    slow(world, before="time.sleep(1.5)")
    world._done_s = 6
    world.do(start())
    threads, out = in_background(*[lambda o=start(): world.do(o) for _ in range(3)])
    time.sleep(0.7)  # one is on its way, two stand in the queue
    began = time.monotonic()
    first = world.do(order("end-all"))
    assert time.monotonic() - began < 1.2
    assert first["result"] in ("ended", "still-running")
    [t.join() for t in threads]
    assert {o["result"] for o in out} <= {"failed", "ended"}
    assert world.runs() == [] and ended(world.do(order("end-all")), count=0)
    world._launcher[2] = world._launcher[2].replace("time.sleep(1.5)", "None")
    assert world.do(start(issued=int(time.time()) + 1))["result"] == "at-computer"  # a new order is a new wish


def test_a_start_that_stood_in_the_queue_too_long(world, monkeypatch):
    world._starting.acquire()
    o = start()
    threads, out = in_background(lambda: world.do(o))
    time.sleep(0.3)
    from tinyagentos.coding_start import service
    monkeypatch.setattr(service, "MAX_AGE_S", -1)
    world._starting.release()
    [t.join() for t in threads]
    assert out[0] == {"result": "failed", "error": "it waited too long behind other starts"}


def test_programs_the_session_started_are_ended_too(world):
    tool = world.place_home / ".local/share/claude/versions" / VERSION
    left = world.t / "left"
    tool.write_text(f"#!/bin/sh\nsetsid sh -c 'echo $$ > {left}; exec sleep 61' &\nexec sleep 60\n")
    o = start()
    world.do(o)
    time.sleep(0.3)
    child = int(left.read_text())
    got = world.do(order("end", run=o["id"]))
    alive = os.path.exists(f"/proc/{child}") and "sleep" in open(f"/proc/{child}/cmdline").read()
    if world.last_scope(o["id"]):
        assert got == {"result": "ended"} and not alive
    else:  # no systemd of the person here: then the answer says so
        assert got == {"result": "ended", "others_may_run": True}
        os.kill(child, 9)
