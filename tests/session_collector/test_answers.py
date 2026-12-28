"""Which model answered: from the session's file to the paired device."""
from __future__ import annotations

import asyncio
import json
import time
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest

from tinyagentos.activity.answers import record_answers
from tinyagentos.activity.feed import ActivityFeed
from tinyagentos.activity.models import short_names
from tinyagentos.session_collector.answers import Answers

from .conftest import READY, app_line, hello
from .test_read_session import ID, typed
from .test_session_text import SECRET, desk  # noqa: F401

RIGHTS = ("agents:read", "sessions:read", "activity:read")


def answered(name, model="claude-opus-5-6", text=SECRET, late=0.0, **more):
    at = (datetime.now(UTC) - timedelta(seconds=late)).isoformat(timespec="milliseconds").replace("+00:00", "Z")
    return {"type": "assistant", "timestamp": at, "message": {
        "id": name, "model": model, "role": "assistant", "content": [{"type": "text", "text": text}]}, **more}


def add(path, *lines):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a") as f:
        f.writelines(json.dumps(line) + "\n" for line in lines)


async def ask(desk, device, place=None):  # noqa: F811
    params = {"boot": place["boot"], "after": place["seq"]} if place else {}
    async with desk.client({"Authorization": f"Bearer {device['scoped_token']}"}) as c:
        r = await c.get("/api/device/v1/activity", params=params)
    assert r.status_code == 200, r.text
    return r.json()


async def until(desk, device, place, count):  # noqa: F811
    for _ in range(300):
        data = await ask(desk, device, place)
        if len(data["pulses"]) >= count:
            break
        await asyncio.sleep(0.02)
    return data


def start(desk, monkeypatch):  # noqa: F811
    monkeypatch.setattr("tinyagentos.session_collector.answers.EVERY", 0.02)
    collector = desk.start(text=False)
    answers = Answers(collector, home=str(desk.home))
    desk.tasks.append(asyncio.ensure_future(answers.run()))
    return collector, answers


async def followed(answers):
    for _ in range(300):
        if answers._files:
            return
        await asyncio.sleep(0.02)
    raise AssertionError("the file is not followed")


@pytest.mark.asyncio
async def test_every_answer_is_one_way_there_and_back(desk, monkeypatch):  # noqa: F811
    add(desk.file, answered("old"))
    _, answers = start(desk, monkeypatch)
    device = await desk.device(*RIGHTS)
    sid = await desk.session(device)
    await followed(answers)
    begin = await ask(desk, device)
    add(desk.file, typed("go"), answered("a"), answered("a"), answered("x", "<synthetic>"), answered("y", f"{SECRET} with words"),
        answered("z", "m" * 65))
    helper = desk.file.with_suffix("") / "subagents" / "agent-1.jsonl"
    data = await until(desk, device, begin, 1)
    add(helper, answered("b", "claude-haiku-5-5", isSidechain=True))
    data = await until(desk, device, begin, 2)
    assert [(p["kind"], p["from"], p["via"], p["to"]) for p in data["pulses"]] == [
        ("exchange", f"session:{sid}", f"model:{m}", f"session:{sid}") for m in ("claude-opus-5-6", "claude-haiku-5-5")]
    models = [n for n in data["nodes"] if n["kind"] == "model"]
    assert [(n["name"], n["facts"][0]["value"]) for n in models] == [
        ("Haiku", "1 answer in the last hour"), ("Opus", "1 answer in the last hour")]
    await asyncio.sleep(0.4)
    assert len((await ask(desk, device, begin))["pulses"]) == 2  # sent again with each full list, shown once
    told = [a for _, sent in desk.sent for row in sent.get("sessions", []) for a in row.get("answers", [])]
    assert told and all(set(a) == {"model", "at"} for a in told)
    everything = json.dumps(desk.sent) + json.dumps(data)
    assert all(x not in everything for x in (SECRET, ID, str(desk.home)))


@pytest.mark.asyncio
@pytest.mark.parametrize("rights", [("agents:read", "sessions:read"), ("agents:read", "activity:read")])
async def test_without_one_of_the_rights_there_is_nothing(desk, monkeypatch, rights):  # noqa: F811
    _, answers = start(desk, monkeypatch)
    device, other = await desk.device(*RIGHTS), await desk.device(*rights)
    stranger = await desk.device(*RIGHTS, user_id="somebody")
    await desk.session(device)
    await followed(answers)
    begin = await ask(desk, device)
    add(desk.file, answered("a"))
    assert (await until(desk, device, begin, 1))["pulses"]
    for one in (other, stranger):
        data = await ask(desk, one, begin)
        assert data["pulses"] == [] and "model:" not in json.dumps(data)


@pytest.mark.asyncio
async def test_an_older_controller_is_never_sent_the_field(desk, monkeypatch):  # noqa: F811
    from tinyagentos.session_collector.run import Collector

    seen = Collector._send_once

    async def forgets(self):
        out = await seen(self)
        self._takes_answers = False
        return out

    monkeypatch.setattr(Collector, "_send_once", forgets)
    collector, answers = start(desk, monkeypatch)
    await followed(answers)
    add(desk.file, answered("a"))
    for _ in range(300):
        if collector.answers and len(desk.sent) > 3:
            break
        await asyncio.sleep(0.02)
    assert collector.answers and "claude-opus" not in json.dumps(desk.sent)


