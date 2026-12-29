#!/usr/bin/python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Real KWin (OpenGL) glass blur and screenshot check for taos-dock, taos-bar, menus, tip, OSD and taos-launcher.

Captures screenshots over a busy high-contrast stripe wallpaper (dark and light):
  - dock floating (dark & light), dock attached (dark), dock pills (dark)
  - dock menu with an open submenu (dark)
  - dock tooltip (dark)
  - bar menu after its opening animation settles (dark)
  - bar OSD while shown and 3 s after (proving blur clears when the flash fades out)
  - launcher while open and after it is closed (dark), when TAOS_LAUNCHER_BIN is set

Every panel must be even (no sharp stripes) AND light: a solid panel is even too, but lets no light through.

Needs a real KWin 6 with OpenGL compositing (e.g. Debian 13 with a render device or vgem)
and built taos-dock + taos-bar binaries.

Debian 13 apt packages:
    apt-get install -y --no-install-recommends kwin-wayland kwin-common dbus-daemon dbus-bin \
        python3-dbus python3-gi python3-pil fonts-dejavu-core libgl1-mesa-dri libegl-mesa0

Build commands (from repo root, with Qt 6.12 + LayerShellQt):
    cmake -S native/shell -B build-shell -G Ninja -DCMAKE_BUILD_TYPE=Release \
        -DCMAKE_PREFIX_PATH="$QT_PREFIX;$LSQT_PREFIX"
    cmake --build build-shell --target taos-dock taos-bar taos-launcher --parallel 2

Run:
    TAOS_DOCK_BIN=build-shell/dock/taos-dock TAOS_BAR_BIN=build-shell/bar/taos-bar \
        TAOS_LAUNCHER_BIN=build-shell/launcher/taos-launcher TAOS_FRAME_SHOTS_DIR=/tmp/dock-glass-shots \
        python3 native/shell/dock/tests/check_dock_glass_kwin.py

If KWin falls back to QPainter (no OpenGL/ScreenShot2 on the host), prints SKIP with the
compositor reason from kwin.log and exits 0 unless TAOS_TEST_REQUIRE_GL=1.
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time

import dbus
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
SHELL_DIR = os.path.dirname(os.path.dirname(HERE))
NATIVE_DIR = os.path.dirname(SHELL_DIR)
WF_DIR = os.path.join(NATIVE_DIR, "kwin", "tests", "window-fit")
sys.path.insert(0, WF_DIR)

from pointer import Pointer  # noqa: E402
from test_window_fit_kwin import CLIENT, KWIN_DIR, Session  # noqa: E402

GL_ENV = {
    "LIBGL_ALWAYS_SOFTWARE": "1",
    "GALLIUM_DRIVER": "llvmpipe",
    "KWIN_COMPOSE": "O2ES",
    "KWIN_WAYLAND_NO_PERMISSION_CHECKS": "1",
    "KWIN_SCREENSHOT_NO_PERMISSION_CHECKS": "1",
}


class NoOpenGLScreenshot(RuntimeError):
    pass


def capture_workspace(session):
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
    return Image.frombuffer("RGBA", (w, h), raw, "raw", "BGRA", stride, 1).convert("RGB")


def kwin_compositor_summary(session):
    lines = [
        ln.strip()
        for ln in session.read("kwin.log").splitlines()
        if any(k in ln.lower() for k in ("opengl", "qpainter", "egl", "scene", "screenshot", "blur", "compositing"))
    ]
    return " | ".join(lines[:6]) or "no compositor lines in kwin.log"


def save_shot(img, shots_dir, name, box=None):
    if not shots_dir:
        return
    os.makedirs(shots_dir, exist_ok=True)
    out = img.crop(box) if box else img
    out.save(os.path.join(shots_dir, name))


def line_spread(img, x0, x1, y):
    """Luminance std dev along a horizontal scanline across the vertical stripes."""
    px = img.load()
    vals = []
    for x in range(max(0, x0), min(img.width, x1)):
        r, g, b = px[x, y]
        vals.append(0.299 * r + 0.587 * g + 0.114 * b)
    if len(vals) < 2:
        return 0.0
    mean = sum(vals) / len(vals)
    return (sum((v - mean) ** 2 for v in vals) / len(vals)) ** 0.5


