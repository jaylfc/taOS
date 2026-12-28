# SPDX-License-Identifier: AGPL-3.0-or-later
"""taos-power: display sleep, lock and sleep settings and the idle service that carries them out.

Drives the real CLI (`taos-power get|set|plan`) and the real daemon (`taos-power daemon`) the way the
KWin session runs it, on a private session bus, against a fake compositor that speaks ext-idle-notify
and stubs for kscreen-doctor, loginctl and systemctl. Nothing here can lock, suspend or blank a real screen.

Run: nice -n 19 python3 -m pytest -q tests/session/test_taos_power.py
"""
import json
import os
import pathlib
import subprocess
import sys
import textwrap
import time

import pytest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from fake_wl_idle import FakeCompositor, wait_for  # noqa: E402

ROOT = pathlib.Path(__file__).resolve().parents[2]
POWER = ROOT / "native" / "kwin" / "power" / "taos-power"
SS = "org.freedesktop.ScreenSaver"


def _need_tool():
    assert POWER.exists(), "native/kwin/power/taos-power is not in the tree"


class Env:
    """A private home, config, runtime dir and stub tools."""

    def __init__(self, root, scale=60):
        self.root = pathlib.Path(root)
        self.config = self.root / "config"
        self.run = self.root / "run"
        self.stubs = self.root / "stubs"
        self.supply = self.root / "power_supply"
        for d in (self.config, self.run, self.stubs, self.supply):
            d.mkdir(parents=True, exist_ok=True)
        self.run.chmod(0o700)
        self.calls = self.root / "calls.log"
        self.calls.touch()
        for name in ("kscreen-doctor", "loginctl", "systemctl"):
            p = self.stubs / name
            body = '#!/bin/sh\necho "%s $*" >> "%s"\n' % (name, self.calls)
            if name == "kscreen-doctor":
                body += 'case "$1" in -j) echo \'{"outputs":[{"name":"DP-1","connected":true},{"name":"HDMI-9","connected":false}]}\';; esac\n'
            if name == "loginctl":
                body += 'case "$1" in show-session) echo no;; esac\n'
            p.write_text(body)
            p.chmod(0o755)
        self.env = dict(
            os.environ, HOME=str(self.root), XDG_CONFIG_HOME=str(self.config), XDG_RUNTIME_DIR=str(self.run),
            XDG_DATA_HOME=str(self.root / "data"), XDG_CACHE_HOME=str(self.root / "cache"), TMPDIR=str(self.root),
            PATH="%s:%s" % (self.stubs, os.environ["PATH"]), TAOS_POWER_SUPPLY_ROOT=str(self.supply),
            TAOS_POWER_SECONDS_PER_MINUTE=str(scale), PYTHONDONTWRITEBYTECODE="1", WAYLAND_DISPLAY="wayland-test",
            LC_ALL="C.UTF-8")
        self.env.pop("TAOS_POWER_CONFIG", None)
        self.env.pop("DBUS_SESSION_BUS_ADDRESS", None)
        self.env.pop("SWAYSOCK", None)

    @property
    def file(self):
        return self.config / "taos" / "power.json"

    def cli(self, *args, check=True):
        _need_tool()
        r = subprocess.run([str(POWER), *args], env=self.env, capture_output=True, text=True, timeout=30)
        if check:
            assert r.returncode == 0, (args, r.stdout, r.stderr)
        return r

    def plan(self, *args):
        return json.loads(self.cli("plan", "--json", *args).stdout)

    def calls_list(self):
        return self.calls.read_text().splitlines()


@pytest.fixture
def env(tmp_path):
    return Env(tmp_path)


def stages(plan):
    """{seconds: [actions]}"""
    return {s["at"]: s["actions"] for s in plan["stages"]}


# ---- the settings -> idle timers mapping ------------------------------------------------------------

def test_defaults_display_off_after_10_minutes_and_lock_with_it(env):
    s = stages(env.plan())
    assert s == {570: ["dim"], 600: ["lock", "display-off"]}, s


