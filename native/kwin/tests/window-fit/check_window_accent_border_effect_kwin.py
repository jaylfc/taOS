#!/usr/bin/python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The line in the accent colour around windows that draw their own title bar (effect/accentborder), in a real KWin.

Needs TAOS_KWIN_EFFECT_DIR (the built effect) and OpenGL; without OpenGL the picture cases are skipped, unless
TAOS_TEST_REQUIRE_GL=1. Pictures go to TAOS_FRAME_SHOTS_DIR."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time

from check_window_frames_blur_kwin import (
    GL_ENV,
    NoOpenGLScreenshot,
    capture_workspace,
    save_crop,
    start_wallpaper,
)
from test_window_feel_kwin import Desk, tile
from test_window_fit_kwin import CLIENT, KWIN_DIR

MINT = (0x4F, 0xD8, 0xB4)
EFFECT = "taos_accent_border"
EFFECT_DIR = os.environ.get("TAOS_KWIN_EFFECT_DIR", "")


def start(root, plugins=EFFECT_DIR, compose="O2ES", scheme="dark"):
    look = os.path.join(root, "appearance.json")
    with open(look, "w") as f:
        json.dump({"theme": "graphite", "mode": scheme}, f)
    env = {**GL_ENV, "KWIN_COMPOSE": compose, "TAOS_APPEARANCE": look, "QT_PLUGIN_PATH": plugins}
    return Desk(root, dock=False, scheme=scheme, compose="", extra_env=env)


def own_bar(desk, app, x, y, w, h):
    desk.s.spawn([sys.executable, CLIENT, "app", app, f"{w}x{h}"], app + ".log")
    desk.s.until(lambda: any(v["app"] == app for v in desk.s.script()), "the window " + app)
    time.sleep(0.6)
    desk.place(x, y, w, h, app=app)
    time.sleep(0.4)
    return desk.get(app)


def picture(desk, name):
    time.sleep(0.7)
    img = capture_workspace(desk.s)
    save_crop(img, os.environ.get("TAOS_FRAME_SHOTS_DIR", ""), name + ".png")
    return img


def far(a, b):
    return max(abs(int(a[i]) - int(b[i])) for i in range(3))


def around(w):
    """One pixel outside each side, in its middle."""
    x, y, r, b = w["x"], w["y"], w["x"] + w["w"], w["y"] + w["h"]
    return {"top": (x + 60, y - 1), "left": (x - 1, y + 60), "right": (r, y + 60), "bottom": (x + 60, b)}


def mint_in(img, box):
    x0, y0, x1, y1 = box
    return [(x, y) for y in range(max(0, y0), min(img.height, y1)) for x in range(max(0, x0), min(img.width, x1))
            if far(img.getpixel((x, y)), MINT) < 40]


def t_two_windows(root, compose, scheme="dark"):
    desk = start(root, compose=compose, scheme=scheme)
    try:
        start_wallpaper(desk, scheme)
        bare = picture(desk, "effect-bare")
        back = own_bar(desk, "back", 80, 80, 700, 420)
        front = own_bar(desk, "front", 300, 240, 700, 420)
        desk.pointer.click(front["x"] + 300, front["y"] + 200)
        img = picture(desk, f"effect-two-{scheme}-{compose}")
        accent = img.getpixel(around(front)["left"])
        if scheme == "dark":
            assert far(accent, MINT) < 12, ("the line of the window in use", accent)
        for side, at in around(front).items():
            assert far(img.getpixel(at), accent) < 12, ("in use", side, img.getpixel(at))
        for side in ("top", "left"):
            at = around(back)[side]
            wanted = [0.55 * accent[i] + 0.45 * bare.getpixel(at)[i] for i in range(3)]
            assert far(img.getpixel(at), wanted) < 14, ("behind", side, img.getpixel(at), wanted)
        # two pixels wide: the third is the wallpaper again
        beside = (front["x"] - 5, front["y"] + 330)
        assert far(img.getpixel(beside), bare.getpixel(beside)) < 6, ("beside the line", img.getpixel(beside))
        inside = (front["x"] + 1, front["y"] + 60)
        assert far(img.getpixel(inside), accent) > 40, ("the line is on the window", img.getpixel(inside))
        # the window in use covers the line of the one behind, also while only that one moves
        for x in (81, 82, 83, 82):
            desk.place(x, 80, 700, 420, app="back")
        desk.pointer.click(front["x"] + 300, front["y"] + 200)
        img = picture(desk, f"effect-covered-{scheme}-{compose}")
        if scheme == "dark":
            # not the corners: there its own line follows the round corner over the window
            x, y = front["x"], front["y"]
            hit = mint_in(img, (x + 2, y + 16, x + 698, y + 404)) + mint_in(img, (x + 16, y + 2, x + 684, y + 418))
            assert not hit, ("a line shines through the window in front", hit[:3])
    finally:
        desk.s.close()


