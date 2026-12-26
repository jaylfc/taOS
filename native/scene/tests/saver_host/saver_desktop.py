# SPDX-License-Identifier: AGPL-3.0-or-later
"""The nested real KWin of kwin/tests/saver-lock, with the shipped grant for the real taos-saver-host."""
import json
import os
import signal
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
NATIVE = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
sys.path.insert(0, os.path.join(NATIVE, "kwin", "tests", "saver-lock"))
import harness  # noqa: E402
from harness import HEIGHT, WIDTH, until  # noqa: E402
from ticker import Ticker  # noqa: E402

SHIPPED_EXEC = "Exec=/opt/taos/shell/bin/taos-saver-host\n"
# What the test passes on to the program alone (never to KWin): where a build's Qt is, when it is not installed.
LIBS = ("LD_LIBRARY_PATH", "QT_PLUGIN_PATH", "QML_IMPORT_PATH")


class Desktop(harness.Desktop):
    def __init__(self, saver, probe, grant=True, outputs=1):
        self.saver, self.outputs, self.savers, self.ticker = saver, outputs, [], None
        super().__init__(probe, grant)
        self.ticker = Ticker(self.env["XDG_RUNTIME_DIR"], self.outer)

    def grant(self, _probe):
        with open(os.path.join(NATIVE, "kwin", "grants", "my.taos.saver.desktop")) as f:
            text = f.read()
        assert SHIPPED_EXEC in text, "the shipped grant does not name the installed program"
        apps = os.path.join(self.env["XDG_DATA_HOME"], "applications")
        os.makedirs(apps, exist_ok=True)
        with open(os.path.join(apps, "my.taos.saver.desktop"), "w") as f:
            f.write(text.replace(SHIPPED_EXEC, "Exec=%s\n" % self.saver))

    def spawn(self, argv, log, env=None):
        if argv[0] == "sway" and self.outputs > 1:
            # Each KWin output is a window in sway: side by side, so both are on screen and both are presented.
            with open(argv[2], "w") as f:
                f.write("output * resolution %dx%d\ndefault_border none\n" % (WIDTH * self.outputs, HEIGHT))
        if argv[0] == "kwin_wayland" and self.outputs > 1:
            argv = argv + ["--output-count", str(self.outputs)]
        return super().spawn(argv, log, env)

    def start_saver(self, *args, debug=False, env=None):
        saver = Saver(self, args, debug, env)
        self.savers.append(saver)
        return saver

    def windows(self):
        """KWin's windows, bottom first: [{pid, output, lock}]."""
        self.seq += 1
        token = "w%d" % self.seq
        path = os.path.join(self.dir, token + ".js")
        with open(path, "w") as f:
            f.write('print("%s " + JSON.stringify(workspace.stackingOrder.map(function (w) { return '
                    '{pid: w.pid, output: w.output ? w.output.name : ""}; })));' % token)
        out = self.dbus("org.kde.KWin", "/Scripting", "org.kde.kwin.Scripting.loadScript", "string:" + path,
                        "string:" + token)
        self.dbus("org.kde.KWin", "/Scripting/Script%d" % int(out.split("int32")[1].split()[0]),
                  "org.kde.kwin.Script.run")
        until(lambda: any(token + " [" in line for line in self.read("kwin.log").split("\n")[:-1]), "the script")
        self.dbus("org.kde.KWin", "/Scripting", "org.kde.kwin.Scripting.unloadScript", "string:" + token)
        windows = json.loads(self.read("kwin.log").split(token + " ", 1)[1].split("\n")[0])
        kwin = [p.pid for p in self.procs if "kwin_wayland" in p.args]
        for w in windows:
            w["lock"] = w["pid"] in kwin
        return windows

    def close(self):
        for saver in self.savers:
            saver.stop()
        if self.ticker:
            self.ticker.stop()
        super().close()


class Saver:
    def __init__(self, desktop, args, debug, env):
        self.number = len(desktop.savers) + 1
        self.out = os.path.join(desktop.dir, "saver%d.out" % self.number)
        self.err = os.path.join(desktop.dir, "saver%d.err" % self.number)
        full = dict(desktop.env, **{k: os.environ[k] for k in LIBS if k in os.environ})
        full.update(env or {})
        if debug:
            full["WAYLAND_DEBUG"] = "1"
        with open(self.out, "wb") as out, open(self.err, "wb") as err:
            self.p = subprocess.Popen([desktop.saver, *args], env=full, stdout=out, stderr=err,
                                      stdin=subprocess.DEVNULL)

    def read(self, path):
        with open(path, errors="replace") as f:
            return f.read()

    lines = property(lambda self: self.read(self.out).count("drawn\n"))
    errors = property(lambda self: self.read(self.err))

    def drawing(self):
        until(lambda: self.lines >= 1 or self.p.poll() is not None, "the first 'drawn' line", 30)
        assert self.p.poll() is None, "it ended with %s: %s" % (self.p.returncode, self.errors[-600:])

    def ended(self, within):
        """The exit code, which must come within "within" seconds."""
        try:
            return self.p.wait(within)
        except subprocess.TimeoutExpired:
            raise AssertionError("still running after %s s" % within)

    def stop(self):
        if self.p.poll() is None:
            self.p.send_signal(signal.SIGKILL)
            self.p.wait(5)


def button(frame):
    """(pixels, x, y) of the close button's disc: a flat neutral grey that nothing else in the picture has."""
    xs, ys = [], []
    for y in range(30, 140):
        row = y * frame.width * 3
        for x in range(frame.width // 2 - 130, frame.width // 2 + 130):
            r, g, b = frame.data[row + x * 3:row + x * 3 + 3]
            if r == g == b and 33 <= r <= 39:
                xs.append(x)
                ys.append(y)
    if not xs:
        return 0, 0, 0
    return len(xs), (min(xs) + max(xs)) // 2, (min(ys) + max(ys)) // 2


def black_corner(frame):
    return all(frame.pixel(x, y) == (0, 0, 0) for x in range(2, 6) for y in range(2, 6))


def coloured(frame):
    """How many pixels have a clear colour: agents do, the web, its dust and the clock are grey."""
    return sum(max(p) > 80 and max(p) - min(p) > 50 for p in zip(*[iter(frame.data)] * 3))
