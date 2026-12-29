# SPDX-License-Identifier: AGPL-3.0-or-later
"""The screensaver's timing rule: the password no longer depends on the display turning off.

  show = saver_start (0 = no screensaver); off = display_off (0 = never)
  lock = the earlier of show and off, plus require_password (never = no lock)

The command line and the service are the real ones (see test_taos_power). The engine tests drive the real Engine,
Actions, InhibitTable and settings file with a fake seat clock in place of the compositor; only the command runner
is replaced, so nothing here can lock, suspend or blank a real screen.

fixtures/taos_power_old_plans.json holds the plans the code of commit 2bc5bf7c3 (before this rule) made for a grid
of power.json files: [file text or null for no file, plan on mains, plan on battery]. "L" means lock before sleep.
It is frozen: never regenerate it from newer code.

Run: nice -n 19 python3 -m pytest -q tests/session/test_taos_power_saver.py
"""
import json
import os
import pathlib
import sys

import pytest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from fake_wl_idle import wait_for  # noqa: E402
from test_taos_power import ROOT, Env, stages, svc  # noqa: E402,F401

sys.dont_write_bytecode = True      # the hygiene test refuses __pycache__ under native/kwin
sys.path.insert(0, str(ROOT / "native" / "kwin" / "power"))
from taos_power import actions, schedule, settings  # noqa: E402
from taos_power.engine import Engine  # noqa: E402
from taos_power.inhibit import InhibitTable  # noqa: E402

OLD = json.loads((pathlib.Path(__file__).parent / "fixtures" / "taos_power_old_plans.json").read_text())


def started(pid):
    """Field 22 of /proc/<pid>/stat, or None for no such process."""
    try:
        with open("/proc/%d/stat" % pid, "rb") as f:
            data = f.read()
    except OSError:
        return None
    return int(data[data.rindex(b")") + 1:].split()[19])


def pretend_service(env, rules=3, pid=None, engine="running", start="its own"):
    """The runtime file of a running screen timer. Without it `plan` and `status` promise no screensaver lock."""
    pid = pid or os.getpid()
    state = {"pid": pid, "engine": engine, "armed_ms": [], "paused": False, "inhibitors": [], "names": {}}
    if rules:
        state["rules"] = rules
    if start == "its own":
        start = started(pid)
    if start is not None:
        state["start"] = start
    (env.run / "taos-power").mkdir(exist_ok=True)
    (env.run / "taos-power" / "state.json").write_text(json.dumps(state))


@pytest.fixture
def env(tmp_path):
    e = Env(tmp_path)
    pretend_service(e)
    return e


def write(path, values):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(values if isinstance(values, str) else json.dumps(values))


def encode(plan):
    j = plan.to_json()
    text = " ".join("%s:%s" % (s["at"], "+".join(s["actions"])) for s in j["stages"])
    return ("%s %s" % ("L" if j["lock_before_sleep"] else "-", text)).strip()


def lock_times(plan):
    return [s["at"] for s in plan["stages"] if "lock" in s["actions"]]


# ---- design test 1: display off never, the screensaver at 10, password immediately: lock at 10 ---------------

def test_display_never_with_a_screensaver_still_locks(env):
    write(env.file, {"display_off": 0, "saver_start": 10, "require_password": 0})
    assert stages(env.plan()) == {600: ["lock"]}


def test_the_running_service_locks_at_the_screensaver_time_with_display_never(svc):
    write(svc.env.file, {"display_off": 0, "saver_start": 10, "require_password": 0})
    svc.start(armed=False)
    wait_for(lambda: svc.comp.timeouts() == [10000], what="the lock timer")
    svc.comp.fire(10000, "idled")
    wait_for(lambda: "loginctl lock-session" in svc.env.calls_list(), what="the lock")
    assert not any("dpms off" in c for c in svc.env.calls_list())


def test_turning_it_on_reaches_the_running_service(svc):
    write(svc.env.file, {"display_off": 0})
    svc.start(armed=False)
    assert svc.comp.timeouts() == []
    svc.env.cli("set", "saver_start", "10")
    wait_for(lambda: svc.comp.timeouts() == [10000, 15000], what="the screensaver timer and the lock, 10 plus 5")


# ---- design test 2: a power.json without the new key keeps its plan ------------------------------------------

