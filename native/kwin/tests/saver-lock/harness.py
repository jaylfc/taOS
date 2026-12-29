# SPDX-License-Identifier: AGPL-3.0-or-later
"""A nested real KWin with its lock screen, inside a headless sway, photographed from outside with grim."""
import json
import os
import shutil
import subprocess
import tempfile
import threading
import time

from outer_input import OuterInput

HERE = os.path.dirname(os.path.abspath(__file__))
KWIN_DIR = os.path.abspath(os.path.join(HERE, "..", ".."))
WIDTH, HEIGHT = 1280, 720
# Eight pixels in a row of one pure colour, as they appear in a PPM. The two colours are chosen so that neither run
# can be found, shifted by a byte or two, inside the other (magenta and cyan can).
DESKTOP = b"\xff\x00\xff" * 8
DOT = b"\x00\xff\x00" * 8


def until(cond, what, seconds=30):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if cond():
            return
        time.sleep(0.1)
    raise AssertionError("no %s after %ss" % (what, seconds))


class Frame:
    def __init__(self, ppm):
        head, self.data = ppm.split(b"\n255\n", 1)
        self.width = int(head.split()[1])

    def pixel(self, x, y):
        at = (y * self.width + x) * 3
        return tuple(self.data[at:at + 3])

    desktop = property(lambda self: DESKTOP in self.data)
    dot = property(lambda self: DOT in self.data)
    # The taOS lock screen with no wallpaper installed is flat #0B0B0C; kscreenlocker's black fallback is not.
    lock_screen = property(lambda self: all(abs(a - b) <= 2 for a, b in zip(self.pixel(8, 8), (11, 11, 12))))
    # "Wrong password. Try again." is the only thing drawn in the lock screen's danger colour.
    # The text is thin and anti-aliased, so count reddish pixels, not the exact colour.
    wrong_password = property(lambda self: sum(
        r > 120 and r - g > 40 and r - b > 40 for r, g, b in zip(*[iter(self.data)] * 3)) >= 30)


