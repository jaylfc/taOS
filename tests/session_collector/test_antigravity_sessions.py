"""Antigravity sessions on devices: the conversation found by its lock, the
state, what it does now, which model answered, a page of messages, and what
never leaves the machine unasked. Everything here is made up."""
from __future__ import annotations

import asyncio
import fcntl
import json
import os
import time
from datetime import UTC, datetime, timedelta

import pytest

from tinyagentos.session_collector.activity import Activities
from tinyagentos.session_collector.answers import Answers

from .conftest import READY, app_line
from .test_session_text import desk  # noqa: F401

HOME = "/home/someone"  # only in names; the files live under tmp_path
A = "aaaaaaaa-1111-2222-3333-444444444444"
B = "bbbbbbbb-1111-2222-3333-444444444444"
PID = 4101
WORDS = "quokkaphrase"  # stands for the words of the talk
MODEL = "gemini-3-pro-made-up"

def stamp(ago=0.0):
    return (datetime.now(UTC) - timedelta(seconds=ago)).isoformat(timespec="seconds").replace("+00:00", "Z")

def user(text=f"{WORDS} please", ago=5.0):
    return {"step_index": 0, "source": "USER_EXPLICIT", "type": "USER_INPUT", "status": "DONE",
            "created_at": stamp(ago), "content": f"<USER_REQUEST>{text}</USER_REQUEST>"}

def planner(text=f"{WORDS} done", ago=5.0, calls=None, model=MODEL, **more):
    line = {"step_index": 1, "source": "MODEL", "type": "PLANNER_RESPONSE", "status": "DONE",
            "created_at": stamp(ago), "content": text, "thinking": f"{WORDS} thinking", "model": model}
    if calls is not None:
        line["tool_calls"] = calls
    line.update(more)
    return line

def result(step=2, ago=4.0):
    return {"step_index": step, "source": "TOOL", "type": "GENERIC", "status": "DONE",
            "created_at": stamp(ago), "content": f"{WORDS} output"}

def transcript(home, cid):
    path = home / ".gemini" / "antigravity-cli" / "brain" / cid / ".system_generated" / "logs" / "transcript.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    return path

def write(path, *lines, tail=""):
    path.write_text("".join(json.dumps(line) + "\n" for line in lines) + tail)
    return path

def presence(home, cid):
    folder = home / ".gemini" / "antigravity-cli" / "presence"
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{cid}.lock"
    if not path.exists():
        path.write_text("")
    return path

def lock_line(path, pid, waiting=False, kind="WRITE"):
    info = os.stat(path)
    where = f"{os.major(info.st_dev):02x}:{os.minor(info.st_dev):02x}:{info.st_ino}"
    arrow = "-> " if waiting else ""
    return f"7: {arrow}FLOCK  ADVISORY  {kind} {pid} {where} 0 EOF\n"

def agy_line(app_id=2, **over):
    row = {"tool": "antigravity", "claude": None, "state": "unknown", "state_since": 0,
           "tool_pid": PID, "pid": 4100}
    row.update(over)
    return app_line(app_id, **row)

class Machine:
    """A home folder with presence locks, transcripts and a made-up /proc/locks."""

    def __init__(self, desk, monkeypatch):  # noqa: F811
        from tinyagentos.session_collector import antigravity_session

        self.desk, self.home = desk, desk.home
        self.locks = desk.home.parent / "locks"
        self.held: dict[str, int] = {}  # conversation -> pid that holds its lock
        self.waiting: list[tuple[str, int]] = []
        monkeypatch.setattr(antigravity_session, "LOCKS", str(self.locks))
        self.locks.write_text("")

    def hold(self, cid, pid=PID):
        presence(self.home, cid)
        self.held[cid] = pid
        self.save()

    def release(self, cid):
        self.held.pop(cid, None)
        self.save()

    def save(self, extra=""):
        text = "1: FLOCK  ADVISORY  WRITE 1311685 fe:20:91449 0 EOF\n"
        text += "".join(lock_line(presence(self.home, cid), pid) for cid, pid in self.held.items())
        text += "".join(lock_line(presence(self.home, cid), pid, waiting=True) for cid, pid in self.waiting)
        self.locks.write_text(text + extra)

    def talk(self, cid, *lines, tail=""):
        return write(transcript(self.home, cid), *lines, tail=tail)

async def until(what, seconds=8.0):
    for _ in range(int(seconds / 0.02)):
        if (got := await what()):
            return got
        await asyncio.sleep(0.02)
    raise AssertionError("it did not come")

async def rows_of(desk, device):  # noqa: F811
    return {r["tool"] + str(r.get("tool_pid", "")): r for r in (await desk.get(device, "")).json()["sessions"]}

