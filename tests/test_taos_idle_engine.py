from __future__ import annotations

import time

from tinyagentos.idle import IdleEngine


def test_stage_fires_with_fake_clock():
    now = [0.0]
    eng = IdleEngine(screensaver_after=1, display_off_after=2, clock=lambda: now[0])
    now[0] = 60.0
    eng.tick()
    assert eng.screensaver_active is True


def test_inhibitor_blocks():
    now = [0.0]
    eng = IdleEngine(screensaver_after=1, display_off_after=2, clock=lambda: now[0])
    eng.inhibit("media", 10)
    now[0] = 60.0
    eng.tick()
    assert eng.screensaver_active is False


def test_stream_attached_blocks():
    now = [0.0]
    eng = IdleEngine(screensaver_after=1, display_off_after=2, clock=lambda: now[0], stream_output_attached=True)
    now[0] = 60.0
    eng.tick()
    assert eng.screensaver_active is False


def test_input_dismisses_saver():
    now = [0.0]
    eng = IdleEngine(screensaver_after=1, display_off_after=2, clock=lambda: now[0])
    now[0] = 60.0
    eng.tick()
    assert eng.screensaver_active is True
    now[0] = 61.0
    eng.on_input()
    assert eng.screensaver_active is False


def test_dpms_returns_on_input():
    now = [0.0]
    eng = IdleEngine(screensaver_after=1, display_off_after=2, clock=lambda: now[0])
    now[0] = 120.0
    eng.tick()
    assert eng.display_off is True
    now[0] = 121.0
    eng.on_input()
    assert eng.display_off is False


def test_frame_rate_capped():
    from tinyagentos.idle import Screensaver

    s = Screensaver("aurora")
    assert s.frame_rate_cap <= 30