def test_every_old_settings_file_gives_exactly_the_old_plan(tmp_path):
    path = tmp_path / "power.json"
    wrong = []
    for text, mains, battery in OLD:
        path.unlink(missing_ok=True)
        if text is not None:
            path.write_text(text)
        values, _ = settings.load(str(path))
        got = [encode(schedule.build(values, False)), encode(schedule.build(values, True))]
        if got != [mains, battery]:
            wrong.append((text, [mains, battery], got))
    assert len(OLD) == 149
    assert not wrong, "%d plans moved, first: %s" % (len(wrong), wrong[:3])


def test_an_old_file_read_by_the_command_line_is_not_rewritten(env):
    write(env.file, {"display_off": 5, "require_password": 1})
    before = env.file.read_bytes()
    assert stages(env.plan()) == {270: ["dim"], 300: ["display-off"], 360: ["lock"]}
    env.cli("get")
    env.cli("status")
    assert env.file.read_bytes() == before


# ---- turning the screensaver on --------------------------------------------------------------------------------

def test_no_screensaver_until_it_is_chosen(env):
    assert env.cli("get", "saver_start").stdout.strip() == "0"


def test_turning_it_on_gives_5_minutes_for_the_password_and_never_turns_the_display_off(env):
    env.cli("set", "saver_start", "10")
    assert json.loads(env.file.read_text()) == {"saver_start": 10}       # nothing is written for the person
    got = json.loads(env.cli("get").stdout)
    assert (got["saver_start"], got["require_password"], got["display_off"]) == (10, 5, 0)
    assert stages(env.plan()) == {900: ["lock"]}


@pytest.mark.parametrize("delay,at", [(0, 600), (1, 660), (5, 900), (15, 1500), (60, 4200), (-1, None)])
def test_a_password_delay_the_person_set_stays(env, delay, at):
    write(env.file, {"require_password": delay})
    env.cli("set", "saver_start", "10")
    assert env.cli("get", "require_password").stdout.strip() == str(delay)
    assert lock_times(env.plan()) == ([] if at is None else [at])


def test_a_display_time_the_person_set_stays(env):
    write(env.file, {"display_off": 5})
    env.cli("set", "saver_start", "10")
    assert stages(env.plan()) == {270: ["dim"], 300: ["display-off"], 600: ["lock"]}


@pytest.mark.parametrize("before", [{}, {"require_password": 1}, {"display_off": 0}, {"display_off": 30, "sleep_ac": 60}])
def test_turning_it_off_again_brings_the_old_plan_back(env, before):
    write(env.file, before)
    old = env.plan()
    env.cli("set", "saver_start", "5")
    assert env.plan() != old
    env.cli("set", "saver_start", "never")
    assert env.plan() == old


@pytest.mark.parametrize("show,off,delay,at", [
    (10, 0, 0, 600), (10, 180, 5, 900), (30, 10, 0, 600), (30, 10, 5, 900), (10, 10, 1, 660), (1, 1440, 0, 60),
    (1440, 0, 1440, 172800), (0, 0, 0, None), (10, 0, -1, None), (0, 10, 5, 900)])
def test_the_lock_counts_from_the_earlier_of_screensaver_and_display_off(env, show, off, delay, at):
    write(env.file, {"saver_start": show, "display_off": off, "require_password": delay})
    assert lock_times(env.plan()) == ([] if at is None else [at])


def test_sleep_still_locks_first_and_never_never(env):
    write(env.file, {"saver_start": 10, "sleep_ac": 12})
    p = env.plan()
    assert stages(p)[720] == ["lock", "sleep"] and p["lock_before_sleep"] is True
    env.cli("set", "require_password", "never")
    p = env.plan()
    assert lock_times(p) == [] and stages(p)[720] == ["sleep"] and p["lock_before_sleep"] is False


def test_status_says_when_the_idle_picture_starts(env):
    assert "idle picture: off" in env.cli("status").stdout
    env.cli("set", "saver_start", "10")
    out = env.cli("status").stdout
    assert "idle picture: after 10 min, password 5 min later, display stays on" in out
    st = json.loads(env.cli("status", "--json").stdout)["settings"]
    assert (st["saver_start"], st["require_password"], st["display_off"]) == (10, 5, 0)


# ---- broken values never end in "no lock" ----------------------------------------------------------------------

@pytest.mark.parametrize("broken", ['"ten"', "-1", "-99999", "99999", "1e999", "NaN", "10.5", "true", "null", "[10]", "{}",
                                    "1" + "0" * 40])
def test_a_broken_screensaver_time_still_locks(env, broken):
    write(env.file, '{"display_off": 0, "saver_start": %s}' % broken)
    assert stages(env.plan()) == {600: ["lock"]}
    assert "saver_start" in env.cli("status").stdout