def t_full_size(root):
    desk = start(root)
    try:
        start_wallpaper(desk, "dark")
        w = own_bar(desk, "plain", 200, 150, 700, 420)
        desk.pointer.click(w["x"] + 300, w["y"] + 200)
        assert far(picture(desk, "effect-plain").getpixel(around(w)["top"]), MINT) < 12, "no line to begin with"
        tile(desk, "plain", "slotWindowMaximize")
        img = picture(desk, "effect-maximised")
        assert not mint_in(img, (0, 0, img.width, 4)) and not mint_in(img, (0, 0, 4, img.height)), "maximised"
        desk.s.script('workspace.windowList().forEach(function (v) { if (String(v.resourceClass) === "plain") v.fullScreen = true; });')
        img = picture(desk, "effect-fullscreen")
        assert not mint_in(img, (0, 0, img.width, 4)) and not mint_in(img, (0, 0, 4, img.height)), "full screen"
    finally:
        desk.s.close()


def t_at_the_edge(root):
    """Tiled: beyond the edge is a panel or no screen, so there the line lies on the window; it goes all the way round."""
    desk = start(root)
    try:
        start_wallpaper(desk, "dark")
        own_bar(desk, "half", 200, 150, 700, 420)
        w = tile(desk, "half", "slotWindowQuickTileLeft")
        assert w["w"] < w["area"][2] and w["h"] == w["area"][3], ("not tiled", w)
        desk.pointer.click(w["x"] + 300, w["y"] + 200)
        img = picture(desk, "effect-tiled")
        x, y, r, b = w["x"], w["y"], w["x"] + w["w"], w["y"] + w["h"]
        for side, spots in {"top": [(x + 200, y), (x + 200, y + 1)], "left": [(x, y + 200), (x + 1, y + 200)],
                            "bottom": [(x + 200, b - 1), (x + 200, b - 2)], "right": [(r, y + 200), (r + 1, y + 200)],
                            "corner of the screen": [(x, y), (x + 1, b - 1)]}.items():
            for at in spots:
                assert far(img.getpixel(at), MINT) < 12, (side, at, img.getpixel(at))
        for at in ((x + 200, y + 3), (x + 3, y + 200), (x + 200, b - 4), (r + 3, y + 200)):
            assert far(img.getpixel(at), MINT) > 40, ("wider than two pixels", at, img.getpixel(at))
    finally:
        desk.s.close()


def t_no_trail(root):
    desk = start(root)
    try:
        start_wallpaper(desk, "dark")
        bare = picture(desk, "effect-bare")
        w = own_bar(desk, "movee", 100, 100, 420, 300)
        desk.pointer.click(w["x"] + 200, w["y"] + 150)
        time.sleep(0.4)
        desk.place(640, 380, 420, 300, app="movee")
        img = picture(desk, "effect-moved")
        old = [(x, y) for x in range(90, 530) for y in (96, 97, 98, 99, 400, 401, 402)]
        old += [(x, y) for y in range(90, 410) for x in (96, 97, 98, 99, 520, 521, 522)]
        left = [p for p in old if far(img.getpixel(p), bare.getpixel(p)) > 4]
        assert not left, ("left behind after a move", left[:4])
        desk.s.script('workspace.windowList().forEach(function (v) { if (String(v.resourceClass) === "movee") v.closeWindow(); });')
        time.sleep(0.8)
        assert not mint_in(picture(desk, "effect-closed"), (630, 370, 1070, 690)), "left behind after closing"
    finally:
        desk.s.close()


