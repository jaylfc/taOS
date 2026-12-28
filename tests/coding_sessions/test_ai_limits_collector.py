"""What the collector makes of its readings, taken by the controller as it is."""
from __future__ import annotations

import itertools
import json
import os

import pytest

from tinyagentos.session_collector.limits_send import read_folder
from tinyagentos.session_collector.limits_setup import state_folder

from .ai_limits_rig import DAY, HOUR, entry, plans, send, switch, win

pytestmark = pytest.mark.asyncio

CHAIN = ((80, 0), (60, 200), (40, 400))


async def _left(live, one, *entries):
    await switch(live.admin, False)
    await switch(live.admin)
    await send(live, one, *entries)
    return [(w["kind"], w["left_percent"], w["resets_at"])
            for p in await plans(live.admin) for w in p["windows"]]


async def test_the_collectors_message_shows_what_the_readings_themselves_show(
        live, clock, tmp_path):
    one = await live.collector(live.admin, "workbench")
    week, five = int(clock.t + 3 * DAY), int(clock.t + HOUR)
    folder = state_folder(tmp_path)
    folder.mkdir(parents=True)
    direct = await _left(live, one, *[
        entry(win("week", 1, week), win("5h", used, five + later)) for used, later in CHAIN])
    for order in itertools.permutations(range(3)):
        for age, i in enumerate(order):
            used, later = CHAIN[i]
            path = folder / f"claude-{i:016x}.json"
            path.write_text(json.dumps({"windows": [
                {"bucket": "main", "kind": "week", "used": 1, "resets_at": week},
                {"bucket": "main", "kind": "5h", "used": used, "resets_at": five + later}]}))
            os.utime(path, (clock.t - 60 * age, clock.t - 60 * age))
        assert await _left(live, one, *read_folder(tmp_path, clock.t)) == direct
    assert direct == [("5h", 40, five + 400), ("week", 99, week)]


@pytest.mark.parametrize("stored", [None, 600])
@pytest.mark.parametrize("later", [0, 400])
async def test_a_reading_without_a_week_shows_the_same_packed_and_raw(
        live, clock, tmp_path, stored, later):
    one = await live.collector(live.admin, "workbench")
    week, five = int(clock.t + 3 * DAY), int(clock.t + HOUR)
    folder = state_folder(tmp_path)
    folder.mkdir(parents=True)
    readings = [[("5h", 80, five + later // 2)], [("week", 1, week), ("5h", 10, five + later)]]
    for i, windows in enumerate(readings):
        path = folder / f"claude-{i:016x}.json"
        path.write_text(json.dumps({"windows": [
            {"bucket": "main", "kind": k, "used": u, "resets_at": r} for k, u, r in windows]}))
        os.utime(path, (clock.t, clock.t))

    async def shown(*entries):
        await switch(live.admin, False)
        await switch(live.admin)
        if stored:  # this machine has already said a newer week
            await send(live, one, entry(win("week", 1, week + stored)))
        await send(live, one, *entries)
        return [(w["kind"], w["left_percent"], w["resets_at"])
                for p in await plans(live.admin) for w in p["windows"]]

    raw = await shown(*[entry(*[win(*w) for w in windows]) for windows in readings])
    assert await shown(*read_folder(tmp_path, clock.t)) == raw
