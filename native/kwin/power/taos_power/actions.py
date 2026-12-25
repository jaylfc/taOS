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
import threading
import time

from . import settings
from .state import log

# The shell's private Qt must not reach the KDE tools (the same list taos-kwin-bridge scrubs).
SCRUB = {"LD_LIBRARY_PATH", "QT_PLUGIN_PATH", "QML_IMPORT_PATH", "QT_WAYLAND_SHELL_INTEGRATION",
         "MESA_LOADER_DRIVER_OVERRIDE", "LIBVA_DRIVER_NAME", "QT_QUICK_CONTROLS_STYLE"}
DIM_PERCENT = 30

# Waking a fast HDMI mode: repeat the off and on once.
# A wide monitor on HDMI (3840x1200 at 120 Hz) can stay black after display sleep while KWin reports it as
# on, and one more full off and on brings the picture back every time it was tried. HDMI modes above
# 340 MHz need scrambling, which the monitor has to switch on again when it wakes; the likely cause is that
# this is missed on the first try, but that is not proven. So this is a repair by repetition, not a fix of
# the cause: after the usual on, a connected and enabled HDMI output whose current mode shows
# REPEAT_MIN_PIXELS or more pixels a second gets off and on once more. 3840x1200 at 60 Hz is 276 million
# pixels a second (no repeat), at 120 Hz 553 million (repeat).
REPEAT_MIN_PIXELS = 300000000
REPEAT_ON_SECONDS = 2.0          # the first on has this long to settle before the repeat's off
REPEAT_OFF_SECONDS = 1.5         # the repeat's off has this long before its on
REPEAT_GAP_SECONDS = 30.0        # at most one repeat in this many seconds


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


def attached_tool():
    """taos-display-attached, looked up next to the session tools: <prefix>/bin when installed
    (this package is in <prefix>/lib/taos_power), native/kwin/session in the repo tree. None if missing."""
    here = os.path.dirname(os.path.realpath(__file__))
    for folder in (os.path.join(here, "..", "..", "bin"), os.path.join(here, "..", "..", "session")):
        path = os.path.normpath(os.path.join(folder, "taos-display-attached"))
        if os.path.isfile(path) and os.access(path, os.X_OK):
            return path
    return None


def display_held():
    """True when taos-display-attached exits 0: a remote attach holds the display. Not found = not held."""
    tool = attached_tool()
    if tool is None:
        return False
    try:
        return subprocess.run([tool], env=tool_env(), capture_output=True, text=True, timeout=20).returncode == 0
    except (OSError, subprocess.SubprocessError) as e:
        log("taos-display-attached failed: %s" % e)
        return False


class Actions:
    def __init__(self, settle_seconds=1.0, sleeper=time.sleep, on_lock=None):
        self.on_lock = on_lock      # the other way the lock is asked for; called at once, on the caller's thread
        self.settle = settle_seconds
        self.sleeper = sleeper
        self._jobs = queue.Queue()
        self._worker = None
        self._lock = threading.Lock()
        self._gen = 0
        self._wake_ev = threading.Event()
        self._clock = time.monotonic
        self._last_repeat = None
        self._actions = 0           # actions submitted to the worker (the drain marker is not one)

    # -- the worker
    def _submit(self, fn, *args, marker=False):
        if self._worker is None:
            self._worker = threading.Thread(target=self._work, daemon=True)
            self._worker.start()
        if not marker:
            with self._lock:
                self._actions += 1
        self._jobs.put((fn, args, marker))

    def _work(self):
        while True:
            fn, args, marker = self._jobs.get()
            try:
                fn(*args)
            except Exception as e:      # a failed action is reported, never fatal
                log("%s failed: %s" % (getattr(fn, "__name__", "action"), e))
            finally:
                if not marker:
                    with self._lock:
                        self._actions -= 1
                self._jobs.task_done()

    def drain(self, timeout=10.0):
        """Wait for the queued commands (at shutdown, so a display turned off is turned back on)."""
        done = threading.Event()
        self._submit(done.set, marker=True)
        done.wait(timeout)

    # -- the commands (each queued by its public name)
    def lock(self):
        if self.on_lock:
            self.on_lock()
        self._submit(run, ["loginctl", "lock-session"])

    def display_off(self):
        self._submit(run, ["kscreen-doctor", "--dpms", "off"])

    def display_on(self):
        self._submit(self._display_on)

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
        if "lock" in actions and self.on_lock:
            self.on_lock()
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

    def _later_action_queued(self):
        """Another action (a display-off, dim, lock, sleep or a later wake) waits behind this wake.
        The drain at shutdown is not one: the service stops only after the worker has finished."""
        with self._lock:
            return self._actions > 1

    def _display_on(self):
        run(["kscreen-doctor", "--dpms", "on"])
        fast = self._fast_hdmi()
        if fast is None:
            return
        name, width, height, rate = fast
        what = "%s %dx%d at %g Hz" % (name, width, height, rate)
        log("display on: %s" % what)
        if display_held():
            log("wake repeat skipped: a remote attach holds the display (%s)" % what)
            return
        now = self._clock()
        if self._last_repeat is not None and now - self._last_repeat < REPEAT_GAP_SECONDS:
            return
        if self._later_action_queued():
            return                              # another action waits behind this wake: leave it to run next
        log("wake repeat: %s, off and on once more" % what)
        self.sleeper(REPEAT_ON_SECONDS)
        if self._later_action_queued():
            return                              # still on, and the action queued behind this wake runs next
        self._last_repeat = self._clock()
        try:
            log("display off (wake repeat): %s" % what)
            run(["kscreen-doctor", "--dpms", "off"])
            self.sleeper(REPEAT_OFF_SECONDS)
        finally:
            # Once the repeat's off was sent, its on follows whatever failed in between, also at shutdown.
            run(["kscreen-doctor", "--dpms", "on"])
            log("display on (wake repeat): %s" % what)

    def _fast_hdmi(self):
        """(name, width, height, rate) of a connected, enabled HDMI output at REPEAT_MIN_PIXELS or more, else None."""
        out = run(["kscreen-doctor", "-j"])
        try:
            outputs = json.loads(out)["outputs"]
            hdmi = [o for o in outputs if str(o.get("name", "")).startswith("HDMI")
                    and o.get("connected") and o.get("enabled")]
            found = []
            for o in hdmi:
                mode = next((m for m in o.get("modes", []) if str(m.get("id")) == str(o.get("currentModeId"))), None)
                if mode is None:
                    continue
                width, height = int(mode["size"]["width"]), int(mode["size"]["height"])
                rate = float(mode["refreshRate"])
                found.append((o["name"], width, height, rate))
        except (ValueError, TypeError, KeyError, AttributeError):
            log("wake repeat skipped: kscreen-doctor -j could not be read")
            return None
        for f in found:
            if f[1] * f[2] * f[3] >= REPEAT_MIN_PIXELS:
                return f
        if not found and hdmi:
            log("wake repeat skipped: no connected and enabled HDMI output with a current mode")
        return None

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
