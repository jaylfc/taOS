# SPDX-License-Identifier: AGPL-3.0-or-later
"""The repairs from the security review of the screensaver lock timing. Same harness as test_taos_power_saver:
the real engine, settings file, command line and service; a fake seat or compositor; only commands are replaced.

Run: nice -n 19 python3 -m pytest -q tests/session/test_taos_power_repairs.py
"""
import fcntl
import json
import os
import pathlib
import subprocess
import sys

import pytest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from fake_wl_idle import wait_for  # noqa: E402
from test_taos_power import POWER, ROOT, stages, svc  # noqa: E402,F401
from test_taos_power_saver import env, lock_times, pretend_service, rig, started, write  # noqa: E402,F401

sys.path.insert(0, str(ROOT / "native" / "kwin" / "power"))
from taos_power import settings, state  # noqa: E402

# ---- the armed timers always match the whole plan --------------------------------------------------------------

BEFORE = {"display_off": 10, "require_password": 5, "sleep_ac": 15}


@pytest.mark.parametrize("change", [{"saver_start": 5}, {"require_password": 0}])
def test_a_change_of_actions_alone_arms_the_whole_plan_again(rig, change):
    r = rig(BEFORE)
    r.seat.to(12)
    r.change(dict(BEFORE, **change))
    r.seat.to(60)
    did = [name for _, name in r.log]
    assert "lock" in did and did.index("lock") < did.index("sleep"), r.log
    # counted again from the change at minute 12: the new lock time is 10, so it comes at 22; sleep at 27
    assert (22, "lock") in r.log and (27, "sleep") in r.log, r.log


def test_a_change_that_alters_nothing_in_the_plan_does_not_arm_again(rig):
    r = rig(BEFORE)
    r.seat.to(12)
    armed = []
    real = r.seat.arm
    r.seat.arm = lambda timeouts: (armed.append(list(timeouts)), real(timeouts))
    r.change(dict(BEFORE, keep_on_media=False, sleep_battery=30, another_key=1, beam_cpu="cores", beam_net=True))
    assert armed == []
    r.seat.to(15)
    assert r.log[-2:] == [(15, "lock"), (15, "sleep")], r.log


def test_the_running_service_arms_again_when_only_the_actions_move(svc):
    svc.env.cli("set", "require_password", "5")
    svc.env.cli("set", "sleep_ac", "15")
    svc.start()
    assert svc.comp.timeouts() == [9500, 10000, 15000]
    seen = len(svc.comp.history)
    svc.env.cli("set", "require_password", "immediately")      # the lock joins display off; the times stay
    wait_for(lambda: len(svc.comp.history) > seen and svc.comp.timeouts() == [9500, 10000, 15000], what="armed again")
    svc.comp.fire(10000, "idled")
    wait_for(lambda: "loginctl lock-session" in svc.env.calls_list(), what="the lock")


# ---- a lost require_password must never mean a later lock ------------------------------------------------------

WRITER = """import sys; sys.path.insert(0, sys.argv[1]); from taos_power import settings
for i in range(200): settings.store(sys.argv[3] + str(i), i, sys.argv[2])"""


def test_two_writers_at_the_same_time_lose_nothing(env):
    path = str(env.file)
    args = [sys.executable, "-B", "-c", WRITER, str(POWER.parent), path]
    writers = [subprocess.Popen(args + [name], env=env.env) for name in ("a", "b")]
    assert [w.wait(60) for w in writers] == [0, 0]
    data = json.loads(env.file.read_text())
    assert len(data) == 400, "%d of 400 keys survived" % len(data)


def test_the_password_choice_survives_a_screensaver_set_at_the_same_moment(env):
    lost = 0
    for _ in range(40):
        env.file.unlink(missing_ok=True)
        both = [subprocess.Popen([str(POWER), "set", k, v], env=env.env)
                for k, v in (("require_password", "immediately"), ("saver_start", "10"))]
        assert [p.wait(30) for p in both] == [0, 0]
        lost += json.loads(env.file.read_text()) != {"require_password": 0, "saver_start": 10}
    assert lost == 0, "%d of 40 rounds lost a choice" % lost


