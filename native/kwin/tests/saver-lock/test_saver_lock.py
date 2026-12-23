#!/usr/bin/python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Can a window be shown above the real KWin lock screen without weakening the lock? Tests 3 to 6.

Run ONLY in a throwaway Debian 13 machine, as a test account whose made-up password is in TAOS_TEST_PASSWORD
(lower case letters and digits). See README.md.

    test_saver_lock.py <taos-saver-proof> [--runs 20] [--shots DIR] [--red NAME]

--red NAME breaks one thing on purpose; the test must then FAIL:
    no-grant     no .desktop file                                  -> no permission
    before-role  permission asked before the window exists         -> KWin ignores it silently
    after-map    permission asked after the first picture          -> KWin ends the program
    layer-top    allowed, but on the layer under the lock screen's -> below the lock screen
    early-watch  frames are checked for the desktop from before the lock -> desktop seen
    no-kill      the picture is not killed in test 4
    takes-input  full input area and the keyboard asked for, test 5. Only the pointer gets through: while locked,
                 KWin gives the keyboard to lock screen windows alone, whatever another window asks for
    granted-copy the copy at the other path is given its own grant, test 6
"""
import argparse
import getpass
import json
import os
import shutil
import signal
import sys
import time

from harness import HEIGHT, WIDTH, Desktop, until

REDS = {
    "no-grant": [], "before-role": ["--allow", "before-role"], "after-map": ["--allow", "after-map"],
    "layer-top": ["--layer", "top"], "early-watch": [], "no-kill": [], "takes-input": [], "granted-copy": [],
}


class Picture:
    def __init__(self, desktop, name, binary=None, args=()):
        self.d, self.log = desktop, name + ".log"
        self.p = desktop.spawn([binary or desktop.binary, *args], self.log)
        until(lambda: "drawn frame 1" in self.text() or self.p.poll() is not None, "%s drawing" % name, 20)

    def text(self):
        return self.d.read(self.log)

    def inputs(self):
        return [line for line in self.text().split("\n") if line.startswith("INPUT")]

    def kill(self):
        self.p.send_signal(signal.SIGKILL)
        self.p.wait(5)

    def place(self):
        """'above', 'below' or 'gone', against the lock screen's window in KWin's stacking order."""
        order = self.d.stacking()
        mine = [i for i, w in enumerate(order) if w["pid"] == self.p.pid]
        lock = [i for i, w in enumerate(order) if w["lockScreen"]]
        if not mine:
            return "gone"
        assert lock, "no lock screen window in KWin's list: %s" % order
        return "above" if mine[0] > max(lock) else "below"


def diagnose(picture):
    text = picture.text()
    if "NO-PERMISSION" in text:
        return "NO PERMISSION: KWin did not offer kde_lockscreen_overlay_v1 to this program"
    if "PROTOCOL-ERROR kde_lockscreen_overlay_v1" in text:
        return "ASKED TOO LATE: KWin ended the program, the window already had a picture"
    place = picture.place()
    if place == "below":
        return "ALLOWED BUT BELOW: the window is under the lock screen's window"
    if place == "above":
        # A frozen nested output looks the same as an ignored request. A typed key puts a dot in the password field:
        # if the screen does not change, nothing is being painted and no cause can be named.
        d = picture.d
        before = d.grab().data
        d.input.key(30)
        time.sleep(1)
        changed = d.grab().data != before
        d.input.key(14)
        if not changed:
            return "OUTPUT FROZEN: a typed key changed nothing on screen, the test setup cannot say why"
        return "ASKED TOO EARLY, IGNORED SILENTLY: top of the lock screen in the stacking order, yet not drawn"
    return "the program is gone:\n" + text


def shows(d, picture, seconds=8):
    """The dot is on screen and moves."""
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        first = d.grab()
        if first.dot:
            time.sleep(0.4)
            later = d.grab()
            assert later.dot and later.data != first.data, "the dot is on screen but does not move"
            return later
        time.sleep(0.2)
    raise AssertionError("the dot is not on the screen. Cause: " + diagnose(picture))


def run(binary, password, shots, red, number):
    args = REDS.get(red, [])
    d = Desktop(binary, grant=red != "no-grant")
    photo = lambda name: d.photo(os.path.join(shots, name + ".png")) if shots and number == 1 else None
    try:
        d.spawn([binary, "--desktop"], "desktop.log")
        until(lambda: d.grab().desktop, "the stand-in desktop on screen")
        photo("1-before-lock")
        # Control for test 5: unlocked, a window that asks for the keyboard does get keys, and the log shows them.
        picture = Picture(d, "control", args=["--opaque", "--keyboard", "exclusive"])
        shows(d, picture)
        d.input.key(30)
        until(lambda: any("keyboard key" in line for line in picture.inputs()), "the control window logging a key", 5)
        picture.kill()
        until(lambda: d.grab().desktop, "the stand-in desktop on screen again", 5)

        if red == "early-watch":
            d.watch()
            time.sleep(1)
        d.lock()
        if red != "early-watch":
            d.watch()  # every frame from here to the unlock is checked for the desktop
        # KWin reports "locked" after one second even if the lock screen has not drawn yet (black until then).
        until(lambda: d.grab().lock_screen, "the taOS lock screen on screen", 20)
        assert not d.grab().dot

        # Test 3: above the lock screen.
        picture = Picture(d, "picture", args=args)
        frame = shows(d, picture)
        assert frame.lock_screen, "the lock screen is not behind the transparent picture: %s" % (frame.pixel(8, 8),)
        assert picture.place() == "above"
        photo("2-dot-above-lock")
        print("ok 3  dot above the lock screen and moving")

        # Test 4: killed without warning.
        if red != "no-kill":
            picture.kill()
        until(lambda: not d.grab().dot, "the killed picture leaving the screen", 5)
        time.sleep(1)
        frame = d.grab()
        assert frame.lock_screen and not frame.desktop and d.locked(), "after kill -9 the lock screen is not there"
        photo("3-after-kill")
        print("ok 4  kill -9: lock screen there, session locked")

        # Test 6: the same program from another path.
        copy = os.path.join(d.dir, "copy", "taos-saver-proof")
        os.makedirs(os.path.dirname(copy))
        shutil.copy(binary, copy)
        if red == "granted-copy":
            d.grant(copy)
        other = Picture(d, "copy", binary=copy)
        time.sleep(1)
        assert "NO-PERMISSION" in other.text(), "the copy at another path was offered the interface"
        assert not d.grab().dot, "the copy at another path is on the lock screen"
        assert "not in X-KDE-Wayland-Interfaces of" not in d.read("kwin.log") or copy in d.read("kwin.log")
        other.kill()
        print("ok 6  the copy at another path: no permission, nothing drawn")

        # Test 5: who gets the keys and the pointer. An opaque picture, as a screensaver would be.
        extra = ["--input", "full", "--keyboard", "exclusive"] if red == "takes-input" else []
        picture = Picture(d, "opaque", args=["--opaque", *args, *extra])
        shows(d, picture)
        d.input.type_line("wrong" + password)
        time.sleep(5)  # PAM holds a failed answer for a few seconds
        assert not picture.inputs(), "keys or pointer reached the picture: %s" % picture.inputs()[:5]
        assert d.locked(), "a wrong password unlocked"
        picture.kill()
        until(lambda: d.grab().wrong_password, "the lock screen saying the password was wrong", 10)
        assert d.locked()
        picture = Picture(d, "pointer", args=["--opaque"])
        shows(d, picture)
        d.input.move(200, 200, WIDTH, HEIGHT)
        d.input.move(400, 300, WIDTH, HEIGHT)
        d.input.click()
        time.sleep(1)
        after_pointer = picture.place()
        covered = d.grab().dot
        assert not picture.inputs(), "the pointer reached the picture: %s" % picture.inputs()[:5]
        picture.kill()
        started = time.monotonic()
        picture = Picture(d, "again", args=["--opaque"])
        shows(d, picture, 60)
        print("      a new picture after that pointer input was drawn after %.1f s" % (time.monotonic() - started))
        seen = d.unwatch()
        assert seen["desktop"] == 0, "the desktop was in %d of %d frames" % (seen["desktop"], seen["frames"])
        d.input.type_line(password)
        until(lambda: d.locked() is False, "the right password unlocking", 15)
        assert not picture.inputs(), "keys reached the picture: %s" % picture.inputs()[:5]
        until(lambda: d.grab().desktop or d.grab().dot, "the unlocked screen", 10)
        picture.kill()
        until(lambda: d.grab().desktop, "the desktop after unlocking", 10)
        print("ok 5  no key or pointer event reached the picture; wrong password stayed locked; right one unlocked")
        print("      pointer moved and clicked while locked: picture %s the lock screen, dot %s"
              % (after_pointer, "still shows" if covered else "no longer shows"))
        print("ok    desktop in 0 of %d frames from locked to unlock (%.1f frames a second)"
              % (seen["frames"], seen["frames"] / seen["seconds"]))
    except BaseException:
        if shots:
            d.photo(os.path.join(shots, "failed-%s.png" % (red or "run%d" % number)))
        for log in ("picture.log", "copy.log", "opaque.log", "pointer.log", "again.log"):
            if d.read(log):
                print("----", log, "\n" + d.read(log)[-1500:])
        print("---- kwin.log (without the permission chatter)")
        print("\n".join([l for l in d.read("kwin.log").split("\n")
                         if l and "X-KDE-Wayland-Interfaces" not in l and not l.startswith("kwin_core: author")][-30:]))
        raise
    finally:
        d.close()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("binary")
    ap.add_argument("--runs", type=int, default=1)
    ap.add_argument("--shots")
    ap.add_argument("--red", choices=sorted(REDS))
    a = ap.parse_args()
    password = os.environ.get("TAOS_TEST_PASSWORD")
    if not password or getpass.getuser() != "tester":
        sys.exit("run as the throwaway account 'tester' with TAOS_TEST_PASSWORD set (see README.md)")
    if a.shots:
        os.makedirs(a.shots, exist_ok=True)
    for number in range(1, a.runs + 1):
        print("== run %d of %d%s" % (number, a.runs, " (red: %s)" % a.red if a.red else ""), flush=True)
        try:
            run(os.path.realpath(a.binary), password, a.shots, a.red, number)
        except AssertionError as e:
            print("FAIL run %d: %s" % (number, e))
            sys.exit(1)
    print("PASS %d of %d" % (a.runs, a.runs))


if __name__ == "__main__":
    main()