@pytest.mark.parametrize("minutes", [1, 2, 5, 10, 15, 30, 60])
def test_display_off_choices_become_seconds(env, minutes):
    env.cli("set", "display_off", str(minutes))
    s = stages(env.plan())
    assert s[minutes * 60] == ["lock", "display-off"]
    assert env.plan()["lock_before_sleep"] is True


def test_never_means_no_timeout_for_display_lock_and_sleep(env):
    env.cli("set", "sleep_ac", "30")                       # off the default first, so "never" really changes something
    assert 1800 in stages(env.plan())
    env.cli("set", "display_off", "never")
    env.cli("set", "sleep_ac", "never")
    p = env.plan()
    assert p["stages"] == [], p
    assert env.cli("get", "display_off").stdout.strip() == "0"


def test_require_password_never_schedules_no_lock_anywhere(env):
    env.cli("set", "require_password", "never")
    p = env.plan()
    env.cli("set", "sleep_ac", "15")
    p2 = env.plan()
    flat = [a for st in p["stages"] + p2["stages"] for a in st["actions"]]
    assert "lock" not in flat and p["lock_before_sleep"] is False


def test_require_password_after_delay_locks_later_than_display_off(env):
    env.cli("set", "require_password", "5")
    s = stages(env.plan())
    assert s[600] == ["display-off"] and s[900] == ["lock"], s


def test_sleep_after_adds_a_suspend_stage(env):
    env.cli("set", "sleep_ac", "30")
    s = stages(env.plan())
    assert s[1800] == ["sleep"], s          # the default lock already happened at 10 minutes


def test_sleep_before_the_lock_delay_locks_first(env):
    env.cli("set", "require_password", "15")
    env.cli("set", "sleep_ac", "15")
    s = stages(env.plan())
    assert s[900] == ["lock", "sleep"], s   # never wake from sleep unlocked
    env.cli("set", "display_off", "never")
    assert stages(env.plan()) == {900: ["lock", "sleep"]}


def test_sleep_defaults_to_never_on_both_supplies(env):
    assert env.cli("get", "sleep_ac").stdout.strip() == "0"
    assert env.cli("get", "sleep_battery").stdout.strip() == "0"
    for supply in ("ac", "battery"):
        assert stages(env.plan("--power", supply)) == {570: ["dim"], 600: ["lock", "display-off"]}


def test_sleep_uses_the_battery_value_on_battery(env):
    env.cli("set", "sleep_ac", "20")                       # moved off the default so AC and battery differ
    env.cli("set", "sleep_battery", "5")
    ac = stages(env.plan("--power", "ac"))
    assert ac[1200] == ["sleep"] and 300 not in ac
    assert stages(env.plan("--power", "battery"))[300] == ["lock", "sleep"]   # sleeps before the 10 minute lock


def test_dim_off_removes_the_dim_stage(env):
    env.cli("set", "dim_before_off", "off")
    assert stages(env.plan()) == {600: ["lock", "display-off"]}


def test_one_minute_display_off_does_not_dim(env):
    env.cli("set", "display_off", "1")
    assert "dim" not in [a for st in env.plan()["stages"] for a in st["actions"]]


# ---- the settings file: the CLI is the agent path ---------------------------------------------------

def test_set_get_roundtrip_keeps_unknown_keys_and_writes_atomically(env):
    env.file.parent.mkdir(parents=True)
    env.file.write_text('{"future_key": [1, 2]}')
    env.cli("set", "require_password", "15")
    data = json.loads(env.file.read_text())
    assert data["require_password"] == 15 and data["future_key"] == [1, 2]
    assert json.loads(env.cli("get").stdout)["require_password"] == 15
    assert [p.name for p in env.file.parent.iterdir()] == ["power.json"]   # no temp file left


@pytest.mark.parametrize("key,value", [("display_off", "7x"), ("display_off", "-3"), ("require_password", "soon"),
                                       ("sleep_ac", "99999"), ("dim_before_off", "maybe"), ("nope", "1")])
def test_bad_values_are_refused_and_change_nothing(env, key, value):
    env.cli("set", "display_off", "5")
    before = env.file.read_text()
    r = env.cli("set", key, value, check=False)
    assert r.returncode != 0 and r.stderr.strip()
    assert env.file.read_text() == before


