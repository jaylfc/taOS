#!/usr/bin/python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""taOS apps carry the desktop's window frame: a real app window (Taos::runQmlApp) in the real KWin.

    TAOS_FRAME_PROBE=<build>/resize_probe python3 check_app_frame_kwin.py

On the taOS desktop session the frame is KWin's: it moves, maximises and closes the window, and the window has the
same size at every start. Under another session and on the phone the app keeps what it had.
"""
import os
import shutil
import subprocess
import sys
import tempfile

from test_window_feel_kwin import TITLE_BY_STYLE, Desk, frame, what
from test_window_fit_kwin import KWIN_DIR

HERE = os.path.dirname(os.path.abspath(__file__))
PROBE_QML = os.path.join(HERE, "../../../qt/tests/resize/probe.qml")
PROBE = os.environ.get("TAOS_FRAME_PROBE", "")
APP = "my.taos.resizeprobe"
W, H = 600, 450             # of probe.qml
KWIN_SESSION = {"XDG_SESSION_DESKTOP": "taos-kwin", "XDG_CURRENT_DESKTOP": "taOS"}


def start(desk):
    desk.s.spawn([PROBE, PROBE_QML], "probe.log")
    return desk.s.window(APP, wait=2.5)


def gone(desk, app=APP):
    desk.s.until(lambda: not any(w["app"] == app for w in desk.s.script()), "end of " + app, 10)


def t_the_frame_works(style):
    desk = Desk(ROOT, dock=False, style=style, extra_env=KWIN_SESSION)
    try:
        w = start(desk)
        title = TITLE_BY_STYLE[style]
        side = 8 if style == "glass" else 0   # the glass pane also has sides and a bottom
        assert (w["w"], w["h"]) == (W + 2 * side, H + title + side), f"no frame of the desktop: {w}, log {desk.s.read('probe.log')[-500:]}"
        w = desk.place(400, 200, 800, 600, app=APP)
        moved = desk.drag(w["x"] + 400, w["y"] + 20, 60, 45, app=APP)
        assert what(w, moved) == "move", f"the title bar does not move the window: {w} {moved}"
        close, big = ((28, 22), (80, 22)) if style == "glass" else ((22, 20), (86, 20))
        desk.pointer.click(moved["x"] + big[0], moved["y"] + big[1])
        full = desk.get(APP)
        assert full["max"] == 3, f"the full size button did nothing: {full}"
        desk.pointer.click(full["x"] + big[0], full["y"] + big[1])
        assert frame(desk.get(APP)) == frame(moved), "full size and back changed the window"
        desk.pointer.click(moved["x"] + close[0], moved["y"] + close[1])
        gone(desk)
    finally:
        desk.s.close()


def t_same_size_at_every_start():
    desk = Desk(ROOT, dock=False, extra_env=KWIN_SESSION)
    try:
        seen = []
        for _ in range(3):
            w = start(desk)
            seen.append((w["w"], w["h"]))
            desk.s.script('workspace.windowList().forEach(function (v) { if (String(v.resourceClass) === "my.taos.resizeprobe") '
                          "v.closeWindow(); });")
            gone(desk)
        assert len(set(seen)) == 1, f"the window grows: {seen}"
    finally:
        desk.s.close()


def t_elsewhere_nothing_changes():
    for name, env in (("another session", {"XDG_CURRENT_DESKTOP": "sway"}),
                      ("the phone", {**KWIN_SESSION, "TAOS_PHONE_CHROME": "1"})):
        desk = Desk(ROOT, dock=False, extra_env=env)
        try:
            w = start(desk)
            assert (w["w"], w["h"]) == (W, H), f"{name}: the desktop drew a frame: {w}"
        finally:
            desk.s.close()


def main():
    global ROOT
    if not shutil.which("kwin_wayland") or not PROBE:
        print("SKIP: needs kwin_wayland and TAOS_FRAME_PROBE")
        return 1 if os.environ.get("TAOS_TEST_REQUIRE_KWIN") == "1" else 0
    ROOT = tempfile.mkdtemp(prefix="taos-appframe-")
    failed = 0
    try:
        subprocess.run(["sh", os.path.join(KWIN_DIR, "install.sh"), "--destdir", ROOT], check=True,
                       stdout=subprocess.DEVNULL)
        tests = [("the frame works: islands", lambda: t_the_frame_works("islands")),
                 ("the frame works: glass", lambda: t_the_frame_works("glass")),
                 ("same size at every start", t_same_size_at_every_start),
                 ("elsewhere nothing changes", t_elsewhere_nothing_changes)]
        for label, fn in tests:
            try:
                fn()
                print("ok   " + label, flush=True)
            except Exception as e:  # noqa: BLE001 - every case is reported
                failed += 1
                print(f"FAIL {label}: {e}", flush=True)
    finally:
        shutil.rmtree(ROOT, ignore_errors=True)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
