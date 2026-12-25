#!/usr/bin/python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""taos-power and the screensaver on a nested real KWin with the taOS lock screen. The picture program is the
probe of package 1, installed where taos-saver-host goes.

    test_show_kwin.py <taos-saver-proof> [show] [greeter] [kill] [fullscreen] [moving] [key] [click] [awake]     (as the throwaway account 'tester', see README.md)

One "minute" is one second: the picture starts after 10 s without input, the lock comes 8 s later, and a quiet
locked screen gets the picture back after 1 s.
"""
import getpass
import json
import os
import shutil
import signal
import subprocess
import sys
import time

from harness import HEIGHT, KWIN_DIR, WIDTH, Desktop, until
from outer_input import CODES


class Rig:
    def __init__(self, binary):
        self.d = d = Desktop(binary, grant=False)
        d.env.update(TAOS_POWER_SECONDS_PER_MINUTE="1", PYTHONDONTWRITEBYTECODE="1")
        prefix = os.path.join(d.dir, "prefix")
        shutil.copytree(os.path.join(KWIN_DIR, "power", "taos_power"), os.path.join(prefix, "lib", "taos_power"),
                        ignore=shutil.ignore_patterns("__pycache__"))
        os.makedirs(os.path.join(prefix, "bin"))
        os.makedirs(os.path.join(prefix, "session-bin"))
        self.power = shutil.copy(os.path.join(KWIN_DIR, "power", "taos-power"), os.path.join(prefix, "bin"))
        self.host = os.path.join(prefix, "bin", "taos-saver-host")
        shutil.copy(binary, self.host)
        # The real window bridge, so that "is a window full screen" is answered as on a desktop.
        scripts = os.path.join(prefix, "share", "kwin-scripts")
        shutil.copytree(os.path.join(KWIN_DIR, "bridge"), scripts)
        bridge = shutil.copy(os.path.join(KWIN_DIR, "bridge", "taos-kwin-bridge"), os.path.join(prefix, "bin"))
        os.symlink("../bin/taos-kwin-bridge", os.path.join(prefix, "session-bin", "taos-window"))
        d.env["TAOS_KWIN_PREFIX"] = prefix
        d.spawn([bridge, "daemon"], "bridge.log")
        self.window = os.path.join(prefix, "session-bin", "taos-window")
        until(lambda: self.windows() is not None, "the window bridge", 15)
        d.grant(self.host)
        os.makedirs(os.path.join(d.env["XDG_CONFIG_HOME"], "taos"))
        with open(os.path.join(d.env["XDG_CONFIG_HOME"], "taos", "power.json"), "w") as f:
            json.dump({"saver_start": 10, "require_password": 8}, f)
        self.daemons = 0

    def windows(self):
        got = subprocess.run([self.window, "list", "--json"], env=self.d.env, capture_output=True, text=True, timeout=10)
        return json.loads(got.stdout) if got.returncode == 0 else None

    def daemon(self):
        self.daemons += 1
        return self.d.spawn([self.power, "daemon"], "power%d.log" % self.daemons)

    def pictures(self):
        """{pid: view} of the running picture programs."""
        found = {}
        for pid in os.listdir("/proc"):
            if not pid.isdigit():
                continue
            try:
                with open("/proc/%s/cmdline" % pid, "rb") as f:
                    argv = f.read().split(b"\0")
                with open("/proc/%s/stat" % pid) as f:
                    state = f.read().rsplit(")", 1)[1].split()[0]
            except OSError:
                continue
            if argv[0] == self.host.encode() and state != "Z":
                found[int(pid)] = argv[1].decode()
        return found

    def view(self):
        views = list(self.pictures().values())
        assert len(views) <= 1, "two pictures at once: %s" % views
        return views[0] if views else None

    def on_top(self):
        """The picture's window is above the lock screen's in KWin's own list."""
        order = self.d.stacking()
        mine = [i for i, w in enumerate(order) if w["pid"] in self.pictures()]
        lock = [i for i, w in enumerate(order) if w["lockScreen"]]
        return bool(mine) and bool(lock) and mine[0] > max(lock)

    def open_show(self):
        d = self.d
        d.spawn([d.binary, "--desktop"], "desktop.log")
        until(lambda: d.grab().desktop, "the stand-in desktop on screen")
        d.input.move(100, 100, WIDTH, HEIGHT)
        daemon = self.daemon()
        until(lambda: self.view() == "--open" and d.grab().dot, "the open picture on screen", 25)
        assert not d.locked() and not d.grab().desktop
        return daemon

    def locked_show(self):
        d = self.d
        until(d.locked, "the lock", 20)
        until(lambda: self.view() == "--locked" and d.grab().dot and self.on_top(), "the picture over the lock screen", 10)


