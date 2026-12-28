#!/usr/bin/python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""How a window feels under the pointer in the taOS desktop: the real KWin, the taOS title bar (Aurorae) and
kwinrc, the bridge's scripts and a stand-in dock.

The title bar moves a window from every row but the thin strip at the very top, which resizes it. Windows stacked by
quick tiling get equal heights in the usable area. A resized edge stops at the dock's gap. With TAOS_DOCK_BIN the
built taos-dock is used too (TAOS_DOCK_ENV: what it needs to run).

Needs what test_window_fit_kwin.py needs, plus KWin's Aurorae decoration plugin.

    python3 native/kwin/tests/window-fit/test_window_feel_kwin.py [name...]
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time

from pointer import Pointer
from test_window_fit_kwin import CLIENT, KWIN_DIR, Session

TITLE_BY_STYLE = {"islands": 48, "glass": 44}
TITLE = TITLE_BY_STYLE[os.environ.get("TAOS_FRAME_STYLE", "islands")]
STRIP = 3                   # its rows that resize
BASE = (400, 200, 1200, 600)


class Desk:
    def __init__(self, root, dock=(), style=None, hide_inactive=False, scheme="dark", compose="Q", extra_env=None):
        """dock: None = the plain stand-in dock of the other tests; () = the same; a tuple of wlclient's dock
        arguments = that dock; False = no dock at all."""
        self.style = style or os.environ.get("TAOS_FRAME_STYLE", "islands")
        self.title_height = TITLE_BY_STYLE.get(self.style, 48)
        with open(os.path.join(KWIN_DIR, "profiles/desktop/kwinrc")) as f:
            kwinrc = f.read()
        share = os.path.join(root, "opt/taos/kwin/share")
        qml_dir = os.environ.get("TAOS_KWIN_QML_DIR") or os.path.join(root, "opt/taos/shell/kwin-qml")
        own = {} if dock == () else {"dock": None}
        env = {
            "KWIN_WAYLAND_NO_PERMISSION_CHECKS": "1",
            "KWIN_SCREENSHOT_NO_PERMISSION_CHECKS": "1",
            "XDG_DATA_DIRS": share + ":" + os.environ.get("XDG_DATA_DIRS", "/usr/local/share:/usr/share"),
        }
        if compose:
            env["KWIN_COMPOSE"] = compose
        if os.path.isdir(qml_dir):
            env["QML_IMPORT_PATH"] = qml_dir
        if extra_env:
            env.update(extra_env)
        auroraerc = (
            f"[taos]\nstyle={self.style}\n"
            f"hideInactive={'true' if hide_inactive else 'false'}\n"
            f"scheme={scheme}\n"
            f"animations=false\n"
        )
        self.s = Session(root, kwinrc=kwinrc, **own, extra_env=env, extra_configs={"auroraerc": auroraerc})
        if dock:
            self.s.spawn([sys.executable, CLIENT, "dock", *map(str, dock)], "dock.log")
            self.s.until(lambda: "dock mapped" in self.s.read("dock.log"), "the dock")
        self.pointer = Pointer(self.s.env["XDG_RUNTIME_DIR"], self.s.env["WAYLAND_DISPLAY"])

    def window(self, app="bar", size="800x600", *args):
        w = self.s.app(app, size, "--decorated", *args)
        if w["h"] == int(size.split("x")[1]):
            klog = self.s.read("kwin.log")[-1200:]
            raise AssertionError("no title bar: is KWin's Aurorae plugin installed? %s\nkwin.log:\n%s" % (w, klog))
        return w

    def get(self, app="bar"):
        return next(w for w in self.s.script() if w["app"] == app)

    def place(self, x, y, w, h, app="bar"):
        self.s.script('workspace.windowList().forEach(function (v) { if (String(v.resourceClass) === "%s") '
                      'v.frameGeometry = { x: %d, y: %d, width: %d, height: %d }; });' % (app, x, y, w, h))
        time.sleep(0.4)
        return self.get(app)

    def drag(self, x, y, dx, dy, app="bar", **how):
        self.pointer.drag(x, y, dx, dy, **how)
        return self.get(app)


def frame(w):
    return w["x"], w["y"], w["w"], w["h"]


def what(before, after):
    if (after["w"], after["h"]) != (before["w"], before["h"]):
        return "resize"
    return "move" if (after["x"], after["y"]) != (before["x"], before["y"]) else "nothing"


