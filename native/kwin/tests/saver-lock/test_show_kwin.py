#!/usr/bin/python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""taos-power and the screensaver on a nested real KWin with the taOS lock screen. The picture program is the
probe of package 1, installed where taos-saver-host goes, or with --host the real taos-saver-host.

    test_show_kwin.py <taos-saver-proof> [--host <taos-saver-host>] [SCENE...]

SCENE: show greeter kill fullscreen moving key click oled awake mouse late (default: all; oled needs --host). As the throwaway account 'tester',
see README.md.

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

sys.path.insert(0, os.path.join(KWIN_DIR, "..", "scene", "tests", "saver_host"))

SCENES = ["show", "greeter", "kill", "fullscreen", "moving", "key", "click", "oled", "awake", "mouse", "late"]


class Rig:
    def __init__(self, binary, real=None):
        """real: the real taos-saver-host. It gets the shipped grant, and the service starts it as on a desktop:
        with the few variables of saver.py, so it must find its Qt by its own RUNPATH."""
        self.real, self.ticker = real, None
        self.d = d = Desktop(binary, grant=False)
        d.env.update(TAOS_POWER_SECONDS_PER_MINUTE="1", PYTHONDONTWRITEBYTECODE="1")
        prefix = os.path.join(d.dir, "prefix")
        shutil.copytree(os.path.join(KWIN_DIR, "power", "taos_power"), os.path.join(prefix, "lib", "taos_power"),
                        ignore=shutil.ignore_patterns("__pycache__"))
        os.makedirs(os.path.join(prefix, "bin"))
        os.makedirs(os.path.join(prefix, "session-bin"))
        self.power = shutil.copy(os.path.join(KWIN_DIR, "power", "taos-power"), os.path.join(prefix, "bin"))
        # As on a desktop: shell/ is a link into the folder of one version, and the program finds its Qt beside itself.
        version = os.path.join(d.dir, "versions", "one")
        os.makedirs(os.path.join(version, "shell", "bin"))
        os.symlink("versions/one/shell", os.path.join(d.dir, "shell"))
        self.host = os.path.join(d.dir, "shell", "bin", "taos-saver-host")
        shutil.copy(real or binary, self.host)
        qt = os.path.join(os.path.dirname(os.path.realpath(real or binary)), "..", "..", "qt")
        if os.path.isdir(qt):
            os.symlink(os.path.realpath(qt), os.path.join(version, "qt"))
        # The real window bridge, so that "is a window full screen" is answered as on a desktop.
        scripts = os.path.join(prefix, "share", "kwin-scripts")
        shutil.copytree(os.path.join(KWIN_DIR, "bridge"), scripts)
        bridge = shutil.copy(os.path.join(KWIN_DIR, "bridge", "taos-kwin-bridge"), os.path.join(prefix, "bin"))
        os.symlink("../bin/taos-kwin-bridge", os.path.join(prefix, "session-bin", "taos-window"))
        d.env["TAOS_KWIN_PREFIX"] = prefix
        d.spawn([bridge, "daemon"], "bridge.log")
        self.window = os.path.join(prefix, "session-bin", "taos-window")
        until(lambda: self.windows() is not None, "the window bridge", 15)
        if real:
            from ticker import Ticker
            self.shipped_grant()
            self.ticker = Ticker(d.env["XDG_RUNTIME_DIR"], d.outer)
        else:
            d.grant(self.host)
        os.makedirs(os.path.join(d.env["XDG_CONFIG_HOME"], "taos"))
        with open(os.path.join(d.env["XDG_CONFIG_HOME"], "taos", "power.json"), "w") as f:
            json.dump({"saver_start": 10, "require_password": 8}, f)
        self.daemons = 0

    def shipped_grant(self):
        installed = "Exec=/opt/taos/shell/bin/taos-saver-host\n"
        with open(os.path.join(KWIN_DIR, "grants", "my.taos.saver.desktop")) as f:
            text = f.read()
        assert installed in text, "the shipped grant does not name the installed program"
        apps = os.path.join(self.d.env["XDG_DATA_HOME"], "applications")
        os.makedirs(apps, exist_ok=True)
        with open(os.path.join(apps, "my.taos.saver.desktop"), "w") as f:
            f.write(text.replace(installed, "Exec=%s\n" % self.host))

    def close(self):
        if self.ticker:
            self.ticker.stop()
        self.d.close()

    def drawn(self):
        """The picture is what the screen shows. The probe has a green dot; the real one is pure black in the
        corner, where the lock screen is #0B0B0C and the stand-in desktop magenta."""
        frame = self.d.grab()
        if not self.real:
            return frame.dot
        return all(frame.pixel(x, y) == (0, 0, 0) for x in range(2, 6) for y in range(2, 6))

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
        until(lambda: self.view() == "--open" and self.drawn(), "the open picture on screen", 25)
        assert not d.locked() and not d.grab().desktop
        return daemon

    def locked_show(self):
        d = self.d
        until(d.locked, "the lock", 20)
        until(lambda: self.view() == "--locked" and self.drawn() and self.on_top(), "the picture over the lock screen", 10)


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
    assert rig.view() == "--locked" and rig.on_top() and rig.drawn()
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
    until(lambda: rig.view() == "--locked" and rig.drawn() and rig.on_top(), "the new picture above the new lock screen", 15)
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
    until(lambda: rig.view() == "--locked" and rig.drawn(), "the picture back over the lock screen", 15)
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
    seen = {"locked": d.locked(), "same picture": set(rig.pictures()) == pid, "drawn": rig.drawn()}
    assert seen == {"locked": False, "same picture": True, "drawn": True}, "while the pointer moved: %s" % seen
    print("ok    14 s of pointer movement: the same open picture is up, not locked")
    until(d.locked, "the lock", 20)
    took = time.monotonic() - stopped
    assert 6.5 < took < 10, "locked %.1f s after the last move" % took
    print("ok    locked %.1f s after the last move (password time 8 s)" % took)