def start(desk, monkeypatch, *, activity=True):  # noqa: F811
    monkeypatch.setattr("tinyagentos.session_collector.activity.EVERY", 0.05)
    monkeypatch.setattr("tinyagentos.session_collector.answers.EVERY", 0.05)
    collector = desk.start(text=True)
    answers = Answers(collector, home=str(desk.home))
    if activity:
        desk.tasks.append(asyncio.ensure_future(Activities(collector, home=str(desk.home)).run()))
        desk.tasks.append(asyncio.ensure_future(answers.run()))
    return collector, answers


def test_the_id_is_the_lock_the_process_holds(tmp_path):
    from tinyagentos.session_collector import antigravity_session as ags

    home = tmp_path / "someone"
    held = presence(home, A)
    presence(home, B)
    locks = tmp_path / "locks"
    locks.write_text("1: POSIX  ADVISORY  READ 99 fe:10:1 0 0\n" + lock_line(held, PID)
                     + lock_line(presence(home, B), 5555))
    assert ags.conversation_id(PID, str(home), str(locks)) == A
    assert ags.conversation_id(5555, str(home), str(locks)) == B

def test_two_locks_of_one_process_give_no_id(tmp_path):
    from tinyagentos.session_collector import antigravity_session as ags

    home = tmp_path / "someone"
    locks = tmp_path / "locks"
    locks.write_text(lock_line(presence(home, A), PID) + lock_line(presence(home, B), PID))
    assert ags.conversation_id(PID, str(home), str(locks)) is None

def test_no_lock_gives_no_id(tmp_path):
    from tinyagentos.session_collector import antigravity_session as ags

    home = tmp_path / "someone"
    locks = tmp_path / "locks"
    locks.write_text(lock_line(presence(home, A), 5555))
    assert ags.conversation_id(PID, str(home), str(locks)) is None
    assert ags.conversation_id(PID, str(home / "missing"), str(locks)) is None
    assert ags.conversation_id(PID, str(home), str(tmp_path / "no-locks")) is None
    assert ags.conversation_id(None, str(home), str(locks)) is None

def test_a_waiting_lock_is_not_a_held_one(tmp_path):
    from tinyagentos.session_collector import antigravity_session as ags

    home = tmp_path / "someone"
    locks = tmp_path / "locks"
    locks.write_text(lock_line(presence(home, A), PID) + lock_line(presence(home, B), PID, waiting=True))
    assert ags.conversation_id(PID, str(home), str(locks)) == A
    locks.write_text(lock_line(presence(home, B), PID, waiting=True))
    assert ags.conversation_id(PID, str(home), str(locks)) is None

def test_the_device_numbers_are_hexadecimal(tmp_path):
    from tinyagentos.session_collector import antigravity_session as ags

    home = tmp_path / "someone"
    path = presence(home, A)
    info = os.stat(path)
    locks = tmp_path / "locks"
    # The same numbers read as decimal would be another device.
    wrong = f"{os.major(info.st_dev)}:{os.minor(info.st_dev)}:{info.st_ino}"
    locks.write_text(f"7: FLOCK  ADVISORY  WRITE {PID} {wrong} 0 EOF\n")
    decimal_is_hex = f"{os.major(info.st_dev):x}" == str(os.major(info.st_dev)) \
        and f"{os.minor(info.st_dev):x}" == str(os.minor(info.st_dev))
    if not decimal_is_hex:
        assert ags.conversation_id(PID, str(home), str(locks)) is None
    locks.write_text(lock_line(path, PID))
    assert ags.conversation_id(PID, str(home), str(locks)) == A

def test_a_lock_file_gone_between_listing_and_stat(tmp_path, monkeypatch):
    from tinyagentos.session_collector import antigravity_session as ags

    home = tmp_path / "someone"
    locks = tmp_path / "locks"
    locks.write_text(lock_line(presence(home, A), PID))
    real = os.stat

    def gone(path, *args, **kwargs):
        if str(path).endswith(f"{A}.lock"):
            raise FileNotFoundError(str(path))
        return real(path, *args, **kwargs)

    monkeypatch.setattr(ags.os, "stat", gone)
    assert ags.conversation_id(PID, str(home), str(locks)) is None

def test_a_home_that_cannot_be_read_gives_no_id(tmp_path):
    from tinyagentos.session_collector import antigravity_session as ags

    home = tmp_path / "someone"
    locks = tmp_path / "locks"
    locks.write_text(lock_line(presence(home, A), PID))
    folder = home / ".gemini" / "antigravity-cli" / "presence"
    folder.chmod(0)
    try:
        assert ags.conversation_id(PID, str(home), str(locks)) is None
    finally:
        folder.chmod(0o700)

