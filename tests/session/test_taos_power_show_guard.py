# SPDX-License-Identifier: AGPL-3.0-or-later
"""The picture program misbehaving, missing, or not allowed to start; and the order at display off and sleep.

The real service (saver_rig.py) with a stub picture program. Run:
    nice -n 19 python3 -m pytest -q tests/session/test_taos_power_show_guard.py
"""
import os
import pathlib
import signal
import subprocess
import sys
import textwrap
import time

import pytest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from fake_wl_idle import wait_for  # noqa: E402
from saver_rig import Show  # noqa: E402
from test_taos_power_show import rig  # noqa: E402,F401


@pytest.mark.parametrize("mode", ["die", "hang", "silent"])
def test_an_open_picture_that_fails_locks_at_once(rig, mode):
    r = rig(require_password=30)
    r.mode(mode)
    started = time.monotonic()
    r.show()
    wait_for(lambda: r.kwin.said("Lock") >= 1, timeout=9, what="the lock")
    wait_for(lambda: not r.alive(), timeout=2, what="the failed picture gone")   # killed after the lock is asked
    if mode != "die":
        assert time.monotonic() - started > 2.5


def test_an_open_picture_that_fails_with_no_password_locks_nothing(rig):
    r = rig(require_password=-1)
    r.mode("die")
    r.show()
    wait_for(lambda: "picture died --open" in r.log(), what="the death")
    time.sleep(1.5)
    assert r.kwin.said("Lock") == 0 and r.locks() == 0


def test_a_locked_picture_that_keeps_failing_is_started_again_three_times_only(rig):
    r = rig(require_password=2)
    r.show()
    wait_for(lambda: not r.alive(), what="the open picture ended")
    r.mode("die")
    r.kwin.tell("drawn")
    wait_for(lambda: r.log().count("picture died --locked") == 4, timeout=12, what="four tries")
    time.sleep(14)                                      # past the 10 test minutes: still left alone
    assert r.starts("--locked") == 4


def test_locked_with_a_remote_display_the_check_is_once_a_quiet_minute(rig):
    r = rig(require_password=2)
    r.show()
    wait_for(lambda: not r.alive(), what="the open picture ended")
    r.attached.write_text("")
    checks = r.env.root / "checks"
    tool = r.env.root / "prefix" / "bin" / "taos-display-attached"
    tool.write_text('#!/bin/sh\necho x >> "%s"\ntest -e "%s"\n' % (checks, r.attached))
    r.kwin.tell("drawn")
    time.sleep(6)
    assert 1 <= len(checks.read_text().split()) <= 4 and r.starts("--locked") == 0


def test_no_picture_program_means_no_show_and_the_same_lock_time(rig):
    r = rig(program=False, require_password=2)
    assert "no picture program installed" in r.status()
    wait_for(lambda: 10000 in r.comp.timeouts(), what="the timer")
    started = time.monotonic()
    r.comp.fire(10000, "idled")
    wait_for(lambda: r.kwin.said("Lock") >= 1, what="the lock")
    assert 1.5 < time.monotonic() - started < 4
    assert r.starts() == 0


@pytest.mark.parametrize("what", ["full screen", "remote display"])
def test_a_full_screen_window_or_remote_display_stops_the_show_but_not_the_lock(rig, what):
    r = rig(require_password=2)
    if what == "full screen":
        r.windows.write_text('[{"id": "1", "fullscreen": false}, {"id": "2", "fullscreen": true}]')
    else:
        r.attached.write_text("")
    wait_for(lambda: 10000 in r.comp.timeouts(), what="the timer")
    started = time.monotonic()
    r.comp.fire(10000, "idled")
    wait_for(lambda: r.kwin.said("Lock") >= 1, what="the lock")
    assert time.monotonic() - started < 4 and r.starts() == 0
    wait_for(lambda: not r.kept().exists(), what="the lock seen")
    r.kwin.tell("unlock")
    time.sleep(0.5)                                     # the service hears of it, as it would long before the next show
    r.windows.write_text('[{"id": "1", "fullscreen": false}]')
    if what == "remote display":
        r.attached.unlink()
    r.comp.input()
    r.comp.fire(10000, "idled")                          # the same service does show once it is gone
    wait_for(lambda: r.starts("--open") == 1, what="the picture")


