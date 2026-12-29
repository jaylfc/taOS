"""The order readings arrive in: what ``_kept`` keeps of them one by one gives
the answer all of them would give at once. Pure functions, no server."""
from __future__ import annotations

import random

from tinyagentos.coding_live.ai_limits import MOST_KEPT, _kept, _newest_window

NOW = 1_000_000.0
FIVE = NOW + 3600
ORDERS = 300


def _one_by_one(readings: list) -> list:
    held: list = []
    for one in readings:
        held = _kept(held + [one])
        assert len(held) <= MOST_KEPT
    return held


def test_up_to_the_bound_every_order_answers_like_all_at_once():
    dice = random.Random(5161)
    for _ in range(ORDERS):
        count = dice.randint(1, MOST_KEPT)
        # Different resets inside 5 minutes; few values of use, so some are equal.
        readings = [(float(dice.choice((10, 40, 40, 60, 80, 90))), FIVE + later,
                     NOW - dice.randint(0, 999))
                    for later in dice.sample(range(0, 301), count)]
        held = _one_by_one(readings)
        assert _newest_window(held, NOW) == _newest_window(readings, NOW)
        # Later, when some or all have run out, the use and the reset still agree.
        for later in (FIVE + 100, FIVE + 200, FIVE + 400):
            assert _newest_window(held, later)[:2] == _newest_window(readings, later)[:2]


def test_past_the_bound_no_order_ever_shows_more_left():
    dice = random.Random(5161)
    readings = [(float(90 - i), FIVE + 10 * i, NOW) for i in range(30)]
    for _ in range(ORDERS):
        dice.shuffle(readings)
        held = _one_by_one(readings)
        assert _newest_window(held, NOW)[:2] == (90.0, FIVE + 290)
        # The window moves on: of all 30, the highest use still inside is 75. The
        # fallback may say more was used than that, never less.
        used, reset, _ = _newest_window(_kept(held + [(1.0, FIVE + 450, NOW)]), NOW)
        assert used >= 75
        assert reset == FIVE + 450