def test_a_lock_really_held_is_found(tmp_path):
    """Against the real /proc/locks, with a lock this test holds itself."""
    from tinyagentos.session_collector import antigravity_session as ags

    home = tmp_path / "someone"
    with presence(home, A).open("w") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        assert ags.conversation_id(os.getpid(), str(home)) == A
    assert ags.conversation_id(os.getpid(), str(home)) is None

def test_the_conversation_is_looked_up_again_every_time(tmp_path):
    from tinyagentos.session_collector import antigravity_session as ags

    home = tmp_path / "someone"
    locks = tmp_path / "locks"
    locks.write_text(lock_line(presence(home, A), PID))
    assert ags.conversation_id(PID, str(home), str(locks)) == A
    locks.write_text(lock_line(presence(home, B), PID))  # /new or /resume
    assert ags.conversation_id(PID, str(home), str(locks)) == B

def other_device_line(path, pid):
    """A held lock of this inode, with a device that is not the one stat() gives (as on btrfs)."""
    info = os.stat(path)
    return f"7: FLOCK  ADVISORY  WRITE {pid} {os.major(info.st_dev) + 1:02x}:{os.minor(info.st_dev):02x}:{info.st_ino} 0 EOF\n"

def fake_proc(tmp_path, pid, *opened):
    fds = tmp_path / "proc" / str(pid) / "fd"
    fds.mkdir(parents=True)
    for n, path in enumerate(opened):
        (fds / str(3 + n)).symlink_to(path)
    return tmp_path / "proc"

def test_another_device_counts_when_the_process_has_the_file_open(tmp_path):
    from tinyagentos.session_collector import antigravity_session as ags

    home = tmp_path / "someone"
    path = presence(home, A)
    presence(home, B)
    locks = tmp_path / "locks"
    locks.write_text(other_device_line(path, PID))
    proc = fake_proc(tmp_path, PID, path)
    assert ags.conversation_id(PID, str(home), str(locks), str(proc)) == A

def test_another_device_without_the_file_open_gives_no_id(tmp_path):
    from tinyagentos.session_collector import antigravity_session as ags

    home = tmp_path / "someone"
    path = presence(home, A)
    other = presence(home, B)
    locks = tmp_path / "locks"
    locks.write_text(other_device_line(path, PID))
    proc = fake_proc(tmp_path, PID, other)  # open, but another file
    assert ags.conversation_id(PID, str(home), str(locks), str(proc)) is None
    assert ags.conversation_id(PID, str(home), str(locks), str(tmp_path / "no-proc")) is None
    (proc / str(PID) / "fd" / "9").symlink_to(tmp_path / "vanished")  # gone meanwhile
    assert ags.conversation_id(PID, str(home), str(locks), str(proc)) is None

def test_two_files_with_another_device_give_no_id(tmp_path):
    from tinyagentos.session_collector import antigravity_session as ags

    home = tmp_path / "someone"
    a, b = presence(home, A), presence(home, B)
    locks = tmp_path / "locks"
    locks.write_text(other_device_line(a, PID) + other_device_line(b, PID))
    proc = fake_proc(tmp_path, PID, a, b)
    assert ags.conversation_id(PID, str(home), str(locks), str(proc)) is None
    # One exact match and one by the open file are two as well.
    locks.write_text(lock_line(a, PID) + other_device_line(b, PID))
    assert ags.conversation_id(PID, str(home), str(locks), str(proc)) is None

def test_a_waiting_lock_with_another_device_is_not_held(tmp_path):
    from tinyagentos.session_collector import antigravity_session as ags

    home = tmp_path / "someone"
    path = presence(home, A)
    locks = tmp_path / "locks"
    locks.write_text(other_device_line(path, PID).replace("7: ", "7: -> ", 1))
    proc = fake_proc(tmp_path, PID, path)
    assert ags.conversation_id(PID, str(home), str(locks), str(proc)) is None


def state(path, now=None):
    from tinyagentos.session_collector import antigravity_session as ags

    return ags.state_of(str(path), now=now)

def test_an_answer_without_tool_calls_is_idle(tmp_path):
    at = stamp(10)
    got = state(write(tmp_path / "t.jsonl", user(), planner(created_at=at)))
    assert got == ("idle", at)

def test_every_other_last_line_is_working(tmp_path):
    at = stamp(10)
    call = [{"name": "run_command", "args": {"CommandLine": f"echo {WORDS}"}}]
    for lines in ([user(ago=10)], [planner(calls=call)], [user(), planner(calls=call), result()]):
        lines[-1] = {**lines[-1], "created_at": at}
        assert state(write(tmp_path / "t.jsonl", *lines)) == ("working", at)

