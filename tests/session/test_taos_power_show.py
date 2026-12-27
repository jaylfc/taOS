# SPDX-License-Identifier: AGPL-3.0-or-later
"""taos-power starts, watches and ends the screensaver picture: when it starts and what the lock does to it.

The real service (saver_rig.py) with a stub picture program. Run:
    nice -n 19 python3 -m pytest -q tests/session/test_taos_power_show.py
"""
import pathlib
import subprocess
import sys
import time

import pytest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from fake_wl_idle import wait_for  # noqa: E402
from saver_rig import Show  # noqa: E402


@pytest.fixture
def rig(tmp_path):
    made = []

    def make(program=True, **values):
        r = Show(tmp_path, program)
        made.append(r)
        r.settings(**values)
        r.start()
        return r

    yield make
    for r in made:
        r.stop()


def test_at_the_screensaver_time_the_open_picture_starts(rig):
    r = rig(require_password=30)
    r.show()
    assert r.log() == ["picture start --open"]
    names = (r.env.root / "picture.env").read_text().split()
    assert "WAYLAND_DISPLAY" in names and not [n for n in names if n.startswith("TAOS_")]
    time.sleep(4)                                       # it says it draws: it is left alone
    assert r.alive() and r.starts() == 1


def test_at_the_lock_time_lock_first_then_end_it_then_wait_for_the_lock_screen(rig):
    r = rig(require_password=2)
    r.show()
    wait_for(lambda: "picture term --open" in r.log(), what="the open picture ended")
    assert r.log().index("loginctl lock-session") < r.log().index("picture term --open")
    time.sleep(2.5)
    assert r.starts("--locked") == 0                    # nothing has said the lock screen is drawn
    r.kwin.tell("drawn")
    wait_for(lambda: r.starts("--locked") == 1, what="the locked picture")
    assert r.log()[-1] == "picture start --locked"


def test_the_open_picture_stays_until_the_lock_is_seen(rig):
    r = rig(require_password=2)
    r.kwin.tell("obey off")
    r.show()
    wait_for(lambda: r.locks() >= 2, timeout=12, what="the lock asked twice")
    assert r.alive() and "picture term --open" not in r.log()


def test_a_new_lock_screen_window_gets_the_picture_on_top_again(rig):
    r = rig(require_password=2)
    r.locked_show()
    r.kwin.tell("drawn")
    wait_for(lambda: r.starts("--locked") == 2 and r.alive(), what="made again")
    assert r.log().count("picture term --locked") == 1


def test_password_at_once_has_no_open_picture(rig):
    r = rig(require_password=0)
    wait_for(lambda: 10000 in r.comp.timeouts(), what="the timer")
    r.comp.fire(10000, "idled")
    wait_for(lambda: r.kwin.said("Lock") >= 1, what="the lock")
    time.sleep(1)
    r.kwin.tell("drawn")
    wait_for(lambda: r.starts("--locked") == 1, what="the locked picture")
    assert r.starts("--open") == 0


@pytest.mark.parametrize("mode", ["", "ignore-term"])
def test_input_ends_the_locked_picture_within_half_a_second(rig, mode):
    r = rig(require_password=2)
    r.mode(mode)
    r.locked_show()
    time.sleep(0.6)
    assert r.alive()
    started = time.monotonic()
    r.comp.input()
    wait_for(lambda: not r.alive(), timeout=3, what="the picture gone")
    assert time.monotonic() - started < 0.7             # 0.4 s for a polite end, then kill -9


def test_locked_and_quiet_the_picture_returns_after_a_minute(rig):
    r = rig(require_password=2)
    r.locked_show()
    time.sleep(0.6)
    r.comp.input()
    wait_for(lambda: not r.alive(), what="ended by input")
    wait_for(lambda: r.starts("--locked") == 2 and r.alive(), timeout=5, what="back after a quiet minute")


def test_a_lock_by_hand_shows_the_lock_screen_first(rig):
    r = rig(require_password=30)
    r.comp.input()
    r.kwin.tell("lock")
    time.sleep(0.2)
    started = time.monotonic()
    r.kwin.tell("drawn")
    wait_for(lambda: r.starts("--locked") == 1, timeout=5, what="the picture after a quiet minute")
    assert time.monotonic() - started > 0.7             # one test minute is one second


def test_unlocking_ends_the_locked_picture(rig):
    r = rig(require_password=2)
    r.locked_show()
    r.kwin.tell("unlock")
    wait_for(lambda: not r.alive(), what="ended on unlock")
    time.sleep(2)
    assert r.starts("--locked") == 1


def test_no_screensaver_no_picture(rig):
    r = rig(require_password=1, saver_start=0, display_off=10)
    wait_for(lambda: 10000 in r.comp.timeouts(), what="the display timer")
    r.comp.fire(10000, "idled")
    wait_for(lambda: "kscreen-doctor --dpms off" in r.log(), what="display off")
    r.kwin.tell("drawn")
    time.sleep(2)
    assert r.host.exists() and r.starts() == 0


# ---- a program asks to keep the screen awake: only a video ends the picture, and nothing does behind the lock ----

def hold(r, reason, app="/usr/bin/some-app"):
    return r.hold(app=app, reason=reason)


def give_back(holder):
    holder.stdin.write("uninhibit\n")
    holder.stdin.flush()
    assert holder.stdout.readline().strip() == "released"


@pytest.mark.parametrize("reason", ["Electron", "Video Wake Lock"])
def test_locked_no_request_ends_the_picture(rig, reason):
    r = rig(require_password=2)
    r.locked_show()
    hold(r, reason)
    wait_for(lambda: reason in r.status(), what="the request is known")
    time.sleep(2.5)                                     # longer than the picture's check, once a second
    assert r.alive() and r.starts("--locked") == 1


def test_not_locked_a_chat_app_keeps_neither_the_picture_nor_the_lock_away(rig):
    r = rig(require_password=2)
    hold(r, "Electron")
    wait_for(lambda: "Electron" in r.status(), what="the request is known")
    r.locked_show()
    assert r.log().index("picture start --open") < r.log().index("loginctl lock-session")


def test_locked_with_a_video_held_the_picture_starts_after_the_quiet_minute(rig):
    r = rig(require_password=30)
    hold(r, "Video Wake Lock")
    wait_for(lambda: "Video Wake Lock" in r.status(), what="the video is known")
    r.comp.input()
    r.kwin.tell("lock")
    time.sleep(0.2)
    r.kwin.tell("drawn")
    wait_for(lambda: r.starts("--locked") == 1, timeout=5, what="the picture after a quiet minute")
    time.sleep(2.5)
    assert r.alive() and r.starts("--locked") == 1


def test_not_locked_a_video_ends_the_picture_and_it_comes_back_after_the_video(rig):
    r = rig(require_password=30)
    r.show()
    video = hold(r, "Video Wake Lock")
    wait_for(lambda: not r.alive(), what="the picture ended")
    assert 10000 not in r.comp.timeouts()
    give_back(video)
    wait_for(lambda: 10000 in r.comp.timeouts(), what="the timers are back")
    r.comp.fire(10000, "idled")
    wait_for(lambda: r.starts("--open") == 2 and r.alive(), what="the picture is back")


def test_music_and_a_download_leave_the_open_picture_alone(rig):
    r = rig(require_password=30)
    r.show()
    hold(r, "Playing audio")
    hold(r, "Download in progress")
    wait_for(lambda: "Download in progress" in r.status(), what="both are known")
    time.sleep(2.5)
    assert r.alive() and r.starts() == 1