# ------------------------------------------------------------- the title bar
def t_every_row_of_the_title_bar_below_the_strip_moves(d):
    d.window()
    wrong = []
    th = d.title_height
    for row in (STRIP, STRIP + 1, 6, 10, 14, 17, 18, 24, 30, th - 1):
        for col in (3, 112, 600, -3):
            w = d.place(*BASE)
            a = d.drag(w["x"] + (col if col >= 0 else w["w"] + col), w["y"] + row, 30, 25)
            if what(w, a) != "move":
                wrong.append("row %d column %d: %s %s" % (row, col, what(w, a), frame(a)))
    if wrong:
        raise AssertionError("; ".join(wrong))


def t_the_strip_and_the_corners_resize(d):
    d.window()
    x, y, width, height = BASE
    # name, where to press, the drag, the frame expected
    for name, at, by, want in (
            ("top row", (x + 600, y), (0, -40), (x, y - 40, width, height + 40)),
            ("last strip row", (x + 600, y + STRIP - 1), (0, -40), (x, y - 40, width, height + 40)),
            ("top left corner", (x + 2, y + 1), (-40, -30), (x - 40, y - 30, width + 40, height + 30)),
            ("left of the bar", (x - 3, y + 10), (-40, -30), (x - 40, y - 30, width + 40, height + 30)),
            ("top right corner", (x + width - 3, y + 1), (40, -30), (x, y - 30, width + 40, height + 30)),
            ("left edge", (x - 3, y + 300), (-60, 0), (x - 60, y, width + 60, height)),
            ("below the window", (x + 600, y + height + 3), (0, 70), (x, y, width, height + 70))):
        d.place(*BASE)
        a = d.drag(*at, *by)
        if any(abs(g - e) > 3 for g, e in zip(frame(a), want)):
            raise AssertionError("%s: %s, wanted %s" % (name, frame(a), want))


def t_the_title_bar_buttons_work(d):
    d.window()
    w = d.place(*BASE)
    if d.style == "glass":
        close_pt = (28, 22)
        max_pt = (80, 22)
    else:
        close_pt = (22, 20)
        max_pt = (86, 20)
    d.pointer.click(w["x"] + max_pt[0], w["y"] + max_pt[1])     # maximise: the third button
    a = d.get()
    if a["max"] != 3:
        raise AssertionError("the maximise button did nothing: %s" % a)
    d.pointer.click(a["x"] + max_pt[0], a["y"] + max_pt[1])
    a = d.get()
    if a["max"] != 0 or frame(a) != frame(w):
        raise AssertionError("the restore button did not restore: %s" % a)
    d.pointer.click(w["x"] + close_pt[0], w["y"] + close_pt[1])      # close
    time.sleep(0.5)
    if any(v["app"] == "bar" for v in d.s.script()):
        raise AssertionError("the close button did nothing")


def t_chromium_moves_from_its_title_bar(d):
    extra = os.environ.get("TAOS_TEST_CHROMIUM_ARGS", "").split()
    d.s.spawn([shutil.which("chromium"), "--ozone-platform=wayland", "--user-data-dir=" + d.s.dir + "/c",
               "--no-first-run", "--disable-gpu", "--password-store=basic", *extra,
               "--app=data:text/html,hello"], "chromium.log")
    d.s.until(lambda: any("chrom" in w["app"].lower() for w in d.s.script()), "Chromium's window", 60)
    time.sleep(6)
    app = next(w["app"] for w in d.s.script() if "chrom" in w["app"].lower())
    wrong = []
    for row in (STRIP, 10, 17, 30):
        w = d.place(*BASE, app=app)
        a = d.drag(w["x"] + 700, w["y"] + row, 30, 25, app=app)
        if what(w, a) != "move":
            wrong.append("row %d: %s %s" % (row, what(w, a), frame(a)))
    if wrong:
        raise AssertionError("; ".join(wrong))