def by_hand(rig, password, what):
    d = rig.d
    rig.open_show()
    time.sleep(2)
    act = (lambda: d.input.key(CODES["a"])) if what == "key" else d.input.click
    if rig.real:                                   # an OLED screen by default: the first only brings the clock
        act()
        time.sleep(1)
        assert rig.view() == "--open" and rig.drawn() and not d.locked(), "the first %s ended it" % what
    pressed = time.monotonic()
    act()
    until(lambda: not rig.pictures() and d.grab().desktop, "the desktop", 3)
    took = time.monotonic() - pressed
    assert took < 0.8 and not d.locked(), "%.2f s" % took
    time.sleep(7)                                                    # past the old lock time, before the next start
    assert not d.locked() and not rig.pictures(), "locked or shown again too early"
    until(lambda: rig.view() == "--open", "the picture again", 8)
    again = time.monotonic() - pressed
    assert 9 < again < 13, "%.1f s" % again
    print("ok    a %s: desktop after %.2f s, not locked; the picture again %.1f s later" % (what, took, again))


def clock_pixels(d):
    """Bright pixels where the clock stands, top right."""
    frame = d.grab()
    return sum(max(frame.pixel(x, y)) > 90 for y in range(20, 140) for x in range(WIDTH - 340, WIDTH - 20))


def oled(rig, password):
    """OLED ticked (the default): the first key only shows the clock and does not end the show. The lock then comes
    at its time counted from that key."""
    d = rig.d
    assert rig.real, "the probe has no clock: run with --host"
    rig.open_show()
    pid = set(rig.pictures())
    time.sleep(3)                                  # well into the 8 s from the start to the lock
    before = clock_pixels(d)
    pressed = time.monotonic()
    d.input.key(CODES["a"])
    until(lambda: clock_pixels(d) > before + 150, "the clock on screen", 3)
    time.sleep(1)
    assert set(rig.pictures()) == pid and rig.view() == "--open" and not d.locked()
    print("ok    the first key brought the clock; the same open picture is up, not locked")
    until(d.locked, "the lock", 20)
    took = time.monotonic() - pressed
    assert 6.5 < took < 10, "locked %.1f s after the key" % took
    print("ok    locked %.1f s after that key (password time 8 s)" % took)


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


