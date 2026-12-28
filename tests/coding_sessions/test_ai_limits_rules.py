"""Which reading counts, and when two readings are one plan (design 3e)."""
from __future__ import annotations

import itertools
import json

import pytest
import pytest_asyncio

from tinyagentos.coding_live.ai_limits import _plans
from tinyagentos.coding_live.wire import InvalidMessage, parse

from .ai_limits_rig import DAY, HOUR, entry, plans, send, switch, win, with_limits
from .conftest import SYNC, bearer, full, row

pytestmark = pytest.mark.asyncio


@pytest_asyncio.fixture
async def one(live, clock):
    await switch(live.admin)
    return await live.collector(live.admin, "workbench")


@pytest_asyncio.fixture
async def two(live, one):
    return await live.collector(live.admin, "laptop")


def _week(used, reset, **kw):
    return entry(win("week", used, reset), **kw)


async def _left(live):
    return [p["left_percent"] for p in await plans(live.admin)]


async def test_an_old_number_arriving_again_changes_nothing(live, clock, one):
    week, first = clock.t + 3 * DAY, clock.t
    await send(live, one, _week(40, week))
    clock.t += 100
    later = clock.t
    await send(live, one, _week(55, week))
    clock.t += 100
    await send(live, one, _week(40, week))  # an idle session
    await send(live, one, _week(40, week + 200))  # the same reset, within 5 minutes
    await send(live, one, _week(55, week))
    plan, = await plans(live.admin)
    # The use and its age stay; the window lasts until the newest reset of it.
    assert (plan["left_percent"], plan["seen_at"], plan["resets_at"]) \
        == (45, int(later), int(week + 200))
    assert first != later


async def test_two_sessions_in_one_message(live, clock, one):
    week = clock.t + 3 * DAY
    await send(live, one, _week(55, week), _week(40, week))
    assert await _left(live) == [45]


async def test_a_later_five_hour_reset_wins(live, clock, one):
    week, five = clock.t + 3 * DAY, clock.t + HOUR
    await send(live, one, entry(win("week", 10, week), win("5h", 90, five)))
    await send(live, one, entry(win("5h", 5, five + 5 * HOUR)))
    await send(live, one, entry(win("5h", 99, five)))  # the old window again
    plan, = await plans(live.admin)
    assert [(w["kind"], w["left_percent"]) for w in plan["windows"]] == [("5h", 95), ("week", 90)]
    assert (plan["window"], plan["left_percent"]) == ("week", 90)


async def test_the_tightest_window_speaks_for_the_plan(live, clock, one):
    week, five = clock.t + 3 * DAY, clock.t + HOUR
    await send(live, one, entry(win("week", 10, week), win("5h", 90, five)))
    plan, = await plans(live.admin)
    assert (plan["window"], plan["left_percent"], plan["resets_at"]) == ("5h", 10, int(five))


async def test_a_passed_five_hour_window_leaves_the_week(live, clock, one):
    await send(live, one, entry(win("week", 10, clock.t + 3 * DAY), win("5h", 90, clock.t + HOUR)))
    clock.t += HOUR
    plan, = await plans(live.admin)
    assert [w["kind"] for w in plan["windows"]] == ["week"]
    assert plan["left_percent"] == 90


async def test_only_a_passed_window_is_no_plan(live, clock, one):
    await send(live, one, entry(win("5h", 90, clock.t + HOUR)))
    clock.t += HOUR
    assert await plans(live.admin) == []


async def test_a_passed_week_takes_the_whole_plan(live, clock, one):
    week = clock.t + HOUR
    await send(live, one, entry(win("week", 10, week), win("5h", 1, week + HOUR)))
    clock.t = week
    assert await plans(live.admin) == []
    await send(live, one, entry(win("5h", 2, week + 2 * HOUR)))  # the week is not known yet
    assert await plans(live.admin) == []
    await send(live, one, entry(win("week", 3, week + 7 * DAY)))
    assert await _left(live) == [97]


async def test_a_week_that_rolls_over_is_still_one_plan(live, clock, one):
    week = clock.t + HOUR
    await send(live, one, entry(win("week", 80, week), win("5h", 50, week + HOUR)))
    clock.t = week + 10
    await send(live, one, _week(2, week + 7 * DAY))
    plan, = await plans(live.admin)
    assert [w["kind"] for w in plan["windows"]] == ["week"]  # its 5h went with it
    assert plan["left_percent"] == 98


async def test_a_weekly_reset_moved_in_the_week_is_still_one_plan(live, clock, one):
    week = clock.t + 3 * DAY
    await send(live, one, entry(win("week", 80, week), win("5h", 50, clock.t + HOUR)))
    await send(live, one, _week(2, week + DAY))
    assert await _left(live) == [98]
    await send(live, one, entry(win("week", 99, week), win("5h", 99, clock.t + 2 * HOUR)))
    plan, = await plans(live.admin)  # the earlier week is ignored, its 5h too
    assert [w["kind"] for w in plan["windows"]] == ["week"]
    assert plan["left_percent"] == 98


