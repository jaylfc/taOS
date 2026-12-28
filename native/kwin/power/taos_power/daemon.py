# SPDX-License-Identifier: AGPL-3.0-or-later
"""`taos-power daemon`: the idle service the session supervisor runs.

Reads power.json, arms the compositor's idle timers, carries out lock, display off and sleep, and
pauses the timers while a video plays. Re-reads the file when it changes (no logout),
and re-arms when the compositor restarts. It never exits because of a missing compositor.
"""
import os
import signal
import sys

from . import actions as actions_mod
from . import kwin, locker_config, settings, state, supply
from .engine import Engine
from .inhibit import InhibitTable
from .keeper import Keeper
from .show import Show
from .wlidle import IdleClient, IdleError, Unsupported

RETRY_SECONDS = 3
RECHECK_SECONDS = 30


def scale():
    try:
        return float(os.environ.get("TAOS_POWER_SECONDS_PER_MINUTE", "60"))
    except ValueError:
        return 60.0


class NullIdle:
    """Stands in while there is no compositor connection; the timers are armed on the next connect."""
    def arm(self, timeouts):
        pass

    def watch(self, ms):
        pass

    def probe(self, ms):
        pass

    def pulse(self):
        pass

    def later(self, ms):
        pass


class Service:
    def __init__(self, GLib, Gio, dbus, bus):
        self.GLib, self.Gio = GLib, Gio
        self.loop, self.bus = GLib.MainLoop(), bus
        self.client = None
        self.watch = None
        self._reconcile_queued = False
        self.engine_state = "waiting for the compositor"
        self.locker = None
        self.actions = actions_mod.Actions(settle_seconds=min(1.0, scale() / 60.0), on_lock=lambda: self.locker.lock())
        self.table = InhibitTable(on_change=self._inhibits_changed)
        self._ticking = False
        self.keeper = Keeper(self.actions.lock, lambda: self.locker.query())
        self.locker = kwin.Locker(bus, self._lock_state)
        self.engine = Engine(NullIdle(), self.actions, self.table, supply.on_battery, scale(), keeper=self.keeper)
        self.show = self.engine.show = Show(GLib, self.engine, self.keeper, scale())
        self.door = kwin.serve_lock_screen(bus, lambda: self.locker.query(self._lock_screen_shown))
        from .dbus_service import InhibitService, PA, SS
        self.service = InhibitService(bus, self.table, self.keeper.ask)
        self.names = self.service.names()
        for name, what in self.names.items():
            if what != "ours":
                if name == SS and self.names.get(PA) == "ours":
                    actions_mod.log("%s is %s (inhibits forwarded via %s)" % (name, what, PA))
                else:
                    actions_mod.log("%s is %s: its inhibits are not seen here" % (name, what))
        if self.engine.settings_error:
            actions_mod.log(self.engine.settings_error)
        self._watch_config()
        GLib.timeout_add_seconds(RECHECK_SECONDS, self._recheck)
        self.keeper.on_change = self._kept_changed
        self.keeper.load(password=self.engine.settings["require_password"] >= 0)
        self._before_sleep()
        self.locker.query()

    # -- what KWin says
    def _lock_state(self, locked):
        self.keeper.seen(locked)
        self._guard(lambda: self.show.lock_state(locked))

    def _lock_screen_shown(self):
        self._guard(self.show.lock_screen_drawn)

    # -- the kept lock
    def _kept_changed(self):
        if self.keeper.due is not None and not self._ticking:
            self._ticking = True
            self.GLib.timeout_add(1000, self._tick)     # a plain timer: it needs no compositor
        self._guard(self.engine.sync_watch)

    def _tick(self):
        try:
            self._guard(self.keeper.tick)
        except Exception as e:      # GLib drops a timer that raises; a kept lock must keep its timer
            actions_mod.log("the lock timer failed (%s); trying again" % e)
        self._ticking = self.keeper.due is not None
        return self._ticking

    def _before_sleep(self):
        if locker_config.apply(self.engine.settings["require_password"]):
            self.locker.configure()

    # -- the compositor connection
    def connect(self):
        try:
            self.client = IdleClient()
        except Unsupported as e:
            self._engine_state("unsupported: %s" % e)
            self.GLib.timeout_add_seconds(RECHECK_SECONDS, self.connect)
            return False
        except IdleError as e:
            self._engine_state("waiting for the compositor (%s)" % e)
            self.GLib.timeout_add_seconds(RETRY_SECONDS, self.connect)
            return False
        self.engine.idle = self.client
        self.engine.armed = None
        self.engine.display_off = self.engine.dimmed = False
        self.watch = self.GLib.io_add_watch(self.client.fileno(), self.GLib.IO_IN | self.GLib.IO_HUP | self.GLib.IO_ERR, self._readable)
        self._engine_state("running")
        self._guard(lambda: self.engine.reconcile(force=True))
        kwin.watch_lock_screen(self.bus, self.GLib)
        return False

    def _readable(self, fd, cond):
        try:
            for ms, event in self.client.events():
                self.engine.on_event(ms, event)
            if cond & (self.GLib.IO_HUP | self.GLib.IO_ERR):
                raise IdleError("the compositor closed the connection")
        except IdleError as e:
            self._lost(e)
            return False
        self._publish()
        return True

    def _lost(self, why):
        actions_mod.log("lost the compositor (%s); reconnecting" % why)
        if self.watch:
            self.GLib.source_remove(self.watch)     # the old socket's watch must not outlive it (or fire on a reused fd)
            self.watch = None
        self.client.close()
        self.client = None
        self.engine.idle = NullIdle()
        self.engine.armed = None
        self._engine_state("waiting for the compositor (%s)" % why)
        self.GLib.timeout_add_seconds(RETRY_SECONDS, self.connect)

    def _guard(self, fn):
        try:
            fn()
        except IdleError as e:
            if self.client:
                self._lost(e)
        self._publish()

    # -- changes
    def _inhibits_changed(self):
        # The cookie is handed back first: KWin's lock service calls us while it waits for the answer, so
        # nothing may wait for KWin before this call returns. The timers change on the next main loop turn.
        if not self._reconcile_queued:
            self._reconcile_queued = True
            self.GLib.idle_add(self._reconcile_now)

    def _reconcile_now(self):
        self._reconcile_queued = False
        self._guard(self.engine.reconcile)
        return False

    def _watch_config(self):
        path = settings.config_path()
        os.makedirs(os.path.dirname(path), exist_ok=True)
        self._pending = None
        self.monitor = self.Gio.File.new_for_path(os.path.dirname(path)).monitor_directory(self.Gio.FileMonitorFlags.NONE, None)
        self.monitor.connect("changed", lambda m, f, o, ev: self._config_event(f.get_basename() == os.path.basename(path)))

    def _config_event(self, mine):
        if mine and self._pending is None:
            self._pending = self.GLib.timeout_add(150, self._reload)

    def _reload(self):
        self._pending = None
        self.engine.settings, self.engine.settings_error = settings.load()
        if self.engine.settings_error:
            actions_mod.log(self.engine.settings_error)
        self._guard(self.engine.reconcile)
        self._before_sleep()
        return False

    def _recheck(self):
        self._guard(self.engine.reconcile)      # mains or battery may have changed
        return True

    # -- status
    def _engine_state(self, text):
        self.engine_state = text
        self._publish()

    def _publish(self):
        try:
            state.write({"pid": os.getpid(), "start": state.start_time(os.getpid()), "rules": settings.RULES, "engine": self.engine_state, "armed_ms": [at for at, _ in self.engine.armed or []],
                     "paused": self.engine.paused, "inhibitors": self.table.holders(), "names": self.names,
                     "settings_error": self.engine.settings_error, "lock": self.keeper.status()})
        except OSError as e:
            actions_mod.log("could not write the status file: %s" % e)

    def run(self):
        for sig in (signal.SIGTERM, signal.SIGINT):
            self.GLib.unix_signal_add(self.GLib.PRIORITY_DEFAULT, sig, self.loop.quit)
        self.actions.recover()
        self.connect()
        self.loop.run()
        self.show.end()
        self.engine.wake()
        self.actions.drain()
        state.remove()


def main():
    os.environ.setdefault("GIO_USE_VFS", "local")      # the local file monitor only: no gvfs daemon is started for a folder watch
    import dbus
    import dbus.mainloop.glib
    from gi.repository import Gio, GLib
    dbus.mainloop.glib.DBusGMainLoop(set_as_default=True)
    try:
        bus = dbus.SessionBus()
    except dbus.exceptions.DBusException as e:
        print("taos-power: no session bus: %s" % e, file=sys.stderr)
        return 1
    Service(GLib, Gio, dbus, bus).run()
    return 0