@pytest.mark.asyncio
async def test_the_last_answer_counts_when_the_session_is_at_rest(desk, monkeypatch):  # noqa: F811
    _, answers = start(desk, monkeypatch)
    device = await desk.device(*RIGHTS)
    await desk.session(device)
    await followed(answers)
    begin = await ask(desk, device)
    desk.fake.say(hello(), app_line(state="idle", claude={"session_id": ID, "name": "n"}), READY)
    await asyncio.sleep(0.2)
    add(desk.file, answered("a"))
    assert (await until(desk, device, begin, 1))["pulses"]


@pytest.mark.asyncio
async def test_the_first_answer_after_a_long_rest_counts(desk, monkeypatch):  # noqa: F811
    monkeypatch.setattr("tinyagentos.session_collector.answers._AFTERWARDS", 0.05)
    collector, answers = start(desk, monkeypatch)
    device = await desk.device(*RIGHTS)
    await desk.session(device)
    await followed(answers)
    begin = await ask(desk, device)
    desk.fake.say(hello(), app_line(state="idle", claude={"session_id": ID, "name": "n"}), READY)
    for _ in range(300):
        if not answers._until:
            break
        await asyncio.sleep(0.02)
    assert not answers._until and not collector.working("claude")
    add(desk.file, answered("a"))  # written before the next look at the file
    desk.fake.say(hello(), app_line(state="working", claude={"session_id": ID, "name": "n"}), READY)
    assert (await until(desk, device, begin, 1))["pulses"]


def test_names():
    assert short_names(["claude-opus-5-6"]) == {"claude-opus-5-6": "Opus"}
    assert short_names(["claude-opus-5-6", "claude-opus-5-5-20261001", "claude-sonnet-5-6", "claude-3-5-haiku-20241022"]) == {
        "claude-opus-5-6": "Opus 5.6", "claude-opus-5-5-20261001": "Opus 5.5", "claude-sonnet-5-6": "Sonnet",
        "claude-3-5-haiku-20241022": "Haiku"}
    assert short_names(["org/qwen3-4b:q4"]) == {"org/qwen3-4b:q4": "qwen3-4b"}


async def told(*windows):
    """Each window is one sync of one session; returns the models counted."""
    async def session_ids(collector_id):
        return {"row": "s1"}

    state = SimpleNamespace(activity_feed=ActivityFeed(),
                            coding_live_store=SimpleNamespace(session_ids=session_ids))
    for window in windows:
        row = SimpleNamespace(key="row", answers=window)
        await record_answers(state, {"collector_id": "c", "user_id": "u1"}, SimpleNamespace(sessions=[row]))
    now = time.time()
    assert all(now - 11 < p.at <= now for p in state.activity_feed.pulses())
    return [p.service.removeprefix("model:") for p in state.activity_feed.pulses()]


@pytest.mark.asyncio
async def test_two_models_at_the_same_time_in_two_syncs():
    at = time.time() - 1
    assert await told([("a", at)], [("a", at), ("b", at)]) == ["a", "b"]


@pytest.mark.asyncio
async def test_a_helper_that_reports_late_is_still_counted():
    at = time.time() - 1
    assert await told([("a", at)], [("helper", at - 3), ("a", at)]) == ["a", "helper"]


@pytest.mark.asyncio
async def test_the_same_window_again_counts_nothing():
    at = time.time() - 1
    assert await told([("a", at), ("a", at)], [("a", at), ("a", at)]) == ["a", "a"]


@pytest.mark.asyncio
async def test_a_machine_whose_clock_is_a_minute_behind():
    at = time.time() - 60
    # What is there at the first sight may be old news; what comes afterwards is not.
    assert await told([("a", at)], [("a", at), ("b", at + 1)], [("b", at + 1), ("c", at + 2)]) == ["b", "c"]


def test_names_that_collide_keep_what_tells_them_apart():
    assert short_names(["qwen3:8b", "qwen3:32b", "llama3:8b"]) == {
        "qwen3:8b": "qwen3:8b", "qwen3:32b": "qwen3:32b", "llama3:8b": "llama3"}
    assert short_names(["org/qwen3", "other/qwen3"]) == {"org/qwen3": "org/qwen3", "other/qwen3": "other/qwen3"}
    long = ["qwen2.5-coder-32b-instruct", "qwen2.5-coder-32b-base"]
    assert short_names(long) == {m: m for m in long}
    dated = ["claude-opus-5-6", "claude-opus-5-6-20261001", "claude-opus-5-5"]
    assert short_names(dated) == {
        "claude-opus-5-6": "claude-opus-5-6", "claude-opus-5-6-20261001": "claude-opus-5-6-20261001",
        "claude-opus-5-5": "Opus 5.5"}
