#!/usr/bin/python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The top bar's menus with a real Qt program in a real KWin (virtual output, no screen needed).

The bar's window tracker, registrar and controller (barprobe, built here against the system's Qt), the real
window bridge and a small Qt Widgets program (menuapp). Build the two programs first:

    cmake -S native/kwin/tests/bar-menus -B /tmp/build-barmenus -G Ninja && cmake --build /tmp/build-barmenus
    TAOS_BARMENUS_BUILD=/tmp/build-barmenus python3 native/kwin/tests/bar-menus/test_bar_menus_kwin.py

Without kwin_wayland the run is skipped (exit 0) unless TAOS_TEST_REQUIRE_KWIN=1. Without the two programs
it fails.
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
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "window-fit"))
from test_window_fit_kwin import KWIN_DIR, Session  # noqa: E402

BUILD = os.environ.get("TAOS_BARMENUS_BUILD", "")


class Bar:
    """barprobe, asked over its stdin."""

    def __init__(self, s, program=""):
        self.s = s
        self.p = subprocess.Popen([program or os.path.join(BUILD, "barprobe")], env=s.env, stdin=subprocess.PIPE,
                                  stdout=subprocess.PIPE, text=True)
        s.procs.append(self.p)

    def ask(self, command="state"):
        self.p.stdin.write(command + "\n")
        self.p.stdin.flush()
        line = self.p.stdout.readline()
        if not line:
            raise RuntimeError("barprobe is gone")
        return json.loads(line)

    def until(self, cond, what, seconds=20):
        end = time.monotonic() + seconds
        state = self.ask()
        while not cond(state):
            if time.monotonic() > end:
                raise RuntimeError("no %s; the bar has %s" % (what, json.dumps(state)[:900]))
            time.sleep(0.2)
            state = self.ask()
        return state


def start_app(s, log):
    env = dict(s.env, QT_QPA_PLATFORM="wayland", QT_QUICK_BACKEND="software")
    with open(os.path.join(s.dir, log), "ab") as f:
        s.procs.append(subprocess.Popen([os.path.join(BUILD, "menuapp")], env=env, stdout=f,
                                        stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL))


def said(s, log, text):
    s.until(lambda: text in s.read(log), "'%s' from the program (it said: %s)" % (text, s.read(log)[-400:]))


def expect(cond, what):
    if not cond:
        raise AssertionError(what)


def row(state, title, text):
    menu = state["rows"][state["titles"].index(title)]
    return next(r["id"] for r in menu if r.get("text") == text)


def focused(state):
    return next((w["uuid"] for w in state["windows"] if w["focused"]), "")


def t_without_the_bar_the_menu_stays_in_the_window(s):
    start_app(s, "alone.log")
    said(s, "alone.log", "menubar native=0 inwindow=1")


def t_with_other_programs_off_the_menu_stays_in_the_window(s):
    bar = Bar(s)
    bar.ask("foreign off")
    start_app(s, "off.log")
    said(s, "off.log", "menubar native=0 inwindow=1")
    expect(bar.ask()["registrations"] == 0, "a program registered although the name was not owned")


def t_the_bar_draws_and_runs_a_real_qt_menu(s):
    bar = Bar(s)
    bar.ask()
    start_app(s, "app.log")
    said(s, "app.log", "menubar native=1 inwindow=0")
    first = bar.until(lambda st: st["titles"] == ["File"] and st["rows"][0], "the menu of the first window")
    window = focused(first)
    expect(window, "no focused window: %s" % first["windows"])
    expect(bar.ask("press %d %s" % (first["serial"], row(first, "File", "Open")))["ok"], "the press was refused")
    said(s, "app.log", "ran open")

    # the menu had the keyboard: the window gets it back
    bar.ask("open")
    bar.ask("verb minimise " + window)
    bar.until(lambda st: not focused(st), "the window to lose the keyboard")
    expect(bar.ask()["titles"] == ["File"], "the open menu changed under the pointer")
    bar.ask("giveback")
    bar.until(lambda st: focused(st) == window, "the keyboard back in the window")
    bar.ask("close")

    state = bar.until(lambda st: st["titles"] == ["File"] and st["rows"][0], "the rows after the menu closed")
    expect(bar.ask("press %d %s" % (state["serial"], row(state, "File", "New Window")))["ok"], "press refused")
    said(s, "app.log", "opened second")
    second = bar.until(lambda st: st["titles"] == ["Tools"] and st["rows"][0], "the second window's own menu")
    expect(focused(second) != window, "the second window is not the focused one")
    expect(not bar.ask("press %d %s" % (first["serial"], row(first, "File", "Open")))["ok"],
           "a press drawn for the first window ran after the focus moved")
    expect(bar.ask("press %d %s" % (second["serial"], row(second, "Tools", "Ping")))["ok"], "press refused")
    said(s, "app.log", "ran ping")
    bar.ask("verb focus " + window)
    bar.until(lambda st: st["titles"] == ["File"], "the first window's menu again")
    expect(s.read("app.log").count("ran open") == 1, "Open ran more than once")


def main():
    if not shutil.which("kwin_wayland"):
        print("SKIP: no kwin_wayland here")
        return 1 if os.environ.get("TAOS_TEST_REQUIRE_KWIN") == "1" else 0
    for program in ("barprobe", "menuapp"):
        if not os.path.exists(os.path.join(BUILD, program)):
            print("FAIL: %s is not built (set TAOS_BARMENUS_BUILD)" % program)
            return 1
    root = tempfile.mkdtemp(prefix="taos-barmenus-root-")
    failed = passed = 0
    try:
        subprocess.run(["sh", os.path.join(KWIN_DIR, "install.sh"), "--destdir", root], check=True,
                       stdout=subprocess.DEVNULL)
        for test in (t_without_the_bar_the_menu_stays_in_the_window,
                     t_with_other_programs_off_the_menu_stays_in_the_window,
                     t_the_bar_draws_and_runs_a_real_qt_menu):
            s = Session(root, dock=0)
            try:
                test(s)
                passed += 1
                print("ok   " + test.__name__[2:], flush=True)
            except Exception as e:
                failed += 1
                print("FAIL %s: %s" % (test.__name__[2:], e), flush=True)
                print(s.read("bridge.log")[-600:], flush=True)
            finally:
                s.close()
    finally:
        shutil.rmtree(root, ignore_errors=True)
    print("-- %d passed, %d failed" % (passed, failed))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