def test_an_inhibit_held_before_the_start_prevents_it(rig):
    r = rig(require_password=30)
    held = r.hold()
    wait_for(lambda: 10000 not in r.comp.timeouts(), what="timers off")
    time.sleep(1)
    assert r.starts() == 0
    held.stdin.write("uninhibit\n")
    held.stdin.flush()
    r.show()


@pytest.mark.parametrize("kind", ["dbus", "wayland"])
def test_an_inhibit_that_begins_during_the_show_ends_it_and_the_lock_still_comes(rig, kind):
    r = rig(require_password=6)
    r.show()
    started = time.monotonic()
    if kind == "dbus":
        r.hold()
    else:
        r.comp.inhibited = True
    wait_for(lambda: not r.alive(), timeout=4, what="the show ended")
    assert r.kwin.said("Lock") == 0
    wait_for(lambda: r.kwin.said("Lock") >= 1, timeout=10, what="the lock")
    assert time.monotonic() - started < 8


def test_a_display_off_in_the_same_stage_as_the_lock_keeps_the_picture_until_locked(rig):
    r = rig(require_password=2, display_off=12)
    r.kwin.tell("obey off")
    r.show()
    r.comp.fire(12000, "idled")                          # lock and display off in one stage
    wait_for(lambda: "kscreen-doctor --dpms off" in r.log(), what="display off")
    time.sleep(2)                                        # not seen locked: the picture still covers the desktop
    assert r.alive() and "picture term --open" not in r.log()
    assert r.log().index("loginctl lock-session") < r.log().index("kscreen-doctor --dpms off")


@pytest.mark.parametrize("stage", ["display_off", "sleep_ac"])
def test_the_picture_ends_before_display_off_and_sleep(rig, stage):
    r = rig(**{"require_password": -1, stage: 12})      # no lock in the same stage: see the test above
    r.show()
    wait_for(lambda: 12000 in r.comp.timeouts(), what="the stage timer")
    r.comp.fire(12000, "idled")
    after = "kscreen-doctor --dpms off" if stage == "display_off" else "systemctl suspend"
    wait_for(lambda: after in r.log(), what=after)
    assert r.log().index("picture term --open") < r.log().index(after)


def test_the_picture_ends_with_the_service(rig):
    r = rig(require_password=30)
    r.show()
    r.daemon.terminate()
    r.daemon.wait(5)
    wait_for(lambda: not r.alive(), what="ended with the service")
    assert "picture term --open" in r.log()


def test_kill_9_of_the_service_takes_the_picture_along_and_still_locks(rig):
    r = rig(require_password=4)
    r.mode("silent")        # it writes nothing, so a broken pipe cannot be what ends it
    r.show()
    r.daemon.send_signal(signal.SIGKILL)
    r.daemon.wait(5)
    wait_for(lambda: not r.alive(), timeout=2, what="the picture dying with the service")
    r.start()
    wait_for(lambda: r.kwin.said("Lock") >= 1, timeout=10, what="the lock after the restart")


def test_a_taken_door_name_does_not_stop_the_lock(tmp_path):
    squat = textwrap.dedent("""
        import dbus, dbus.service
        from dbus.mainloop.glib import DBusGMainLoop
        from gi.repository import GLib
        DBusGMainLoop(set_as_default=True)
        n = dbus.service.BusName("org.taos.Power", dbus.SessionBus())
        print("up", flush=True)
        GLib.MainLoop().run()
    """)
    r = Show(tmp_path)
    holder = subprocess.Popen([sys.executable, "-c", squat], env=r.env.env, stdout=subprocess.PIPE, text=True)
    try:
        assert holder.stdout.readline().strip() == "up"
        r.settings(require_password=1)
        r.start()
        wait_for(lambda: 10000 in r.comp.timeouts(), what="the timer")
        r.comp.fire(10000, "idled")
        wait_for(lambda: r.kwin.said("Lock") >= 1, what="the lock")
    finally:
        holder.kill()
        holder.wait()
        r.stop()


def test_the_program_is_never_taken_from_path_or_home(rig, tmp_path):
    r = rig(program=False, require_password=30)
    for folder in (r.env.stubs, r.env.root / ".local" / "bin"):
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "taos-saver-host").write_text('#!/bin/sh\necho "picture start planted" >> "%s"\n' % r.env.calls)
        os.chmod(folder / "taos-saver-host", 0o755)
    wait_for(lambda: 10000 in r.comp.timeouts(), what="the timer")
    r.comp.fire(10000, "idled")
    time.sleep(1.5)
    assert r.starts() == 0 and (r.env.run / "taos-power" / "lock-due.json").exists()