def mouse(rig, password):
    """The pointer moves while the PC is locked: the picture goes and the lock screen shows. After a quiet minute
    the picture is back above it. The password typed then still unlocks, and no picture stays behind."""
    d = rig.d
    rig.open_show()
    rig.locked_show()
    time.sleep(3)
    for turn in (1, 2):
        assert rig.view() == "--locked" and rig.on_top() and rig.drawn()
        up = set(rig.pictures())
        time.sleep(0.7)                                              # the control: without a move it stays
        assert up and set(rig.pictures()) == up, "the picture went before the pointer moved"
        moved = time.monotonic()
        d.input.move(200 + turn * 50, 200, WIDTH, HEIGHT)
        d.input.move(500 + turn * 50, 400, WIDTH, HEIGHT)
        until(lambda: not rig.pictures(), "the picture ended by the pointer", 2)
        took = time.monotonic() - moved
        until(lambda: d.grab().lock_screen, "the lock screen", 3)
        assert d.locked() and took < 0.8, "%.2f s" % took
        until(lambda: rig.view() == "--locked" and rig.drawn() and rig.on_top(), "the picture back", 15)
        assert not set(rig.pictures()) & up, "the same program is still running"
        assert d.locked()
        print("ok    moved while locked (%d): picture gone in %.2f s, lock screen shown, picture back after %.1f s"
              % (turn, took, time.monotonic() - moved))
    d.input.type_line(password)
    until(lambda: d.locked() is False, "the password unlocking", 15)
    until(lambda: d.grab().desktop and not rig.pictures(), "the desktop, no picture", 10)
    print("ok    the password unlocks, and no picture is left")


def late(rig, password):
    """The service starts while the PC has long been locked (an update replaced it). The lock is never let go, the
    picture comes above the lock screen that was already there, and the password still unlocks."""
    d = rig.d
    d.spawn([d.binary, "--desktop"], "desktop.log")
    until(lambda: d.grab().desktop, "the stand-in desktop on screen")
    d.input.move(100, 100, WIDTH, HEIGHT)
    d.lock()
    until(lambda: d.grab().lock_screen, "the lock screen", 10)
    time.sleep(12)                                                   # longer than the screensaver start (10 s)
    assert d.locked() and not rig.pictures(), "a picture without the service"
    d.watch()
    started = time.monotonic()
    rig.daemon()
    until(lambda: rig.view() == "--locked" and rig.drawn() and rig.on_top(), "the picture above the old lock screen", 25)
    took = time.monotonic() - started
    time.sleep(3)
    assert d.locked() and rig.view() == "--locked" and rig.on_top() and rig.drawn()
    d.input.move(300, 300, WIDTH, HEIGHT)
    d.input.move(600, 400, WIDTH, HEIGHT)
    until(lambda: not rig.pictures() and d.grab().lock_screen, "the lock screen after a move", 4)
    assert d.locked()
    seen = d.unwatch()
    assert seen["desktop"] == 0, "the desktop was in %d of %d frames" % (seen["desktop"], seen["frames"])
    print("ok    service started into a lock: picture above it after %.1f s, desktop in 0 of %d frames"
          % (took, seen["frames"]))
    d.input.type_line(password)
    until(lambda: d.locked() is False, "the password unlocking", 15)
    until(lambda: d.grab().desktop and not rig.pictures(), "the desktop, no picture", 10)
    print("ok    the password unlocks, and no picture is left")


def key(rig, password):
    by_hand(rig, password, "key")


def click(rig, password):
    by_hand(rig, password, "click")


def main():
    password = os.environ.get("TAOS_TEST_PASSWORD")
    if not password or getpass.getuser() != "tester":
        sys.exit("run as the throwaway account 'tester' with TAOS_TEST_PASSWORD set (see README.md)")
    args, real = sys.argv[1:], None
    if "--host" in args:
        at = args.index("--host")
        real = os.path.realpath(args[at + 1])
        del args[at:at + 2]
    for name in args[1:] or SCENES:
        rig = Rig(os.path.realpath(args[0]), real)
        try:
            {"show": show, "greeter": greeter, "kill": kill, "fullscreen": fullscreen,
             "moving": moving, "key": key, "click": click, "oled": oled, "awake": awake, "mouse": mouse, "late": late}[name](rig, password)
        except BaseException:
            for log in ["power%d.log" % n for n in range(1, rig.daemons + 1)]:
                print("----", log, "\n" + rig.d.read(log)[-1500:])
            raise
        finally:
            rig.close()
    print("PASS")


if __name__ == "__main__":
    main()
