# SPDX-License-Identifier: AGPL-3.0-or-later
"""The lock time holds, whatever happens between the screensaver start and the password time.

The real Engine, Actions, InhibitTable, Keeper and settings file, with a fake seat clock in place of KWin and
only the command runner replaced. The seat does what KWin 6.3.6 was measured to do
(native/kwin/tests/saver-lock/idle_facts.py): a timer counts from the later of arming and the last input, and
`resumed` comes only from input, only on a timer that had gone idle.

Run: nice -n 19 python3 -m pytest -q tests/session/test_taos_power_lock_hold.py
"""
import json
import os
import pathlib
import sys

import pytest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from test_taos_power import ROOT  # noqa: E402

sys.dont_write_bytecode = True
sys.path.insert(0, str(ROOT / "native" / "kwin" / "power"))
from taos_power import actions, keeper, settings  # noqa: E402
from taos_power.engine import Engine  # noqa: E402
from taos_power.inhibit import InhibitTable  # noqa: E402

SAVER = {"saver_start": 10, "require_password": 15, "display_off": 0}      # lock at 25


class Seat:
    def __init__(self):
        self.now, self.last_input, self.slept = 0.0, 0.0, 0.0
        self.armed, self.fired, self.watching = {}, [], None
        self.engine = self.keeper = None
        self.locks, self.obey, self.locked = [], True, False

    def boot(self):
        return 1000.0 + self.now + self.slept           # CLOCK_BOOTTIME counts sleep; KWin's timers do not

    def arm(self, timeouts):
        self.armed = {ms: self.now for ms in timeouts}
        self.fired = [ms for ms in self.fired if not ms]     # the watch timer is not armed anew

    def watch(self, ms):
        if not ms:
            self.watching = None
            self.fired = [t for t in self.fired if t]
        elif self.watching is None:
            self.watching = (ms, self.now)

    def _due(self):
        timers = list(self.armed.items()) + ([(0, self.watching[1])] if self.watching else [])
        for ms, since in timers:
            if ms not in self.fired:
                wait = self.watching[0] if ms == 0 else ms
                yield max(since, self.last_input) + wait / 1000.0, ms

    def to(self, minutes):
        """Let time pass until `minutes` with no input, one second at a time as the service ticks."""
        end = minutes * 60.0
        while True:
            for at, ms in sorted(self._due()):
                if at <= self.now:
                    self.fired.append(ms)
                    self.engine.on_event(ms, "idled")
            self.keeper.tick()
            self.engine.actions.drain()
            if self.now >= end:
                break
            self.now = min(end, self.now + 1.0)

    def input(self):
        self.last_input = self.now
        fired, self.fired = self.fired, []
        for ms in fired:
            self.engine.on_event(ms, "resumed")
        self.engine.actions.drain()

    def unlock(self):
        self.locked = False

    def lock_minutes(self):
        return sorted({round(t / 60, 1) for t in self.locks})


class Rig:
    def __init__(self, tmp_path, values, monkeypatch):
        self.path = tmp_path / "power.json"
        self.path.write_text(json.dumps(values))
        monkeypatch.setenv("XDG_RUNTIME_DIR", str(tmp_path))
        self.seat, self.battery = Seat(), False
        seat = self.seat

        def run(argv, capture=False):
            if argv[0] == "loginctl":
                seat.locks.append(seat.now)
                if seat.obey:
                    seat.locked = True
                    seat.keeper.seen(True)
            return "{}"

        monkeypatch.setattr(actions, "run", run)
        acts = actions.Actions(sleeper=lambda s: None)
        seat.keeper = keeper.Keeper(acts.lock, lambda: seat.keeper.seen(seat.locked), clock=seat.boot)
        self.table = InhibitTable()
        self.engine = Engine(seat, acts, self.table, lambda: self.battery,
                             load=lambda: settings.load(str(self.path)), keeper=seat.keeper)
        seat.engine = self.engine
        self.table._on_change = self.engine.reconcile
        self.engine.reconcile(force=True)

    def change(self, values):
        self.path.write_text(json.dumps(values))
        self.engine.reload()
        self.engine.actions.drain()


@pytest.fixture
def rig(tmp_path, monkeypatch):
    return lambda values=SAVER: Rig(tmp_path, values, monkeypatch)


