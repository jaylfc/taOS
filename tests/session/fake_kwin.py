# SPDX-License-Identifier: AGPL-3.0-or-later
"""A stand-in for the two KWin faces taos-power talks to, run as its own process on a private session bus:

  org.kde.screensaver   /ScreenSaver   GetActive, Lock, configure, the ActiveChanged signal (kscreenlocker)
  org.kde.KWin          /Scripting     loadScript, start, unloadScript (the lock screen watcher script)

Orders on stdin: `lock` `unlock` (the state, with the signal), `obey on|off` (whether Lock locks), `drawn`
(what the loaded script would report when a lock screen window appears). Everything asked of it is printed.
"""
import re
import sys

import dbus
import dbus.service
from dbus.mainloop.glib import DBusGMainLoop
from gi.repository import GLib

LOCKER = "org.freedesktop.ScreenSaver"


def say(*words):
    print(*words, flush=True)


class Locker(dbus.service.Object):
    def __init__(self, bus, obey):
        super().__init__(bus, "/ScreenSaver")
        self.locked, self.obey = False, obey

    def set(self, locked):
        if locked != self.locked:
            self.locked = locked
            self.ActiveChanged(locked)

    @dbus.service.signal(LOCKER, signature="b")
    def ActiveChanged(self, active):
        pass

    @dbus.service.method(LOCKER, out_signature="b")
    def GetActive(self):
        return self.locked

    @dbus.service.method(LOCKER)
    def Lock(self):
        say("Lock")
        if self.obey:
            GLib.timeout_add(50, lambda: self.set(True))

    @dbus.service.method("org.kde.screensaver")
    def configure(self):
        say("configure")


class Scripting(dbus.service.Object):
    def __init__(self, bus):
        super().__init__(bus, "/Scripting")
        self.bus, self.script = bus, ""

    @dbus.service.method("org.kde.kwin.Scripting", in_signature="ss", out_signature="i")
    def loadScript(self, path, name):
        with open(path) as f:
            self.script = f.read()
        say("loadScript", name)
        return 1

    @dbus.service.method("org.kde.kwin.Scripting")
    def start(self):
        say("start")

    @dbus.service.method("org.kde.kwin.Scripting", in_signature="s", out_signature="b")
    def unloadScript(self, name):
        return True

    def drawn(self):
        """Do what the script's callDBus does, with the address the script itself names."""
        found = re.search(r'callDBus\("([^"]+)", "([^"]+)", "([^"]+)", "([^"]+)"', self.script)
        if not found:
            return say("no script")
        dest, path, iface, method = found.groups()
        self.bus.call_async(dest, path, iface, method, "", (), lambda: say("drawn sent"),
                            lambda e: say("drawn failed", e))


def main():
    DBusGMainLoop(set_as_default=True)
    bus = dbus.SessionBus()
    names = [dbus.service.BusName(n, bus) for n in ("org.kde.screensaver", "org.kde.KWin")]
    locker, scripting = Locker(bus, "obey" in sys.argv), Scripting(bus)

    def order(fd, cond):
        words = sys.stdin.readline().split()
        if not words:
            loop.quit()
            return False
        if words[0] in ("lock", "unlock"):
            locker.set(words[0] == "lock")
        elif words[0] == "obey":
            locker.obey = words[1] == "on"
        elif words[0] == "drawn":
            scripting.drawn()
        return True

    GLib.io_add_watch(sys.stdin.fileno(), GLib.IO_IN | GLib.IO_HUP, order)
    loop = GLib.MainLoop()
    say("up", len(names))
    loop.run()


if __name__ == "__main__":
    main()
