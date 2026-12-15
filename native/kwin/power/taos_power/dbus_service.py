# SPDX-License-Identifier: AGPL-3.0-or-later
"""The session-bus faces of the inhibit table.

  org.freedesktop.ScreenSaver          Chromium, Firefox and most players (Inhibit / UnInhibit)
  org.freedesktop.PowerManagement      older players (Inhibit / UnInhibit / HasInhibit)
  org.kde.Solid.PowerManagement.PolicyAgent   where KDE's kscreenlocker forwards a ScreenSaver inhibit (AddInhibition / ReleaseInhibition)

Each name is requested WITHOUT replacing an owner: KWin's own lock service may already hold
org.freedesktop.ScreenSaver, and taking it would break the lock checks that read it. Which names
this service really got is reported by names().
"""
import subprocess

import dbus
import dbus.service

from .inhibit import InhibitError

SS = "org.freedesktop.ScreenSaver"
PM = "org.freedesktop.PowerManagement"
PA = "org.kde.Solid.PowerManagement.PolicyAgent"
NAME_FLAG_DO_NOT_QUEUE = 4
PRIMARY_OWNER, ALREADY_OWNER = 1, 4


def _fail(e):
    return dbus.exceptions.DBusException(str(e), name="org.freedesktop.DBus.Error.InvalidArgs")


class _Face(dbus.service.Object):
    def __init__(self, bus, path, table):
        super().__init__(bus, path)
        self.table = table

    def _inhibit(self, sender, app, reason):
        return dbus.UInt32(self.table.add(sender, app, reason))

    def _uninhibit(self, sender, cookie):
        try:
            self.table.remove(int(cookie), sender)
        except InhibitError as e:
            raise _fail(e)


def make_screensaver(session_locked, lock_now):
    class ScreenSaver(_Face):
        @dbus.service.method(SS, in_signature="ss", out_signature="u", sender_keyword="sender")
        def Inhibit(self, application, reason, sender=None):
            return self._inhibit(sender, application, reason)

        @dbus.service.method(SS, in_signature="u", out_signature="", sender_keyword="sender")
        def UnInhibit(self, cookie, sender=None):
            self._uninhibit(sender, cookie)

        @dbus.service.method(SS, in_signature="", out_signature="b")
        def GetActive(self):
            return bool(session_locked())

        @dbus.service.method(SS, in_signature="", out_signature="")
        def Lock(self):
            lock_now()
    return ScreenSaver


def make_power_management():
    class PowerManagement(_Face):
        @dbus.service.method(PM + ".Inhibit", in_signature="ss", out_signature="u", sender_keyword="sender")
        def Inhibit(self, application, reason, sender=None):
            return self._inhibit(sender, application, reason)

        @dbus.service.method(PM + ".Inhibit", in_signature="u", out_signature="", sender_keyword="sender")
        def UnInhibit(self, cookie, sender=None):
            self._uninhibit(sender, cookie)

        @dbus.service.method(PM + ".Inhibit", in_signature="", out_signature="b")
        def HasInhibit(self):
            return len(self.table) > 0
    return PowerManagement


def make_policy_agent():
    class PolicyAgent(_Face):
        @dbus.service.method(PA, in_signature="uss", out_signature="u", sender_keyword="sender")
        def AddInhibition(self, types, application, reason, sender=None):
            return self._inhibit(sender, application, reason)

        @dbus.service.method(PA, in_signature="u", out_signature="", sender_keyword="sender")
        def ReleaseInhibition(self, cookie, sender=None):
            self._uninhibit(sender, cookie)
    return PolicyAgent


def session_locked():
    """True when logind says this session is locked (the same answer kscreenlocker gives)."""
    try:
        out = subprocess.run(["loginctl", "show-session", "self", "-p", "LockedHint", "--value"],
                             capture_output=True, text=True, timeout=5).stdout
    except (OSError, subprocess.SubprocessError):
        return False
    return out.strip() == "yes"


class InhibitService:
    """Exports the faces on `bus`, requests the names, drops the cookies of clients that leave."""

    def __init__(self, bus, table, lock_now):
        self.bus, self.table = bus, table
        self._objects = []
        for path in ("/org/freedesktop/ScreenSaver", "/ScreenSaver"):
            self._objects.append(make_screensaver(session_locked, lock_now)(bus, path, table))
        self._objects.append(make_power_management()(bus, "/org/freedesktop/PowerManagement/Inhibit", table))
        self._objects.append(make_policy_agent()(bus, "/org/kde/Solid/PowerManagement/PolicyAgent", table))
        self._names = {}
        for name in (SS, PM, PM + ".Inhibit", PA):
            try:
                rc = bus.request_name(name, NAME_FLAG_DO_NOT_QUEUE)
            except dbus.exceptions.DBusException as e:
                self._names[name] = "error: %s" % e.get_dbus_message()
                continue
            self._names[name] = "ours" if rc in (PRIMARY_OWNER, ALREADY_OWNER) else "owned by another service"
        bus.add_signal_receiver(self._owner_changed, "NameOwnerChanged", "org.freedesktop.DBus", "org.freedesktop.DBus")

    def names(self):
        return dict(self._names)

    def _owner_changed(self, name, old, new):
        if old and not new and name.startswith(":"):
            self.table.drop_owner(name)