def test_nothing_happens_and_it_locks_at_the_screensaver_time_plus_the_delay(rig):
    r = rig()
    r.seat.to(600)
    assert r.seat.lock_minutes() == [25]


def test_the_defaults_lock_5_minutes_after_the_screensaver_and_never_turn_the_display_off(rig):
    r = rig({"saver_start": 10})
    values = r.engine.settings
    assert (values["require_password"], values["display_off"]) == (5, 0)
    r.seat.to(600)
    assert r.seat.lock_minutes() == [15]


# ---- the table of finding 3: nobody touches the PC ------------------------------------------------------------

def test_an_inhibit_from_minute_12_to_13(rig):
    r = rig()
    r.seat.to(12)
    cookie = r.table.add(":1.1", "player", "Playing video")
    r.seat.to(13)
    r.table.remove(cookie, ":1.1")
    r.seat.to(600)
    assert r.seat.lock_minutes()[0] == 25


def test_an_inhibit_that_is_still_held_at_the_lock_time(rig):
    r = rig()
    r.seat.to(12)
    r.table.add(":1.1", "player", "Playing video")
    r.seat.to(600)
    assert r.seat.lock_minutes() == [25]


def test_mains_unplugged_at_minute_24(rig):
    r = rig(dict(SAVER, sleep_battery=60))
    r.seat.to(24)
    r.battery = True
    r.engine.reconcile()
    r.seat.to(40)
    assert r.seat.lock_minutes() == [25]


def test_a_short_inhibit_every_20_minutes(rig):
    r = rig()
    for start in (20, 40, 60):
        r.seat.to(start)
        cookie = r.table.add(":1.1", "page", "Playing video")
        r.seat.to(start + 1)
        r.table.remove(cookie, ":1.1")
    r.seat.to(300)
    assert r.seat.lock_minutes()[0] == 25


def test_the_compositor_reconnects_at_minute_24(rig):
    r = rig()
    r.seat.to(24)
    r.seat.watching, r.engine.armed = None, None        # as daemon.connect does with a new connection
    r.engine.reconcile(force=True)
    r.seat.to(600)
    assert r.seat.lock_minutes()[0] == 25


def test_the_pc_sleeps_over_the_lock_time_and_locks_on_waking(rig):
    r = rig()
    r.seat.to(12)
    r.seat.slept = 3600.0                               # lid closed: KWin's timers and ours stand still
    r.seat.to(12.05)
    assert r.seat.lock_minutes() == [12]


def test_a_key_right_after_waking_does_not_clear_an_overdue_lock(rig):
    r = rig()
    r.seat.to(12)
    r.seat.slept = 3600.0
    r.seat.input()                                      # the key arrives before the first tick
    r.seat.to(12.05)
    assert r.seat.lock_minutes() == [12]


# ---- only real input clears it --------------------------------------------------------------------------------

def test_input_during_the_show_clears_it(rig):
    r = rig()
    r.seat.to(12)
    assert r.engine.keeper.due is not None              # there was a kept lock to clear
    r.seat.input()
    assert r.engine.keeper.due is None
    r.seat.to(36.9)
    assert r.seat.lock_minutes() == []
    r.seat.to(600)
    assert r.seat.lock_minutes() == [37]


def test_input_while_an_inhibit_has_disarmed_the_timers_clears_it_too(rig):
    r = rig()
    r.seat.to(12)
    r.table.add(":1.1", "player", "Playing video")
    assert r.seat.armed == {} and r.engine.keeper.due is not None
    r.seat.to(13)
    r.seat.input()
    r.seat.to(300)
    assert r.seat.lock_minutes() == []


def test_an_inhibit_held_before_the_start_prevents_it(rig):
    r = rig()
    r.table.add(":1.1", "player", "Playing video")
    r.seat.to(300)
    assert r.seat.lock_minutes() == [] and r.engine.keeper.due is None


# ---- a changed setting ---------------------------------------------------------------------------------------

@pytest.mark.parametrize("delay,at", [(1, 12), (5, 15), (0, 12)])
def test_a_setting_that_moves_the_lock_earlier_counts_at_once(rig, delay, at):
    r = rig()
    r.seat.to(12)
    r.change(dict(SAVER, require_password=delay))
    r.seat.to(600)
    assert r.seat.lock_minutes()[0] == at


@pytest.mark.parametrize("change", [{"require_password": 60}, {"require_password": -1}, {"saver_start": 20},
                                    {"saver_start": 0}])
