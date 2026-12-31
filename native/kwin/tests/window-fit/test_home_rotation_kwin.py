#!/usr/bin/python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Phone home screen and bar survive output rotation in a real KWin.

Starts taos-bar and taos-launcher --home on a virtual output, rotates the
output (and toggles the panel off/on between turns), changes its scale and checks after each step
that both layer surfaces exist at the output's current size. A control confirms
the same check fails when the launcher is stopped.

Needs kwin_wayland, dbus-daemon, kscreen-doctor, python3-dbus and python3-gi.
Skips (exit 0) when kwin_wayland is missing unless TAOS_TEST_REQUIRE_KWIN=1.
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
ROOT_DEFAULT = os.environ.get("TAOS_KWIN_TEST_ROOT", "")

W, H = 1080, 2400
SCALE = 2


def skip(msg):
    print("SKIP: " + msg)
    return 1 if os.environ.get("TAOS_TEST_REQUIRE_KWIN") == "1" else 0


class Session:
    def __init__(self, root, profile="mobile"):
        self.dir = tempfile.mkdtemp(prefix="taos-rot-")
        self.procs = []
        run = os.path.join(self.dir, "run")
        os.mkdir(run, 0o700)
        env = {
            "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
            "HOME": self.dir,
            "XDG_RUNTIME_DIR": run,
            "XDG_CONFIG_HOME": os.path.join(self.dir, "config"),
            "XDG_CACHE_HOME": os.path.join(self.dir, "cache"),
            "XDG_DATA_HOME": os.path.join(self.dir, "data"),
            "TMPDIR": self.dir,
            "QT_LOGGING_RULES": "js.debug=true;kwin_scripting.debug=true",
            "QT_FORCE_STDERR_LOGGING": "1",
            "QT_QPA_PLATFORM": "wayland",
            "XDG_SESSION_TYPE": "wayland",
            "TAOS_KWIN_PREFIX": os.path.join(root, "opt/taos/kwin"),
            "TAOS_KWIN_PROFILE": profile,
            "TAOS_THEME_VARIANT": "dark",
            "TAOS_BAR_SAFE_AREA": "94,0,54",
            "KWIN_WAYLAND_NO_PERMISSION_CHECKS": "1",   # for the finger of test_phone_shade_kwin.py
        }
        for k in ("QT_PLUGIN_PATH", "QML2_IMPORT_PATH", "QML_IMPORT_PATH", "LD_LIBRARY_PATH", "XDG_DATA_DIRS", "XDG_CONFIG_DIRS", "KWIN_COMPOSE", "LIBGL_ALWAYS_SOFTWARE"):
            v = os.environ.get(k)
            if v:
                env[k] = v
        os.makedirs(env["XDG_CONFIG_HOME"])
        bus = subprocess.Popen(["dbus-daemon", "--session", "--nofork", "--print-address=1"], env=env,
                               stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
        self.procs.append(bus)
        env["DBUS_SESSION_BUS_ADDRESS"] = bus.stdout.readline().strip()
        self.env = env
        self.log = os.path.join(self.dir, "kwin.log")
        with open(self.log, "ab") as f:
            p = subprocess.Popen(["kwin_wayland", "--virtual", "--width", str(W), "--height", str(H),
                                  "--scale", str(SCALE), "--no-lockscreen", "--socket", "wayland-r"],
                                 env=env, stdout=f, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL)
        self.procs.append(p)
        self.until(lambda: os.path.exists(os.path.join(run, "wayland-r")), "KWin's socket")
        env["WAYLAND_DISPLAY"] = "wayland-r"
        self.until(lambda: self.dbus("/Scripting", "org.freedesktop.DBus.Peer.Ping") is not None, "KWin scripting")

    def spawn(self, argv, name):
        with open(os.path.join(self.dir, name + ".log"), "ab") as f:
            p = subprocess.Popen(argv, env=self.env, stdout=f, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL)
        self.procs.append(p)
        return p

    def read(self, name):
        try:
            with open(os.path.join(self.dir, name + ".log"), errors="replace") as f:
                return f.read()
        except FileNotFoundError:
            return ""

    def until(self, cond, what, seconds=30):
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            if cond():
                return
            time.sleep(0.1)
        raise RuntimeError("no %s after %ss\nlauncher: %s\nbar: %s" % (what, seconds, self.read("launcher")[-600:], self.read("bar")[-600:]))

    def dbus(self, path, method, *args):
        r = subprocess.run(["dbus-send", "--session", "--print-reply", "--dest=org.kde.KWin", path, method, *args],
                           env=self.env, capture_output=True, text=True)
        return r.stdout if r.returncode == 0 else None

    def script(self, js, token):
        path = os.path.join(self.dir, token + ".js")
        with open(path, "w") as f:
            f.write(js)
        out = self.dbus("/Scripting", "org.kde.kwin.Scripting.loadScript", "string:" + path, "string:" + token)
        if not out or "int32" not in out:
            return ""
        sid = int(out.split("int32")[1].split()[0])
        self.dbus("/Scripting/Script%d" % sid, "org.kde.kwin.Script.run")
        mark = "ROT %s " % token
        end = time.monotonic() + 10
        while time.monotonic() < end:
            log = self.read("kwin")
            for line in log.split("\n")[:-1]:
                if mark in line:
                    self.dbus("/Scripting", "org.kde.kwin.Scripting.unloadScript", "string:" + token)
                    return line.split(mark, 1)[1]
            time.sleep(0.1)
        self.dbus("/Scripting", "org.kde.kwin.Scripting.unloadScript", "string:" + token)
        raise RuntimeError("no probe answer for " + token)

    def output_name(self):
        out = subprocess.check_output(["kscreen-doctor", "-j"], env=dict(self.env, QT_QPA_PLATFORM="wayland"), text=True)
        data = json.loads(out)
        for o in data.get("outputs", []):
            if o.get("connected"):
                return o["name"]
        raise RuntimeError("no connected output: " + out)

    def rotate(self, rotation):
        name = self.output_name()
        subprocess.check_call(["kscreen-doctor", "output.%s.rotation.%s" % (name, rotation)],
                              env=dict(self.env, QT_QPA_PLATFORM="wayland"),
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        time.sleep(1.0)

    def scale(self, scale):
        subprocess.check_call(["kscreen-doctor", "output.%s.scale.%s" % (self.output_name(), scale)],
                              env=dict(self.env, QT_QPA_PLATFORM="wayland"),
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def expect_safe_area(self, scale, left, right):
        """The bar's last word on the room beside the camera hole: the same size on the glass at every scale."""
        want = "safe area %d,0,%d at scale %.2f" % (left, right, scale)

        def said():
            lines = [line for line in self.read("bar").splitlines() if "safe area " in line]
            return bool(lines) and lines[-1].endswith(want)
        self.until(said, "bar line '%s'" % want, 15)
        print("ok  " + want)

    def panel(self, enable):
        name = self.output_name()
        subprocess.check_call(["kscreen-doctor", "output.%s.%s" % (name, "enable" if enable else "disable")],
                              env=dict(self.env, QT_QPA_PLATFORM="wayland"),
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        time.sleep(1.0)

    def surfaces(self):
        token = "p%d" % int(time.monotonic() * 1000)
        js = r"""
var out = {out:null, items:[]};
try {
    var outs = workspace.screens || [];
    for (var i = 0; i < outs.length; i++) { var o = outs[i]; if (o && o.geometry) { out.out = {name:String(o.name), w:Math.round(o.geometry.width), h:Math.round(o.geometry.height)}; break; } }
} catch(e) {}
function pick(w) {
    try {
        var g = w.frameGeometry; if (!g) return;
        var name = String(w.resourceName||w.windowClass||w.caption||"");
        var cap = String(w.caption||"");
        var cls = String(w.resourceClass||"");
        out.items.push({name:name, cls:cls, cap:cap, x:Math.round(g.x), y:Math.round(g.y), w:Math.round(g.width), h:Math.round(g.height)});
    } catch(e) {}
}
try { var wl = workspace.windowList(); for (var i=0;i<wl.length;i++) pick(wl[i]); } catch(e) {}
print("ROT %s " + JSON.stringify(out));
""" % token
        return json.loads(self.script(js, token))

    def close(self):
        for p in reversed(self.procs):
            if p.poll() is None:
                p.terminate()
        for p in reversed(self.procs):
            try:
                p.wait(timeout=3)
            except Exception:
                try:
                    p.kill()
                except Exception:
                    pass
        shutil.rmtree(self.dir, ignore_errors=True)


def find(items, needle):
    needle = needle.lower()
    return [i for i in items if needle in i.get("name", "").lower() or needle in i.get("cap", "").lower() or needle in i.get("cls", "").lower()]


def expect_surface(s, needle, label, full_height=True):
    end = time.monotonic() + 15
    last = None
    while time.monotonic() < end:
        last = s.surfaces()
        out = last.get("out") or {}
        ow, oh = out.get("w"), out.get("h")
        matches = find(last.get("items", []), needle)
        for m in matches:
            if not (ow and oh):
                continue
            ok_w = abs(m["w"] - ow) <= 4
            if full_height:
                # The home surface must cover the output width and leave room for the bar's reserved zone.
                gap = oh - m["h"]
                ok = ok_w and 20 <= gap <= 160
            else:
                # The bar is a strip: full width, shorter than the output.
                ok = ok_w and 0 < m["h"] <= min(oh, 120)
            if ok:
                return m, out
        time.sleep(0.5)
    raise RuntimeError("%s: no %s surface at output size; saw %s" % (label, needle, json.dumps(last)))


def main():
    missing = [b for b in ("kwin_wayland", "kscreen-doctor", "dbus-daemon") if not shutil.which(b)]
    if missing:
        return skip("missing " + ", ".join(missing))

    root = ROOT_DEFAULT
    if not root:
        root = tempfile.mkdtemp(prefix="taos-rot-root-")
        subprocess.check_call(["bash", os.path.join(KWIN_DIR, "install.sh"), "--destdir", root],
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        cleanup_root = True
    else:
        cleanup_root = False

    s = Session(root)
    launcher = None
    bar = None
    try:
        bar_bin = os.path.join(root, "opt/taos/shell/bin/taos-bar")
        launcher_bin = os.path.join(root, "opt/taos/shell/bin/taos-launcher")
        if not os.path.exists(bar_bin):
            bar_bin = shutil.which("taos-bar") or bar_bin
        if not os.path.exists(launcher_bin):
            launcher_bin = shutil.which("taos-launcher") or launcher_bin
        if not os.path.exists(bar_bin) or not os.path.exists(launcher_bin):
            return skip("taos-bar/taos-launcher not found (set TAOS_KWIN_TEST_ROOT or build)")

        bar = s.spawn([bar_bin, "--variant", "dark"], "bar")
        launcher = s.spawn([launcher_bin, "--home", "--variant", "dark"], "launcher")
        s.until(lambda: "ready" in s.read("launcher"), "launcher ready")

        steps = [
            ("initial", None),
            ("rotate-left", lambda: s.rotate("left")),
            ("rotate-normal", lambda: s.rotate("normal")),
            ("panel-off", lambda: s.panel(False)),
            ("panel-on-rot-left", lambda: (s.panel(True), s.rotate("left"))),
            ("rotate-normal-2", lambda: s.rotate("normal")),
        ]
        for label, action in steps:
            if action:
                action()
            bar_s, out = expect_surface(s, "taos-bar", label, full_height=False)
            launcher_s, _ = expect_surface(s, "taos-launcher", label, full_height=True)
            print("ok  %s bar=%sx%s launcher=%sx%s out=%sx%s" % (label, bar_s["w"], bar_s["h"], launcher_s["w"], launcher_s["h"], out.get("w"), out.get("h")))

        # The bar is told its room at scale 2; a change of scale while it runs must not change it on the glass.
        # (KWin's virtual output starts at scale 1, whatever --scale says.)
        for scale, left, right in ((1, 188, 108), (2, 94, 54), (2.75, 68, 39), (1.5, 125, 72), (2, 94, 54)):
            s.scale(scale)
            s.expect_safe_area(scale, left, right)

        # Control: with the launcher stopped the same check fails.
        launcher.terminate()
        try:
            launcher.wait(timeout=5)
        except Exception:
            launcher.kill()
        launcher = None
        time.sleep(1)
        failed = False
        try:
            expect_surface(s, "taos-launcher", "control-launcher-stopped")
        except RuntimeError as e:
            failed = True
            print("ok  control launcher-stopped -> " + str(e).split(";")[0])
        if not failed:
            print("FAIL: launcher surface still present after launcher stopped")
            return 1

        print("-- home rotation KWin test passed")
        return 0
    finally:
        for p in (launcher, bar):
            if p and p.poll() is None:
                p.terminate()
        s.close()
        if cleanup_root:
            shutil.rmtree(root, ignore_errors=True)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except RuntimeError as e:
        print("FAIL:", e)
        sys.exit(1)
