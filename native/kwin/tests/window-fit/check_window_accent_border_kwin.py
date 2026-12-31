#!/usr/bin/python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Accent border on taOS KWin window frames.

Verifies (real KWin, OpenGL/llvmpipe, ScreenShot2):
  - two overlapping windows: front border is accent, back border is weaker accent
  - no accent pixel inside the content
  - no border when maximised
  - islands: no accent in the strip between the islands
  - palette change while windows are open updates both borders
  - light mode with a pale accent falls back to ink
"""
import json
import os
import shutil
import statistics
import subprocess
import sys
import tempfile
import time

from PIL import Image

from check_window_frames_blur_kwin import GL_ENV, NoOpenGLScreenshot, capture_workspace, kwin_compositor_summary, save_crop, start_wallpaper
from test_window_feel_kwin import Desk, tile
from test_window_fit_kwin import CLIENT, KWIN_DIR

# Graphite dark accent (#4FD8B4) and graphite-ice dark accent (#7FB2FF)
MINT = (0x4F, 0xD8, 0xB4)
ICE = (0x7F, 0xB2, 0xFF)
INK_LIGHT = (0x16, 0x16, 0x17)  # frame ink in light mode / text

def near(px, color, tol=45):
    return all(abs(int(px[i]) - color[i]) <= tol for i in range(3))

def accentish(px, accent, tol=55):
    # allow alpha blending over background: check hue-ish by dominant channel relation and distance
    r, g, b = [int(x) for x in px[:3]]
    ar, ag, ab = accent
    return abs(r - ar) <= tol and abs(g - ag) <= tol and abs(b - ab) <= tol

def strong_accent(px, accent):
    return accentish(px, accent, 50)

# what lies behind the softer line of a window in the back: dark frame and wallpaper, or the light wallpaper
BEHIND = {
    "dark": [(30, 30, 32), (20, 20, 22), (40, 40, 44)],
    "light": [(197, 202, 206), (215, 219, 223)],
}

def weak_accent(px, accent, scheme="dark"):
    r, g, b = [int(x) for x in px[:3]]
    ar, ag, ab = accent
    # weak should be closer to scaled accent than to full accent
    dr_full = abs(r - ar) + abs(g - ag) + abs(b - ab)
    targets = []
    for bg in BEHIND[scheme]:
        targets.append(tuple(int(ar * 0.55 + bg[i] * 0.45) for i in range(3)))
    dr_weak = min(sum(abs(r - t[i]) for i in range(3)) for t in targets)
    return dr_weak < dr_full and dr_weak <= 90

def sample_border_points(w, style):
    # return list of (x,y,label) points on the 2px accent border (outside content/body)
    x, y, ww, wh = w["x"], w["y"], w["w"], w["h"]
    title = 48 if style == "islands" else 44
    if style == "islands":
        top = y + title - 1  # top edge of border line just above body
        bottom = y + wh + 0
        left = x - 1
        right = x + ww + 0
        return [
            (x + ww // 2, top, "top"),
            (x + ww // 2, bottom, "bottom"),
            (left, y + title + 60, "left"),
            (right, y + title + 60, "right"),
        ]
    else:
        top = y - 1
        bottom = y + wh + 0
        left = x - 1
        right = x + ww + 0
        return [
            (x + ww // 2, top, "top"),
            (x + ww // 2, bottom, "bottom"),
            (left, y + 80, "left"),
            (right, y + 80, "right"),
        ]

def content_points(w, style):
    x, y, ww, wh = w["x"], w["y"], w["w"], w["h"]
    title = 48 if style == "islands" else 44
    inset = 10
    return [
        (x + ww // 2, y + title + inset, "content-top"),
        (x + ww // 2, y + wh - inset, "content-bottom"),
        (x + inset, y + title + 60, "content-left"),
        (x + ww - inset, y + title + 60, "content-right"),
    ]

def gap_points(w):
    # islands gap between island 1 and 2: around x+108..116, y within title strip
    x, y = w["x"], w["y"]
    return [(x + 112, y + 20, "gap1"), (x + 114, y + 10, "gap2")]

def write_appearance(path, theme, mode):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        json.dump({"theme": theme, "mode": mode}, f)

def start_desk(root, style, scheme, appearance_path, extra=None):
    env = dict(GL_ENV)
    env["TAOS_APPEARANCE"] = appearance_path
    if extra:
        env.update(extra)
    return Desk(root, dock=False, style=style, hide_inactive=False, scheme=scheme, compose="", extra_env=env)

def run_two_windows(root, shots_dir, style, scheme, palette, expected_accent):
    app_json = os.path.join(root, "cfg", f"appearance-{style}-{scheme}-{palette}.json")
    write_appearance(app_json, palette, "dark" if scheme == "dark" else "light")
    desk = start_desk(root, style, scheme, app_json)
    try:
        start_wallpaper(desk, scheme)
        desk.window("back", "700x460")
        wb = desk.place(180, 140, 700, 460 + (48 if style == "islands" else 44), app="back")
        desk.window("front", "700x460")
        wf = desk.place(420, 260, 700, 460 + (48 if style == "islands" else 44), app="front")
        desk.pointer.click(wf["x"] + 350, wf["y"] + 200)
        time.sleep(0.6)
        img = capture_workspace(desk.s)
        save_crop(img, shots_dir, f"accent-{style}-{scheme}-{palette}.png")

        # front border should be accent
        for x, y, name in sample_border_points(wf, style):
            px = img.getpixel((x, y))
            if not strong_accent(px, expected_accent):
                raise AssertionError(f"front {name} border not accent {expected_accent}: got {px} at {(x,y)}")
        # islands: the program has square corners, the line goes round them without a gap
        if style == "islands":
            right, bottom = wf["x"] + wf["w"], wf["y"] + wf["h"]
            for x, y in [(right, bottom - 1), (right - 1, bottom), (wf["x"] - 1, bottom - 1), (wf["x"], bottom)]:
                px = img.getpixel((x, y))
                if not strong_accent(px, expected_accent):
                    raise AssertionError(f"line broken at the corner: got {px} at {(x,y)}")
        # back border should be weaker accent (sample a visible edge of back window)
        # use left edge of back window which is not covered by front
        bx, by, bw, bh = wb["x"], wb["y"], wb["w"], wb["h"]
        title = 48 if style == "islands" else 44
        back_points = [(bx - 1, by + title + 40, "back-left")]
        if style == "islands":
            back_points.append((bx + 100, by + title - 1, "back-top"))
        else:
            back_points.append((bx + 100, by - 1, "back-top"))
        for x, y, name in back_points:
            px = img.getpixel((x, y))
            if strong_accent(px, expected_accent):
                raise AssertionError(f"back {name} border unexpectedly full accent: got {px} at {(x,y)}")
            if not weak_accent(px, expected_accent, scheme):
                raise AssertionError(f"back {name} border not weak accent {expected_accent}: got {px} at {(x,y)}")

        # no accent pixel inside content
        for x, y, name in content_points(wf, style):
            px = img.getpixel((x, y))
            if strong_accent(px, expected_accent):
                raise AssertionError(f"accent leaked into content {name}: got {px} at {(x,y)}")

        # islands: no accent in gap between islands
        if style == "islands":
            for x, y, name in gap_points(wf):
                px = img.getpixel((x, y))
                if strong_accent(px, expected_accent):
                    raise AssertionError(f"accent leaked into island gap {name}: got {px} at {(x,y)}")

        # maximised: no border
        tile(desk, "front", "slotWindowMaximize")
        time.sleep(0.5)
        img2 = capture_workspace(desk.s)
        save_crop(img2, shots_dir, f"accent-{style}-{scheme}-{palette}-max.png")
        wf2 = desk.get("front")
        title = 48 if style == "islands" else 44
        body_top = wf2["y"] + (title if style == "islands" else 0)
        candidates = []
        top_y = body_top - 1
        if 0 <= top_y < img2.height:
            candidates.append((min(img2.width - 2, wf2["x"] + wf2["w"] // 2), top_y, "max-top"))
        left_x = wf2["x"] - 1
        if 0 <= left_x < img2.width:
            candidates.append((left_x, min(img2.height - 2, body_top + 60), "max-left"))
        right_x = wf2["x"] + wf2["w"]
        if 0 <= right_x < img2.width:
            candidates.append((right_x, min(img2.height - 2, body_top + 60), "max-right"))
        bottom_y = wf2["y"] + wf2["h"]
        if 0 <= bottom_y < img2.height:
            candidates.append((min(img2.width - 2, wf2["x"] + wf2["w"] // 2), bottom_y, "max-bottom"))
        # For a fully maximised window the border may be clipped off-screen;
        # also scan visible outer edges of the window body for an accent line.
        if not candidates:
            xs = list(range(max(0, wf2["x"]), min(img2.width, wf2["x"] + wf2["w"]), 8))
            ys = list(range(max(0, body_top), min(img2.height, wf2["y"] + wf2["h"]), 8))
            scan = []
            for x in xs:
                scan.append((x, max(0, body_top), "max-edge-top"))
                scan.append((x, min(img2.height - 1, wf2["y"] + wf2["h"] - 1), "max-edge-bottom"))
            for y in ys:
                scan.append((max(0, wf2["x"]), y, "max-edge-left"))
                scan.append((min(img2.width - 1, wf2["x"] + wf2["w"] - 1), y, "max-edge-right"))
            for x, y, name in scan:
                px = img2.getpixel((x, y))
                if strong_accent(px, expected_accent):
                    raise AssertionError(f"accent visible while maximised ({name}): got {px} at {(x,y)}")
        for x, y, name in candidates:
            px = img2.getpixel((x, y))
            if strong_accent(px, expected_accent):
                raise AssertionError(f"accent visible while maximised ({name}): got {px} at {(x,y)}")
        return img
    finally:
        desk.s.close()

def run_tiled(root, shots_dir):
    """Beyond the edge is a panel or no screen: there the line lies on the glass. Between two windows it stays outside."""
    app_json = os.path.join(root, "cfg", "appearance-tiled.json")
    write_appearance(app_json, "graphite", "dark")
    desk = start_desk(root, "glass", "dark", app_json)
    try:
        start_wallpaper(desk, "dark")
        desk.window("half", "700x460")
        w = tile(desk, "half", "slotWindowQuickTileLeft")
        desk.pointer.click(w["x"] + 350, w["y"] + 200)
        time.sleep(0.6)
        img = capture_workspace(desk.s)
        save_crop(img, shots_dir, "accent-glass-tiled.png")
        x, y, r, b = w["x"], w["y"], w["x"] + w["w"], w["y"] + w["h"]
        for px, py, name in [(x + 200, y, "top"), (x + 200, y + 1, "top"), (x, y + 200, "left"), (x + 1, y + 200, "left"),
                             (x + 200, b - 1, "bottom"), (r, y + 200, "right"), (r + 1, y + 200, "right")]:
            if not near(img.getpixel((px, py)), MINT, 12):
                raise AssertionError(f"tiled {name}: got {img.getpixel((px, py))} at {(px, py)}")
    finally:
        desk.s.close()

def run_palette_change(root, shots_dir, style="glass", scheme="dark"):
    app_json = os.path.join(root, "cfg", "appearance-change.json")
    write_appearance(app_json, "graphite", "dark")
    desk = start_desk(root, style, scheme, app_json)
    try:
        start_wallpaper(desk, scheme)
        desk.window("back", "700x460")
        wb = desk.place(180, 140, 700, 460 + 44, app="back")
        desk.window("front", "700x460")
        wf = desk.place(420, 260, 700, 460 + 44, app="front")
        desk.pointer.click(wf["x"] + 350, wf["y"] + 200)
        time.sleep(0.6)
        img1 = capture_workspace(desk.s)
        save_crop(img1, shots_dir, f"accent-{style}-before-palette.png")
        for x, y, name in sample_border_points(wf, style):
            px = img1.getpixel((x, y))
            if not strong_accent(px, MINT):
                raise AssertionError(f"before change front {name} not mint: {px} at {(x,y)}")

        # change palette while windows are open
        write_appearance(app_json, "graphite-ice", "dark")
        time.sleep(1.0)
        img2 = capture_workspace(desk.s)
        save_crop(img2, shots_dir, f"accent-{style}-after-palette.png")
        for x, y, name in sample_border_points(wf, style):
            px = img2.getpixel((x, y))
            if not strong_accent(px, ICE):
                raise AssertionError(f"after change front {name} not ice: {px} at {(x,y)}")
        # back window also changed
        bx, by = wb["x"], wb["y"]
        px = img2.getpixel((bx - 1, by + 80))
        if strong_accent(px, MINT):
            raise AssertionError(f"back border still mint after palette change: {px}")
        if not weak_accent(px, ICE):
            r,g,b = px[:3]
            if abs(r-ICE[0])+abs(g-ICE[1])+abs(b-ICE[2]) > 180:
                raise AssertionError(f"back border not weak ice after change: {px}")
    finally:
        desk.s.close()

def run_pale_accent_fallback(root, shots_dir):
    # Create a pale-accent light theme in a user theme dir and select it.
    theme_dir = os.path.join(root, "themes", "pale")
    os.makedirs(theme_dir, exist_ok=True)
    theme = {
        "id":"pale","name":"Pale","description":"pale","variants":["light","dark"],
        "colors":{
            "light":{
                "ground":"#EBEBEC","surface":"#F5F5F6","raised":"#FAFAFA",
                "stroke":"#00000017","hairline":"#00000017",
                "text":"#161617","textSecondary":"#55555A","textTertiary":"#606065",
                "accent":"#F2F2F2","accentText":"#161617",
                "warning":"#8A5E00","danger":"#B3392F","ok":"#2B7650",
                "series1":"#161617B3","series2":"#16161759",
                "selection":"#0000001A","focusRing":"#161617",
                "live":"#0D7F68","track":"#0000000F","scrollbar":"#00000038"
            },
            "dark":{
                "ground":"#181A1F","surface":"#21242B","raised":"#2A2E37",
                "stroke":"#FFFFFF14","hairline":"#FFFFFF14",
                "text":"#ECEEF2","textSecondary":"#A6ACB8","textTertiary":"#A0A7B5",
                "accent":"#F2F2F2","accentText":"#071412",
                "warning":"#E2B15B","danger":"#EB7B73","ok":"#62C58E",
                "series1":"#ECEEF2B3","series2":"#ECEEF259",
                "selection":"#FFFFFF29","focusRing":"#F2F2F2",
                "live":"#4FD8B4","track":"#FFFFFF14","scrollbar":"#FFFFFF38"
            }
        }
    }
    with open(os.path.join(theme_dir, "theme.json"), "w") as f:
        json.dump(theme, f)
    app_json = os.path.join(root, "cfg", "appearance-pale.json")
    write_appearance(app_json, "pale", "light")
    env_extra = {"TAOS_THEME_DIR": os.path.join(root, "themes")}
    desk = start_desk(root, "glass", "light", app_json, extra=env_extra)
    try:
        start_wallpaper(desk, "light")
        desk.window("front", "700x460")
        wf = desk.place(420, 260, 700, 460 + 44, app="front")
        time.sleep(0.6)
        img = capture_workspace(desk.s)
        save_crop(img, shots_dir, "accent-pale-light-fallback.png")
        # border should fall back to dark ink, not pale nearly-white
        for x, y, name in sample_border_points(wf, "glass"):
            px = img.getpixel((x, y))
            r, g, b = [int(v) for v in px[:3]]
            if r > 180 and g > 180 and b > 180:
                raise AssertionError(f"pale accent was used instead of ink on {name}: {px} at {(x,y)}")
            if not (max(r, g, b) < 90 and abs(r - g) < 20 and abs(g - b) < 20):
                raise AssertionError(f"pale accent fallback not ink on {name}: {px} at {(x,y)}")
    finally:
        desk.s.close()

def main():
    if not shutil.which("kwin_wayland"):
        print("SKIP: no kwin_wayland here")
        return 1 if os.environ.get("TAOS_TEST_REQUIRE_KWIN") == "1" else 0
    root = tempfile.mkdtemp(prefix="taos-accent-root-")
    shots_dir = os.environ.get("TAOS_FRAME_SHOTS_DIR", "")
    failed = 0
    try:
        subprocess.run(["sh", os.path.join(KWIN_DIR, "install.sh"), "--destdir", root], check=True,
                       stdout=subprocess.DEVNULL)
        tests = [
            ("glass_dark_mint", lambda: run_two_windows(root, shots_dir, "glass", "dark", "graphite", MINT)),
            ("glass_light_mint", lambda: run_two_windows(root, shots_dir, "glass", "light", "graphite", (0x0D,0x7F,0x68))),
            ("islands_dark_mint", lambda: run_two_windows(root, shots_dir, "islands", "dark", "graphite", MINT)),
            ("islands_light_mint", lambda: run_two_windows(root, shots_dir, "islands", "light", "graphite", (0x0D,0x7F,0x68))),
            ("glass_dark_ice", lambda: run_two_windows(root, shots_dir, "glass", "dark", "graphite-ice", ICE)),
            ("islands_dark_ice", lambda: run_two_windows(root, shots_dir, "islands", "dark", "graphite-ice", ICE)),
            ("glass_tiled", lambda: run_tiled(root, shots_dir)),
            ("palette_change_live", lambda: run_palette_change(root, shots_dir, "glass", "dark")),
            ("pale_accent_falls_back_to_ink", lambda: run_pale_accent_fallback(root, shots_dir)),
        ]
        for label, fn in tests:
            try:
                fn()
                print("ok   " + label, flush=True)
            except NoOpenGLScreenshot as e:
                print(f"SKIP {label}: {e}", flush=True)
                if os.environ.get("TAOS_TEST_REQUIRE_GL") == "1":
                    failed += 1
            except Exception as e:
                failed += 1
                print(f"FAIL {label}: {e}", flush=True)
    finally:
        shutil.rmtree(root, ignore_errors=True)
    return 1 if failed else 0

if __name__ == "__main__":
    sys.exit(main())
