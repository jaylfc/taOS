#!/usr/bin/python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The phone's list of open apps (KWin's Overview) closes with its last window, in a real KWin with the real bridge.

One of two windows closed: the list stays. The last one closed: it goes, and the home page is asked for. A list opened
with no window at all stays, because nothing was closed in it. On the desktop the list always stays.

Needs what test_home_rotation_kwin.py needs, and OpenGL in KWin (llvmpipe will do). Skips (exit 0) without
kwin_wayland (unless TAOS_TEST_REQUIRE_KWIN=1) and without OpenGL (unless TAOS_TEST_REQUIRE_GL=1). The bridge's own
decisions are tested without a KWin in ../test_last_window.py.
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
KWIN_DIR = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, HERE)
from test_home_rotation_kwin import Session, find, skip  # noqa: E402


class NoOpenGL(Exception):
    pass


def overview(s):
    out = s.dbus("/Effects", "org.freedesktop.DBus.Properties.Get", "string:org.kde.kwin.Effects", "string:activeEffects")
    return '"overview"' in (out or "")


def toggle(s):
    subprocess.check_call(["dbus-send", "--session", "--print-reply", "--dest=org.kde.kglobalaccel", "/component/kwin",
                           "org.kde.kglobalaccel.Component.invokeShortcut", "string:Overview"], env=s.env, stdout=subprocess.DEVNULL)


def window(s, name):
    p = s.spawn([sys.executable, os.path.join(HERE, "wlclient.py"), "app", name, "600x800", "--maximized"], name)
    s.until(lambda: find(s.surfaces()["items"], name), "window " + name)
    return p


def close(s, name):
    tool = [sys.executable, s.bridge_program]
    for w in json.loads(subprocess.check_output(tool + ["list", "--json"], env=s.env)):
        if name in (w["app_id"], w["title"]):
            subprocess.check_call(tool + ["close", str(w["id"])], env=s.env)
    s.until(lambda: not find(s.surfaces()["items"], name), "end of " + name)


def stays(s, what, seconds=3):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if not overview(s):
            raise RuntimeError("the list of open apps closed: " + what)
        time.sleep(0.1)
    print("ok  the list stays:", what)


def run(profile):
    root = tempfile.mkdtemp(prefix="taos-last-")
    s = None
    try:
        for d in ("bin", "opt/taos/kwin/share/kwin-scripts"):
            os.makedirs(os.path.join(root, d))
        for name in os.listdir(os.path.join(KWIN_DIR, "bridge")):
            if name.endswith(".js"):
                shutil.copy(os.path.join(KWIN_DIR, "bridge", name), os.path.join(root, "opt/taos/kwin/share/kwin-scripts"))
        asked = os.path.join(root, "asked")
        with open(os.path.join(root, "bin/taos-launcher"), "w") as f:
            f.write('#!/bin/sh\necho "$@" >>"%s"\n' % asked)
        os.chmod(os.path.join(root, "bin/taos-launcher"), 0o755)
        taos_window = os.path.join(root, "bin/taos-window")
        os.symlink(os.path.join(KWIN_DIR, "bridge/taos-kwin-bridge"), taos_window)
        os.environ["XDG_CONFIG_DIRS"] = os.path.join(KWIN_DIR, "profiles", profile) + ":/etc/xdg"
        os.environ["PATH"] = os.path.join(root, "bin") + ":" + os.environ["PATH"]
        os.environ["KWIN_COMPOSE"] = "O2"
        os.environ["LIBGL_ALWAYS_SOFTWARE"] = "1"
        s = Session(root, profile)
        s.bridge_program = taos_window
        s.spawn([sys.executable, os.path.join(KWIN_DIR, "bridge/taos-kwin-bridge"), "daemon"], "bridge")
        s.until(lambda: "window script loaded" in s.read("bridge"), "bridge\n" + s.read("bridge"))

        effects = s.dbus("/Effects", "org.freedesktop.DBus.Properties.Get", "string:org.kde.kwin.Effects", "string:loadedEffects")
        if '"overview"' not in (effects or ""):
            raise NoOpenGL("this KWin has no Overview: no OpenGL here")
        toggle(s)
        s.until(lambda: overview(s), "Overview", 10)
        stays(s, "opened without a window", 2)
        toggle(s)
        s.until(lambda: not overview(s), "end of the Overview", 10)

        window(s, "taos-one")
        window(s, "taos-two")
        toggle(s)
        s.until(lambda: overview(s), "Overview", 10)
        time.sleep(1)
        close(s, "taos-one")
        stays(s, "one of two windows closed")
        close(s, "taos-two")
        if profile == "desktop":
            stays(s, "the last window closed on the desktop")
        else:
            s.until(lambda: not overview(s), "end of the list after its last window", 6)
            time.sleep(3)
            if overview(s):
                raise RuntimeError("the list of open apps came back")
            print("ok  the last window closes the list")
        said = open(asked).read().split("\n")[:-1] if os.path.exists(asked) else []
        want = [] if profile == "desktop" else ["show"]
        if said != want:
            raise RuntimeError("the launcher was asked %s, not %s" % (said, want))
        print("ok  the home page was asked for" if want else "ok  nothing was asked of the launcher")
    except RuntimeError:
        if s:
            print(s.read("bridge")[-1500:], s.read("kwin")[-1500:])
        raise
    finally:
        if s:
            s.close()
        shutil.rmtree(root, ignore_errors=True)


def main():
    missing = [b for b in ("kwin_wayland", "dbus-daemon", "dbus-send") if not shutil.which(b)]
    if missing:
        return skip("missing " + ", ".join(missing))
    path = os.environ["PATH"]
    for profile in ("mobile", "desktop"):
        os.environ["PATH"] = path
        try:
            run(profile)
        except NoOpenGL as e:
            print("SKIP:", e)
            return 1 if os.environ.get("TAOS_TEST_REQUIRE_GL") == "1" else 0
    print("-- last window KWin test passed")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except RuntimeError as e:
        print("FAIL:", e)
        sys.exit(1)