@pytest.mark.parametrize("broken", ['"soon"', "-2", "99999", "1e999", "true", "null", "15.5", "[]"])
def test_a_broken_password_delay_with_a_screensaver_locks_at_once(env, broken):
    write(env.file, '{"display_off": 0, "saver_start": 10, "require_password": %s}' % broken)
    assert lock_times(env.plan()) == [600]


@pytest.mark.parametrize("broken", ['"never"', "-1", "99999", "false", "null"])
def test_a_broken_display_time_with_a_screensaver_uses_the_shorter_default(env, broken):
    write(env.file, '{"saver_start": 30, "require_password": 0, "display_off": %s}' % broken)
    assert lock_times(env.plan()) == [600]


@pytest.mark.parametrize("text", ["not json", "[" * 100000, '{"saver_start": ' + "9" * 5000 + "}", "[10]", "\xff\xfe"])
def test_a_file_that_cannot_be_read_still_locks(env, text):
    write(env.file, text)
    assert stages(env.plan()) == {570: ["dim"], 600: ["lock", "display-off"]}


def test_turning_it_on_over_an_unreadable_file_keeps_the_immediate_password(env):
    write(env.file, '{"require_password": 0, broken')
    env.cli("set", "saver_start", "10")
    assert env.cli("get", "require_password").stdout.strip() == "0"      # what was in force, not the later 15
    assert lock_times(env.plan()) == [600]
    assert (env.file.parent / "power.json.bad").read_text() == '{"require_password": 0, broken'


# ---- the real engine on a fake seat clock ----------------------------------------------------------------------

class Seat:
    """ext-idle-notify as this service uses it: one notification per timeout, counted from the later of the last
    input and the moment it was armed."""

    def __init__(self):
        self.now, self.last_input = 0.0, 0.0
        self.armed, self.fired = {}, []
        self.moved = None                   # the timer of its own for a sleep that was held back: (ms, armed at)
        self.engine = None

    def arm(self, timeouts):
        self.armed = {ms: self.now for ms in timeouts}
        self.fired = [ms for ms in self.fired if ms == -3]

    def later(self, ms):
        self.moved = (ms, self.now)
        self.fired = [t for t in self.fired if t != -3]

    def to(self, minutes):
        """Let time pass until `minutes` on the clock, with no input."""
        end = minutes * 60.0
        while True:
            due = sorted((max(since, self.last_input) + ms / 1000.0, ms) for ms, since in self.armed.items() if ms not in self.fired)
            if self.moved and -3 not in self.fired:
                due = sorted(due + [(max(self.moved[1], self.last_input) + self.moved[0] / 1000.0, -3)])
            if not due or due[0][0] > end:
                break
            self.now, ms = due[0]
            self.fired.append(ms)
            self.engine.on_event(ms, "idled")
            self.engine.actions.drain()
        self.now = end

    def input(self):
        self.last_input = self.now
        fired, self.fired = self.fired, []
        for ms in fired:
            self.engine.on_event(ms, "resumed")
        self.engine.actions.drain()


class Rig:
    def __init__(self, path, values, monkeypatch):
        self.path, self.log = path, []
        self.seat = Seat()
        monkeypatch.setenv("XDG_RUNTIME_DIR", str(path.parent))
        names = {"loginctl": "lock", "systemctl": "sleep"}

        def run(argv, capture=False):
            if argv[0] in names:
                self.log.append((self.seat.now / 60, names[argv[0]]))
            elif "--dpms" in argv:
                self.log.append((self.seat.now / 60, "display " + argv[-1]))
            return "{}"

        monkeypatch.setattr(actions, "run", run)
        write(path, values)
        self.table = InhibitTable()
        self.engine = Engine(self.seat, actions.Actions(sleeper=lambda s: None), self.table, lambda: False,
                             load=lambda: settings.load(str(path)))
        self.seat.engine = self.engine
        self.table._on_change = self.engine.reconcile
        self.engine.reconcile(force=True)

    def change(self, values):
        write(self.path, values)
        self.engine.reload()
        self.engine.actions.drain()


@pytest.fixture
def rig(tmp_path, monkeypatch):
    return lambda values: Rig(tmp_path / "power.json", values, monkeypatch)


def test_idle_then_input_then_idle_again(rig):
    r = rig({"saver_start": 10, "display_off": 0})
    r.seat.to(12)
    assert r.log == []
    r.seat.input()                                   # input before the lock time: the count starts again
    r.seat.to(26.9)
    assert r.log == []
    r.seat.to(600)
    assert r.log == [(27, "lock")]