def test_an_old_last_line_is_unknown(tmp_path):
    at = stamp(31 * 60)
    assert state(write(tmp_path / "t.jsonl", user(), planner(created_at=at))) == ("unknown", at)
    assert state(write(tmp_path / "t.jsonl", user(ago=29 * 60)))[0] == "working"

def test_a_half_written_last_line_is_not_read(tmp_path):
    at = stamp(10)
    half = json.dumps(planner(calls=[{"name": "read_file", "args": {}}]))[:30]
    got = state(write(tmp_path / "t.jsonl", user(), planner(created_at=at), tail=half))
    assert got == ("idle", at)

def test_an_empty_or_missing_transcript_is_unknown(tmp_path):
    assert state(write(tmp_path / "t.jsonl")) == ("unknown", None)
    assert state(tmp_path / "missing.jsonl") == ("unknown", None)
    assert state(write(tmp_path / "h.jsonl", tail='{"type": "PLANNER_RESPONSE"')) == ("unknown", None)

def aged(path, ago):
    when = time.time() - ago
    os.utime(path, (when, when))
    return path

def test_a_last_line_without_a_time_takes_the_age_of_the_file(tmp_path):
    asked, answered = ({k: v for k, v in line.items() if k != "created_at"} for line in (user(), planner()))
    early = "1969-12-31T23:59:59Z"  # the controller would refuse the whole list for it
    for lines, tail, word in (
        ([user(), answered], "", "idle"),
        ([user(), {**answered, "created_at": early}], "", "idle"),
        ([asked], "", "working"),
        ([], "{not json\n", "working"),
        ([asked], "[1, 2]\n", "working"),
    ):
        fresh = aged(write(tmp_path / "t.jsonl", *lines, tail=tail), 60)
        assert state(fresh) == (word, None), (lines, tail)
        old = aged(tmp_path / "t.jsonl", 31 * 60)
        assert state(old) == ("unknown", None), (lines, tail)

def test_a_last_line_too_long_to_read_is_a_line(tmp_path):
    long = json.dumps(user("x" * (5 * 1024 * 1024)))
    fresh = aged(write(tmp_path / "t.jsonl", planner(), tail=long + "\n"), 60)
    assert state(fresh) == ("working", None)
    old = aged(tmp_path / "t.jsonl", 31 * 60)
    assert state(old) == ("unknown", None)


async def shown(desk, device, tool, **want):  # noqa: F811
    async def check():
        rows = [r for r in (await desk.get(device, "")).json()["sessions"] if r["tool"] == tool]
        return rows[0] if rows and all(rows[0].get(k) == v for k, v in want.items()) else None
    return await until(check)

@pytest.mark.asyncio
async def test_an_antigravity_session_shows_its_state(desk, monkeypatch):  # noqa: F811
    machine = Machine(desk, monkeypatch)
    machine.hold(A)
    at = stamp(10)
    machine.talk(A, user(), planner(created_at=at))
    desk.fake.say(agy_line(), READY)
    start(desk, monkeypatch, activity=False)
    device = await desk.device("sessions:read")
    row = await shown(desk, device, "antigravity", state="idle")
    assert row["state_since"] == at
    # The conversation changes while agy runs: the new one is working.
    machine.release(A)
    machine.hold(B)
    machine.talk(B, user(ago=3))
    await shown(desk, device, "antigravity", state="working")

@pytest.mark.asyncio
async def test_what_tuiui_says_wins(desk, monkeypatch):  # noqa: F811
    machine = Machine(desk, monkeypatch)
    machine.hold(A)
    machine.talk(A, user(), planner())
    desk.fake.say(agy_line(state="working", state_since=1_798_000_000_123), READY)
    start(desk, monkeypatch, activity=False)
    device = await desk.device("sessions:read")
    await desk.session(device, 2)
    await asyncio.sleep(1.0)
    row = await shown(desk, device, "antigravity")
    assert row["state"] == "working"

@pytest.mark.asyncio
async def test_the_state_is_never_waiting(desk, monkeypatch):  # noqa: F811
    machine = Machine(desk, monkeypatch)
    machine.hold(A)
    machine.talk(A, user(), planner(calls=[{"name": "run_command", "args": {}}]))
    desk.fake.say(agy_line(), READY)
    start(desk, monkeypatch, activity=False)
    device = await desk.device("sessions:read")
    row = await shown(desk, device, "antigravity", state="working")
    assert row["state"] != "waiting"