def t_after_opening_a_window_is_the_persons(d):
    # A guard: the window rule fits a new window once, then lets the person's own drags stand, also for an app that
    # rounds or refuses the size it was asked for.
    for app, args in (("rounds", ("--round", "16")), ("refuses", ("--stubborn",))):
        w = d.window(app, "1873x1300", *args)
        area = w["area"]
        if w["y"] < area[1]:
            raise AssertionError("%s: the title bar opened above the area: %s" % (app, w))
        a = d.drag(w["x"] + 900, w["y"] + 17, 0, 300, app=app)
        if a["y"] < w["y"] + 290 or a["y"] + a["h"] <= area[1] + area[3]:
            raise AssertionError("%s: could not be moved behind the dock: %s -> %s" % (app, frame(w), frame(a)))
        if app == "rounds":
            b = d.drag(a["x"] + a["w"] + 3, a["y"] + 200, 400, 0, app=app)
            if b["w"] < a["w"] + 380 or b["y"] != a["y"]:
                raise AssertionError("%s: the resize did not stay: %s -> %s" % (app, frame(a), frame(b)))
        close(d, app)


# ------------------------------------------------------------- resizing towards the dock
# A dock as taos-dock makes it: 62 high, 4 above the screen edge, so windows end 4 above it too. The scope is not
# KWin's "dock": that is a dock KWin would also snap a window onto, as on a desktop whose dock predates the fix.
GAP_DOCK = (62, 4, "bottom", "taos-dock")


def edges(w):
    ax, ay, aw, ah = w["area"]
    return ax, ay, ax + aw, ay + ah


