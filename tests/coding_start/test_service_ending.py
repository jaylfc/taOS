"""Sessions can change the files of the service. Ending all must still end the others,
and never say "ended" when that is not certain."""
from __future__ import annotations

import json
import os
import stat
import subprocess
import time

import pytest

from tinyagentos.coding_start import runs as runs_mod
from tinyagentos.coding_start.launch import BOOT, started_at
from tinyagentos.coding_start.orders import NotAccepted
from tinyagentos.coding_start.service import end_runs, person_scopes, run_alive

from .test_service import VERSION, ended, order, service_of, start, world  # noqa: F401 - world is a fixture


def again(world, **kw):  # noqa: F811
    return service_of(world._place, world.t / "state", tuiui="/x", launcher=["/x"], **kw)


def note_of(run_id, pid, **kw):
    return json.dumps({"id": run_id, "pid": pid, "start": 1, "boot": BOOT, "scope": "", "at": 1, "tool": "claude-code", "mode": "ask", "device": "d", **kw})


def of_somebody_else():
    for name in os.listdir("/proc"):
        if name.isdigit() and int(name) > 1 and os.stat(f"/proc/{name}").st_uid != os.getuid():
            return int(name)
    pytest.skip("no process of another user here")


@pytest.mark.parametrize("what", ["first", "other", "huge", "me", "zero"])
def test_a_forged_note_does_not_stop_end_all(world, what):  # noqa: F811
    world.do(start())
    forged = "0" * 32  # sorts first
    pid = {"first": lambda: 1, "other": of_somebody_else, "huge": lambda: 2**40, "me": os.getpid, "zero": lambda: 0}[what]()
    path = world.t / "state/runs" / forged
    path.write_text(note_of(forged, pid, start=started_at(pid) if what in ("first", "other", "me") else 1))
    path.chmod(0o600)
    service = again(world)
    [real] = service.runs()
    assert service.do(order("end-all")) == {"result": "unknown", "count": 1}
    assert not run_alive(real)


def test_one_that_cannot_be_ended_holds_up_no_other(monkeypatch):
    procs = [subprocess.Popen(["sleep", "61"]) for _ in range(2)]
    runs = [{"id": f"{n:032x}", "pid": p.pid, "start": started_at(p.pid), "boot": BOOT, "scope": ""} for n, p in enumerate(procs)]
    real = runs_mod.signal.pidfd_send_signal

    def send(fd, sig):
        if f"Pid:\t{procs[0].pid}\n" in open(f"/proc/self/fdinfo/{fd}").read():
            raise PermissionError
        real(fd, sig)

    monkeypatch.setattr(runs_mod.signal, "pidfd_send_signal", send)
    try:
        assert end_runs(runs, grace_s=0.2) == [False, True]
    finally:
        [p.kill() for p in procs]
        [p.wait() for p in procs]


def test_many_that_do_not_listen_are_ended_together():
    procs = [subprocess.Popen(["sh", "-c", "trap '' HUP TERM; echo; while :; do sleep 0.1; done"], stdout=subprocess.PIPE) for _ in range(6)]
    [p.stdout.readline() for p in procs]
    runs = [{"id": f"{n:032x}", "pid": p.pid, "start": started_at(p.pid), "boot": BOOT, "scope": ""} for n, p in enumerate(procs)]
    began = time.monotonic()
    assert end_runs(runs, grace_s=1.0) == [True] * 6
    assert time.monotonic() - began < 3
    [p.wait() for p in procs]


@pytest.mark.parametrize("trouble", ["file", "gone", "closed"])
def test_notes_that_cannot_be_listed_are_not_no_sessions(world, trouble):  # noqa: F811
    o = start()
    world.do(o)
    runs = world.t / "state/runs"
    runs.rename(world.t / "elsewhere")
    if trouble == "file":
        runs.write_text("")
    elif trouble == "closed":
        runs.mkdir(0)
    service = again(world, scopes=lambda: ({}, True))
    if trouble == "gone":
        runs.rmdir()
    assert service.do(order("end", run=o["id"])) == {"result": "unknown"}
    assert service.do(order("end-all")) == {"result": "unknown", "count": 0}
    if trouble != "gone":
        assert service.do(start(issued=int(time.time()) + 1))["result"] == "failed"
    if trouble == "closed":
        runs.chmod(0o700)


def with_scope(world, o):  # noqa: F811
    world.do(o)
    if not world.last_scope(o["id"]):
        pytest.skip("no systemd of the person here")


def test_a_session_without_its_note_is_found_by_its_cgroup(world):  # noqa: F811
    o, other = start(), start()
    with_scope(world, o)
    world.do(other)
    [real] = [r for r in world.runs() if r["id"] == o["id"]]
    (world.t / "state/runs" / o["id"]).unlink()
    (world.t / "state/runs" / other["id"]).write_text("{}")
    service = again(world)
    assert {r["id"] for r in service.runs()} == {o["id"], other["id"]}
    assert service.do(order("end", run=o["id"])) == {"result": "ended"} and not run_alive(real)
    assert service.do(order("end-all")) == {"result": "ended", "count": 1}
    assert service.runs() == []


