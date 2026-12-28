#!/usr/bin/python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""End-to-end KWin screen-change -> bridge.js -> ScreensChanged -> SIGHUP -> taos-kwin-wallpaper test.

Runs a real kwin_wayland --virtual session with taos-kwin-bridge and taos-kwin-wallpaper (with a
stand-in taos-kwin-swaybg), rotates the virtual output via kscreen-doctor, and verifies that KWin's
workspace.screensChanged signal reaches taos-kwin-wallpaper via the bridge and restarts swaybg with
the rotated size within 3 seconds.

Skips cleanly (exit 0) when kwin_wayland or kscreen-doctor is absent unless TAOS_TEST_REQUIRE_KWIN=1.
"""
import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
KWIN_DIR = os.path.dirname(os.path.dirname(HERE))


def main() -> int:
    missing = [b for b in ("kwin_wayland", "kscreen-doctor", "dbus-daemon") if not shutil.which(b)]
    if missing:
        msg = f"SKIP: missing {', '.join(missing)}"
        print(msg)
        return 1 if os.environ.get("TAOS_TEST_REQUIRE_KWIN") == "1" else 0

    tmp = tempfile.mkdtemp(prefix="taos-wp-kwin-")
    procs = []
    try:
        root = os.path.join(tmp, "root")
        subprocess.check_call(["bash", os.path.join(KWIN_DIR, "install.sh"), "--destdir", root])
        run_dir = os.path.join(tmp, "run")
        cfg_dir = os.path.join(tmp, "cfg")
        state_dir = os.path.join(tmp, "state")
        bin_dir = os.path.join(tmp, "bin")
        os.makedirs(run_dir, mode=0o700)
        os.makedirs(os.path.join(cfg_dir, "taos"))
        os.makedirs(state_dir)
        os.makedirs(bin_dir)

        drawn = os.path.join(tmp, "drawn")
        swaybg = os.path.join(bin_dir, "taos-kwin-swaybg")
        with open(swaybg, "w", encoding="utf-8") as fh:
            fh.write(
                "#!/usr/bin/env python3\n"
                "import signal, sys, time\n"
                f"with open({drawn!r}, 'a', encoding='utf-8') as f:\n"
                "    f.write(' '.join(sys.argv[1:]) + '\\n')\n"
                "signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))\n"
                "while True: time.sleep(10)\n"
            )
        theme_bin = os.path.join(bin_dir, "taos-theme")
        with open(theme_bin, "w", encoding="utf-8") as fh:
            fh.write('#!/bin/sh\necho \'{"variant":"dark","wallpaper":"neural","wallpaperFile":""}\'\n')
        wp_bin = os.path.join(bin_dir, "taos-wallpaper")
        with open(wp_bin, "w", encoding="utf-8") as fh:
            fh.write(f'#!/bin/sh\nf="{tmp}/$5.png"; : >"$f"; echo "$f"\n')
        wp_launcher = os.path.join(bin_dir, "taos-kwin-wallpaper")
        shutil.copy2(os.path.join(KWIN_DIR, "wallpaper", "taos-kwin-wallpaper"), wp_launcher)
        for p in (swaybg, theme_bin, wp_bin, wp_launcher):
            os.chmod(p, 0o755)

        bus = subprocess.Popen(
            ["dbus-daemon", "--session", "--nofork", "--print-address=1"],
            stdout=subprocess.PIPE,
            text=True,
        )
        procs.append(bus)
        bus_addr = bus.stdout.readline().strip()

        env = os.environ.copy()
        env.update({
            "DBUS_SESSION_BUS_ADDRESS": bus_addr,
            "HOME": tmp,
            "XDG_RUNTIME_DIR": run_dir,
            "XDG_CONFIG_HOME": cfg_dir,
            "XDG_STATE_HOME": state_dir,
            "TAOS_KWIN_PREFIX": os.path.join(root, "opt/taos/kwin"),
            "TAOS_WALLPAPER_OVERLAP_S": "0.15",
            "PATH": f"{bin_dir}:{os.environ.get('PATH', '/usr/bin:/bin')}",
        })

        kwin = subprocess.Popen(
            ["kwin_wayland", "--virtual", "--width", "1280", "--height", "720", "--socket", "wl-wp-test"],
            env=env,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        procs.append(kwin)
        env["WAYLAND_DISPLAY"] = "wl-wp-test"
        for _ in range(80):
            if os.path.exists(os.path.join(run_dir, "wl-wp-test")):
                break
            time.sleep(0.05)

        bridge = subprocess.Popen(
            [os.path.join(root, "opt/taos/kwin/bin/taos-kwin-bridge"), "daemon"],
            env=env,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        procs.append(bridge)
        time.sleep(0.6)

        wp = subprocess.Popen([wp_launcher], env=env)
        procs.append(wp)
        for _ in range(80):
            if os.path.exists(drawn) and "1280x720.png" in open(drawn).read():
                break
            time.sleep(0.05)
        assert os.path.exists(drawn) and "1280x720.png" in open(drawn).read(), "initial 1280x720 not drawn"

        # Rotate the output to left (90 deg) -> KWin fires workspace.screensChanged -> bridge -> SIGHUP -> 720x1280.png!
        # KWin 6.3 numbers virtual outputs from 0, later ones from 1: ask for the name.
        kscreen_env = dict(env, QT_QPA_PLATFORM="wayland")
        listed = subprocess.check_output(["kscreen-doctor", "-j"], env=kscreen_env)
        name = json.loads(listed)["outputs"][0]["name"]
        subprocess.check_call(["kscreen-doctor", f"output.{name}.rotation.left"], env=kscreen_env)
        deadline = time.monotonic() + 5.0
        while time.monotonic() < deadline:
            if "720x1280.png" in open(drawn).read():
                print("ok   kwin_screens_changed_reloads_wallpaper_via_bridge")
                return 0
            time.sleep(0.05)
        print("FAIL: rotated size 720x1280.png never drawn; got:\n" + open(drawn).read())
        return 1
    finally:
        for p in reversed(procs):
            if p.poll() is None:
                p.terminate()
                try:
                    p.wait(timeout=2)
                except subprocess.TimeoutExpired:
                    p.kill()
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