def show(rig, password):
    d = rig.d
    rig.open_show()
    d.watch()           # from the open picture on: the desktop must not be in any frame until the unlock
    print("ok    the open picture is on screen, not locked")
    time.sleep(3)
    assert rig.view() == "--open", "the picture did not stay with nobody there"
    rig.locked_show()
    print("ok    locked, and the picture is above the lock screen")
    time.sleep(3)
    assert rig.view() == "--locked" and rig.on_top() and d.grab().dot
    pressed = time.monotonic()
    d.input.key(CODES[password[0]])                                  # the first key of the password
    until(lambda: not rig.pictures(), "the picture ended by a key", 2)
    took = time.monotonic() - pressed
    until(lambda: d.grab().lock_screen, "the lock screen", 3)
    assert d.locked() and took < 0.6, "%.2f s" % took
    print("ok    a key ended the picture in %.2f s, still locked" % took)
    seen = d.unwatch()
    assert seen["desktop"] == 0, "the desktop was in %d of %d frames" % (seen["desktop"], seen["frames"])
    print("ok    desktop in 0 of %d frames from the open picture to here" % seen["frames"])
    for letter in password[1:]:
        d.input.key(CODES[letter])
    d.input.key(28)
    until(lambda: d.locked() is False, "the right password, its first key typed with the picture up, unlocking", 15)
    until(lambda: d.grab().desktop and not rig.pictures(), "the desktop, no picture", 10)
    print("ok    unlocked with that password: the key that ended the picture was typed into the field")


def greeter_of(d):
    """The pid of this desktop's lock screen program: the child of its own KWin."""
    kwin = next(p.pid for p in d.procs if p.args[0] == "kwin_wayland")
    for pid in os.listdir("/proc"):
        try:
            with open("/proc/%s/cmdline" % pid, "rb") as f:
                if b"kscreenlocker_greet" not in f.read().split(b"\0")[0]:
                    continue
            with open("/proc/%s/stat" % pid) as f:
                if int(f.read().rsplit(")", 1)[1].split()[1]) == kwin:
                    return int(pid)
        except (OSError, ValueError):
            continue
    return None


def greeter(rig, password):
    """A new lock screen window (here: the lock screen program restarted) gets the picture made again above it."""
    d = rig.d
    rig.open_show()
    rig.locked_show()
    before, old = set(rig.pictures()), None
    until(lambda: greeter_of(d), "the lock screen program", 5)
    old = greeter_of(d)
    os.kill(old, signal.SIGKILL)        # KWin starts it again
    until(lambda: rig.pictures() and not set(rig.pictures()) & before, "a new picture program", 20)
    until(lambda: rig.view() == "--locked" and d.grab().dot and rig.on_top(), "the new picture above the new lock screen", 15)
    assert d.locked()
    print("ok    lock screen program restarted: the picture was made again and is above it")


def kill(rig, password):
    d = rig.d
    daemon = rig.open_show()
    daemon.send_signal(signal.SIGKILL)
    daemon.wait(5)
    until(lambda: not rig.pictures(), "the picture dying with taos-power", 2)
    assert not d.locked()
    rig.daemon()
    until(d.locked, "the lock after kill -9 and a restart", 15)
    until(lambda: d.grab().lock_screen, "the lock screen", 10)
    print("ok    kill -9 during the show: the picture went with it, and the restarted service locked")
    until(lambda: rig.view() == "--locked" and d.grab().dot, "the picture back over the lock screen", 15)
    print("ok    and the picture came back over the lock screen")


