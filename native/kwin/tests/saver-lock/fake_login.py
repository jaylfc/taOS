#!/usr/bin/python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""As much of logind as KWin's screen locker uses, on the test's own system bus. It prints what it is asked.
A line `sleep` on stdin emits PrepareForSleep(true)."""
import os
import sys

import dbus
import dbus.service
from dbus.mainloop.glib import DBusGMainLoop
from gi.repository import GLib

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '../../../testing'))
from fake_controller import end_with_parent  # tsk-rq3vxj: shared, defined once

NAME, MANAGER = "org.freedesktop.login1", "org.freedesktop.login1.Manager"
SESSION = "org.freedesktop.login1.Session"
AT = "/org/freedesktop/login1/session/_1"


class Manager(dbus.service.Object):
    @dbus.service.method(MANAGER, in_signature="s", out_signature="o")
    def GetSession(self, name):
        return dbus.ObjectPath(AT)

    @dbus.service.method(MANAGER, in_signature="ssss", out_signature="h")
    def Inhibit(self, what, who, why, mode):
        print("Inhibit", what, mode, flush=True)
        r, w = os.pipe()
        fd = dbus.types.UnixFd(w)
        os.close(w)
        os.close(r)
        return fd

    @dbus.service.signal(MANAGER, signature="b")
    def PrepareForSleep(self, going):
        pass


class Session(dbus.service.Object):
    locked = False

    @dbus.service.method(SESSION, in_signature="b")
    def SetLockedHint(self, locked):
        self.locked = bool(locked)

    @dbus.service.method("org.freedesktop.DBus.Properties", in_signature="ss", out_signature="v")
    def Get(self, interface, name):
        return dbus.Boolean(self.locked)


def main():
    end_with_parent()  # tsk-rq3vxj: end with the test that started us
    DBusGMainLoop(set_as_default=True)
    bus = dbus.bus.BusConnection(os.environ["DBUS_SYSTEM_BUS_ADDRESS"])
    name = dbus.service.BusName(NAME, bus)
    manager, session = Manager(bus, "/org/freedesktop/login1"), Session(bus, AT)

    def order(fd, cond):
        line = sys.stdin.readline()
        if line.strip() == "sleep":
            manager.PrepareForSleep(True)
        return bool(line)

    GLib.io_add_watch(sys.stdin.fileno(), GLib.IO_IN | GLib.IO_HUP, order)
    print("up", flush=True)
    GLib.MainLoop().run()
    del name, session


if __name__ == "__main__":
    main()
