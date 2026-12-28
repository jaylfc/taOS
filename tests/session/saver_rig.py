# SPDX-License-Identifier: AGPL-3.0-or-later
"""The real taos-power installed under a temporary prefix, with a stub picture program at its fixed place, a
stub taos-window and taos-display-attached, the fake compositor and fake KWin. One "minute" is one second."""
import json
import os
import pathlib
import shutil
import subprocess
import time

from fake_wl_idle import wait_for
from test_taos_power import ROOT
from test_taos_power_lock_service import Rig

HERE = pathlib.Path(__file__).resolve().parent
POWER_DIR = ROOT / "native" / "kwin" / "power"


def script(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    path.chmod(0o755)


class Show(Rig):
    def __init__(self, tmp_path, program=True):
        super().__init__(tmp_path)
        self.comp.auto_below = 1000
        prefix = self.env.root / "prefix"
        shutil.copytree(POWER_DIR / "taos_power", prefix / "lib" / "taos_power",
                        ignore=shutil.ignore_patterns("__pycache__"))
        script(prefix / "bin" / "taos-power", (POWER_DIR / "taos-power").read_text())
        self.host = prefix.parent / "shell" / "bin" / "taos-saver-host"
        if program:
            script(self.host, (HERE / "stub_saver_host.py").read_text().replace("@LOG@", str(self.env.calls)))
        self.windows = self.env.root / "windows.json"
        self.windows.write_text("[]")
        script(prefix / "session-bin" / "taos-window", '#!/bin/sh\ncat "%s"\n' % self.windows)
        self.attached = self.env.root / "attached"
        script(prefix / "bin" / "taos-display-attached", '#!/bin/sh\ntest -e "%s"\n' % self.attached)
        self.power = prefix / "bin" / "taos-power"

    def start(self, armed=False):
        self.daemon = subprocess.Popen([str(self.power), "daemon"], env=self.env.env, stdout=subprocess.PIPE,
                                       stderr=subprocess.STDOUT, text=True)
        wait_for(lambda: self.comp.clients >= 1, what="the service to connect")
        wait_for(lambda: self.owner("org.freedesktop.ScreenSaver"), what="the ScreenSaver name")
        wait_for(lambda: self.kwin.said("start") >= 1, what="the lock screen watcher in KWin")

    def status(self):
        return subprocess.run([str(self.power), "status"], env=self.env.env, capture_output=True, text=True,
                              timeout=30).stdout

    def mode(self, how):
        (self.env.root / "mode").write_text(how)

    def act(self, what):
        """What the person did to the picture: "exit N"."""
        (self.env.root / "act").write_text(what)

    def move(self, seconds):
        """The pointer moves for this long; returns when it last moved."""
        end = time.monotonic() + seconds
        while True:
            self.comp.input()
            last = time.monotonic()
            if last >= end:
                return last
            time.sleep(0.05)

    def due(self):
        """(seconds from last input to the lock, the last input) as kept, or None."""
        try:
            kept = json.loads(self.kept().read_text())
        except (OSError, ValueError):
            return None
        return kept["due"] - kept["last"], kept["last"]

    def log(self):
        """The calls that matter here, in order."""
        keep = ("picture ", "loginctl lock-session", "kscreen-doctor --dpms", "systemctl suspend")
        return [line for line in self.env.calls_list() if line.startswith(keep)]

    def starts(self, view=""):
        return sum(line.startswith("picture start " + view) for line in self.log())

    def alive(self):
        try:
            pid = int((self.env.root / "picture.pid").read_text())
            with open("/proc/%d/stat" % pid) as f:
                return f.read().rsplit(")", 1)[1].split()[0] != "Z"
        except (OSError, ValueError):
            return False

    def show(self):
        """The screensaver start passes and the open picture comes up."""
        wait_for(lambda: 10000 in self.comp.timeouts(), what="the screensaver timer")
        self.comp.fire(10000, "idled")
        wait_for(lambda: self.starts("--open") >= 1, what="the open picture")

    def locked_show(self):
        """On to the lock time, the lock screen drawn, the picture above it."""
        self.show()
        wait_for(lambda: self.kwin.said("Lock") >= 1, what="the lock")
        wait_for(lambda: not self.alive(), what="the open picture ended")
        self.kwin.tell("drawn")
        wait_for(lambda: self.starts("--locked") >= 1, what="the locked picture")
