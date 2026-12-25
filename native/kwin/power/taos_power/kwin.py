# SPDX-License-Identifier: AGPL-3.0-or-later
"""What the service asks KWin's screen locker over the session bus. Every call is asynchronous: KWin calls this
service while it waits (a forwarded Inhibit), so nothing here may wait for KWin.

The names are kscreenlocker's own (org.kde.screensaver), so the answer can never come from this service. Its
state is the truth about this desktop's screen; logind's LockedHint of "some session of this user" is not.
"""
NAME, PATH = "org.kde.screensaver", "/ScreenSaver"
IFACE = "org.freedesktop.ScreenSaver"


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

    def query(self):
        self._call("GetActive", lambda active: self.on_state(bool(active)))

    def lock(self):
        self._call("Lock")

    def configure(self):
        self._call("configure", iface=NAME)
