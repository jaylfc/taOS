#!/usr/bin/python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""OpenGL (llvmpipe) blur and screenshot verification for taOS KWin window frames.

Runs real KWin with OpenGL compositing (LIBGL_ALWAYS_SOFTWARE=1, NOT KWIN_COMPOSE=Q)
and the compiled org.taos.kwin.glassregion QML module:
  1. Draws high-contrast 6 px vertical stripes behind a decorated window.
  2. Captures the compositor output via KWin's org.kde.KWin.ScreenShot2 D-Bus API.
  3. Proves that in "islands" style the pixels inside the glass island are blurred
     (much lower horizontal contrast than the raw stripes) while the gap between the
     two islands remains sharp.
  4. Proves that with hideInactive=true on an inactive window, the hidden island area
     returns to sharp raw stripes (empty decorationMask).
  5. Proves that the title shows the app's icon (PNG and SVG), and a letter when the icon is missing.
  6. Saves PNG screenshots to $TAOS_FRAME_SHOTS_DIR (when set) for Islands and Glass
     styles across dark/light, active/inactive, dialog, tiled, and maximised states.
"""
import os
import shutil
import statistics
import subprocess
import sys
import tempfile
import time

import dbus
from PIL import Image

from pointer import Pointer
from test_window_feel_kwin import Desk, tile
from test_window_fit_kwin import CLIENT, KWIN_DIR


class NoOpenGLScreenshot(RuntimeError):
    pass


def capture_workspace(session):
    """Capture the virtual KWin workspace via org.kde.KWin /org/kde/KWin/ScreenShot2 -> PIL Image."""
    bus = dbus.bus.BusConnection(session.env["DBUS_SESSION_BUS_ADDRESS"])
    try:
        obj = bus.get_object("org.kde.KWin", "/org/kde/KWin/ScreenShot2")
        iface = dbus.Interface(obj, "org.kde.KWin.ScreenShot2")
        r_fd, w_fd = os.pipe()
    except dbus.exceptions.DBusException as exc:
        raise NoOpenGLScreenshot(str(exc)) from exc
    try:
        try:
            meta = iface.CaptureWorkspace(
                dbus.Dictionary({"include-cursor": dbus.Boolean(False)}, signature="sv"),
                dbus.types.UnixFd(w_fd),
            )
        except dbus.exceptions.DBusException as exc:
            if "UnknownObject" in str(exc) or "No such object" in str(exc):
                raise NoOpenGLScreenshot(str(exc)) from exc
            raise
        os.close(w_fd)
        w_fd = -1
        chunks = []
        while True:
            data = os.read(r_fd, 1 << 20)
            if not data:
                break
            chunks.append(data)
    finally:
        if r_fd >= 0:
            os.close(r_fd)
        if w_fd >= 0:
            os.close(w_fd)
    raw = b"".join(chunks)
    w = int(meta["width"])
    h = int(meta["height"])
    stride = int(meta["stride"])
    # Qt QImage::Format_ARGB32 / Format_RGB32 on little-endian is BGRA in memory.
    img = Image.frombuffer("RGBA", (w, h), raw, "raw", "BGRA", stride, 1)
    return img.convert("RGB")


def row_luma_stddev(img, x0, x1, y):
    vals = []
    for x in range(max(0, x0), min(img.width, x1)):
        r, g, b = img.getpixel((x, y))
        vals.append(0.2126 * r + 0.7152 * g + 0.0722 * b)
    return statistics.pstdev(vals) if len(vals) > 1 else 0.0


def save_crop(img, shots_dir, name, box=None):
    if not shots_dir:
        return
    os.makedirs(shots_dir, exist_ok=True)
    out = img.crop(box) if box else img
    out.save(os.path.join(shots_dir, name))


def start_wallpaper(desk, pattern="stripes"):
    desk.s.spawn([sys.executable, CLIENT, "wallpaper", pattern], f"wallpaper-{pattern}.log")
    desk.s.until(lambda: "wallpaper mapped" in desk.s.read(f"wallpaper-{pattern}.log"), "the wallpaper")
    time.sleep(0.4)


GL_ENV = {"LIBGL_ALWAYS_SOFTWARE": "1", "GALLIUM_DRIVER": "llvmpipe", "KWIN_COMPOSE": "O2ES"}


def kwin_compositor_summary(session):
    lines = [
        ln.strip()
        for ln in session.read("kwin.log").splitlines()
        if any(k in ln.lower() for k in ("opengl", "qpainter", "egl", "gl", "scene", "screenshot", "blur", "compositing"))
    ]
    return " | ".join(lines[:6]) or "no compositor lines in kwin.log"


def run_blur_test(root, shots_dir):
    desk = Desk(root, dock=False, style="islands", hide_inactive=False, scheme="dark", compose="", extra_env=GL_ENV)
    try:
        start_wallpaper(desk, "stripes")
        desk.window("sample", "800x520")
        w = desk.place(400, 180, 800, 568, app="sample")
        time.sleep(0.5)
        try:
            img = capture_workspace(desk.s)
        except NoOpenGLScreenshot as exc:
            raise NoOpenGLScreenshot(f"{exc} ({kwin_compositor_summary(desk.s)})") from exc
        save_crop(img, shots_dir, "islands-blur-stripes.png", (360, 140, 1240, 320))

        # Raw stripes above the window.
        raw_sd = row_luma_stddev(img, w["x"] + 20, w["x"] + 200, w["y"] - 20)
        # Gap between Island 1 (w=108) and Island 2 (starts at +116): x in [109..115].
        gap_sd = row_luma_stddev(img, w["x"] + 109, w["x"] + 116, w["y"] + 20)
        # Inside Island 2 (plain glass tail to the right of short title): x in [w["x"]+116+80 .. +180] or Island 1 top strip.
        # Use Island 2 y = w["y"] + 8 (above text glyphs, purely glass + blur).
        island_sd = row_luma_stddev(img, w["x"] + 130, w["x"] + 210, w["y"] + 8)
        print(f"     blur stddev: raw={raw_sd:.1f} gap={gap_sd:.1f} island={island_sd:.1f}", flush=True)
        if raw_sd < 60.0:
            raise AssertionError(f"stripe wallpaper did not render sharply: raw_sd={raw_sd:.1f}")
        if gap_sd < 50.0:
            raise AssertionError(f"gap between islands was blurred instead of sharp: gap_sd={gap_sd:.1f}")
        if island_sd >= raw_sd * 0.55:
            raise AssertionError(
                f"island interior did not blur the stripes (raw={raw_sd:.1f}, island={island_sd:.1f})"
            )
    finally:
        desk.s.close()


def run_hide_inactive_mask_test(root):
    desk = Desk(root, dock=False, style="islands", hide_inactive=True, scheme="dark", compose="", extra_env=GL_ENV)
    try:
        start_wallpaper(desk, "stripes")
        desk.window("back", "700x480")
        wb = desk.place(300, 180, 700, 528, app="back")
        desk.window("front", "700x480")
        wf = desk.place(1200, 180, 700, 528, app="front")
        desk.pointer.click(wf["x"] + 350, wf["y"] + 250)
        time.sleep(0.5)
        img = capture_workspace(desk.s)
        # With hideInactive=true and back inactive, its island area must show sharp unblurred stripes.
        hidden_sd = row_luma_stddev(img, wb["x"] + 20, wb["x"] + 100, wb["y"] + 20)
        print(f"     hidden-inactive stddev: {hidden_sd:.1f}", flush=True)
        if hidden_sd < 55.0:
            raise AssertionError(f"hidden inactive island still blurred stripes: hidden_sd={hidden_sd:.1f}")
    finally:
        desk.s.close()


ICON_SVG = '<svg xmlns="http://www.w3.org/2000/svg" width="64" height="64"><rect width="64" height="64" fill="#e63c3c"/></svg>'


def run_icon_test(root, shots_dir):
    """The title shows the app's icon (PNG and SVG), and the first letter of the title when the icon is missing."""
    share = os.path.join(root, "opt/taos/kwin/share")
    apps = os.path.join(share, "applications")
    os.makedirs(apps, exist_ok=True)
    Image.new("RGB", (64, 64), (230, 60, 60)).save(os.path.join(share, "probe.png"))
    with open(os.path.join(share, "probe.svg"), "w") as f:
        f.write(ICON_SVG)
    icons = {"probe.png": os.path.join(share, "probe.png"), "probe.svg": os.path.join(share, "probe.svg"),
             "probe.missing": "no-such-icon-taos"}
    for app, icon in icons.items():
        with open(os.path.join(apps, app + ".desktop"), "w") as f:
            f.write(f"[Desktop Entry]\nType=Application\nName={app}\nExec=true\nIcon={icon}\n")
    desk = Desk(root, dock=False, style="islands", hide_inactive=False, scheme="light", compose="", extra_env=GL_ENV)
    try:
        start_wallpaper(desk, "light")
        places = {}
        for i, app in enumerate(icons):
            desk.window(app, "600x160")
            places[app] = desk.place(200, 60 + i * 240, 600, 208, app=app)
        time.sleep(0.6)
        img = capture_workspace(desk.s)
        save_crop(img, shots_dir, "islands-light-icons.png", (160, 30, 840, 780))
        for app, w in places.items():
            # The title island starts at x 116 with a 12 px margin; the icon is 16 px wide, in the middle of 40 px.
            spot = img.crop((w["x"] + 128, w["y"] + 12, w["x"] + 144, w["y"] + 28))
            pixels = list(spot.getdata())
            red = sum(1 for r, g, b in pixels if r > 180 and g < 110 and b < 110)
            sd = statistics.pstdev([0.2126 * r + 0.7152 * g + 0.0722 * b for r, g, b in pixels])
            print(f"     icon spot of {app}: red={red} of {len(pixels)}, stddev={sd:.1f}", flush=True)
            if app == "probe.missing":
                if red or sd < 8.0:
                    raise AssertionError(f"no letter in place of a missing icon: stddev={sd:.1f}")
            elif red < 200:
                raise AssertionError(f"the icon of {app} is not drawn: {red} of {len(pixels)} pixels")
    finally:
        desk.s.close()