class Desktop:
    def __init__(self, binary, grant, login=None):
        """binary: the built probe. grant: install its .desktop file before KWin starts. login: a program that
        is logind on a system bus of its own, so KWin hears it (fake_login.py)."""
        self.binary, self.login = binary, login
        self.dir = tempfile.mkdtemp(prefix="taos-saver-lock.")
        self.procs, self.seq, self.outer, self.input, self.capturing = [], 0, None, None, None
        env = {k: os.environ[k] for k in ("PATH", "LANG", "USER", "LOGNAME", "SHELL") if k in os.environ}
        for name in ("XDG_RUNTIME_DIR", "XDG_CONFIG_HOME", "XDG_DATA_HOME", "XDG_CACHE_HOME", "XDG_STATE_HOME",
                     "HOME", "TMPDIR"):
            env[name] = os.path.join(self.dir, name)
            os.makedirs(env[name], mode=0o700)
        self.env = env
        try:
            self.start(grant)
        except BaseException:
            self.close()
            raise

    def install(self, source, *to):
        path = os.path.join(*to)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        shutil.copy(source, path)
        return path

    def start(self, grant):
        env = self.env
        config, data = env["XDG_CONFIG_HOME"], env["XDG_DATA_HOME"]
        # The shipped lock screen, the shipped application menu, and the test's own grant.
        shutil.copytree(os.path.join(KWIN_DIR, "lock", "org.kde.plasma.desktop"),
                        os.path.join(data, "plasma", "shells", "org.kde.plasma.desktop"))
        self.install(os.path.join(KWIN_DIR, "grants", "applications.menu"), config, "menus", "applications.menu")
        with open(os.path.join(config, "kscreenlockerrc"), "w") as f:
            f.write("[Daemon]\nAutolock=false\nLockOnResume=false\nLockGrace=0\n")
        if grant:
            self.grant(self.binary)
        bus = subprocess.Popen(["dbus-daemon", "--session", "--nofork", "--print-address=1"], env=env,
                               stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
        self.procs.append(bus)
        env["DBUS_SESSION_BUS_ADDRESS"] = bus.stdout.readline().strip()
        if self.login:
            system = subprocess.Popen(["dbus-daemon", "--session", "--nofork", "--print-address=1"], env=env,
                                      stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
            self.procs.append(system)
            env["DBUS_SYSTEM_BUS_ADDRESS"] = system.stdout.readline().strip()
            self.logind = subprocess.Popen(["python3", self.login], env=env, stdin=subprocess.PIPE,
                                           stdout=subprocess.PIPE, text=True)
            self.procs.append(self.logind)
            assert self.logind.stdout.readline().strip() == "up"
        sway_conf = os.path.join(self.dir, "sway.conf")
        with open(sway_conf, "w") as f:
            f.write("output * resolution %dx%d\ndefault_border none\nfor_window [title=\".*\"] fullscreen enable\n"
                    % (WIDTH, HEIGHT))
        # KWin's nested backend sometimes commits its output with no damage and then waits for that frame to be
        # "presented". sway draws nothing for such a commit, so KWin would stop painting for good: a fault of running
        # nested, not of the lock. "rerender" makes sway draw every frame in full.
        self.spawn(["sway", "-c", sway_conf], "sway.log",
                   dict(env, WLR_BACKENDS="headless", WLR_RENDERER="pixman", WLR_LIBINPUT_NO_DEVICES="1",
                        WLR_SCENE_DEBUG_DAMAGE="rerender"))
        run = env["XDG_RUNTIME_DIR"]
        sockets = lambda: [n for n in os.listdir(run) if n.startswith("wayland-") and not n.endswith(".lock")]
        until(sockets, "sway")
        self.outer = sockets()[0]
        self.input = OuterInput(run, self.outer)
        kwin_env = dict(env, QT_LOGGING_RULES="kwin_core.debug=true;KWIN_UTILS.debug=true")
        self.spawn(["kwin_wayland", "--wayland-display", self.outer, "--width", str(WIDTH), "--height", str(HEIGHT),
                    "--socket", "wayland-t"], "kwin.log", kwin_env)
        until(lambda: os.path.exists(os.path.join(run, "wayland-t")), "KWin's socket")
        env["WAYLAND_DISPLAY"] = "wayland-t"
        until(lambda: self.dbus("org.kde.KWin", "/Scripting", "org.freedesktop.DBus.Peer.Ping") is not None,
              "KWin scripting")
        until(lambda: self.locked() is not None, "KWin's lock service")

    def grant(self, binary):
        with open(os.path.join(HERE, "org.taos.saverlockproof.desktop.in")) as f:
            text = f.read().replace("@BINARY@", binary)
        apps = os.path.join(self.env["XDG_DATA_HOME"], "applications")
        os.makedirs(apps, exist_ok=True)
        name = "org.taos.saverlockproof%d.desktop" % len(os.listdir(apps))
        with open(os.path.join(apps, name), "w") as f:
            f.write(text)

    def spawn(self, argv, log, env=None):
        with open(os.path.join(self.dir, log), "ab") as f:
            p = subprocess.Popen(argv, env=env or self.env, stdout=f, stderr=subprocess.STDOUT,
                                 stdin=subprocess.DEVNULL)
        self.procs.append(p)
        return p

    def read(self, log):
        try:
            with open(os.path.join(self.dir, log), errors="replace") as f:
                return f.read()
        except FileNotFoundError:
            return ""

    def dbus(self, dest, path, method, *args):
        r = subprocess.run(["dbus-send", "--session", "--print-reply", "--dest=" + dest, path, method, *args],
                           env=self.env, capture_output=True, text=True)
        return r.stdout if r.returncode == 0 else None

    def locked(self):
        out = self.dbus("org.freedesktop.ScreenSaver", "/org/freedesktop/ScreenSaver",
                        "org.freedesktop.ScreenSaver.GetActive")
        return None if out is None else "boolean true" in out

    def lock(self):
        self.dbus("org.freedesktop.ScreenSaver", "/org/freedesktop/ScreenSaver", "org.freedesktop.ScreenSaver.Lock")
        until(self.locked, "the session being locked")

    def stacking(self):
        """KWin's stacking order, bottom first: [{pid, layer, lockScreen}] (lockScreen: see below)."""
        self.seq += 1
        token = "s%d" % self.seq
        path = os.path.join(self.dir, token + ".js")
        with open(path, "w") as f:
            f.write('print("%s " + JSON.stringify(workspace.stackingOrder.map(function (w) { return '
                    '{pid: w.pid, layer: w.layer}; })));' % token)
        out = self.dbus("org.kde.KWin", "/Scripting", "org.kde.kwin.Scripting.loadScript", "string:" + path,
                        "string:" + token)
        self.dbus("org.kde.KWin", "/Scripting/Script%d" % int(out.split("int32")[1].split()[0]),
                  "org.kde.kwin.Script.run")
        mark = token + " ["
        until(lambda: any(mark in line for line in self.read("kwin.log").split("\n")[:-1]), "the probe")
        self.dbus("org.kde.KWin", "/Scripting", "org.kde.kwin.Scripting.unloadScript", "string:" + token)
        order = json.loads(self.read("kwin.log").split(token + " ", 1)[1].split("\n")[0])
        for window in order:
            with open("/proc/%d/comm" % window["pid"]) as f:
                window["comm"] = f.read().strip()
            # KWin hands kscreenlocker_greet a private socket pair it made itself, so the greeter's windows
            # carry KWin's own pid. The test opens no other window that does.
            window["lockScreen"] = window["comm"] == "kwin_wayland"
        return order

    def grab(self):
        """What the outer compositor shows right now, that is, what KWin drew."""
        out = subprocess.run(["grim", "-t", "ppm", "-"], env=dict(self.env, WAYLAND_DISPLAY=self.outer),
                             capture_output=True, check=True, timeout=60).stdout
        return Frame(out)

    def photo(self, png):
        subprocess.run(["grim", png], env=dict(self.env, WAYLAND_DISPLAY=self.outer), check=True, timeout=60)

    def watch(self):
        """Grab frame after frame in the background until unwatch(): [(frames taken, with the desktop)]."""
        stop, seen = threading.Event(), {"frames": 0, "desktop": 0, "errors": []}

        def loop():
            while not stop.is_set():
                try:
                    frame = self.grab()
                except Exception as e:  # reported by unwatch(): a failed grab is not a clean frame
                    seen["errors"].append(repr(e))
                    return
                seen["frames"] += 1
                seen["desktop"] += frame.desktop

        thread = threading.Thread(target=loop, daemon=True)
        started = time.monotonic()
        thread.start()
        self.capturing = (stop, thread, seen, started)

    def unwatch(self):
        stop, thread, seen, started = self.capturing
        stop.set()
        thread.join()
        self.capturing = None
        seen["seconds"] = time.monotonic() - started
        assert not seen["errors"], "capture failed: %s" % seen["errors"]
        return seen

    def close(self):
        if self.capturing:
            self.capturing[0].set()
            self.capturing[1].join()
        if self.input:
            self.input.close()
        for p in reversed(self.procs):
            p.terminate()
        for p in self.procs:
            try:
                p.wait(5)
            except subprocess.TimeoutExpired:
                p.kill()
                p.wait()
        shutil.rmtree(self.dir, ignore_errors=True)