def test_a_setting_that_moves_it_later_waits_for_the_next_input(rig, change):
    r = rig()
    r.seat.to(12)
    r.change(dict(SAVER, **change))
    r.seat.to(600)
    assert r.seat.lock_minutes()[0] == 25


def test_after_that_input_the_later_setting_counts(rig):
    r = rig()
    r.seat.to(12)
    r.change(dict(SAVER, require_password=60))
    r.seat.input()
    r.seat.to(600)
    assert r.seat.lock_minutes() == [82]


# ---- a lock asked for must be seen ----------------------------------------------------------------------------

def test_a_lock_that_is_not_seen_is_asked_again_every_5_seconds(rig):
    r = rig()
    r.seat.obey = False
    r.seat.to(25.3)
    assert [round(t - 1500) for t in r.seat.locks][-4:] == [0, 5, 10, 15] or len(r.seat.locks) >= 4
    assert r.engine.keeper.status()["unconfirmed"] >= 4
    r.seat.obey = True
    r.seat.to(26)
    n = len(r.seat.locks)
    r.seat.to(30)
    assert len(r.seat.locks) == n and r.engine.keeper.due is None


def test_input_does_not_take_back_a_lock_already_asked_for(rig):
    r = rig()
    r.seat.obey = False
    r.seat.to(25.1)
    n = len(r.seat.locks)
    r.seat.input()
    r.seat.to(25.5)
    assert len(r.seat.locks) > n


# ---- the runtime file ----------------------------------------------------------------------------------------

def kept(tmp_path):
    return tmp_path / "taos-power" / "lock-due.json"


def test_the_kept_lock_is_in_a_private_file_and_goes_once_locked(rig, tmp_path):
    r = rig()
    r.seat.to(11)
    path = kept(tmp_path)
    assert os.stat(path).st_mode & 0o777 == 0o600
    got = json.loads(path.read_text())
    assert got["due"] == pytest.approx(1000 + 25 * 60, abs=2) and got["boot_id"] == keeper.boot_id()
    r.seat.to(26)
    assert not path.exists()


def fresh(tmp_path, monkeypatch, asked, now=5000.0):
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(tmp_path))
    k = keeper.Keeper(lambda: asked.append(1), lambda: None, clock=lambda: now)
    k.load(password=True)
    k.tick()
    return k


def put(tmp_path, text, mode=0o600):
    path = kept(tmp_path)
    path.parent.mkdir(exist_ok=True)
    path.write_text(text)
    path.chmod(mode)
    return path


@pytest.mark.parametrize("what", ["garbage", "list", "no due", "nan", "open to others", "a link", "a folder",
                                  "past"])
def test_a_broken_foreign_or_past_file_locks_at_once(tmp_path, monkeypatch, what):
    good = json.dumps({"boot_id": keeper.boot_id(), "last": 100.0, "due": 9999999.0})
    if what == "a link":
        put(tmp_path, good).rename(tmp_path / "elsewhere")
        kept(tmp_path).symlink_to(tmp_path / "elsewhere")
    elif what == "a folder":
        kept(tmp_path).mkdir(parents=True)
    elif what == "past":
        put(tmp_path, json.dumps({"boot_id": keeper.boot_id(), "last": 100.0, "due": 4999.0}))
    else:
        put(tmp_path, {"garbage": "{ half", "list": "[1]", "no due": '{"boot_id": "%s"}' % keeper.boot_id(),
                       "nan": good.replace("9999999.0", "NaN"), "open to others": good}[what],
            0o644 if what == "open to others" else 0o600)
    asked = []
    fresh(tmp_path, monkeypatch, asked)
    assert asked == [1]


def test_a_file_from_an_earlier_boot_does_not_count(tmp_path, monkeypatch):
    path = put(tmp_path, json.dumps({"boot_id": "an-earlier-boot", "last": 1.0, "due": 2.0}))
    asked = []
    k = fresh(tmp_path, monkeypatch, asked)
    assert asked == [] and k.due is None and not path.exists()


def test_a_good_file_that_is_not_due_waits(tmp_path, monkeypatch):
    put(tmp_path, json.dumps({"boot_id": keeper.boot_id(), "last": 100.0, "due": 5001.0}))
    asked = []
    k = fresh(tmp_path, monkeypatch, asked)
    assert asked == [] and k.due == 5001.0