def test_corrupt_file_gives_defaults_and_the_error_is_reported_not_hidden(env):
    env.file.parent.mkdir(parents=True)
    env.file.write_text("not json")
    assert stages(env.plan()) == {570: ["dim"], 600: ["lock", "display-off"]}
    assert "power.json" in env.cli("status").stdout


def test_an_invalid_value_keeps_the_file_and_only_that_key_falls_back(env):
    env.file.parent.mkdir(parents=True)
    env.file.write_text('{"display_off": 99999, "sleep_ac": 20, "future_key": {"a": 1}}')
    p = env.plan()
    assert stages(p) == {570: ["dim"], 600: ["lock", "display-off"], 1200: ["sleep"]}, p   # display_off falls back to 10; sleep_ac 20 is honoured
    assert "display_off" in env.cli("status").stdout and "power.json" in env.cli("status").stdout
    env.cli("set", "require_password", "5")
    data = json.loads(env.file.read_text())
    assert data == {"display_off": 99999, "sleep_ac": 20, "future_key": {"a": 1}, "require_password": 5}, data
    assert [p.name for p in env.file.parent.iterdir()] == ["power.json"]    # nothing moved aside


def test_an_unparseable_file_is_moved_aside_not_overwritten(env):
    env.file.parent.mkdir(parents=True)
    env.file.write_text("{ not json")
    env.cli("set", "display_off", "5")
    assert (env.file.parent / "power.json.bad").read_text() == "{ not json"
    assert json.loads(env.file.read_text()) == {"display_off": 5, "require_password": 0}    # not known: at once


def test_status_reports_battery_only_when_one_exists(env):
    assert json.loads(env.cli("status", "--json").stdout)["has_battery"] is False
    bat = env.supply / "BAT0"
    bat.mkdir()
    (bat / "type").write_text("Battery\n")
    ac = env.supply / "AC"
    ac.mkdir()
    (ac / "type").write_text("Mains\n")
    (ac / "online").write_text("0\n")
    st = json.loads(env.cli("status", "--json").stdout)
    assert st["has_battery"] is True and st["on_battery"] is True


