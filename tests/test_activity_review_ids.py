"""Steps of one review stay together, and an answer that is reported as well counts once."""
from __future__ import annotations

import time

import pytest
from test_activity_reviews import _post, rig  # noqa: F401

SONNET = "claude-sonnet-4-6"
OPUS = "claude-opus-4-6"


async def _device(rig):  # noqa: F811
    return await rig.device(scopes=("agents:read", "activity:read"))


async def _say(rig, *steps):  # noqa: F811
    for step in steps:
        r = await _post(rig, step)
        assert r.status_code == 204, r.text


async def _facts(rig, device, node="reviewer"):  # noqa: F811
    nodes = {n["id"]: n for n in (await rig.news(device))["nodes"]}
    return [(f["label"], f["value"]) for f in nodes[node]["facts"]]


def _asked(review=None):
    return {"step": "asked", **({"review": review} if review else {})}


def _done(result, review=None):
    return {"step": "done", "result": result, **({"review": review} if review else {})}


def _model(step, model, review=None):
    return {"step": step, "model": model, **({"review": review} if review else {})}


@pytest.mark.asyncio
async def test_a_measured_and_a_reported_answer_count_once(rig):  # noqa: F811
    device = await _device(rig)
    feed = rig.app.state.activity_feed
    feed.record("answer", rig.cid, f"model:{SONNET}", detail="measured provider")
    await _say(rig, _model("model_answered", SONNET, "r1"))
    assert await _facts(rig, device, f"model:{SONNET}") == [
        ("", "1 answer in the last hour"), ("from", "measured provider")]
    node = next(n for n in (await rig.news(device))["nodes"] if n["id"] == f"model:{SONNET}")
    assert node["last"] == feed.pulses()[-1].at  # the newest line, also a reported one


@pytest.mark.asyncio
async def test_answers_that_are_only_reported_still_count(rig):  # noqa: F811
    device = await _device(rig)
    await _say(rig, *[_model("model_answered", SONNET)] * 3)
    assert await _facts(rig, device, f"model:{SONNET}") == [("", "3 answers in the last hour")]


@pytest.mark.asyncio
async def test_a_measured_request_does_not_hide_reported_answers(rig):  # noqa: F811
    device = await _device(rig)
    rig.app.state.activity_feed.record("request", rig.cid, f"model:{SONNET}")
    await _say(rig, *[_model("model_answered", SONNET, "r1")] * 3)
    assert await _facts(rig, device, f"model:{SONNET}") == [("", "3 answers in the last hour")]


@pytest.mark.asyncio
async def test_answers_of_two_agents_are_added_up(rig):  # noqa: F811
    device = await _device(rig)
    bob = await rig.agent("bob")
    rig.app.state.activity_feed.record("answer", bob, f"model:{SONNET}")
    await _say(rig, *[_model("model_answered", SONNET, "r1")] * 2)
    assert await _facts(rig, device, f"model:{SONNET}") == [("", "3 answers in the last hour")]


@pytest.mark.asyncio
async def test_a_newer_review_that_began_long_ago_still_keeps_an_older_result_out(rig, monkeypatch):  # noqa: F811
    device = await _device(rig)
    await _say(rig, _asked("r1"), _asked("r2"))
    begun = time.time()
    monkeypatch.setattr(time, "time", lambda: begun + 3700)
    await _say(rig, _done("block", "r2"), _done("pass", "r1"))
    assert await _facts(rig, device) == [("Last", "ann"), ("Result", "Changes needed")]


@pytest.mark.asyncio
async def test_a_start_that_is_sent_again_is_not_a_newer_review(rig):  # noqa: F811
    device = await _device(rig)
    await _say(rig, _asked("r1"), _asked("r2"), _asked("r1"), _done("block", "r2"))
    assert await _facts(rig, device) == [("Last", "ann"), ("Result", "Changes needed")]