def resize_bottom_to(d, target, app="bar", undecorated=False, corner=False):
    w = d.place(400, 300, 1200, 500, app=app)
    bottom = w["y"] + w["h"]
    if undecorated:     # KWin's Super+right resize takes the edge nearest the pointer
        x, y = w["x"] + w["w"] // 2, bottom - 20
    else:
        x, y = w["x"] + (w["w"] + 3 if corner else w["w"] // 2), bottom + 3
    a = d.drag(x, y, 40 if corner else 0, target - bottom, app=app, meta_right=undecorated)
    return a["y"] + a["h"]


def bottom_stops_above_the_dock(d, **how):
    app = how.get("app", "bar")
    limit = edges(d.get(app))[3]
    dock_top = limit + 4
    wrong = []
    for label, target, want in (("well short", limit - 40, limit - 40), ("within snapping", limit - 6, limit),
                                ("onto the gap line", limit, limit), ("onto the dock's top", dock_top, limit),
                                ("just past it", dock_top + 8, limit), ("far past it", dock_top + 30, limit),
                                ("to the screen's edge", 1199, limit)):
        got = resize_bottom_to(d, target, **how)
        if abs(got - want) > 1:
            wrong.append("%s (%d): ends at %d, wanted %d" % (label, target, got, want))
    if wrong:
        raise AssertionError("gap line %d, dock top %d: %s" % (limit, dock_top, "; ".join(wrong)))


def t_a_resized_bottom_edge_stops_above_the_dock(d):
    d.window()
    bottom_stops_above_the_dock(d)
    bottom_stops_above_the_dock(d, corner=True)


t_a_resized_bottom_edge_stops_above_the_dock.dock = GAP_DOCK


def t_a_window_without_a_title_bar_stops_there_too(d):
    d.s.app("plain", "800x600")
    bottom_stops_above_the_dock(d, app="plain", undecorated=True)


t_a_window_without_a_title_bar_stops_there_too.dock = GAP_DOCK


def t_the_largest_window_is_the_whole_area(d):
    d.window()
    w = d.place(400, 300, 1200, 500)
    ax, ay, ar, ab = edges(w)
    a = d.drag(w["x"] + 600, w["y"] + 1, 0, ay - w["y"], app="bar")
    a = d.drag(a["x"] + 600, a["y"] + a["h"] + 3, 0, 700, app="bar")
    if (a["y"], a["y"] + a["h"]) != (ay, ab):
        raise AssertionError("not as tall as the area %s: %s" % (w["area"], frame(a)))


t_the_largest_window_is_the_whole_area.dock = GAP_DOCK


def t_a_dock_on_the_left_keeps_its_gap_and_the_other_edges_are_free(d):
    d.window()
    w = d.place(400, 300, 1200, 500)
    limit = edges(w)[0]
    if limit != 70:
        raise AssertionError("the stand-in dock reserves %s" % (w["area"],))
    for target in (limit - 4, limit - 30, 0):
        w = d.place(400, 300, 1200, 500)
        a = d.drag(w["x"] - 3, w["y"] + 200, target - w["x"], 0, app="bar")
        if a["x"] != limit or a["x"] + a["w"] != w["x"] + w["w"]:
            raise AssertionError("left edge to %d: %s, wanted x %d" % (target, frame(a), limit))
    got = resize_bottom_to(d, 1180)
    if abs(got - 1180) > 3:
        raise AssertionError("no dock below, yet the bottom edge ended at %d, not 1180" % got)


t_a_dock_on_the_left_keeps_its_gap_and_the_other_edges_are_free.dock = (62, 4, "left", "taos-dock")


def t_without_a_dock_there_is_no_gap(d):
    d.window()
    got = resize_bottom_to(d, 1180)
    if abs(got - 1180) > 3:
        raise AssertionError("the bottom edge ended at %d, not 1180" % got)


t_without_a_dock_there_is_no_gap.dock = False


def t_a_window_already_behind_the_dock_is_left_there(d):
    d.window()
    w = d.place(400, 300, 1200, 500)
    w = d.drag(w["x"] + 600, w["y"] + 17, 0, 400, app="bar")             # moved down behind the dock
    if w["y"] + w["h"] <= edges(w)[3] + 20:
        raise AssertionError("could not be moved behind the dock: %s" % (frame(w),))
    a = d.drag(w["x"] + w["w"] + 3, w["y"] + 100, 200, 0, app="bar")
    if (a["w"], a["y"], a["h"]) != (w["w"] + 200, w["y"], w["h"]):
        raise AssertionError("a sideways resize changed the height: %s -> %s" % (frame(w), frame(a)))


t_a_window_already_behind_the_dock_is_left_there.dock = GAP_DOCK


def real_dock(d):
    """Start the built taos-dock. False where the shell is not built (TAOS_DOCK_BIN unset)."""
    binary = os.environ.get("TAOS_DOCK_BIN")
    if not binary:
        print("     (no TAOS_DOCK_BIN: the real dock was not tried)")
        return False
    # a SWAYSOCK left behind by an earlier sway session must not count as sway
    run = ["env", "QT_QPA_PLATFORM=wayland", "TAOS_DOCK_ENGINE=cli", "TAOS_DOCK_GAP=4",
           "SWAYSOCK=" + d.s.dir + "/gone.sock", *os.environ.get("TAOS_DOCK_ENV", "").split(), binary]
    d.s.spawn(run, "dock.log")
    d.window()
    try:
        d.s.until(lambda: edges(d.get())[3] < 1190, "the real dock's reserved strip")
    except Exception:
        raise AssertionError("the real dock did not reserve a strip: %s" % d.s.read("dock.log")[-800:])
    d.dock_command = run
    return True


def say(d, expression):
    d.s.seq += 1
    mark = "SAY%d " % d.s.seq
    d.s.script('print("%s" + (%s));' % (mark, expression))
    d.s.until(lambda: mark in d.s.read("kwin.log"), "the script's answer")
    return d.s.read("kwin.log").split(mark)[1].split("\n")[0]


DOCK_WINDOWS = ('JSON.stringify(workspace.windowList().filter(function (v) { return String(v.resourceClass)'
                '.indexOf("dock") >= 0; }).map(function (v) { var f = v.frameGeometry; '
                'return [f.x, f.y, f.width, f.height, v.dock]; }))')
ACTIVE = 'workspace.activeWindow ? String(workspace.activeWindow.resourceClass) : "-"'


def t_the_real_dock_still_takes_keys_and_clicks(d):
    if not real_dock(d):
        return
    if say(d, ACTIVE) != "bar":
        raise AssertionError("the dock took the focus when it started: %s" % say(d, ACTIVE))
    d.s.spawn(d.dock_command + ["focus"], "dock-focus.log")
    d.s.until(lambda: "dock" in say(d, ACTIVE), "the keyboard on the dock")
    d.pointer.key(1, True)          # Escape: the dock lets the keyboard go
    d.pointer.key(1, False)
    time.sleep(0.8)
    before = json.loads(say(d, DOCK_WINDOWS))
    if len(before) != 1 or not before[0][4]:
        raise AssertionError("KWin does not take the dock's surface for a dock: %s" % before)
    x, y, width, height, _ = before[0]
    d.pointer.click(x + width // 2, y + height // 2, right=True)
    d.s.until(lambda: len(json.loads(say(d, DOCK_WINDOWS))) > 1, "the dock's menu after a right click")


t_the_real_dock_still_takes_keys_and_clicks.dock = False


def t_the_real_dock_is_never_snapped_onto(d):
    # Only where the shell is built: TAOS_DOCK_BIN names taos-dock. Measured with the button still down.
    if not real_dock(d):
        return
    limit = edges(d.get())[3]
    wrong = []
    for target in (limit - 6, limit + 4, limit + 7):
        w = d.place(1320, 300, 1200, 500)     # over the dock, which is centred
        seen = []
        d.drag(w["x"] + 600, w["y"] + w["h"] + 3, 0, target - w["y"] - w["h"], app="bar",
               held=lambda: seen.append(d.get()))
        got = seen[0]["y"] + seen[0]["h"]
        want = limit
        if got != want:
            wrong.append("to %d: the edge is at %d while dragging, wanted %d" % (target, got, want))
    if wrong:
        raise AssertionError("; ".join(wrong))


t_the_real_dock_is_never_snapped_onto.dock = False


# ------------------------------------------------------------- tiles
def tile(d, app, slot):
    d.s.script('workspace.windowList().forEach(function (v) { if (String(v.resourceClass) === "%s") '
               'workspace.activeWindow = v; }); workspace.%s();' % (app, slot))
    time.sleep(0.8)
    return d.get(app)


def close(d, app):
    d.s.script('workspace.windowList().forEach(function (v) { if (String(v.resourceClass) === "%s") '
               'v.closeWindow(); });' % app)
    time.sleep(0.8)


def stack(d, top="one", bottom="two"):
    d.window(top)
    tile(d, top, "slotWindowQuickTileTop")
    d.window(bottom)
    tile(d, bottom, "slotWindowQuickTileBottom")
    return d.get(top), d.get(bottom)


def equal(a, b, label):
    area = a["area"]
    if not (abs(a["h"] - b["h"]) <= 1 and a["y"] == area[1] and b["y"] == a["y"] + a["h"]
            and b["y"] + b["h"] == area[1] + area[3]):
        raise AssertionError("%s: not equal halves of %s: %s and %s" % (label, area, frame(a), frame(b)))


def t_stacked_tiles_are_equal_halves_of_the_usable_area(d):
    equal(*stack(d), "two tiled windows")


def t_a_dragged_split_lasts_only_as_long_as_its_windows(d):
    a, b = stack(d)
    a = d.drag(a["x"] + 900, a["y"] + a["h"] + 1, 0, 900, app="one")
    b = d.get("two")
    if not (a["h"] > 700 and b["y"] == a["y"] + a["h"]):
        raise AssertionError("the split did not follow the drag: %s and %s" % (frame(a), frame(b)))
    d.window("other")                    # a floating window: the split stays
    if frame(d.get("one")) != frame(a):
        raise AssertionError("an untiled window moved the split: %s" % (frame(d.get("one")),))
    close(d, "one")
    d.window("three")
    equal(tile(d, "three", "slotWindowQuickTileTop"), d.get("two"), "a new window beside one that stayed")
    a = d.drag(1000, d.get("two")["y"] + 1, 0, 300, app="three")
    tile(d, "two", "slotWindowQuickTileTop")     # Super+Up on the bottom window takes it out of its tile
    tile(d, "two", "slotWindowQuickTileBottom")
    equal(d.get("three"), d.get("two"), "tiled again")


def t_a_minimum_height_is_kept(d):
    d.window("one")
    tile(d, "one", "slotWindowQuickTileTop")
    d.window("tall", "800x700", "--min", "800x700")
    b = tile(d, "tall", "slotWindowQuickTileBottom")
    a = d.get("one")
    area = a["area"]
    if not (b["h"] >= 734 and a["h"] + b["h"] == area[3] and b["y"] == a["y"] + a["h"]):
        raise AssertionError("the minimum height was not kept: %s and %s in %s" % (frame(a), frame(b), area))


def t_glass_frame_moves_resizes_and_buttons_work(d):
    d.window()
    w = d.place(*BASE)
    if w["h"] != BASE[3]:
        raise AssertionError("unexpected frame height: %s" % (frame(w),))
    # Move from title bar below top 3 px strip.
    a = d.drag(w["x"] + 600, w["y"] + 20, 30, 25)
    if what(w, a) != "move":
        raise AssertionError("glass title bar did not move: %s -> %s" % (frame(w), frame(a)))
    # Top strip resizes.
    w = d.place(*BASE)
    a = d.drag(w["x"] + 600, w["y"] + 1, 0, -40)
    if what(w, a) != "resize":
        raise AssertionError("glass top strip did not resize: %s -> %s" % (frame(w), frame(a)))
    # Buttons work (maximise, restore, close).
    w = d.place(*BASE)
    d.pointer.click(w["x"] + 80, w["y"] + 22)
    a = d.get()
    if a["max"] != 3:
        raise AssertionError("glass maximise button did nothing: %s" % a)
    d.pointer.click(a["x"] + 80, a["y"] + 22)
    a = d.get()
    if a["max"] != 0:
        raise AssertionError("glass restore button did nothing: %s" % a)
    d.pointer.click(w["x"] + 28, w["y"] + 22)
    time.sleep(0.5)
    if any(v["app"] == "bar" for v in d.s.script()):
        raise AssertionError("glass close button did nothing")


t_glass_frame_moves_resizes_and_buttons_work.style = "glass"


def t_hide_inactive_hover_brings_islands_back_and_close_works(d):
    d.window("back")
    wb = d.place(300, 200, 700, 500, app="back")
    d.window("front")
    wf = d.place(1200, 200, 700, 500, app="front")
    # Focus front so back is inactive and its islands are hidden.
    d.pointer.click(wf["x"] + 350, wf["y"] + 250)
    time.sleep(0.3)
    if say(d, ACTIVE) != "front":
        raise AssertionError("front did not take focus: %s" % say(d, ACTIVE))
    # Hover over back's 48 px title strip, then click its close button.
    d.pointer.move(wb["x"] + 22, wb["y"] + 20)
    time.sleep(0.3)
    d.pointer.click(wb["x"] + 22, wb["y"] + 20)
    time.sleep(0.5)
    if any(v["app"] == "back" for v in d.s.script()):
        raise AssertionError("clicking close on hovered hidden-inactive island did not close back")


t_hide_inactive_hover_brings_islands_back_and_close_works.hide_inactive = True


TESTS = [t_stacked_tiles_are_equal_halves_of_the_usable_area, t_a_dragged_split_lasts_only_as_long_as_its_windows,
         t_a_minimum_height_is_kept, t_every_row_of_the_title_bar_below_the_strip_moves, t_the_strip_and_the_corners_resize,
         t_the_title_bar_buttons_work, t_glass_frame_moves_resizes_and_buttons_work,
         t_hide_inactive_hover_brings_islands_back_and_close_works, t_after_opening_a_window_is_the_persons,
         t_a_resized_bottom_edge_stops_above_the_dock, t_a_window_without_a_title_bar_stops_there_too,
         t_the_largest_window_is_the_whole_area, t_a_dock_on_the_left_keeps_its_gap_and_the_other_edges_are_free,
         t_without_a_dock_there_is_no_gap, t_a_window_already_behind_the_dock_is_left_there,
         t_the_real_dock_is_never_snapped_onto, t_the_real_dock_still_takes_keys_and_clicks]


def main():
    if not shutil.which("kwin_wayland"):
        print("SKIP: no kwin_wayland here")
        return 1 if os.environ.get("TAOS_TEST_REQUIRE_KWIN") == "1" else 0
    if not shutil.which("chromium") and os.environ.get("TAOS_TEST_REQUIRE_CHROMIUM") == "1":
        print("FAIL: no chromium here")
        return 1
    root = tempfile.mkdtemp(prefix="taos-feel-root-")
    failed = passed = 0
    try:
        subprocess.run(["sh", os.path.join(KWIN_DIR, "install.sh"), "--destdir", root], check=True,
                       stdout=subprocess.DEVNULL)
        for test in TESTS + ([t_chromium_moves_from_its_title_bar] if shutil.which("chromium") else []):
            name = test.__name__[2:]
            if sys.argv[1:] and name not in sys.argv[1:]:
                continue
            desk = None
            try:
                desk = Desk(
                    root,
                    getattr(test, "dock", ()),
                    style=getattr(test, "style", None),
                    hide_inactive=getattr(test, "hide_inactive", False),
                )
                test(desk)
                passed += 1
                print("ok   " + name, flush=True)
            except Exception as e:
                failed += 1
                print("FAIL %s: %s" % (name, e), flush=True)
            finally:
                if desk:
                    desk.s.close()
    finally:
        shutil.rmtree(root, ignore_errors=True)
    print("-- %d passed, %d failed" % (passed, failed))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
