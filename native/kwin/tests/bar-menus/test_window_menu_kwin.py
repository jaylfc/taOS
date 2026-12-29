#!/usr/bin/python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The bar's Window menu in a real KWin, for every window, through the right the bar is granted.

barprobe (the bar's controller without a face) gets the shipped grant (grants/my.taos.bar.desktop with its
Exec pointing at the probe), the real window bridge lists the windows, and each press is checked on the
windows themselves. Build and run as test_bar_menus_kwin.py:

    TAOS_BARMENUS_BUILD=/tmp/build-barmenus python3 native/kwin/tests/bar-menus/test_window_menu_kwin.py
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.dont_write_bytecode = True
sys.path.insert(0, HERE)
from test_bar_menus_kwin import BUILD, Bar, expect, focused, said  # noqa: E402
from test_window_fit_kwin import KWIN_DIR, Session  # noqa: E402

GRANT = os.path.join(KWIN_DIR, "grants", "my.taos.bar.desktop")
INSTALLED = "Exec=/opt/taos/shell/bin/taos-bar\n"
PROBE = os.path.realpath(os.path.join(BUILD, "barprobe"))


def grant_dir():
    """A data dir holding the shipped grant, its Exec pointing at the probe."""
    base = tempfile.mkdtemp(prefix="taos-bargrant-")
    os.mkdir(os.path.join(base, "applications"))
    with open(GRANT) as f:
        text = f.read()
    expect(INSTALLED in text, "the shipped grant does not name the installed bar")
    with open(os.path.join(base, "applications", "my.taos.bar.desktop"), "w") as f:
        f.write(text.replace(INSTALLED, "Exec=%s\n" % PROBE))
    return base


def session(root, grants, outputs=1):
    return Session(root, outputs=outputs, dock=0, kwinrc="[Windows]\nPlacement=Centered\n[Desktops]\nNumber=2\n",
                   extra_env={"XDG_DATA_DIRS": grants + ":/usr/local/share:/usr/share",
                              "XDG_CONFIG_DIRS": root + "/opt/taos/kwin/etc/xdg:/etc/xdg"})


def program(s, log, *args):
    env = dict(s.env, QT_QPA_PLATFORM="wayland", QT_QUICK_BACKEND="software")
    with open(os.path.join(s.dir, log), "ab") as f:
        p = subprocess.Popen([os.path.join(BUILD, "menuapp"), *args], env=env, stdout=f, stderr=subprocess.STDOUT,
                             stdin=subprocess.DEVNULL)
    s.procs.append(p)
    return p


def rows(state, title="Window"):
    return state["rows"][state["titles"].index(title)] if title in state["titles"] else []


def find(state, text):
    for row in rows(state):
        if row.get("text") == text:
            return row
        for sub in row.get("rows", []):
            if sub.get("text") == text:
                return sub
    raise AssertionError("no row '%s' in %s" % (text, json.dumps(rows(state))))


def press(bar, state, row_id):
    return bar.ask("press %d %s" % (state["serial"], row_id))["ok"]


def menu_of(bar, what="a Window menu"):
    return bar.until(lambda st: "Window" in st["titles"] and focused(st) and rows(st), what)


def window(s, uuid):
    out = s.cli("list", "--json").communicate(timeout=20)[0]
    return next((w for w in json.loads(out or "[]") if w["uuid"] == uuid), None)


def becomes(s, uuid, what, cond):
    s.until(lambda: cond(window(s, uuid)), what + " (window is %s)" % window(s, uuid), 10)


def refocus(s, bar, uuid):
    expect(s.cli("focus", str(window(s, uuid)["id"])).wait(20) == 0, "focus")
    return bar.until(lambda st: focused(st) == uuid and rows(st), "the window's menu again")


def t_a_program_without_menus_is_managed(s, bar):
    s.app("plain", "500x350")
    st = menu_of(bar)
    expect(st["titles"] == ["Window"], "titles %s" % st["titles"])
    uuid = focused(st)
    for text in ("Minimise", "Full Size", "Close Window"):
        expect(find(st, text)["enabled"], "%s is greyed" % text)
    expect(press(bar, st, find(st, "Full Size")["id"]), "full size refused")
    becomes(s, uuid, "full size", lambda w: w and w["full_size"])
    st = bar.until(lambda v: find(v, "Full Size")["checked"], "the check mark")
    expect(press(bar, st, find(st, "Full Size")["id"]), "restore refused")
    becomes(s, uuid, "the old size", lambda w: w and not w["full_size"])
    expect(press(bar, menu_of(bar), "win.minimise"), "minimise refused")
    becomes(s, uuid, "minimised", lambda w: w and w["minimised"])


def t_the_window_menu_follows_the_apps_own(s, bar):
    program(s, "app.log")
    said(s, "app.log", "menubar native=1")
    st = menu_of(bar)
    expect(st["titles"] == ["File", "Window"], "titles %s" % st["titles"])


def t_an_apps_own_window_menu_is_the_one(s, bar):
    program(s, "own.log", "window")
    st = bar.until(lambda v: any(r.get("text") == "Tile" for r in rows(v)) and find(v, "Close Window"),
                   "one Window menu with both")
    expect(st["titles"] == ["File", "Window"], "titles %s" % st["titles"])


