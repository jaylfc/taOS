# SPDX-License-Identifier: AGPL-3.0-or-later
"""What each action does: the same tools the rest of the KWin session uses.

  lock         loginctl lock-session   (logind tells KWin's screen locker, which shows the taOS lock screen)
  display-off  kscreen-doctor --dpms off   (taos-display-wake uses the same tool)
  dim          kscreen-doctor output.<name>.brightness.<percent>
  sleep        systemctl suspend
A failed command is reported on stderr and never stops the service.
"""
import json
import os
import subprocess
import sys
import time

# The shell's private Qt must not reach the KDE tools (the same list taos-kwin-bridge scrubs).
SCRUB = {"LD_LIBRARY_PATH", "QT_PLUGIN_PATH", "QML_IMPORT_PATH", "QT_WAYLAND_SHELL_INTEGRATION",
         "MESA_LOADER_DRIVER_OVERRIDE", "LIBVA_DRIVER_NAME", "QT_QUICK_CONTROLS_STYLE"}
DIM_PERCENT = 30


def log(msg):
    print("taos-power: " + msg, file=sys.stderr, flush=True)


def tool_env():
    env = {k: v for k, v in os.environ.items() if k not in SCRUB}
    env["QT_QPA_PLATFORM"] = "wayland"
    return env


def run(argv, capture=False):
    try:
        r = subprocess.run(argv, env=tool_env(), capture_output=True, text=True, timeout=20)
    except (OSError, subprocess.SubprocessError) as e:
        log("%s failed: %s" % (argv[0], e))
        return None
    if r.returncode != 0:
        log("%s %s exited %d: %s" % (argv[0], " ".join(argv[1:]), r.returncode, r.stderr.strip()))
        return None
    return r.stdout


class Actions:
    def __init__(self, settle_seconds=1.0, sleeper=time.sleep):
        self.settle = settle_seconds
        self.sleeper = sleeper
        self.saved = {}              # output name -> brightness before the dim

    def lock(self):
        run(["loginctl", "lock-session"])

    def display_off(self):
        run(["kscreen-doctor", "--dpms", "off"])

    def display_on(self):
        run(["kscreen-doctor", "--dpms", "on"])

    def sleep(self):
        run(["systemctl", "suspend"])

    def _outputs(self):
        out = run(["kscreen-doctor", "-j"])
        try:
            return [o for o in json.loads(out or "{}").get("outputs", []) if o.get("connected")]
        except ValueError:
            return []

    def dim(self):
        outs = self._outputs()
        if not outs:
            log("dim: no output to dim")
        for o in outs:
            self.saved.setdefault(o["name"], int(o.get("brightness", 100)))
            run(["kscreen-doctor", "output.%s.brightness.%d" % (o["name"], DIM_PERCENT)])

    def undim(self):
        saved, self.saved = self.saved, {}
        for name, value in saved.items():
            run(["kscreen-doctor", "output.%s.brightness.%d" % (name, value)])

    def perform(self, actions):
        """Run one stage's actions in order. The lock gets a moment to appear before the screen goes dark."""
        for i, a in enumerate(actions):
            {"dim": self.dim, "lock": self.lock, "display-off": self.display_off, "sleep": self.sleep}[a]()
            if a == "lock" and i + 1 < len(actions) and actions[i + 1] in ("display-off", "sleep"):
                self.sleeper(self.settle)
