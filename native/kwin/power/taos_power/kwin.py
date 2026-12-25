# SPDX-License-Identifier: AGPL-3.0-or-later
"""What the service asks KWin's screen locker over the session bus. Every call is asynchronous: KWin calls this
service while it waits (a forwarded Inhibit), so nothing here may wait for KWin.

The names are kscreenlocker's own (org.kde.screensaver), so the answer can never come from this service. Its
state is the truth about this desktop's screen; logind's LockedHint of "some session of this user" is not.

When the lock screen is drawn is told by a KWin script: a window gets into KWin's list when it has its first
picture, and the greeter's windows carry KWin's own process id (it hands them a socket it made). KWin says
"locked" well before that.
"""
import os

from . import state
NAME, PATH = "org.kde.screensaver", "/ScreenSaver"
IFACE = "org.freedesktop.ScreenSaver"
POWER, POWER_PATH = "org.taos.Power", "/org/taos/Power"
SCRIPT_NAME = "taos-power-lockscreen"
RETRY_SECONDS = 3
SCRIPT = """// Written by taos-power. Tells it when a lock screen window appears.
function tell(w) {
    if (w.pid === %d && w.output && w.frameGeometry.width >= w.output.geometry.width
            && w.frameGeometry.height >= w.output.geometry.height)
        callDBus("%s", "%s", "%s", "LockScreenShown");
}
workspace.windowAdded.connect(tell);
workspace.stackingOrder.forEach(tell);
"""


def watch_lock_screen(bus, glib):
    """Load the script into KWin, again after a KWin restart. Tried until it works."""
    import dbus

    def again(why):
        state.log("the lock screen cannot be watched yet (%s): no picture over it until then" % why)
        glib.timeout_add_seconds(RETRY_SECONDS, lambda: watch_lock_screen(bus, glib) and False)

    def scripting(method, signature, args, then):
        bus.call_async("org.kde.KWin", "/Scripting", "org.kde.kwin.Scripting", method, signature, args, then, again)

    def load(*_):
        try:
            pid = bus.call_blocking("org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus",
                                    "GetConnectionUnixProcessID", "s", ("org.kde.KWin",))
            path = os.path.join(os.path.dirname(state.path()), "lockscreen-watch.js")
            os.makedirs(os.path.dirname(path), mode=0o700, exist_ok=True)
            with open(path, "w", encoding="utf-8") as f:
                f.write(SCRIPT % (pid, POWER, POWER_PATH, POWER))
        except (OSError, dbus.exceptions.DBusException) as e:
            return again(e)
        scripting("loadScript", "ss", (path, SCRIPT_NAME), lambda number: scripting("start", "", (), lambda: None))

    # A script of an earlier run is taken out first; KWin lets the name go on its next turn.
    scripting("unloadScript", "s", (SCRIPT_NAME,), lambda *_: glib.timeout_add(300, lambda: load() and False))
    return False


def serve_lock_screen(bus, shown):
    """The door the script calls. Anybody on the session bus can: all it does is make `shown` look again."""
    import dbus.service

    class Door(dbus.service.Object):
        @dbus.service.method(POWER, in_signature="", out_signature="")
        def LockScreenShown(self):
            shown()

    try:
        name = dbus.service.BusName(POWER, bus, replace_existing=False, do_not_queue=True)
        return name, Door(bus, POWER_PATH)
    except dbus.exceptions.DBusException as e:      # a taken name must never stop the service that locks
        state.log("%s cannot be offered (%s): no picture over the lock screen" % (POWER, e))
        return None


class Locker:
    def __init__(self, bus, on_state):
        self.bus, self.on_state = bus, on_state
        bus.add_signal_receiver(lambda active: on_state(bool(active)), "ActiveChanged", IFACE, NAME, PATH)

    def _call(self, method, reply=None, iface=IFACE):
        import dbus
        try:
            self.bus.call_async(NAME, PATH, iface, method, "", (), reply or (lambda *a: None), lambda e: None)
        except dbus.exceptions.DBusException:
            pass            # no KWin: the lock stays unconfirmed and is asked for again

    def query(self, then=None):
        def reply(active):
            self.on_state(bool(active))
            if then:
                then()
        self._call("GetActive", reply)

    def lock(self):
        self._call("Lock")

    def configure(self):
        self._call("configure", iface=NAME)