def assert_blurred_band(img, label, x0, x1, y_min, y_max):
    """Find a blurred horizontal band inside [y_min, y_max] and verify sharp stripes 2 px outside."""
    spreads = [(y, line_spread(img, x0, x1, y)) for y in range(y_min, y_max)]
    blurred = [y for y, s in spreads if s < 45.0]
    if len(blurred) < 12:
        min_y, min_s = min(spreads, key=lambda p: p[1])
        raise AssertionError(f"{label}: expected blurred band (<45), min spread={min_s:.1f} at y={min_y}")
    top_y = blurred[0]
    mid_y = blurred[len(blurred) // 2]
    inside_s = line_spread(img, x0, x1, mid_y)
    out_y = top_y - 2 if top_y - 2 >= y_min else blurred[-1] + 2
    outside_s = line_spread(img, x0, x1, out_y)
    if outside_s < 75.0 or inside_s * 2.0 >= outside_s:
        raise AssertionError(
            f"{label}: blur edge failed (inside y={mid_y} spread={inside_s:.1f}, outside y={out_y} spread={outside_s:.1f})"
        )
    print(f"ok   {label}: inside={inside_s:.1f} (y={mid_y}) outside={outside_s:.1f} (y={out_y})", flush=True)
    return mid_y


# The dark tint alone is 25 to 33 bright (0 to 255). Over the half white stripes real glass is far lighter, a solid panel is not.
SOLID_DARK = 40.0


def assert_glass(img, label, x0, x1, y):
    """Light from behind comes through. A solid panel shows no stripes either, so an even band alone proves nothing."""
    px = img.load()
    vals = sorted(0.299 * px[x, y][0] + 0.587 * px[x, y][1] + 0.114 * px[x, y][2] for x in range(x0, x1))
    mid = vals[len(vals) // 2]
    if mid < SOLID_DARK:
        raise AssertionError(f"{label}: the panel is solid (brightness {mid:.0f} on y={y}), no light comes through")
    print(f"ok   {label}: glass, brightness {mid:.0f} (y={y})", flush=True)


def assert_even_line(img, label, x0, x1, y):
    """No stripe shows through anywhere on this line of the glass, not even in a narrow gap."""
    px = img.load()
    vals = [0.299 * px[x, y][0] + 0.587 * px[x, y][1] + 0.114 * px[x, y][2] for x in range(x0, x1)]
    mid = sorted(vals)[len(vals) // 2]
    off = [(x0 + i, round(v)) for i, v in enumerate(vals) if abs(v - mid) > 25]
    if off:
        raise AssertionError(f"{label}: {len(off)} pixels on y={y} are not blurred (middle {mid:.0f}), first {off[:4]}")
    print(f"ok   {label}: even on y={y}", flush=True)


def assert_sharp_band(img, label, x0, x1, y):
    """Verify vertical stripes are sharp again (no lingering blur)."""
    s = line_spread(img, x0, x1, y)
    if s < 75.0:
        raise AssertionError(f"{label}: expected sharp stripes (>=75) at y={y}, got spread={s:.1f}")
    print(f"ok   {label}: sharp={s:.1f} (y={y})", flush=True)


def start_session(root):
    with open(os.path.join(KWIN_DIR, "profiles/desktop/kwinrc"), encoding="utf-8") as f:
        kwinrc = f.read()
    share = os.path.join(root, "opt/taos/kwin/share")
    env = dict(GL_ENV)
    env["XDG_DATA_DIRS"] = share + ":" + os.environ.get("XDG_DATA_DIRS", "/usr/local/share:/usr/share")
    s = Session(root, kwinrc=kwinrc, dock=None, extra_env=env)
    s.spawn([sys.executable, CLIENT, "wallpaper", "stripes"], "wallpaper.log")
    s.until(lambda: "wallpaper mapped" in s.read("wallpaper.log"), "the stripe wallpaper")
    time.sleep(0.4)
    return s


def write_dock_cfg(session, **overrides):
    cfg_dir = os.path.join(session.env["XDG_CONFIG_HOME"], "taos")
    os.makedirs(cfg_dir, exist_ok=True)
    cfg = {
        "position": "bottom",
        "attached": False,
        "autohide": False,
        "zoneStyle": "pills",
        "size": "medium",
    }
    cfg.update(overrides)
    with open(os.path.join(cfg_dir, "dock.json"), "w", encoding="utf-8") as f:
        json.dump(cfg, f)


def run_gallery(root, dock_bin, bar_bin, shots_dir):
    s = start_session(root)
    try:
        try:
            capture_workspace(s)
        except NoOpenGLScreenshot as exc:
            raise NoOpenGLScreenshot(f"{exc} ({kwin_compositor_summary(s)})") from exc

        ptr = Pointer(s.env["XDG_RUNTIME_DIR"], s.env["WAYLAND_DISPLAY"])
        extra_shell_env = os.environ.get("TAOS_SHELL_ENV", "").split()

        for variant in ("dark", "light"):
            write_dock_cfg(s, attached=False, zoneStyle="pills")
            dock_cmd = ["env", "QT_QPA_PLATFORM=wayland", "TAOS_DOCK_ENGINE=cli",
                        f"TAOS_THEME_VARIANT={variant}", *extra_shell_env, dock_bin]
            dock_proc = s.spawn(dock_cmd, f"dock-{variant}.log")
            time.sleep(1.2)
            img = capture_workspace(s)
            save_shot(img, shots_dir, f"dock-floating-pills-{variant}.png", (1200, 1040, 2640, 1200))
            if variant == "dark":
                assert_glass(img, "dock-floating-pill-dark", 1860, 1980,
                             assert_blurred_band(img, "dock-floating-pill-dark", 1860, 1980, 1080, 1196))

            if variant == "dark":
                # Attached dock
                write_dock_cfg(s, attached=True, zoneStyle="dividers")
                time.sleep(1.5)  # the zones melt into one panel; look once that has settled
                att_img = capture_workspace(s)
                save_shot(att_img, shots_dir, "dock-attached-dark.png", (1200, 1040, 2640, 1200))
                # One strip now: the old pills' blur must not stay behind (sharp stripes between the zones).
                assert_even_line(att_img, "dock-attached-one-strip-dark", 1610, 2230, 1194)
                write_dock_cfg(s, attached=False, zoneStyle="pills")
                time.sleep(0.6)

                # Dock tooltip (hover over dock centre)
                ptr.move(1920, 1165)
                time.sleep(0.9)
                save_shot(capture_workspace(s), shots_dir, "dock-tip-dark.png", (1500, 1020, 2340, 1200))

                # Dock menu with open submenu
                s.spawn(["env", *extra_shell_env, dock_bin, "menu"], "dock-menu.log")
                time.sleep(0.6)
                ptr.key(108, True); ptr.key(108, False)  # Down
                time.sleep(0.2)
                ptr.key(106, True); ptr.key(106, False)  # Right (open submenu)
                time.sleep(0.4)
                menu_img = capture_workspace(s)
                save_shot(menu_img, shots_dir, "dock-menu-submenu-dark.png", (1200, 500, 2640, 1200))
                assert_glass(menu_img, "dock-menu-dark", 1820, 2020,
                             assert_blurred_band(menu_img, "dock-menu-dark", 1820, 2020, 520, 1140))
                ptr.key(1, True); ptr.key(1, False)      # Escape
                ptr.key(1, True); ptr.key(1, False)
                time.sleep(0.3)

            dock_proc.terminate()
            time.sleep(0.4)

        # Bar + bar menu after animation + OSD shown and 3 s after
        bar_cmd = ["env", "QT_QPA_PLATFORM=wayland", "TAOS_THEME_VARIANT=dark", *extra_shell_env, bar_bin]
        bar_proc = s.spawn(bar_cmd, "bar-dark.log")
        time.sleep(1.2)
        # Click network icon near right side of 3840-wide bar to open NetMenu, wait for 190 ms animation
        ptr.click(3640, 20)
        time.sleep(0.6)
        bmenu_img = capture_workspace(s)
        save_shot(bmenu_img, shots_dir, "bar-menu-after-anim-dark.png", (3300, 0, 3840, 620))
        assert_glass(bmenu_img, "bar-menu-dark", 3340, 3620,
                     assert_blurred_band(bmenu_img, "bar-menu-dark", 3340, 3620, 42, 420))
        ptr.key(1, True); ptr.key(1, False)  # Escape
        time.sleep(0.4)

        # Trigger volume OSD via bar IPC, capture while shown, then capture 3 s later
        s.spawn(["env", *extra_shell_env, bar_bin, "volume", "up"], "bar-osd.log")
        time.sleep(0.35)
        osd_img = capture_workspace(s)
        save_shot(osd_img, shots_dir, "bar-osd-shown-dark.png", (1700, 980, 2140, 1140))
        osd_mid_y = assert_blurred_band(osd_img, "bar-osd-shown-dark", 1840, 2000, 1000, 1120)
        assert_glass(osd_img, "bar-osd-shown-dark", 1840, 2000, osd_mid_y)
        time.sleep(3.0)
        osd_after = capture_workspace(s)
        save_shot(osd_after, shots_dir, "bar-osd-after-3s-dark.png", (1700, 980, 2140, 1140))
        assert_sharp_band(osd_after, "bar-osd-after-3s-dark", 1840, 2000, osd_mid_y)
        bar_proc.terminate()

        # The launcher: glass while it is open, sharp stripes again once it is closed.
        launcher_bin = os.environ.get("TAOS_LAUNCHER_BIN")
        if not launcher_bin:
            print("     (no TAOS_LAUNCHER_BIN: the launcher was not tried)", flush=True)
            return
        s.spawn(["env", "TAOS_THEME_VARIANT=dark", *extra_shell_env, launcher_bin, "daemon"], "launcher.log")
        time.sleep(1.5)
        s.spawn(["env", *extra_shell_env, launcher_bin, "show"], "launcher-show.log")
        time.sleep(1.0)
        launch_img = capture_workspace(s)
        save_shot(launch_img, shots_dir, "launcher-dark.png", (1200, 60, 2640, 900))
        launch_y = assert_blurred_band(launch_img, "launcher-dark", 1700, 2140, 150, 420)
        assert_glass(launch_img, "launcher-dark", 1700, 2140, launch_y)
        s.spawn(["env", *extra_shell_env, launcher_bin, "hide"], "launcher-hide.log")
        time.sleep(1.0)
        assert_sharp_band(capture_workspace(s), "launcher-closed-dark", 1700, 2140, launch_y)
    finally:
        s.close()


def main():
    if not shutil.which("kwin_wayland"):
        print("SKIP: no kwin_wayland here")
        return 1 if os.environ.get("TAOS_TEST_REQUIRE_KWIN") == "1" else 0
    dock_bin = os.environ.get("TAOS_DOCK_BIN")
    bar_bin = os.environ.get("TAOS_BAR_BIN")
    if not dock_bin or not bar_bin:
        print("SKIP: set TAOS_DOCK_BIN and TAOS_BAR_BIN to run check_dock_glass_kwin.py")
        return 0
    shots_dir = os.environ.get("TAOS_FRAME_SHOTS_DIR", "")
    root = tempfile.mkdtemp(prefix="taos-dock-glass-")
    try:
        subprocess.run(["sh", os.path.join(KWIN_DIR, "install.sh"), "--destdir", root], check=True,
                       stdout=subprocess.DEVNULL)
        try:
            run_gallery(root, dock_bin, bar_bin, shots_dir)
            print("ok   dock_and_bar_glass_gallery", flush=True)
            return 0
        except NoOpenGLScreenshot as e:
            print(f"SKIP dock_and_bar_glass_gallery: KWin has no OpenGL/ScreenShot2 on this host: {e}", flush=True)
            return 1 if os.environ.get("TAOS_TEST_REQUIRE_GL") == "1" else 0
    finally:
        shutil.rmtree(root, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
