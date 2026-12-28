# SPDX-License-Identifier: AGPL-3.0-or-later
"""--locked against the real lock screen, and monitors that come and go."""
import os
import re
import subprocess
import time

from saver_desktop import HEIGHT, WIDTH, Desktop, black_corner, until


def locked_desktop(d):
    d.spawn([d.binary, "--desktop"], "desktop.log")
    until(lambda: d.grab().desktop, "the stand-in desktop")
    d.lock()
    until(lambda: d.grab().lock_screen, "the taOS lock screen", 20)


def places(d, p):
    """For each output with one of the program's windows: is it above that output's lock window?"""
    order = d.windows()
    out = {}
    for i, w in enumerate(order):
        if w["pid"] == p.p.pid:
            out[w["output"]] = all(i > j for j, o in enumerate(order) if o["lock"] and o["output"] == w["output"])
    return out


def received(p):
    """Key and pointer events the compositor sent to the program (WAYLAND_DEBUG lines without "->")."""
    return [l for l in p.errors.split("\n")
            if "->" not in l and re.search(r"wl_(keyboard|pointer|touch)[#@]\d+\.(key|button|motion|down|enter)\(", l)]


def no_permission(saver, probe):
    d = Desktop(saver, probe, grant=False)
    try:
        locked_desktop(d)
        p = d.start_saver("--locked")
        assert p.ended(20) == 3, p.errors
        assert p.lines == 0 and len(p.errors.strip().split("\n")) == 1, p.errors
        assert d.grab().lock_screen and d.locked()
        print("ok    --locked without the grant: 3, one line on stderr (%s), lock screen as before" % p.errors.strip())
    finally:
        d.close()


def locked_picture(saver, probe, password, shots):
    d = Desktop(saver, probe)
    try:
        locked_desktop(d)
        assert not black_corner(d.grab())
        p = d.start_saver("--locked", debug=True)
        p.drawing()
        until(lambda: black_corner(d.grab()), "the picture above the lock screen", 10)
        assert list(places(d, p).values()) == [True]
        if shots:
            d.photo(os.path.join(shots, "locked.png"))
        time.sleep(2.2)
        assert p.lines >= 2 and d.locked()
        log = p.errors
        role = re.search(r"get_layer_surface\(new id \w+[#@]\d+, \w+[#@](\d+)", log)
        allow = re.search(r"kde_lockscreen_overlay_v1[#@]\d+\.allow\(\w+[#@](\d+)\)", log)
        attach = re.search(r"wl_surface[#@]%s\.attach\(wl_buffer" % role.group(1), log)
        assert role and allow and attach and allow.group(1) == role.group(1)
        assert role.start() < allow.start() < attach.start(), "the permission was asked at the wrong moment"
        print("ok    above the lock screen; allow() after the layer surface and before the first buffer")

        d.input.type_line("wrong" + password)
        time.sleep(5)
        assert d.locked() and not received(p), received(p)[:4]
        d.input.move(200, 200, WIDTH, HEIGHT)
        d.input.move(500, 400, WIDTH, HEIGHT)
        d.input.click()
        time.sleep(1)
        covered = not black_corner(d.grab())
        assert not received(p), "input reached the locked picture: %s" % received(p)[:4]
        print("ok    no key, pointer motion or click reached --locked; wrong password stayed locked")
        print("      after the pointer moved, the picture %s" % ("is UNDER the lock screen" if covered else "is still on top"))
        time.sleep(10)
        print("      10 s later: %s" % ("still running" if p.p.poll() is None else "ended with %s" % p.p.returncode))
        d.input.type_line(password)
        until(lambda: d.locked() is False, "the right password unlocking", 15)
        assert not received(p)
        print("ok    the right password unlocks while --locked runs")
        p.stop()

        until(lambda: d.grab().desktop, "the desktop")
        d.lock()
        until(lambda: d.grab().lock_screen, "the lock screen again", 20)
        p = d.start_saver("--locked")
        p.drawing()
        until(lambda: black_corner(d.grab()), "the picture above the lock screen", 10)
        p.p.kill()
        p.p.wait(5)
        until(lambda: d.grab().lock_screen, "the lock screen after kill -9", 5)
        assert d.locked() and not d.grab().desktop
        print("ok    kill -9 while locked leaves the lock screen, session locked")
    except BaseException:
        if shots:
            d.photo(os.path.join(shots, "failed-locked.png"))
        for s in d.savers:
            print("---- saver%d" % s.number, s.p.poll(), "\n" + "\n".join(
                l for l in s.errors.split("\n") if not l.startswith("["))[-1500:])
        raise
    finally:
        d.close()


def monitors(saver, probe, mode, shots):
    """A second monitor plugged in and taken away, with the program running."""
    d = Desktop(saver, probe, outputs=2)
    try:
        def screens():
            r = subprocess.run(["kscreen-doctor", "-j"], env=d.env, capture_output=True, text=True, timeout=20)
            return [o["name"] for o in __import__("json").loads(r.stdout)["outputs"]]

        def switch(name, on):
            subprocess.run(["kscreen-doctor", "output.%s.%s" % (name, "enable" if on else "disable")], env=d.env,
                           check=True, capture_output=True, timeout=20)

        names = screens()
        assert len(names) == 2, names
        switch(names[1], False)
        time.sleep(1)
        if mode == "--locked":
            d.lock()
            time.sleep(4)
        p = d.start_saver(mode)
        p.drawing()
        time.sleep(1.5)
        assert len(places(d, p)) == 1, places(d, p)
        switch(names[1], True)
        time.sleep(7)
        now = places(d, p)
        assert p.p.poll() is None, "it ended with %s" % p.p.returncode
        assert len(now) == 2, "windows on %s" % now
        if mode == "--locked":
            assert all(now.values()), "below the lock screen on one monitor: %s" % now
        count = p.lines
        time.sleep(2.2)
        assert p.lines > count, "no 'drawn' line with two monitors"
        switch(names[1], False)
        time.sleep(3)
        assert p.p.poll() is None and len(places(d, p)) == 1, (p.p.poll(), places(d, p))
        count = p.lines
        time.sleep(2.2)
        assert p.lines > count
        print("ok    %s: a monitor plugged in gets a window%s, taken away is no crash, lines go on"
              % (mode, " above its lock screen" if mode == "--locked" else ""))
    except BaseException:
        for s in d.savers:
            print("---- saver%d" % s.number, s.p.poll(), s.errors[-800:])
        raise
    finally:
        d.close()