@pytest.mark.parametrize("broken", ['{"require_password": 0, broken', "[1, 2]"])
def test_a_broken_file_then_another_key_then_the_screensaver_locks_at_once(env, broken):
    write(env.file, broken)
    env.cli("set", "display_off", "30")
    env.cli("set", "saver_start", "10")
    assert env.cli("get", "require_password").stdout.strip() == "0"
    assert lock_times(env.plan()) == [600]


def test_a_password_choice_over_a_broken_file_is_the_one_made(env):
    write(env.file, "{broken")
    env.cli("set", "require_password", "15")
    assert json.loads(env.file.read_text()) == {"require_password": 15}


def test_a_write_that_fails_leaves_the_broken_file_where_it_was(tmp_path, monkeypatch):
    path = tmp_path / "power.json"
    path.write_text("{broken")

    def full(*a):
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(settings, "write_atomic", full)
    with pytest.raises(OSError):
        settings.store("display_off", 30, str(path))
    assert path.read_text() == "{broken"      # gone, it would read as "nothing chosen" and the later default


def test_a_lock_nobody_gives_back_is_an_error_and_nothing_is_written(env):
    write(env.file, {"require_password": 0})
    with open(str(env.file) + ".lock", "w") as held:
        fcntl.flock(held, fcntl.LOCK_EX)
        r = env.cli("set", "saver_start", "10", check=False)
    assert r.returncode == 1 and "could not save" in r.stderr, (r.returncode, r.stderr)
    assert json.loads(env.file.read_text()) == {"require_password": 0}
    env.cli("set", "saver_start", "10")
    assert [p.name for p in env.file.parent.iterdir()] == ["power.json"]


# ---- the service from before the update ignores saver_start: nothing may promise that lock ----------------------

NEVER = "The display stays on, so the screen never locks by itself."


def stale_services():
    gone = subprocess.Popen(["true"])
    gone.wait()
    return [pytest.param({"rules": 0}, id="old service"), pytest.param({"rules": 2}, id="15 minute service"), pytest.param({"pid": gone.pid}, id="dead service"),
            pytest.param(None, id="no service")]


@pytest.mark.parametrize("service", stale_services())
def test_no_screensaver_lock_is_promised_without_a_service_that_knows_the_rule(env, service):
    state = env.run / "taos-power" / "state.json"
    state.unlink()
    if service is not None:
        pretend_service(env, **service)
    write(env.file, {"saver_start": 10, "display_off": 0})
    plan = env.plan()
    assert lock_times(plan) == [] and plan["needs_sign_in"] is True, plan
    text = env.cli("plan").stdout
    assert NEVER in text and "Sign out and in once" in text and ": lock" not in text, text
    out = env.cli("status").stdout
    assert NEVER in out and "Sign out and in once" in out and "password 15 min later" not in out, out


def test_an_old_service_still_locks_with_the_display_and_no_warning_is_made_up(env):
    pretend_service(env, rules=0)
    write(env.file, {"saver_start": 30})
    assert stages(env.plan()) == {570: ["dim"], 600: ["lock", "display-off"]}      # what that service arms
    out = env.cli("status").stdout
    assert "Sign out and in once" in out and NEVER not in out, out


def test_a_file_without_a_screensaver_needs_no_new_service(env):
    pretend_service(env, rules=0)
    write(env.file, {"display_off": 0})
    assert env.plan() == {"stages": [], "lock_before_sleep": True}
    assert "Sign out" not in env.cli("status").stdout