@pytest.mark.parametrize("known", [True, False])
@pytest.mark.parametrize("closed", ["events", "scope"])  # the slice is not only ours: see test_loop_trouble
def test_a_session_that_closes_its_cgroup_is_not_called_ended(world, monkeypatch, closed, known):  # noqa: F811
    """The cgroup is the person's own, so a session can do that. It says "ended"
    only when it is, and it does get there."""
    if os.getuid() == 0:
        pytest.skip("root reads everything")
    o = start()
    with_scope(world, o)
    [real] = world.runs()
    scope = runs_mod._CGROUPS / real["scope"].lstrip("/")
    what = {"events": scope / "cgroup.events", "scope": scope}[closed]
    service = world
    if not known:
        (world.t / "state/runs" / o["id"]).unlink()
        service = again(world)
    mode = stat.S_IMODE(what.stat().st_mode)
    try:
        what.chmod(0)
        assert [r["id"] for r in service.runs()] == [o["id"]] and not service.nothing_left()
        with monkeypatch.context() as m:
            m.setattr(runs_mod, "_open", lambda _scope: None)
            m.setattr(runs_mod, "_kill", lambda _scope: None)
            m.setattr(runs_mod, "run_alive", lambda _run: False)  # what it started is all that is left
            m.setattr(runs_mod.signal, "pidfd_send_signal", lambda *_: None)
            m.setattr(runs_mod, "wait_for", lambda _s, done: done())
            assert service.do(order("end", run=o["id"]))["result"] == "still-running"
            assert run_alive(real)
        assert service.do(order("end", run=o["id"]))["result"] == "ended" and not run_alive(real)
        assert service.do(order("end-all")) == {"result": "ended", "count": 0}
        assert runs_mod.wait_for(5, lambda: not scope.exists())  # the person's systemd has cleaned up
    finally:
        if what.exists():
            what.chmod(mode)


@pytest.mark.parametrize("path", ["/\0", "/a" * 3000, "/not/there"])
def test_a_note_with_a_cgroup_that_cannot_be(path):
    run = {"id": "a" * 32, "boot": BOOT, "scope": f"{path}/taos-session-{'a' * 32}.scope"}
    assert not runs_mod.left_over(run)


def test_a_note_with_another_cgroup_does_not_help(world):  # noqa: F811
    o = start()
    with_scope(world, o)
    note = world.t / "state/runs" / o["id"]
    note.write_text(json.dumps({**json.loads(note.read_text()), "scope": ""}))
    assert again(world).do(order("end", run=o["id"])) == {"result": "ended"}


def test_a_note_from_another_start_of_the_machine_does_not_help(world):  # noqa: F811
    o = start()
    with_scope(world, o)
    [real] = world.runs()
    note = world.t / "state/runs" / o["id"]
    note.write_text(json.dumps({**json.loads(note.read_text()), "boot": "0" * 36}))
    service = again(world)
    assert [r["id"] for r in service.runs()] == [o["id"]]
    assert service.do(order("end", run=o["id"])) == {"result": "ended"} and not run_alive(real)


def test_the_note_that_comes_after_the_cgroup_counts(world):  # noqa: F811
    """Between the two the service may look at any moment."""
    o = start()
    with_scope(world, o)
    note = world.t / "state/runs" / o["id"]
    text = note.read_text()
    note.unlink()
    service = again(world)
    assert [r["pid"] for r in service.runs()] == [0]
    note.write_text(text)
    note.chmod(0o600)
    [run] = service.runs()
    assert run["pid"] == json.loads(text)["pid"] and run_alive(run)
    service.do(order("end-all"))


def test_what_a_session_left_running_is_not_forgotten(world):  # noqa: F811
    """The tool ends by itself, a program of it goes on, for more than a day."""
    left = world.t / "left"
    tool = world.place_home / ".local/share/claude/versions" / VERSION
    tool.write_text(f"#!/bin/sh\nsetsid sh -c 'echo $$ > {left}; exec sleep 61' &\nexec sleep 1.5\n")
    o = start()
    with_scope(world, o)
    child = int(left.read_text())
    time.sleep(2)
    old = time.time() - 2 * 86400
    os.utime(world.t / "state/runs" / o["id"], (old, old))
    for service in (world, again(world, scopes=lambda: ({}, True))):
        assert [r["id"] for r in service.runs()] == [o["id"]]
        assert (world.t / "state/runs" / o["id"]).exists()
    assert world.do(order("end-all")) == {"result": "ended", "count": 1}
    assert not os.path.exists(f"/proc/{child}") and world.runs() == []


@pytest.mark.parametrize("restarted", [False, True])
def test_a_start_ordered_before_end_all_never_comes_after_it(world, restarted):  # noqa: F811
    now = int(time.time())
    late, new = start(), start()
    late["issued"], new["issued"] = now - 1, now + 1
    end = order("end-all")
    end["issued"] = now
    assert ended(world.do(end), count=0)
    if restarted:
        world = service_of(world._place, world.t / "state", tuiui=world._tuiui, launcher=world._launcher)  # noqa: F811
    with pytest.raises(NotAccepted, match="before"):
        world.do(late)
    with pytest.raises(NotAccepted, match="before"):
        world.do({**late, "id": "e" * 32, "issued": now})
    assert world.do(new)["result"] == "at-computer"
    end_runs(world.runs(), grace_s=0.2)


def test_end_all_counts_even_when_the_book_is_broken(world):  # noqa: F811
    (world.t / "state/book.json").write_text("{")
    late = start()
    world.do(order("end-all"))
    with pytest.raises(NotAccepted, match="before"):
        world.do(late)


def test_only_scopes_of_sessions_are_found():
    for run_id, path in person_scopes()[0].items():
        assert len(run_id) == 32 and path.endswith(f"/taos-session-{run_id}.scope")