@pytest.mark.parametrize("base_offset", [0, 1, 150, 299])
@pytest.mark.parametrize("apart,count", [(299, 1), (300, 1), (301, 2)])
async def test_two_machines_by_distance_never_by_rounding(live, clock, one, two,
                                                          base_offset, apart, count):
    week = clock.t + 3 * DAY + base_offset  # 1_800_000_000 is a round 5 minutes
    await send(live, one, _week(10, week))
    await send(live, two, _week(30, week + apart))
    assert len(await plans(live.admin)) == count


async def test_two_machines_with_one_plan(live, clock, one, two):
    week, first = clock.t + 3 * DAY, clock.t
    await send(live, one, entry(win("week", 30, week), win("5h", 10, clock.t + HOUR)))
    clock.t += 100
    await send(live, two, _week(30, week + 10))  # the same value: not younger
    plan, = await plans(live.admin)
    assert (plan["left_percent"], plan["seen_at"]) == (70, int(first))
    assert [w["kind"] for w in plan["windows"]] == ["5h", "week"]
    await send(live, two, _week(60, week))
    plan, = await plans(live.admin)
    assert (plan["left_percent"], plan["seen_at"]) == (40, int(clock.t))


async def test_two_machines_with_two_plans(live, clock, one, two):
    await send(live, one, _week(10, clock.t + 3 * DAY))
    await send(live, two, _week(30, clock.t + 5 * DAY))
    assert await _left(live) == [90, 70]


async def test_without_a_week_the_machine_tells_them_apart(live, clock, one, two):
    five = clock.t + HOUR
    await send(live, one, entry(win("5h", 10, five)))
    await send(live, two, entry(win("5h", 10, five)))
    assert await _left(live) == [90, 90]


async def test_the_order_is_fixed(live, clock, one):
    week = clock.t + DAY
    await send(live, one, _week(1, week, tool="antigravity", bucket="other"),
               _week(2, week, tool="antigravity", bucket="gemini"),
               _week(3, week, tool="codex"), _week(4, week))
    assert [(p["tool"], p["bucket"], p["name"]) for p in await plans(live.admin)] == [
        ("claude", "main", "Claude"), ("codex", "main", "Codex"),
        ("antigravity", "gemini", "Antigravity Gemini"),
        ("antigravity", "other", "Antigravity other models")]


async def test_three_readings_in_a_circle_give_one_answer_in_every_order():
    """80% until R, 60% until R+200s, 40% until R+400s: each pair has a winner
    and the three go round. The newest reset anchors the window, so R is older."""
    now = 1_000_000.0
    week, five = now + 3 * DAY, now + HOUR
    readings = [(80.0, five), (60.0, five + 200), (40.0, five + 400)]
    seen = set()
    for order in itertools.permutations(readings):
        rows = []
        for collector, (used, reset) in zip("abc", order):
            rows.append((collector, "claude", "main", week, "week", 1.0, week, now))
            rows.append((collector, "claude", "main", week, "5h", used, reset, now))
        plan, = _plans(rows, now)
        seen.add((plan["window"], plan["left_percent"], plan["resets_at"]))
    assert seen == {("5h", 40, int(five + 400))}


async def test_equal_use_in_one_window_keeps_the_later_reset_and_the_older_sight():
    from tinyagentos.coding_live.ai_limits import _newest_window

    now = 1_000_000.0
    five = now + HOUR
    rows = [("a", "claude", "main", None, "5h", 50.0, five, now - 9)]
    other = [("a", "claude", "main", None, "5h", 50.0, five + 100, now)]
    for pair in (rows + other, other + rows):
        merged = _newest_window([(r[5], r[6], r[7]) for r in pair], now)
        assert merged == (50.0, five + 100, now - 9)


async def test_an_oversized_integer_drops_its_own_entry_only(live, clock, one):
    good = _week(30, clock.t + 3 * DAY)
    huge = entry(win("week", "HUGE", 1), bucket="other")
    body = json.dumps(with_limits(good, huge, rows=[row()])).replace('"HUGE"', "9" * 4301)
    async with live.anon() as c:
        r = await c.post(SYNC, content=body, headers={**bearer(one["credential"]),
                                                      "content-type": "application/json"})
    assert r.status_code == 200, r.text
    assert await _left(live) == [70]
    message = parse(body.encode())
    assert [kept.id for kept in message.sessions] == [row()["id"]]
    assert [(tool, bucket) for tool, bucket, _ in message.limits] == [("claude", "main")]


@pytest.mark.parametrize("field, where", [("tool_pid", "tool_pid"), ("state_since", "state_since")])
async def test_an_oversized_integer_is_still_refused_in_a_strict_field(field, where):
    body = json.dumps(full(row(**{field: "HUGE"}))).replace('"HUGE"', "9" * 4301)
    with pytest.raises(InvalidMessage) as refused:
        parse(body.encode())
    assert refused.value.field == f"sessions.0.{where}"