def t_move_to_another_desktop_and_screen(s, bar):
    s.app("plain", "500x350")
    st = menu_of(bar)
    uuid = focused(st)
    before = window(s, uuid)
    expect(find(st, "Desktop 1")["checked"], "the current desktop is not marked")
    expect(press(bar, st, find(st, "Desktop 2")["id"]), "the desktop row was refused")
    becomes(s, uuid, "desktop 2", lambda w: w and w["workspace"] != before["workspace"])
    st = refocus(s, bar, uuid)
    other = "Virtual-1" if before["output"] == "Virtual-0" else "Virtual-0"
    expect(press(bar, st, "win.screen:" + other), "the screen row was refused: %s" % rows(st))
    becomes(s, uuid, "the other screen", lambda w: w and w["output"] == other)


def t_what_a_window_does_not_allow_is_greyed(s, bar):
    program(s, "fixed.log", "fixed")
    st = bar.until(lambda v: rows(v) and not find(v, "Full Size")["enabled"], "a greyed Full Size")
    expect(find(st, "Full Size")["reason"], "no reason given")
    expect(not press(bar, st, "win.maximise"), "a greyed row was pressed")
    time.sleep(0.5)
    expect(not window(s, focused(st))["full_size"], "the fixed window was maximised")


def t_close_asks_the_program(s, bar):
    p = program(s, "stubborn.log", "stubborn")
    st = menu_of(bar)
    uuid = focused(st)
    expect(press(bar, st, "win.close"), "close refused")
    said(s, "stubborn.log", "asked to close")
    time.sleep(1)
    expect(p.poll() is None and window(s, uuid), "the program was ended, not asked")
    expect(press(bar, refocus(s, bar, uuid), "win.close"), "the second close was refused")
    s.until(lambda: window(s, uuid) is None, "the window gone", 10)


def t_a_window_that_goes_while_the_menu_is_open(s, bar):
    s.app("stays", "400x300")
    p = program(s, "goes.log")
    st = bar.until(lambda v: v["titles"] == ["File", "Window"] and rows(v), "the program's menu")
    bar.ask("open")
    p.kill()
    p.wait()
    after = bar.until(lambda v: v["serial"] != st["serial"], "the target to change")
    expect(not press(bar, st, "win.close"), "a press drawn for the gone window was sent")
    expect(not press(bar, st, "win.minimise"), "a press drawn for the gone window was sent")
    time.sleep(0.7)
    left = json.loads(s.cli("list", "--json").communicate(timeout=20)[0])
    expect([w["app_id"] for w in left] == ["stays"] and not left[0]["minimised"], "the other window changed: %s" % left)
    expect(after is not None and bar.ask() is not None, "the bar is gone")


def t_nothing_acts_while_locked(s, bar):
    s.app("plain", "500x350")
    st = menu_of(bar)
    uuid = focused(st)
    locked = bar.ask("lock on")
    expect(locked["titles"] == [], "menus drawn while locked: %s" % locked["titles"])
    for row in ("win.minimise", "win.maximise", "win.close"):
        expect(not press(bar, st, row), "%s ran while locked" % row)
        expect(not press(bar, locked, row), "%s ran while locked" % row)
    time.sleep(0.7)
    w = window(s, uuid)
    expect(w and not w["minimised"] and not w["full_size"], "the window changed: %s" % w)


def t_another_path_gets_no_right(s, bar):
    s.app("plain", "500x350")
    st = bar.until(lambda v: v["app"] == "Plain", "the window")
    time.sleep(1.5)
    expect("Window" not in bar.ask()["titles"], "a program the grant does not name got the right")


def run(root, grants, test):
    s = session(root, grants, outputs=2)
    try:
        if test is t_another_path_gets_no_right:
            copy = os.path.join(s.dir, "barprobe")
            shutil.copy(PROBE, copy)
            bar = Bar(s, copy)
        else:
            bar = Bar(s)
        bar.ask("foreign on")
        test(s, bar)
    except Exception:
        print(s.read("bridge.log")[-600:], flush=True)
        raise
    finally:
        s.close()


def main():
    if not shutil.which("kwin_wayland"):
        print("SKIP: no kwin_wayland here")
        return 1 if os.environ.get("TAOS_TEST_REQUIRE_KWIN") == "1" else 0
    for name in ("barprobe", "menuapp"):
        if not os.path.exists(os.path.join(BUILD, name)):
            print("FAIL: %s is not built (set TAOS_BARMENUS_BUILD)" % name)
            return 1
    root = tempfile.mkdtemp(prefix="taos-winmenu-root-")
    failed = passed = 0
    grants = None
    try:
        subprocess.run(["sh", os.path.join(KWIN_DIR, "install.sh"), "--destdir", root], check=True,
                       stdout=subprocess.DEVNULL)
        grants = grant_dir()
        for test in [v for k, v in list(globals().items()) if k.startswith("t_")]:
            try:
                run(root, grants, test)
                passed += 1
                print("ok   " + test.__name__[2:], flush=True)
            except Exception as e:
                failed += 1
                print("FAIL %s: %s" % (test.__name__[2:], e), flush=True)
    finally:
        shutil.rmtree(root, ignore_errors=True)
        if grants:
            shutil.rmtree(grants, ignore_errors=True)
    print("-- %d passed, %d failed" % (passed, failed))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
