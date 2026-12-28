"""Several readings in one message, and readings on either side of a reset."""
from __future__ import annotations

import itertools

import pytest
import pytest_asyncio

from tinyagentos.coding_live.ai_limits import MOST_KEPT, _plans

from .ai_limits_rig import DAY, HOUR, entry, plans, send, switch, win

pytestmark = pytest.mark.asyncio


@pytest_asyncio.fixture
async def one(live, clock):
    await switch(live.admin)
    return await live.collector(live.admin, "workbench")


async def _stored(live, clock, one, *entries):
    """What a fresh controller shows after one message with *entries*."""
    await switch(live.admin, False)
    await switch(live.admin)
    await send(live, one, *entries)
    return [(w["kind"], w["left_percent"], w["resets_at"])
            for p in await plans(live.admin) for w in p["windows"]]


async def test_the_order_inside_one_message_changes_nothing(live, clock, one):
    week, five = clock.t + 3 * DAY, clock.t + HOUR
    readings = [entry(win("week", 1, week), win("5h", used, five + later))
                for used, later in ((80, 0), (60, 200), (40, 400))]
    seen = {tuple(await _stored(live, clock, one, *order))
            for order in itertools.permutations(readings)}
    assert seen == {(("5h", 40, int(five + 400)), ("week", 99, int(week)))}


async def test_a_session_from_before_the_week_rolled_is_left_out_whole(live, clock, one):
    old, new = clock.t + HOUR, clock.t + 7 * DAY
    stale = entry(win("week", 90, old), win("5h", 90, clock.t + 3 * HOUR))
    fresh = entry(win("week", 2, new))
    for order in ((stale, fresh), (fresh, stale)):
        assert await _stored(live, clock, one, *order) == [("week", 98, int(new))]


async def test_an_expired_reading_does_not_hide_an_active_one():
    now = 1_000_000.0
    week = now + 3 * DAY
    rows = []
    for collector, used, reset in (("a", 80.0, now - 350), ("b", 60.0, now - 150),
                                   ("c", 40.0, now + 50)):
        rows.append((collector, "claude", "main", week, "week", 1.0, week, now))
        rows.append((collector, "claude", "main", week, "5h", used, reset, now))
    plan, = _plans(rows, now)
    assert (plan["window"], plan["left_percent"], plan["resets_at"]) == ("5h", 60, int(now + 50))


async def test_a_wholly_expired_week_still_hides_the_plan():
    now = 1_000_000.0
    rows = [(c, "claude", "main", now - 100, "week", 5.0, reset, now)
            for c, reset in (("a", now - 100), ("b", now - 10))]
    rows.append(("a", "claude", "main", now - 100, "5h", 5.0, now + HOUR, now))
    assert _plans(rows, now) == []


async def test_in_one_message_the_active_reading_beats_the_expired_one(live, clock, one):
    week, past, ahead = clock.t + 3 * DAY, clock.t - 150, clock.t + 50
    expired = entry(win("week", 1, week), win("5h", 60, past))
    active = entry(win("5h", 40, ahead))
    for order in ((expired, active), (active, expired)):
        assert await _stored(live, clock, one, *order) == [
            ("5h", 60, int(ahead)), ("week", 99, int(week))]


async def test_a_later_message_replaces_a_reading_that_has_expired(live, clock, one):
    week, first = clock.t + 3 * DAY, clock.t + 10
    await send(live, one, entry(win("week", 1, week), win("5h", 80, first)))
    clock.t += 60
    await send(live, one, entry(win("5h", 40, first + 120)))  # within 5 minutes, lower use
    plan, = await plans(live.admin)
    assert [(w["kind"], w["left_percent"]) for w in plan["windows"]] == [("5h", 60), ("week", 99)]


def _five(shown):
    return [(left, reset) for kind, left, reset in shown if kind == "5h"]


