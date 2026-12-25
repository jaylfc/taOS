# SPDX-License-Identifier: AGPL-3.0-or-later
"""The kept lock in the real `taos-power daemon`: restarts, KWin's lock state, and locking on sleep.

The real service on a private session bus, the fake compositor for idle timers and fake_kwin.py for KWin's
screen locker and scripting. One "minute" is one second.

Run: nice -n 19 python3 -m pytest -q tests/session/test_taos_power_lock_service.py
"""
import json
import pathlib
import queue
import subprocess
import sys
import threading
import time

import pytest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from fake_wl_idle import wait_for  # noqa: E402
from test_taos_power import Service  # noqa: E402

HERE = pathlib.Path(__file__).resolve().parent


class FakeKWin:
    def __init__(self, env, obey=True):
        self.p = subprocess.Popen([sys.executable, str(HERE / "fake_kwin.py"), *(["obey"] if obey else [])],
                                  env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
        self.lines, self.q = [], queue.Queue()
        threading.Thread(target=lambda: [self.q.put(line.strip()) for line in self.p.stdout], daemon=True).start()
        wait_for(lambda: self.said("up"), what="the fake KWin")

    def said(self, word):
        while not self.q.empty():
            self.lines.append(self.q.get())
        return sum(line.split()[:1] == [word] for line in self.lines)

    def tell(self, order):
        self.p.stdin.write(order + "\n")
        self.p.stdin.flush()

    def stop(self):
        self.p.kill()
        self.p.wait()


class Rig(Service):
    def __init__(self, tmp_path, obey=True):
        super().__init__(tmp_path)
        self.kwin = FakeKWin(self.env.env, obey)
        self.log = None

    def locks(self):
        return self.env.calls_list().count("loginctl lock-session")

    def kept(self):
        return self.env.run / "taos-power" / "lock-due.json"

    def settings(self, **values):
        self.env.file.parent.mkdir(parents=True, exist_ok=True)
        self.env.file.write_text(json.dumps(dict({"saver_start": 10, "display_off": 0}, **values)))

    def show_starts(self):
        """The screensaver start passes."""
        wait_for(lambda: 10000 in self.comp.timeouts(), what="the screensaver timer")
        self.comp.fire(10000, "idled")
        wait_for(self.kept().exists, what="the kept lock")

    def kill(self):
        self.daemon.kill()
        self.daemon.wait()
        clients = self.comp.clients
        self.daemon = None
        return clients

    def stop(self):
        self.kwin.stop()
        super().stop()


@pytest.fixture
def rig(tmp_path):
    made = []

    def make(obey=True, **values):
        r = Rig(tmp_path, obey)
        made.append(r)
        r.settings(**values)
        r.start(armed=False)
        return r

    yield make
    for r in made:
        r.stop()


@pytest.mark.parametrize("minute", [12, 14])
def test_a_restart_does_not_move_the_lock(rig, minute):
    r = rig(require_password=5)
    r.show_starts()
    started = time.monotonic()
    time.sleep(minute - 10)
    assert r.locks() == 0
    r.kill()
    r.start(armed=False)
    wait_for(lambda: r.locks() >= 1, timeout=10, what="the kept lock")
    assert 4.0 <= time.monotonic() - started <= 6.5


def test_a_lock_that_fell_due_while_the_service_was_dead_comes_at_once(rig):
    r = rig(require_password=2)
    r.show_starts()
    r.kill()
    time.sleep(2.5)
    assert r.locks() == 0
    started = time.monotonic()
    r.start(armed=False)
    wait_for(lambda: r.locks() >= 1, what="the lock at start")
    assert time.monotonic() - started < 3


def test_input_during_the_show_clears_the_kept_lock(rig):
    r = rig(require_password=3)
    r.show_starts()
    r.comp.fire(10000, "resumed")
    wait_for(lambda: not r.kept().exists(), what="the kept lock cleared")
    time.sleep(3.5)
    assert r.locks() == 0


def test_the_lock_is_asked_of_kwin_and_seen(rig):
    r = rig(require_password=1)
    r.show_starts()
    wait_for(lambda: r.kwin.said("Lock") >= 1, what="Lock asked of KWin")
    wait_for(lambda: not r.kept().exists(), what="the lock seen")
    time.sleep(5.5)
    assert r.locks() == 1 and r.kwin.said("Lock") == 1


def test_a_lock_not_seen_is_asked_again_and_status_says_so(rig):
    r = rig(obey=False, require_password=1)
    r.show_starts()
    wait_for(lambda: r.locks() >= 2, timeout=9, what="the second try")
    wait_for(lambda: "asked for, but the screen is not locked" in r.env.cli("status").stdout, what="status")
    r.kwin.tell("lock")
    wait_for(lambda: not r.kept().exists(), what="the lock seen")
    assert "not locked" not in r.env.cli("status").stdout


def test_status_says_when_the_kept_lock_is_due(rig):
    r = rig(require_password=30)
    r.show_starts()
    wait_for(lambda: "lock due in" in r.env.cli("status").stdout, what="status")


def test_a_screensaver_lock_call_is_followed_up_too(rig):
    r = rig(obey=False)
    subprocess.run(["gdbus", "call", "--session", "--dest", "org.freedesktop.ScreenSaver", "--object-path", "/ScreenSaver",
                    "--method", "org.freedesktop.ScreenSaver.Lock"], env=r.env.env, check=True, capture_output=True)
    wait_for(lambda: r.locks() >= 2, timeout=9, what="asked again")


def test_a_runtime_folder_that_cannot_be_written_does_not_stop_the_lock(rig):
    r = rig(require_password=3)
    r.show_starts()
    folder = r.kept().parent
    folder.chmod(0o500)
    try:
        wait_for(lambda: r.kwin.said("Lock") >= 1, timeout=9, what="the lock with the folder full")
        assert r.daemon.poll() is None and r.locks() >= 1
    finally:
        folder.chmod(0o700)


def test_the_screen_timer_asks_kwin_in_the_same_moment(rig):
    r = rig(obey=False, require_password=0)
    wait_for(lambda: 10000 in r.comp.timeouts(), what="the timer")
    started = time.monotonic()
    r.comp.fire(10000, "idled")
    wait_for(lambda: r.kwin.said("Lock") >= 1, what="Lock asked of KWin")
    assert time.monotonic() - started < 2


def locker_rc(env):
    return (env.config / "kscreenlockerrc").read_text()


def test_kwin_locks_before_sleep_unless_the_password_is_never(rig):
    r = rig(require_password=5)
    (r.env.config / "kscreenlockerrc").parent.mkdir(exist_ok=True)
    wait_for(lambda: (r.env.config / "kscreenlockerrc").exists() and "LockOnResume=true" in locker_rc(r.env),
             what="LockOnResume on")
    wait_for(lambda: r.kwin.said("configure") >= 1, what="KWin told to read it again")
    r.env.cli("set", "require_password", "never")
    wait_for(lambda: "LockOnResume=false" in locker_rc(r.env), what="LockOnResume off")


def test_the_rest_of_the_lock_screen_file_is_kept(tmp_path):
    r = Rig(tmp_path)
    try:
        rc = r.env.config / "kscreenlockerrc"
        rc.write_text("[Daemon]\nAutolock=false\nLockOnResume=false\nLockGrace=0\n\n[Greeter]\nWallpaper=x\n")
        r.start(armed=True)
        wait_for(lambda: "LockOnResume=true" in rc.read_text(), what="rewritten")
        assert rc.read_text() == "[Daemon]\nAutolock=false\nLockOnResume=true\nLockGrace=0\n\n[Greeter]\nWallpaper=x\n"
    finally:
        r.stop()