def test_the_running_service_says_it_knows_the_rule(svc):
    write(svc.env.file, {"saver_start": 10, "display_off": 0})
    svc.start(armed=False)
    wait_for(lambda: svc.comp.timeouts() == [10000, 15000], what="the lock timer")
    wait_for(lambda: "Sign out" not in svc.env.cli("status").stdout, what="the service's state")
    plan = svc.env.plan()
    assert lock_times(plan) == [15] and "needs_sign_in" not in plan, plan


# ---- 10.0 means the same to the service and the page ------------------------------------------------------------

def test_a_whole_float_screensaver_time_is_that_time(env):
    write(env.file, '{"saver_start": 10.0, "display_off": 0}')
    assert lock_times(env.plan()) == [900]                             # 10, then the 5 minute password delay
    assert env.cli("get", "saver_start").stdout.strip() == "10"
    assert "saver_start" not in env.cli("status").stdout


@pytest.mark.parametrize("value", ["10.5", "-10.0", "1441.0", "1e999", "NaN"])
def test_any_other_float_is_invalid_and_locks_on_the_safe_side(env, value):
    write(env.file, '{"saver_start": %s, "display_off": 0}' % value)
    assert lock_times(env.plan()) == [600]
    assert "saver_start" in env.cli("status").stdout


# ---- a live service that has nothing armed, or another process under its id, promises nothing --------------------

def promises_nothing(env):
    plan = env.plan()
    return lock_times(plan) == [], plan, env.cli("plan").stdout, env.cli("status").stdout


def test_a_service_without_a_compositor_promises_nothing_and_says_why(env):
    pretend_service(env, engine="waiting for the compositor (cannot talk to the compositor)")
    write(env.file, {"saver_start": 10, "display_off": 0})
    none, plan, text, out = promises_nothing(env)
    assert none and plan["not_connected"] is True and "needs_sign_in" not in plan, plan
    for said in (text, out):
        assert "screen timer is not connected" in said and NEVER in said and "Sign out" not in said, said
    assert "password 15 min later" not in out, out


def test_the_running_service_without_a_compositor_promises_nothing(svc):
    write(svc.env.file, {"saver_start": 10, "display_off": 0})
    svc.env.env["WAYLAND_DISPLAY"] = "no-compositor-here"
    svc.daemon = subprocess.Popen([str(POWER), "daemon"], env=svc.env.env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    wait_for(lambda: "waiting for the compositor" in svc.env.cli("status").stdout, what="the service's state")
    plan = svc.env.plan()
    assert lock_times(plan) == [] and plan["not_connected"] is True, plan


@pytest.mark.parametrize("start", [None, 1], ids=["no start time", "another start time"])
def test_a_reused_process_id_promises_nothing(env, start):
    pretend_service(env, start=start)
    write(env.file, {"saver_start": 10, "display_off": 0})
    none, plan, text, out = promises_nothing(env)
    assert none and plan["needs_sign_in"] is True, plan
    assert "Sign out and in once" in out and "password 15 min later" not in out, out
    if start is not None:
        assert "service: not running" in out, out      # that id belongs to some other process now


def test_the_start_time_is_read_after_the_last_bracket(env):
    child = subprocess.Popen([sys.executable, "-B", "-c", "import sys\n"
                              "print(flush=True); sys.stdin.readline()\n"
                              "open('/proc/self/comm', 'w').write('a) (b 1 2')\n"
                              "print(flush=True); sys.stdin.readline()"],
                             stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
    try:
        child.stdout.readline()
        before = state.start_time(child.pid)
        child.stdin.write("\n")
        child.stdin.flush()
        child.stdout.readline()
        assert state.start_time(child.pid) == before == started(child.pid) and before > 0
    finally:
        child.communicate("\n", timeout=10)


def test_the_running_service_publishes_its_own_start_time(svc):
    svc.start()
    wait_for(lambda: (svc.env.run / "taos-power" / "state.json").exists(), what="the state file")
    data = json.loads((svc.env.run / "taos-power" / "state.json").read_text())
    assert data["pid"] == svc.daemon.pid and data["start"] == started(svc.daemon.pid)