def test_the_display_turns_off_later_and_input_turns_it_on(rig):
    r = rig({"saver_start": 10, "display_off": 180})
    r.seat.to(200)
    assert r.log == [(15, "lock"), (180, "display off")]
    r.seat.input()
    assert r.log[-1] == (200, "display on")


def test_sleep_and_resume_lock_again_the_next_time(rig):
    r = rig({"saver_start": 10, "display_off": 0, "sleep_ac": 20})
    r.seat.to(20)
    assert r.log == [(15, "lock"), (20, "sleep")]
    r.seat.now = 500 * 60.0                          # asleep: no timer runs
    r.seat.input()
    r.seat.to(520)
    assert r.log[2:] == [(515, "lock"), (520, "sleep")]


def test_an_inhibit_holds_the_lock_back_and_releasing_it_brings_the_lock(rig):
    r = rig({"saver_start": 10, "display_off": 0})
    cookie = r.table.add(":1.1", "player", "Playing video")
    r.seat.to(300)
    assert r.log == []
    r.table.remove(cookie, ":1.1")
    r.seat.to(600)
    assert r.log == [(315, "lock")]


# ---- a request that is no video holds back sleep, and nothing else ---------------------------------------------

SLEEPS = {"saver_start": 10, "require_password": 5, "display_off": 12, "dim_before_off": False, "sleep_ac": 20}


def test_sleep_waits_for_a_download_and_comes_a_full_sleep_time_after_it(rig):
    r = rig(SLEEPS)
    cookie = r.table.add(":1.1", "browser", "Download in progress")
    r.seat.to(60)
    assert r.log == [(12, "display off"), (15, "lock")]
    r.table.remove(cookie, ":1.1")
    r.engine.reconcile()                             # the service looks again every now and then: no new count
    r.seat.to(70)
    r.engine.reconcile()
    r.seat.to(600)
    assert r.log == [(12, "display off"), (15, "lock"), (80, "sleep")]      # and the display was not turned on


def test_the_gap_between_two_songs_is_not_the_end(rig):
    r = rig(SLEEPS)
    for start in range(0, 100, 5):
        cookie = r.table.add(":1.1", "music", "Playing audio")
        r.seat.to(start + 4.9)
        r.table.remove(cookie, ":1.1")
        r.seat.to(start + 5)
    assert "sleep" not in [what for _, what in r.log]
    r.seat.to(600)
    assert r.log[-1] == (119.9, "sleep") and [what for _, what in r.log].count("sleep") == 1


def test_input_starts_the_sleep_time_again(rig):
    r = rig(SLEEPS)
    cookie = r.table.add(":1.1", "browser", "Download in progress")
    r.seat.to(30)
    r.table.remove(cookie, ":1.1")
    r.seat.to(35)
    r.seat.input()
    r.seat.to(600)
    assert [entry for entry in r.log if entry[1] == "sleep"] == [(55, "sleep")]


def test_a_call_that_ends_before_the_sleep_time_moves_only_sleep(rig):
    r = rig(SLEEPS)
    r.seat.to(13)
    cookie = r.table.add(":1.1", "call", "Capturing")
    r.seat.to(18)
    r.table.remove(cookie, ":1.1")
    r.seat.to(600)
    assert r.log == [(12, "display off"), (15, "lock"), (38, "sleep")]


def test_the_setting_off_lets_nothing_hold_sleep_back(rig):
    r = rig(dict(SLEEPS, keep_on_media=False))
    r.table.add(":1.1", "browser", "Download in progress")
    r.seat.to(600)
    assert r.log[-1] == (20, "sleep")


def test_turning_the_screensaver_on_while_idle_still_locks(rig):
    r = rig({"display_off": 0})
    r.seat.to(60)
    assert r.log == []                               # the old plan: never
    r.change({"display_off": 0, "saver_start": 10})
    r.seat.to(600)
    assert r.log == [(75, "lock")]                   # counted again from the change


def test_a_change_that_moves_no_timer_keeps_the_count(rig):
    r = rig({"saver_start": 10, "display_off": 0})
    r.seat.to(12)
    r.change({"saver_start": 10, "display_off": 0, "require_password": 5, "dim_before_off": False})
    r.seat.to(600)
    assert r.log == [(15, "lock")]


def test_a_settings_file_broken_while_idle_still_locks(rig):
    r = rig({"saver_start": 10, "display_off": 0})
    r.seat.to(12)
    r.change("{ half written")
    r.seat.to(600)
    assert r.log[0] == (22, "lock")                  # the defaults, counted from the change