async def _after(live, one, *messages):
    """What a fresh controller shows after *messages*, each a list of entries."""
    await switch(live.admin, False)
    await switch(live.admin)
    for entries in messages:
        await send(live, one, *entries)
    return [(w["kind"], w["left_percent"], w["resets_at"])
            for p in await plans(live.admin) for w in p["windows"]]


async def test_an_entry_behind_the_stored_week_adds_nothing(live, clock, one):
    week, five = clock.t + 3 * DAY, clock.t + HOUR
    stale = entry(win("week", 10, week), win("5h", 90, five))
    close = entry(win("week", 60, week + 200), win("5h", 50, five))
    for order in ((stale, close), (close, stale)):
        shown = await _after(live, one, [entry(win("week", 1, week + 400))], order)
        assert _five(shown) == [(50, int(five))]


async def test_a_stored_reading_older_than_the_newest_reset_is_replaced(live, clock, one):
    five = clock.t + HOUR
    shown = await _after(
        live, one, [entry(win("5h", 80, five))],
        [entry(win("5h", 60, five + 200)), entry(win("5h", 40, five + 400))])
    assert _five(shown) == [(40, int(five + 400))]


async def test_the_window_lasts_until_the_newest_reset_of_one_message(live, clock, one):
    start = clock.t
    await send(live, one, entry(win("5h", 80, start + 50)), entry(win("5h", 60, start + 200)))
    clock.t += 60
    plan, = await plans(live.admin)
    # The first reading has run out, so only the one still running counts.
    assert [(w["left_percent"], w["resets_at"]) for w in plan["windows"]] \
        == [(40, int(start + 200))]


@pytest.mark.parametrize("second", [50, 40])
async def test_two_messages_give_the_same_window_in_either_order(live, clock, one, second):
    five = clock.t + HOUR
    first = [entry(win("5h", 50, five))]
    later = [entry(win("5h", second, five + 200))]
    for order in ((first, later), (later, first)):
        assert _five(await _after(live, one, *order)) == [(50, int(five + 200))]


@pytest.mark.parametrize("kind", ["5h", "week"])
async def test_separate_messages_answer_like_one_message(live, clock, one, kind):
    base = clock.t + (HOUR if kind == "5h" else 3 * DAY)
    readings = [entry(win(kind, used, base + later))
                for used, later in ((80, 0), (60, 200), (40, 400))]
    seen = {tuple(await _after(live, one, list(readings)))}
    for order in itertools.permutations(readings):
        seen.add(tuple(await _after(live, one, *([r] for r in order))))
    assert seen == {((kind, 40, int(base + 400)),)}


async def test_a_reset_that_slides_at_every_message_lets_the_use_fall(live, clock, one):
    five = clock.t + HOUR
    for i in range(10):
        await send(live, one, entry(win("5h", 90 - 5 * i, five + 200 * i)))
    plan, = await plans(live.admin)
    # The last two are within 5 minutes of the newest reset: 45 and 50 used.
    assert [(w["left_percent"], w["resets_at"]) for w in plan["windows"]] \
        == [(50, int(five + 1800))]


async def _kept_rows(live) -> int:
    db = live.app.state.coding_live_store._db
    async with db.execute("SELECT COUNT(*) FROM coding_live_limits") as cur:
        return (await cur.fetchone())[0]


async def test_the_readings_kept_for_one_window_are_bounded_and_never_show_more_left(
        live, clock, one):
    five = clock.t + HOUR
    # Every one of these can still count later: less use, a later reset.
    for i in range(30):
        await send(live, one, entry(win("5h", 90 - i, five + 10 * i)))
    assert await _kept_rows(live) == MOST_KEPT
    plan, = await plans(live.admin)
    assert (plan["left_percent"], plan["resets_at"]) == (10, int(five + 290))
    # The window moves on: of all 30, the highest use still inside is 90 - 15.
    await send(live, one, entry(win("5h", 1, five + 450)))
    plan, = await plans(live.admin)
    assert plan["left_percent"] <= 25
    assert plan["resets_at"] == int(five + 450)
    await switch(live.admin, False)
    assert await _kept_rows(live) == 0
