# SPDX-License-Identifier: AGPL-3.0-or-later
"""The open picture and input: it stays, the lock moves, and only an exit 0 after input takes the lock back.

The real service (saver_rig.py) with a stub picture program; one "minute" is one second. Run:
    nice -n 19 python3 -m pytest -q tests/session/test_taos_power_show_open.py
"""
import pathlib
import signal
import sys
import time

import pytest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from fake_wl_idle import wait_for  # noqa: E402
from test_taos_power_show import rig  # noqa: E402,F401


def up(r, settle=0.8):
    r.show()
    time.sleep(settle)                                   # the watch timer has gone idle: nobody there
    assert r.alive()


def locked_after(r, since, delay, timeout=15):
    wait_for(lambda: r.kwin.said("Lock") >= 1, timeout=timeout, what="the lock")
    took = time.monotonic() - since
    assert delay - 0.7 < took < delay + 1.7, "locked %.1f s after the last input, wanted %s" % (took, delay)


def test_a_moving_pointer_keeps_the_picture_and_moves_the_lock(rig):
    r = rig(require_password=3)
    up(r)
    first = r.due()
    r.move(1)
    assert r.alive() and r.due()[0] == pytest.approx(3, abs=0.05) and r.due()[1] > first[1] + 9
    seen = r.due()[1]
    last = r.move(4.5)                                   # longer than the lock delay and than two probes
    assert r.alive() and r.kwin.said("Lock") == 0 and r.starts() == 1 and r.due()[1] > seen + 2
    locked_after(r, last, 3)


def test_a_key_takes_the_lock_back_and_the_picture_returns_after_the_start_time(rig):
    r = rig(require_password=3)
    up(r)
    r.comp.input()
    r.act("exit 0")
    wait_for(lambda: not r.alive(), timeout=2, what="the picture gone")
    wait_for(lambda: r.due() is None, timeout=3, what="the lock taken back")
    time.sleep(4.5)
    assert r.kwin.said("Lock") == 0 and r.locks() == 0 and r.starts() == 1
    r.comp.fire(10000, "idled")
    wait_for(lambda: r.starts("--open") == 2 and r.alive(), what="the picture again")


def test_input_seen_just_after_the_exit_is_believed_too(rig):
    r = rig(require_password=8)
    up(r)
    r.act("exit 0")
    wait_for(lambda: "picture exit 0 --open" in r.log(), what="the exit")
    time.sleep(0.3)
    r.comp.input()
    wait_for(lambda: r.due() is None, timeout=3, what="the lock taken back")
    time.sleep(1.5)
    assert r.kwin.said("Lock") == 0


@pytest.mark.parametrize("what", ["exit 0 with no input", "exit 3 with input", "exit 0 long after input"])
def test_any_other_end_asks_for_the_lock(rig, what):
    r = rig(require_password=30)
    up(r)
    if what != "exit 0 with no input":
        r.comp.input()
    if what == "exit 0 long after input":
        time.sleep(3)
    r.act("exit 3" if what.startswith("exit 3") else "exit 0")
    wait_for(lambda: r.kwin.said("Lock") >= 1, timeout=4, what="the lock")


def test_with_no_password_nothing_is_kept_and_nothing_locks(rig):
    r = rig(require_password=-1)
    up(r)
    r.move(1)
    assert r.alive() and r.due() is None
    r.act("exit 0")
    time.sleep(2)
    assert r.kwin.said("Lock") == 0 and not r.alive()


@pytest.mark.parametrize("moving", [False, True])
def test_a_keep_awake_taken_while_the_picture_is_up_ends_it(rig, moving):
    r = rig(require_password=8)
    up(r)
    since = r.move(1) if moving else None
    r.comp.inhibited = True
    wait_for(lambda: not r.alive(), timeout=4, what="the show ended")
    assert r.kwin.said("Lock") == 0 and r.due() is not None
    if moving:
        locked_after(r, since, 8)


def test_a_dbus_inhibit_after_a_move_ends_it(rig):
    r = rig(require_password=30)
    up(r)
    r.move(0.5)
    r.hold()
    wait_for(lambda: not r.alive(), timeout=4, what="the show ended")


def test_the_moved_lock_holds_over_a_restart_of_the_service(rig):
    r = rig(require_password=6)
    up(r, settle=3)                                      # the first promise is now 3 s old
    since = r.move(0.3)
    time.sleep(0.5)
    r.daemon.send_signal(signal.SIGKILL)
    r.daemon.wait(5)
    r.start()
    locked_after(r, since, 6)


def test_a_shorter_password_time_counts_from_the_last_move(rig):
    r = rig(require_password=20)
    up(r)
    since = r.move(0.5)
    r.settings(require_password=4)
    wait_for(lambda: r.due() and r.due()[0] == pytest.approx(4, abs=0.05), what="tightened")
    assert r.alive()
    locked_after(r, since, 4)


def test_a_restart_still_knows_the_lock_counts_from_the_last_move(rig):
    r = rig(require_password=20)
    up(r)
    since = r.move(0.5)
    time.sleep(0.5)
    r.daemon.send_signal(signal.SIGKILL)
    r.daemon.wait(5)
    r.settings(require_password=5)                       # shortened while the service was not running
    r.start()
    locked_after(r, since, 5)


def test_mains_or_battery_changing_keeps_picture_and_time(rig):
    r = rig(require_password=8, sleep_ac=60, sleep_battery=50)
    up(r)
    since = r.move(0.5)
    time.sleep(0.6)
    for name, files in (("BAT0", {"type": "Battery"}), ("AC", {"type": "Mains", "online": "0"})):
        (r.env.supply / name).mkdir(parents=True)
        for key, value in files.items():
            (r.env.supply / name / key).write_text(value)
    r.settings(require_password=8, sleep_ac=60, sleep_battery=50)
    wait_for(lambda: 50000 in r.comp.timeouts(), what="the battery timers")
    time.sleep(1.5)
    assert r.alive() and r.due()[0] == pytest.approx(8, abs=0.05)
    locked_after(r, since, 8)


@pytest.mark.parametrize("stage", ["display_off", "sleep_ac"])
def test_display_off_and_sleep_after_a_move_end_the_picture(rig, stage):
    r = rig(**{"require_password": 6, stage: 12})
    up(r)
    since = r.move(0.5)
    time.sleep(0.6)
    r.comp.fire(12000, "idled")
    after = "kscreen-doctor --dpms off" if stage == "display_off" else "systemctl suspend"
    wait_for(lambda: after in r.log(), what=after)
    wait_for(lambda: not r.alive(), timeout=3, what="the picture ended")
    if stage == "display_off":
        assert r.log().index("picture term --open") < r.log().index(after)
        locked_after(r, since, 6)
    else:
        assert r.kwin.said("Lock") >= 1


def test_a_lock_seen_after_a_move_ends_the_open_picture(rig):
    r = rig(require_password=30)
    up(r)
    r.move(0.5)
    r.kwin.tell("lock")
    wait_for(lambda: not r.alive(), timeout=3, what="ended")
