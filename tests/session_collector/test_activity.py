"""What a working session does right now: one word, and nothing else of it."""
from __future__ import annotations

import asyncio
import json

import pytest

from tinyagentos.coding_live.wire import KNOWN_ACTIVITIES
from tinyagentos.session_collector.activity import _KINDS, Activities, now_doing

from .conftest import READY, app_line, hello
from .test_read_session import ID, result, said, tool, typed, write
from .test_session_text import SECRET, desk  # noqa: F401

NOW = "2026-12-23T15:00:00Z"


@pytest.mark.parametrize("lines, doing", [
    ([typed("go")], "thinking"),
    ([typed("go"), said("Looking.", tool("t1", command="make"))], "command"),
    ([said(tool("t1")), result("t1")], "thinking"),
    # Two at once: the one that has not ended.
    ([said(tool("t1", "Edit")), said(tool("t2")), result("t2")], "edit"),
    # One that never got its answer is over once the agent has gone on.
    ([said(tool("t1")), said("Never mind.")], "thinking"),
    ([said(tool("t1", "WebSearch"))], "web"),
    # Text behind a call in the same record does not end it.
    ([said(tool("t1", "Edit"), "I change it now.")], "edit"),
    ([said(tool("t1", "Edit"), "I change it now."), result("t1")], "thinking"),
    ([said(tool("t1", "Task")), {**said(tool("t9")), "isSidechain": True}], "helper"),
    ([said(tool("t1", f"mcp__{SECRET}__read"))], "tool"),
    ([], "thinking"),
])
def test_the_last_step_that_has_not_ended(tmp_path, lines, doing):
    got = now_doing(write(tmp_path / "s", *lines))
    assert got == ({"activity": doing} if doing == "thinking" else {"activity": doing, "activity_since": NOW})
    assert got["activity"] in KNOWN_ACTIVITIES


def test_every_word_is_known_to_the_controller():
    assert set(_KINDS.values()) <= KNOWN_ACTIVITIES


async def _until(what):
    for _ in range(300):
        if (got := await what()):
            return got
        await asyncio.sleep(0.02)
    raise AssertionError("it did not come")


def _start(desk, monkeypatch):  # noqa: F811
    monkeypatch.setattr("tinyagentos.session_collector.activity.EVERY", 0.02)
    collector = desk.start(text=False)
    desk.tasks.append(asyncio.ensure_future(Activities(collector, home=str(desk.home)).run()))
    return collector


@pytest.mark.asyncio
async def test_a_device_sees_it_come_and_go_with_the_list_right_alone(desk, monkeypatch):  # noqa: F811
    _start(desk, monkeypatch)
    device = await desk.device("sessions:read")

    async def shows(word, since):
        rows = (await desk.get(device, "")).json()["sessions"]
        return rows and (rows[0]["activity"], rows[0]["activity_since"]) == (word, since)

    await _until(lambda: shows("command", NOW))
    with desk.file.open("a") as f:
        f.write(json.dumps(result("t1")) + "\n")
    await _until(lambda: shows("thinking", None))
    desk.fake.say(hello(), app_line(state="idle", claude={"session_id": ID, "name": "n"}), READY)
    await _until(lambda: shows(None, None))
    everything = json.dumps(desk.sent)
    assert all(x not in everything for x in (SECRET, "Open the door", ID, str(desk.home)))


@pytest.mark.asyncio
async def test_an_older_controller_is_never_sent_the_field(desk, monkeypatch):  # noqa: F811
    from tinyagentos.session_collector.run import Collector

    seen = Collector._send_once

    async def forgets(self):
        out = await seen(self)
        self._takes_activity = False  # its answer does not say that it takes it
        return out

    monkeypatch.setattr(Collector, "_send_once", forgets)
    collector = _start(desk, monkeypatch)

    async def known():
        return collector.activity and len(desk.sent) > 3

    await _until(known)
    assert "activity" not in json.dumps(desk.sent)


@pytest.mark.asyncio
async def test_a_file_that_did_not_change_is_not_read_again(desk, monkeypatch):  # noqa: F811
    reads = []
    monkeypatch.setattr("tinyagentos.session_collector.activity.now_doing",
                        lambda path: reads.append(path) or {"activity": "thinking"})
    _start(desk, monkeypatch)

    async def read():
        return len(reads) >= 1

    await _until(read)
    await asyncio.sleep(0.3)
    assert len(reads) == 1


def test_a_second_file_of_the_session_ends_the_reading(tmp_path):
    class Holder:
        activity: dict = {}

        def working(self, tool_name):
            return [("key", ID)]

        def set_activity(self, found):
            self.activity = found

    holder = Holder()
    looks = Activities(holder, home=str(tmp_path))
    for folder in ("one", "two"):
        (tmp_path / ".claude" / "projects" / folder).mkdir(parents=True)
    first = tmp_path / ".claude" / "projects" / "one" / f"{ID}.jsonl"
    write(first, said(tool("t1")))
    looks.look()
    assert holder.activity["key"]["activity"] == "command"
    second = tmp_path / ".claude" / "projects" / "two" / f"{ID}.jsonl"
    write(second, said(tool("t2", "Edit")))
    looks.look()
    assert holder.activity == {}  # nobody knows which one it is
    first.unlink()
    looks.look()
    assert holder.activity["key"]["activity"] == "edit"