def capture_gallery(root, shots_dir):
    if not shots_dir:
        return
    for style in ("islands", "glass"):
        for scheme in ("dark", "light"):
            desk = Desk(root, dock=False, style=style, hide_inactive=False, scheme=scheme, compose="", extra_env=GL_ENV)
            try:
                start_wallpaper(desk, scheme)
                desk.window("sample", "820x520")
                w = desk.place(380, 180, 820, 568, app="sample")
                time.sleep(0.4)
                img = capture_workspace(desk.s)
                save_crop(img, shots_dir, f"{style}-{scheme}-active.png", (330, 130, 1250, 790))

                if scheme == "dark":
                    # Inactive window shot: open a second window and focus it.
                    desk.window("other", "600x400")
                    w2 = desk.place(1300, 220, 600, 448, app="other")
                    desk.pointer.click(w2["x"] + 300, w2["y"] + 200)
                    time.sleep(0.4)
                    img2 = capture_workspace(desk.s)
                    save_crop(img2, shots_dir, f"{style}-dark-inactive.png", (330, 130, 1250, 790))

                    # Maximised shot.
                    desk.pointer.click(w["x"] + 400, w["y"] + 300)
                    time.sleep(0.2)
                    tile(desk, "sample", "slotWindowMaximize")
                    time.sleep(0.4)
                    img3 = capture_workspace(desk.s)
                    save_crop(img3, shots_dir, f"{style}-dark-maximised.png", (0, 0, 1400, 260))

                    if style == "islands":
                        # Tiled shot.
                        tile(desk, "sample", "slotWindowQuickTileLeft")
                        time.sleep(0.4)
                        img4 = capture_workspace(desk.s)
                        save_crop(img4, shots_dir, "islands-dark-tiled.png", (0, 0, 1400, 600))

                        # Fixed-size dialog shot.
                        desk.window("dialog", "460x260", "--min", "460x260", "--max", "460x260")
                        wd = desk.place(500, 240, 460, 308, app="dialog")
                        time.sleep(0.4)
                        img5 = capture_workspace(desk.s)
                        save_crop(img5, shots_dir, "islands-dark-dialog.png", (wd["x"] - 40, wd["y"] - 40, wd["x"] + wd["w"] + 40, wd["y"] + wd["h"] + 40))
            finally:
                desk.s.close()


def main():
    if not shutil.which("kwin_wayland"):
        print("SKIP: no kwin_wayland here")
        return 1 if os.environ.get("TAOS_TEST_REQUIRE_KWIN") == "1" else 0
    root = tempfile.mkdtemp(prefix="taos-blur-root-")
    shots_dir = os.environ.get("TAOS_FRAME_SHOTS_DIR", "")
    failed = 0
    try:
        subprocess.run(["sh", os.path.join(KWIN_DIR, "install.sh"), "--destdir", root], check=True,
                       stdout=subprocess.DEVNULL)
        for label, fn in (
            ("islands_blur_vs_sharp_gap", lambda: run_blur_test(root, shots_dir)),
            ("hide_inactive_clears_blur_mask", lambda: run_hide_inactive_mask_test(root)),
            ("title_shows_icon_or_letter", lambda: run_icon_test(root, shots_dir)),
            ("frame_screenshot_gallery", lambda: capture_gallery(root, shots_dir)),
        ):
            try:
                fn()
                print("ok   " + label, flush=True)
            except NoOpenGLScreenshot as e:
                print(f"SKIP {label}: KWin has no OpenGL/ScreenShot2 on this host: {e}", flush=True)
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
