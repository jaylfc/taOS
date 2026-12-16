# SPDX-License-Identifier: AGPL-3.0-or-later
"""What each action does: the same tools the rest of the KWin session uses.

  lock         loginctl lock-session   (logind tells KWin's screen locker, which shows the taOS lock screen)
  display-off  kscreen-doctor --dpms off   (taos-display-wake uses the same tool)
  dim          kscreen-doctor output.<name>.brightness.<percent>   (KDE Plasma 6.3 or newer; restored to 100)
  sleep        systemctl suspend
A failed command is reported on stderr and never stops the service.

Commands run on one worker thread, in order, so the service's main loop (which answers the Inhibit calls
KWin forwards to it while it waits) is never held up by a slow kscreen-doctor.
"""
import json
import os
import queue
import subprocess
import sys
import threading
import time

from . import settings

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
        self._jobs = queue.Queue()
        self._worker = None
        self._lock = threading.Lock()
        self._gen = 0
        self._wake_ev = threading.Event()

    # -- the worker
    def _submit(self, fn, *args):
        if self._worker is None:
            self._worker = threading.Thread(target=self._work, daemon=True)
            self._worker.start()
        self._jobs.put((fn, args))

    def _work(self):
        while True:
            fn, args = self._jobs.get()
            try:
                fn(*args)
            except Exception as e:      # a failed action is reported, never fatal
                log("%s failed: %s" % (getattr(fn, "__name__", "action"), e))
            finally:
                self._jobs.task_done()

    def drain(self, timeout=10.0):
        """Wait for the queued commands (at shutdown, so a display turned off is turned back on)."""
        done = threading.Event()
        self._submit(done.set)
        done.wait(timeout)

    # -- the commands (each queued by its public name)
    def lock(self):
        self._submit(run, ["loginctl", "lock-session"])

    def display_off(self):
        self._submit(run, ["kscreen-doctor", "--dpms", "off"])

    def display_on(self):
        self._submit(run, ["kscreen-doctor", "--dpms", "on"])

    def sleep(self):
        self._submit(run, ["systemctl", "suspend"])

    def dim(self):
        self._submit(self._dim)

    def undim(self):
        self._submit(self._undim)

    def recover(self):
        """A dim a dead service left behind (the brightness may persist in KWin's output setup) is undone."""
        self._submit(self._undim)

    def cancel_pending(self):
        """Abort any queued or settling stage actions (e.g. user activity right after lock)."""
        with self._lock:
            self._gen += 1
            self._wake_ev.set()
            self._wake_ev = threading.Event()

    def perform(self, actions):
        """Run one stage's actions in order. The lock gets a moment to appear before the screen goes dark."""
        with self._lock:
            gen = self._gen
        self._submit(self._perform, list(actions), gen)

    # -- run on the worker
    def _perform(self, actions, gen):
        for i, a in enumerate(actions):
            with self._lock:
                if self._gen != gen:
                    return
                ev = self._wake_ev
            {"dim": self._dim, "lock": lambda: run(["loginctl", "lock-session"]),
             "display-off": lambda: run(["kscreen-doctor", "--dpms", "off"]),
             "sleep": lambda: run(["systemctl", "suspend"])}[a]()
            if a == "lock" and i + 1 < len(actions) and actions[i + 1] in ("display-off", "sleep"):
                if self.sleeper is time.sleep:
                    ev.wait(self.settle)
                else:
                    self.sleeper(self.settle)

    @staticmethod
    def _dim_file():
        return os.path.join(os.environ.get("XDG_RUNTIME_DIR") or "/tmp", "taos-power", "dimmed.json")

    def _outputs(self):
        out = run(["kscreen-doctor", "-j"])
        try:
            return [o["name"] for o in json.loads(out or "{}").get("outputs", []) if o.get("connected")]
        except (ValueError, KeyError):
            return []

    def _dim(self):
        done = []
        for name in self._outputs():
            if run(["kscreen-doctor", "output.%s.brightness.%d" % (name, DIM_PERCENT)]) is not None:
                done.append(name)
        if done:
            settings.write_atomic(self._dim_file(), done)      # written after the dim so a crash can be undone
        else:
            log("dim: no output accepted a brightness change (needs KDE Plasma 6.3 or newer)")

    def _undim(self):
        try:
            with open(self._dim_file(), encoding="utf-8") as f:
                names = json.load(f)
        except (OSError, ValueError):
            return
        for name in names:
            run(["kscreen-doctor", "output.%s.brightness.100" % name])
        try:
            os.unlink(self._dim_file())
        except FileNotFoundError:
            pass