def test_the_installed_layout_runs_and_the_session_starts_it(tmp_path):
    """install.sh into an empty root, then the installed launcher: what the desktop really runs."""
    root = tmp_path / "root"
    r = subprocess.run([str(ROOT / "native/kwin/install.sh"), "--destdir", str(root)], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    kwin = root / "opt/taos/kwin"
    e = Env(tmp_path / "home")
    p = subprocess.run([str(kwin / "session-bin/taos-power"), "plan", "--json"], env=e.env, capture_output=True, text=True)
    assert p.returncode == 0, p.stderr
    assert json.loads(p.stdout)["stages"][-1]["actions"] == ["lock", "display-off"]
    shell_env = (kwin / "shell.env").read_text()
    assert " taos-power " in shell_env and "TAOS_SHELL_ARGS_TAOS_POWER=daemon" in shell_env
    session = (kwin / "bin/taos-kwin-session").read_text()
    assert "restart taos-display-sleep-stopgap" not in session          # the hand-placed swayidle service is only stopped
    assert "stop taos-display-sleep-stopgap" in session
    assert not list((kwin / "lib").rglob("__pycache__"))


def test_the_session_turns_the_kde_screen_locker_autolock_off(tmp_path):
    """kscreenlocker locks by itself after 5 minutes by default: Never would not mean never."""
    root = tmp_path / "root"
    subprocess.run([str(ROOT / "native/kwin/install.sh"), "--destdir", str(root)], check=True, capture_output=True)
    cfg = tmp_path / "cfg"
    cfg.mkdir()
    env = dict(os.environ, TAOS_KWIN_PREFIX=str(root / "opt/taos/kwin"), XDG_CONFIG_HOME=str(cfg))
    subprocess.run([str(root / "opt/taos/kwin/bin/taos-kwin-seed")], env=env, check=True, capture_output=True)
    text = (cfg / "kscreenlockerrc").read_text()
    assert "[Daemon]" in text and "Autolock=false" in text and "LockOnResume=true" in text


def test_lock_now_runs_loginctl_lock_session(env):
    env.cli("lock")
    assert env.calls_list() == ["loginctl lock-session"]


# ---- the running service ------------------------------------------------------------------------------

HOLDER = textwrap.dedent('''
    import sys, dbus
    from dbus.mainloop.glib import DBusGMainLoop
    from gi.repository import GLib
    DBusGMainLoop(set_as_default=True)
    bus = dbus.SessionBus()
    path, name, ifname, add, release, app, reason = sys.argv[1:8]
    iface = dbus.Interface(bus.get_object(name, path), ifname)
    args = (dbus.UInt32(4), app, reason) if add == "AddInhibition" else (app, reason)
    cookie = getattr(iface, add)(*args)
    print(int(cookie), flush=True)
    def on_stdin(fd, cond):
        line = sys.stdin.readline().strip()
        if line == "uninhibit":
            getattr(iface, release)(cookie); print("released", flush=True)
            return True
        loop.quit(); return False
    GLib.io_add_watch(sys.stdin.fileno(), GLib.IO_IN | GLib.IO_HUP, on_stdin)
    loop = GLib.MainLoop(); loop.run()
''')


class Service:
    def __init__(self, tmp_path):
        _need_tool()
        self.env = Env(tmp_path, scale=1)       # one second a "minute": 10 s timers, nothing waits that long
        self.bus = subprocess.Popen(["dbus-daemon", "--session", "--nofork", "--print-address=1"],
                                    stdout=subprocess.PIPE, text=True, env=self.env.env)
        self.address = self.bus.stdout.readline().strip()
        assert self.address.startswith("unix:"), self.address
        self.env.env["DBUS_SESSION_BUS_ADDRESS"] = self.address
        self.comp = FakeCompositor(str(self.env.run / "wayland-test"))
        self.holders = []
        self.daemon = None

    def start(self, armed=True):
        self.daemon = subprocess.Popen([str(POWER), "daemon"], env=self.env.env, stdout=subprocess.PIPE,
                                       stderr=subprocess.STDOUT, text=True)
        if armed:
            wait_for(lambda: self.comp.timeouts(), what="the service to arm its idle timers")
        else:
            wait_for(lambda: self.comp.clients >= 1, what="the service to connect")
        wait_for(lambda: self.owner(SS), what="the ScreenSaver name")

    def owner(self, name):
        r = subprocess.run(["gdbus", "call", "--session", "--dest", "org.freedesktop.DBus", "--object-path", "/org/freedesktop/DBus",
                            "--method", "org.freedesktop.DBus.NameHasOwner", name], env=self.env.env, capture_output=True, text=True)
        return "true" in r.stdout

    def hold(self, name=SS, path="/org/freedesktop/ScreenSaver", iface=SS, add="Inhibit", release="UnInhibit",
             app="chromium", reason="Video Wake Lock"):
        p = subprocess.Popen([sys.executable, "-c", HOLDER, path, name, iface, add, release, app, reason], env=self.env.env, stdin=subprocess.PIPE,
                             stdout=subprocess.PIPE, text=True)
        p.cookie = int(p.stdout.readline())
        self.holders.append(p)
        return p

    def stop(self):
        for h in self.holders:
            if h.poll() is None:
                h.kill()
                h.wait()
        if self.daemon:
            self.daemon.terminate()
            try:
                self.daemon.wait(5)
            except subprocess.TimeoutExpired:
                self.daemon.kill()
                self.daemon.wait()
        self.comp.close()
        self.bus.terminate()
        self.bus.wait(5)


@pytest.fixture
def svc(tmp_path):
    s = Service(tmp_path)
    yield s
    s.stop()


def test_service_arms_timers_from_the_settings_file(svc):
    svc.env.cli("set", "display_off", "5")
    svc.start()
    assert svc.comp.timeouts() == [4500, 5000]       # dim half a second early, then lock and display off


def test_never_arms_no_timer_at_all(svc):
    svc.env.cli("set", "display_off", "never")
    svc.start(armed=False)
    time.sleep(0.5)
    assert svc.comp.timeouts() == []
    assert svc.daemon.poll() is None                  # idle with nothing to do is not a crash


def test_settings_change_is_picked_up_without_a_restart(svc):
    svc.start()
    assert svc.comp.timeouts() == [9500, 10000]
    pid = svc.daemon.pid
    svc.env.cli("set", "display_off", "2")
    wait_for(lambda: svc.comp.timeouts() == [1500, 2000], what="the new timers")
    svc.env.cli("set", "display_off", "never")
    wait_for(lambda: svc.comp.timeouts() == [], what="all timers gone")
    assert svc.daemon.pid == pid and svc.daemon.poll() is None


def test_idle_runs_lock_then_display_off_and_input_turns_the_display_on(svc):
    svc.start()
    svc.comp.fire(10000, "idled")
    wait_for(lambda: any("dpms off" in c for c in svc.env.calls_list()), what="display off")
    calls = [c for c in svc.env.calls_list() if "lock-session" in c or "dpms" in c]
    assert calls == ["loginctl lock-session", "kscreen-doctor --dpms off"], calls
    svc.comp.fire(10000, "resumed")
    wait_for(lambda: any("dpms on" in c for c in svc.env.calls_list()), what="display on")


def test_dim_then_input_restores_the_brightness(svc):
    svc.start()
    svc.comp.fire(9500, "idled")
    wait_for(lambda: any("brightness" in c for c in svc.env.calls_list()), what="dim")
    assert "kscreen-doctor output.DP-1.brightness.30" in svc.env.calls_list()
    assert not any("HDMI-9" in c for c in svc.env.calls_list())          # only connected outputs
    svc.comp.fire(9500, "resumed")
    wait_for(lambda: "kscreen-doctor output.DP-1.brightness.100" in svc.env.calls_list(), what="brightness restored")


def test_a_dim_left_by_a_dead_service_is_undone_at_start(svc):
    left = svc.env.run / "taos-power"
    left.mkdir()
    (left / "dimmed.json").write_text('["DP-1"]')
    svc.start()
    wait_for(lambda: "kscreen-doctor output.DP-1.brightness.100" in svc.env.calls_list(), what="the leftover dim undone")
    assert not (left / "dimmed.json").exists()


def test_a_dim_that_no_output_accepts_is_not_remembered(svc):
    (svc.env.stubs / "kscreen-doctor").write_text(
        '#!/bin/sh\necho "kscreen-doctor $*" >> "%s"\ncase "$1" in -j) echo \'{"outputs":[{"name":"DP-1","connected":true}]}\';; output.*) exit 1;; esac\n' % svc.env.calls)
    svc.start()
    svc.comp.fire(9500, "idled")
    wait_for(lambda: any("brightness.30" in c for c in svc.env.calls_list()), what="the dim attempt")
    time.sleep(0.3)
    assert not (svc.env.run / "taos-power" / "dimmed.json").exists()      # nothing to undo later


def test_a_slow_display_command_never_holds_up_an_inhibit_answer(svc):
    """KWin forwards a browser's Inhibit to us and waits; the answer must not wait for kscreen-doctor."""
    svc.start()
    (svc.env.stubs / "kscreen-doctor").write_text('#!/bin/sh\nsleep 4\n')
    svc.comp.fire(10000, "idled")                         # lock, then a 4 second dpms off on the worker
    time.sleep(0.5)
    t = time.time()
    svc.hold()
    assert time.time() - t < 2.0, "the Inhibit call waited for the display command"


def test_sleep_stage_suspends_the_computer(svc):
    svc.env.cli("set", "display_off", "never")
    svc.env.cli("set", "sleep_ac", "3")
    svc.start()
    svc.comp.fire(3000, "idled")
    wait_for(lambda: "systemctl suspend" in svc.env.calls_list(), what="suspend")
    assert svc.env.calls_list().index("loginctl lock-session") < svc.env.calls_list().index("systemctl suspend")


PA = "org.kde.Solid.PowerManagement.PolicyAgent"
INHIBIT_FACES = [
    (SS, "/org/freedesktop/ScreenSaver", SS, "Inhibit", "UnInhibit"),                        # Chromium, Firefox
    (SS, "/ScreenSaver", SS, "Inhibit", "UnInhibit"),                                         # KDE clients
    ("org.freedesktop.PowerManagement", "/org/freedesktop/PowerManagement/Inhibit",
     "org.freedesktop.PowerManagement.Inhibit", "Inhibit", "UnInhibit"),                      # older players
    (PA, "/org/kde/Solid/PowerManagement/PolicyAgent", PA, "AddInhibition", "ReleaseInhibition"),  # kscreenlocker's forward
]


@pytest.mark.parametrize("name,path,iface,add,release", INHIBIT_FACES)
def test_an_inhibit_pauses_the_timers_and_releasing_resumes_them(svc, name, path, iface, add, release):
    svc.start()
    assert svc.comp.timeouts() == [9500, 10000]
    h = svc.hold(name, path, iface, add, release)
    wait_for(lambda: svc.comp.timeouts() == [], what="timers paused while a video plays")
    h.stdin.write("uninhibit\n")
    h.stdin.flush()
    wait_for(lambda: svc.comp.timeouts() == [9500, 10000], what="timers back after UnInhibit")


def test_a_request_that_is_no_video_pauses_nothing_and_status_names_both(svc):
    svc.start()
    svc.hold(app="/usr/bin/claude-desktop", reason="Electron")
    wait_for(lambda: "held by /usr/bin/claude-desktop (other): Electron" in svc.env.cli("status").stdout, what="the request in status")
    assert "paused by a video: no (1 held)" in svc.env.cli("status").stdout
    assert svc.comp.timeouts() == [9500, 10000]
    svc.hold()
    wait_for(lambda: "held by chromium (video): Video Wake Lock" in svc.env.cli("status").stdout, what="the video in status")
    assert svc.comp.timeouts() == []


def test_a_download_holds_sleep_back_until_a_full_sleep_time_after_it_ends(svc):
    svc.env.cli("set", "display_off", "never")
    svc.env.cli("set", "sleep_ac", "2")
    svc.comp.auto_below = 5000                  # the compositor counts by itself: two seconds to sleep
    svc.start()
    h = svc.hold(app="browser", reason="Download in progress")
    wait_for(lambda: "loginctl lock-session" in svc.env.calls_list(), what="the lock, on time")
    time.sleep(1)
    assert "systemctl suspend" not in svc.env.calls_list()
    h.stdin.write("uninhibit\n")
    h.stdin.flush()
    assert h.stdout.readline().strip() == "released"
    ended = time.monotonic()
    wait_for(lambda: "systemctl suspend" in svc.env.calls_list(), what="sleep after the download")
    assert time.monotonic() - ended > 1.5


def test_a_crashed_client_cannot_keep_the_screen_on_forever(svc):
    svc.start()
    h = svc.hold()
    wait_for(lambda: svc.comp.timeouts() == [], what="paused")
    h.kill()
    h.wait()
    wait_for(lambda: svc.comp.timeouts() == [9500, 10000], what="timers back after the client died")


def test_two_inhibits_need_both_released(svc):
    svc.start()
    a, b = svc.hold(), svc.hold()
    assert a.cookie != b.cookie
    wait_for(lambda: svc.comp.timeouts() == [], what="paused")
    a.stdin.write("uninhibit\n")
    a.stdin.flush()
    time.sleep(0.6)
    assert svc.comp.timeouts() == []
    b.stdin.write("uninhibit\n")
    b.stdin.flush()
    wait_for(lambda: svc.comp.timeouts() == [9500, 10000], what="resumed after the last release")


def test_keep_display_on_while_media_plays_off_ignores_inhibits(svc):
    svc.env.cli("set", "keep_on_media", "off")
    svc.start()
    svc.hold()
    time.sleep(0.8)
    assert svc.comp.timeouts() == [9500, 10000]


def test_turning_the_media_setting_on_applies_to_an_inhibit_already_held(svc):
    svc.env.cli("set", "keep_on_media", "off")
    svc.start()
    svc.hold()
    svc.env.cli("set", "keep_on_media", "on")
    wait_for(lambda: svc.comp.timeouts() == [], what="the held inhibit now counts")


def test_service_survives_the_compositor_restarting(svc):
    svc.start()
    svc.comp.drop_client()
    wait_for(lambda: svc.comp.clients >= 2 and svc.comp.timeouts() == [9500, 10000], what="re-armed on a new connection")
    assert svc.daemon.poll() is None


def test_a_foreign_screensaver_owner_does_not_crash_the_service(svc):
    """KWin's own kscreenlocker may already own the name: the service must not steal it nor die."""
    squat = subprocess.Popen([sys.executable, "-c", textwrap.dedent('''
        import dbus, dbus.service
        from dbus.mainloop.glib import DBusGMainLoop
        from gi.repository import GLib
        DBusGMainLoop(set_as_default=True)
        bus = dbus.SessionBus()
        n = dbus.service.BusName("org.freedesktop.ScreenSaver", bus)
        print("up", flush=True)
        GLib.MainLoop().run()
    ''')], env=svc.env.env, stdout=subprocess.PIPE, text=True)
    try:
        assert squat.stdout.readline().strip() == "up"
        svc.daemon = subprocess.Popen([str(POWER), "daemon"], env=svc.env.env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        wait_for(lambda: svc.comp.timeouts() == [9500, 10000], what="timers still armed")
        time.sleep(0.5)
        assert svc.daemon.poll() is None
        assert "screensaver" in svc.env.cli("status").stdout.lower()
    finally:
        squat.kill()
        squat.wait()


def test_resume_during_lock_settle_cancels_pending_sleep(tmp_path):
    """User activity during the settle window after lock must cancel pending suspend."""
    s = Service(tmp_path)
    s.env.env["TAOS_POWER_SECONDS_PER_MINUTE"] = "60"      # 1.0 s settle between lock and suspend
    try:
        s.env.cli("set", "display_off", "never")
        s.env.cli("set", "sleep_ac", "5")
        s.start()
        s.comp.fire(300000, "idled")
        wait_for(lambda: "loginctl lock-session" in s.env.calls_list(), what="lock-session started")
        s.comp.fire(300000, "resumed")                     # user moved mouse during the 1 s settle
        time.sleep(1.3)
        assert "systemctl suspend" not in s.env.calls_list(), s.env.calls_list()
    finally:
        s.stop()


def test_foreign_screensaver_with_policy_agent_logs_forwarding(svc):
    """On KWin, kscreenlocker owns ScreenSaver and forwards inhibits to PolicyAgent."""
    squat = subprocess.Popen([sys.executable, "-c", textwrap.dedent('''
        import dbus, dbus.service
        from dbus.mainloop.glib import DBusGMainLoop
        from gi.repository import GLib
        DBusGMainLoop(set_as_default=True)
        bus = dbus.SessionBus()
        n = dbus.service.BusName("org.freedesktop.ScreenSaver", bus)
        print("up", flush=True)
        GLib.MainLoop().run()
    ''')], env=svc.env.env, stdout=subprocess.PIPE, text=True)
    try:
        assert squat.stdout.readline().strip() == "up"
        svc.daemon = subprocess.Popen([str(POWER), "daemon"], env=svc.env.env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        wait_for(lambda: svc.comp.timeouts() == [9500, 10000], what="timers armed")
        svc.daemon.terminate()
        out, _ = svc.daemon.communicate(timeout=5)
        svc.daemon = None
        assert "not seen here" not in out.lower(), out
        assert "policyagent" in out.lower(), out
    finally:
        squat.kill()
        squat.wait()


def test_inhibit_service_watches_name_owner_before_requesting_names():
    """NameOwnerChanged must be subscribed before request_name so early disconnects cannot leak cookies."""
    sys.path.insert(0, str(ROOT / "native" / "kwin" / "power"))
    from taos_power import dbus_service
    from taos_power.inhibit import InhibitTable

    events = []

    class FakeBus:
        def _register_object_path(self, *args, **kwargs):
            pass

        def add_signal_receiver(self, *args, **kwargs):
            events.append("watch")

        def request_name(self, name, flags=0):
            events.append(("request", name))
            return dbus_service.PRIMARY_OWNER

    old_init = dbus_service._Face.__init__
    dbus_service._Face.__init__ = lambda self, bus, path, table: setattr(self, "table", table)
    try:
        dbus_service.InhibitService(FakeBus(), InhibitTable(), lambda: None)
    finally:
        dbus_service._Face.__init__ = old_init

    assert events and events[0] == "watch", events