def fullscreen(rig, password):
    """A real full-screen window, listed by the real bridge: no show, and the lock comes all the same."""
    d = rig.d
    film = d.spawn([d.binary, "--window"], "film.log")
    until(lambda: any(w["fullscreen"] for w in rig.windows()), "the full-screen window in the bridge's list", 10)
    d.input.move(100, 100, WIDTH, HEIGHT)
    rig.daemon()
    until(d.locked, "the lock", 40)
    assert "picture started (--open)" not in d.read("power1.log")
    until(lambda: rig.view() == "--locked", "the picture over the lock screen", 10)
    assert film.poll() is None
    print("ok    full-screen window: no open picture, locked at the same time, picture over the lock screen")


def moving(rig, password):
    """The pointer moving keeps the open picture, for longer than the password time; the lock follows the last move."""
    d = rig.d
    rig.open_show()
    pid = set(rig.pictures())
    end, x = time.monotonic() + 14, 100                              # the lock was promised 8 s after the start
    while time.monotonic() < end:
        x = 100 + (x - 99) % 300
        d.input.move(x, 200, WIDTH, HEIGHT)
        time.sleep(0.05)
    stopped = time.monotonic()
    assert not d.locked() and set(rig.pictures()) == pid and d.grab().dot, "it did not stay while the pointer moved"
    print("ok    14 s of pointer movement: the same open picture is up, not locked")
    until(d.locked, "the lock", 20)
    took = time.monotonic() - stopped
    assert 6.5 < took < 10, "locked %.1f s after the last move" % took
    print("ok    locked %.1f s after the last move (password time 8 s)" % took)


def by_hand(rig, password, what):
    d = rig.d
    rig.open_show()
    time.sleep(2)
    pressed = time.monotonic()
    d.input.key(CODES["a"]) if what == "key" else d.input.click()
    until(lambda: not rig.pictures() and d.grab().desktop, "the desktop", 3)
    took = time.monotonic() - pressed
    assert took < 0.8 and not d.locked(), "%.2f s" % took
    time.sleep(7)                                                    # past the old lock time, before the next start
    assert not d.locked() and not rig.pictures(), "locked or shown again too early"
    until(lambda: rig.view() == "--open", "the picture again", 8)
    again = time.monotonic() - pressed
    assert 9 < again < 13, "%.1f s" % again
    print("ok    a %s: desktop after %.2f s, not locked; the picture again %.1f s later" % (what, took, again))


def awake(rig, password):
    """A keep-awake taken while the open picture is up: the picture goes, and the lock keeps its time (KWin must
    not report the inhibitor as input)."""
    d = rig.d
    kept = os.path.join(d.env["XDG_RUNTIME_DIR"], "taos-power", "lock-due.json")
    rig.open_show()
    time.sleep(2)
    with open(kept) as f:
        before = f.read()
    d.spawn([d.binary, "--inhibit", "--allow", "never"], "awake.log")
    until(lambda: not rig.pictures(), "the picture ended by the keep-awake", 5)
    with open(kept) as f:
        assert not d.locked() and f.read() == before, "the kept lock changed"
    until(d.locked, "the lock at its time", 15)
    print("ok    a keep-awake during the show: picture ended, lock time unchanged, locked")


def key(rig, password):
    by_hand(rig, password, "key")


def click(rig, password):
    by_hand(rig, password, "click")


def main():
    password = os.environ.get("TAOS_TEST_PASSWORD")
    if not password or getpass.getuser() != "tester":
        sys.exit("run as the throwaway account 'tester' with TAOS_TEST_PASSWORD set (see README.md)")
    for name in sys.argv[2:] or ["show", "greeter", "kill", "fullscreen", "moving", "key", "click", "awake"]:
        rig = Rig(os.path.realpath(sys.argv[1]))
        try:
            {"show": show, "greeter": greeter, "kill": kill, "fullscreen": fullscreen,
             "moving": moving, "key": key, "click": click, "awake": awake}[name](rig, password)
        except BaseException:
            for log in ["power%d.log" % n for n in range(1, rig.daemons + 1)]:
                print("----", log, "\n" + rig.d.read(log)[-1500:])
            raise
        finally:
            rig.d.close()
    print("PASS")


if __name__ == "__main__":
    main()