@pytest.mark.asyncio
async def test_a_start_that_is_sent_again_keeps_the_result_and_the_model(rig):  # noqa: F811
    device = await _device(rig)
    await _say(rig, _asked("r1"), _model("model_asked", SONNET, "r1"), _done("pass", "r1"), _asked("r1"))
    assert await _facts(rig, device) == [("Last", "ann"), ("Result", "Passed"), ("Model", "Sonnet")]


@pytest.mark.asyncio
async def test_a_start_without_an_id_always_begins_a_new_review(rig):  # noqa: F811
    device = await _device(rig)
    await _say(rig, _asked(), _model("model_asked", SONNET), _done("pass"), _asked())
    assert await _facts(rig, device) == [("Last", "ann")]


@pytest.mark.asyncio
async def test_a_late_result_does_not_land_on_the_newer_review(rig):  # noqa: F811
    device = await _device(rig)
    await _say(rig, _asked("r1"), _asked("r2"), _done("pass", "r1"))
    assert await _facts(rig, device) == [("Last", "ann")]
    await _say(rig, _done("block", "r2"))
    assert await _facts(rig, device) == [("Last", "ann"), ("Result", "Changes needed")]


@pytest.mark.asyncio
async def test_a_late_result_does_not_hide_the_newer_one(rig):  # noqa: F811
    device = await _device(rig)
    await _say(rig, _asked("r1"), _asked("r2"), _model("model_asked", SONNET, "r2"), _done("block", "r2"))
    before = await _facts(rig, device)
    assert before == [("Last", "ann"), ("Result", "Changes needed"), ("Model", "Sonnet")]
    await _say(rig, _model("model_answered", OPUS, "r1"), _done("pass", "r1"))
    assert await _facts(rig, device) == before


@pytest.mark.asyncio
async def test_a_late_result_of_one_agent_leaves_the_review_of_another(rig):  # noqa: F811
    device = await _device(rig)
    bob = await rig.agent("bob")
    feed = rig.app.state.activity_feed
    await _say(rig, _asked("r1"), _asked("r2"))
    feed.record("request", bob, "reviewer", about="r3")
    await _say(rig, _done("pass", "r1"))
    assert await _facts(rig, device) == [("Last", "bob")]


@pytest.mark.asyncio
async def test_a_late_model_step_gives_no_model(rig):  # noqa: F811
    device = await _device(rig)
    await _say(rig, _asked("r2"), _model("model_asked", SONNET, "r1"))
    assert await _facts(rig, device) == [("Last", "ann")]


@pytest.mark.asyncio
@pytest.mark.parametrize("review", [None, "r1"])
async def test_the_four_steps_show_last_result_and_model(rig, review):  # noqa: F811
    device = await _device(rig)
    await _say(rig, _asked(review), _model("model_asked", SONNET, review),
               _model("model_answered", SONNET, review), _done("pass", review))
    assert await _facts(rig, device) == [("Last", "ann"), ("Result", "Passed"), ("Model", "Sonnet")]


@pytest.mark.asyncio
async def test_steps_without_an_id_count_for_the_newest_review(rig):  # noqa: F811
    device = await _device(rig)
    await _say(rig, _asked("r2"), _model("model_asked", SONNET), _done("none"))
    assert [label for label, _ in await _facts(rig, device)] == ["Last", "Result", "Model"]


@pytest.mark.asyncio
@pytest.mark.parametrize("review", ["", "a" * 65, "has space", "line\n", "a/b"])
async def test_an_id_that_is_not_allowed_is_refused(rig, review):  # noqa: F811
    assert (await _post(rig, {"step": "asked", "review": review})).status_code == 422
    assert rig.app.state.activity_feed.pulses() == []


@pytest.mark.asyncio
async def test_the_id_never_reaches_a_device(rig):  # noqa: F811
    device = await _device(rig)
    start = await rig.news(device)
    review = "r" + "x" * 63
    await _say(rig, _asked(review), _model("model_asked", SONNET, review),
               _model("model_answered", SONNET, review), _done("pass", review))
    news = await rig.news(device, start)
    assert len(news["pulses"]) == 4
    assert review not in str(news)