@pytest.mark.asyncio
async def test_several_antigravity_sessions_of_one_user(desk, monkeypatch):  # noqa: F811
    machine = Machine(desk, monkeypatch)
    machine.hold(A, PID)
    machine.hold(B, 4201)
    machine.talk(A, user(), planner())
    machine.talk(B, user())
    desk.fake.say(agy_line(2), agy_line(3, tool_pid=4201), READY)
    start(desk, monkeypatch, activity=False)
    device = await desk.device("sessions:read")
    await desk.session(device, 3)

    async def both():
        rows = sorted(r["state"] for r in (await desk.get(device, "")).json()["sessions"]
                      if r["tool"] == "antigravity")
        return rows == ["idle", "working"]
    await until(both)

@pytest.mark.asyncio
async def test_the_activity_word_of_each_tool(desk, monkeypatch):  # noqa: F811
    machine = Machine(desk, monkeypatch)
    machine.hold(A)
    machine.talk(A, user(), planner(calls=[{"name": "run_command", "args": {"CommandLine": f"cat {WORDS}"}}]))
    desk.fake.say(agy_line(), READY)
    start(desk, monkeypatch)
    device = await desk.device("sessions:read")
    row = await shown(desk, device, "antigravity", activity="command")
    claude = await shown(desk, device, "claude", activity="command")
    assert row["activity"] == claude["activity"] == "command"

@pytest.mark.asyncio
async def test_the_model_and_time_of_an_antigravity_answer(desk, monkeypatch):  # noqa: F811
    machine = Machine(desk, monkeypatch)
    machine.hold(A)
    path = machine.talk(A, user())
    desk.fake.say(agy_line(), READY)
    _, answers = start(desk, monkeypatch)
    device = await desk.device("sessions:read")
    await shown(desk, device, "antigravity", state="working")

    async def followed():
        return any(A in path for path in answers._files_agy)
    await until(followed)
    at = stamp(0)
    with path.open("a") as f:
        f.write(json.dumps(planner(created_at=at)) + "\n")

    async def answered():
        return [a for _, body in desk.sent for r in body.get("sessions", [])
                if r["tool"] == "antigravity" for a in r.get("answers", [])]
    told = await until(answered)
    assert told[-1] == {"model": MODEL, "at": at.replace("Z", ".000Z")}

@pytest.mark.asyncio
async def test_a_page_of_antigravity_messages(desk, monkeypatch):  # noqa: F811
    machine = Machine(desk, monkeypatch)
    machine.hold(A)
    machine.talk(A, user("Fix the door"), planner("On it."))
    desk.fake.say(agy_line(), READY)
    desk.start(text=True)
    device = await desk.device("sessions:read", "sessions:content")
    sid = None
    for _ in range(400):
        rows = [r for r in (await desk.get(device, "")).json()["sessions"] if r["tool"] == "antigravity"]
        if rows:
            sid = rows[0]["id"]
            break
        await asyncio.sleep(0.02)
    page = (await desk.until(device, sid)).json()
    assert [(e["kind"], e["text"]) for e in page["entries"]] == [("user", "Fix the door"), ("agent", "On it.")]

@pytest.mark.asyncio
async def test_nothing_of_the_talk_leaves_unasked(desk, monkeypatch):  # noqa: F811
    machine = Machine(desk, monkeypatch)
    machine.hold(A)
    path = machine.talk(A, user())
    desk.fake.say(agy_line(), READY)
    collector = start(desk, monkeypatch)
    device = await desk.device("sessions:read")
    await shown(desk, device, "antigravity", state="working")
    with path.open("a") as f:
        f.write(json.dumps(planner(calls=[{"name": "run_command", "args": {
            "CommandLine": f"echo {WORDS}", "toolSummary": f"{WORDS} title"}}])) + "\n")
        f.write(json.dumps(result()) + "\n")
        f.write(json.dumps(planner()) + "\n")
    await shown(desk, device, "antigravity", state="idle")
    await asyncio.sleep(0.5)
    everything = json.dumps([body for where, body in desk.sent if where.endswith("/sync")])
    for secret in (WORDS, A, B, str(desk.home), HOME, "presence", "transcript"):
        assert secret not in everything, secret
    rows = [r for body in (b for w, b in desk.sent if w.endswith("/sync")) for r in body.get("sessions", [])
            if r["tool"] == "antigravity"]
    allowed = {"instance", "run", "id", "tool", "project", "state", "state_since", "tool_pid",
               "tool_started", "activity", "activity_since", "answers"}
    assert rows and all(set(r) <= allowed for r in rows)
    assert collector is not None