def t_others_have_none(root):
    """A panel has no line, and a window with the taOS frame has only the one of its frame."""
    desk = start(root)
    try:
        start_wallpaper(desk, "dark")
        desk.s.spawn([sys.executable, CLIENT, "dock", "48"], "dock.log")
        desk.s.until(lambda: "dock mapped" in desk.s.read("dock.log"), "the dock")
        desk.window("framed", "600x300")
        w = desk.place(200, 120, 600, 348, app="framed")
        img = picture(desk, "effect-framed")
        assert not mint_in(img, (0, img.height - 60, img.width, img.height)), "a line around the panel"
        columns = {x for x, _ in mint_in(img, (w["x"] - 12, w["y"] + 150, w["x"] + 12, w["y"] + 160))}
        assert len(columns) <= 3, ("two lines beside a taOS frame", sorted(columns))
    finally:
        desk.s.close()


def works_without(root, plugins):
    desk = start(root, plugins=plugins)
    try:
        w = own_bar(desk, "plain", 200, 150, 600, 400)
        assert w["w"] == 600, w
        loaded = subprocess.run(["busctl", "--user", "call", "org.kde.KWin", "/Effects", "org.kde.kwin.Effects",
                                 "isEffectLoaded", "s", EFFECT], env={**os.environ, **desk.s.env},
                                capture_output=True, text=True, check=False).stdout.strip()
        assert loaded != "b true", "loaded an effect that cannot be used"
    finally:
        desk.s.close()


def t_missing(root):
    works_without(root, os.path.join(root, "nothing-here"))


def t_built_for_another_kwin(root):
    """The real effect with another KWin version written into it: KWin must leave it out and go on."""
    source = os.path.join(EFFECT_DIR, "kwin/effects/plugins", EFFECT + ".so")
    with open(source, "rb") as f:
        code = f.read()
    version = subprocess.run(["kwin_wayland", "--version"], capture_output=True, text=True, check=True,
                             env={**os.environ, "QT_QPA_PLATFORM": "offscreen"}).stdout.split()[-1].encode()
    assert version in code, ("the effect does not name the KWin it was built for", version)
    folder = os.path.join(root, "other", "kwin/effects/plugins")
    os.makedirs(folder)
    with open(os.path.join(folder, EFFECT + ".so"), "wb") as f:
        f.write(code.replace(version, b"9" + version[1:]))
    works_without(root, os.path.join(root, "other"))


def main():
    if not shutil.which("kwin_wayland"):
        print("SKIP: no kwin_wayland here")
        return 1 if os.environ.get("TAOS_TEST_REQUIRE_KWIN") == "1" else 0
    if not os.path.isfile(os.path.join(EFFECT_DIR, "kwin/effects/plugins", EFFECT + ".so")):
        print("FAIL: TAOS_KWIN_EFFECT_DIR does not hold the built effect")
        return 1
    cases = [
        ("two windows, OpenGL ES", lambda r: t_two_windows(r, "O2ES")),
        ("two windows, OpenGL", lambda r: t_two_windows(r, "O2")),
        ("two windows, light", lambda r: t_two_windows(r, "O2", "light")),
        ("maximised and full screen", t_full_size), ("at the edge", t_at_the_edge),
        ("no trail", t_no_trail), ("others have none", t_others_have_none),
        ("effect missing", t_missing), ("effect for another KWin", t_built_for_another_kwin),
    ]
    failed = 0
    root = tempfile.mkdtemp(prefix="taos-accent-effect-")
    try:
        subprocess.run(["sh", os.path.join(KWIN_DIR, "install.sh"), "--destdir", root], check=True,
                       stdout=subprocess.DEVNULL)
        for name, case in cases:
            try:
                case(root)
                print("ok   " + name, flush=True)
            except NoOpenGLScreenshot as exc:
                failed += os.environ.get("TAOS_TEST_REQUIRE_GL") == "1"
                print(f"SKIP {name}: no pictures here: {exc}", flush=True)
            except Exception as exc:  # noqa: BLE001 - every case reports, then the next one runs
                failed += 1
                print(f"FAIL {name}: {type(exc).__name__}: {exc}", flush=True)
    finally:
        shutil.rmtree(root, ignore_errors=True)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