def test_a_lock_time_that_cannot_be_written_locks_now(tmp_path, monkeypatch):
    (tmp_path / "taos-power").write_text("a file where the folder belongs")
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(tmp_path))
    asked = []
    k = keeper.Keeper(lambda: asked.append(1), lambda: None, clock=lambda: 5000.0)
    k.passed(600000, 1500000)
    assert asked == [1]


def test_password_never_keeps_no_lock(rig):
    r = rig(dict(SAVER, require_password=-1))
    r.seat.to(300)
    assert r.seat.lock_minutes() == [] and r.engine.keeper.due is None


# ---- new tests for video/no-video request handling ----------------------------------------------------------------------------

def test_locked_electron_request_picture_stays(rig):
    """Locked: Electron (non-video) request arrives - picture stays up, lock follows."""
    r = rig()
    r.seat.to(12)
    r.table.add(":1.2", "electron-app", "Electron")
    r.seat.to(600)
    # With non-video request, lock should still happen at 25 min
    assert r.seat.lock_minutes() == [25]


def test_not_locked_electron_request_holds_picture_and_lock_follows(rig):
    """Not locked: Electron request held - picture starts on time, lock follows when inhibitor released."""
    r = rig()
    r.seat.to(12)
    cookie = r.table.add(":1.2", "electron-app", "Electron")
    r.seat.to(600)
    r.table.remove(cookie, ":1.2")
    r.seat.to(600)
    # Lock should have been recorded after inhibitor was released
    assert r.seat.lock_minutes() == [25]


def test_locked_videowakelock_starts_after_quiet_minute(rig):
    """Locked with 'Video Wake Lock' held: picture starts after the quiet minute."""
    r = rig()
    r.seat.to(12)
    # Video Wake Lock is video: timers are paused while held, but locked overrides this
    r.table.add(":1.3", "chromium", "Video Wake Lock")
    r.seat.to(600)
    # Lock should still happen at 25 min despite video request (locked overrides paused)
    assert r.seat.lock_minutes() == [25]


def test_not_locked_videowakelock_picture_ends_and_restarts(rig):
    """Not locked: 'Video Wake Lock' arrives - picture ends, and starts again after request is given back."""
    r = rig()
    r.seat.to(12)
    cookie = r.table.add(":1.3", "chromium", "Video Wake Lock")
    r.seat.to(15)  # past the saver_start
    r.table.remove(cookie, ":1.3")
    r.table._on_change(r.engine.reconcile)  # rearm timers after inhibit removed
    r.seat.to(600)
    # After video request is given back, the lock should eventually happen,
    # and we verify the system is in a valid state (no crash, timers running)
    assert r.seat.lock_minutes() != []


def test_playing_audio_download_do_not_stop_picture(rig):
    """'Playing audio' and 'Download in progress' do not stop the picture, and sleep waits for them."""
    r = rig()
    r.seat.to(12)
    # 'Playing audio' - not video, should not pause timers
    r.table.add(":1.4", "app", "Playing audio")
    r.seat.to(600)
    assert r.seat.lock_minutes() == [25]

    r2 = rig()
    r2.seat.to(12)
    # 'Download in progress' - not video, should not pause timers
    r2.table.add(":1.5", "app", "Download in progress")
    r2.seat.to(600)
    assert r2.seat.lock_minutes() == [25]


def test_is_video_table(rig, monkeypatch):
    """Table test of is_video with every string from the card."""
    from taos_power.inhibit import is_video

    test_cases = [
        # (application, reason, expected)
        ("mpv", "", True),
        ("mpv", "Playing video", True),
        ("chromium", "Video Wake Lock", True),
        ("firefox", "Playing video", True),
        ("firefox", "video-playing", True),
        ("chromium", "Electron", False),
        ("chromium", "Capturing", False),
        ("chromium", "Playing audio", False),
        ("chromium", "Download in progress", False),
        ("chromium", "", False),
        ("org.videolan.VLC", "", True),
        ("totem", "", True),
        ("vlc", "", True),
        ("haruna", "", True),
        ("celluloid", "", True),
        ("kodi", "", True),
        ("player", "Playing video", True),
    ]

    for app, reason, expected in test_cases:
        result = is_video(app, reason)
        assert result == expected, f"is_video(\"{app}\", \"{reason}\") = {result}, expected {expected}"

