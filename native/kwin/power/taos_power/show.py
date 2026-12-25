# SPDX-License-Identifier: AGPL-3.0-or-later
"""When the picture is up, and in which view.

Not locked: from the screensaver start (--open). Locked: once the lock screen is drawn, and again after a quiet
minute (--locked). Any input ends it. The lock never waits for any of this.

Before each start, and every second while it is up, a new short idle timer is armed: KWin lets it fire only when
there is no input and no Wayland idle inhibitor, which it would otherwise hide from this service.
"""
import threading
import time

from . import actions, saver, windows
from .state import log

PROBE_MS = 300          # longer than the watch timer, so that input is already being seen when it fires
RESTARTS = 3
RESTART_WINDOW_MINUTES = 10


class Show:
    def __init__(self, glib, engine, keeper, scale=60):
        self.glib, self.engine, self.keeper, self.scale = glib, engine, keeper, scale
        self.picture = saver.Picture(glib, self._failed)
        self.locked = self.drawn = False
        self.away = False               # the screensaver start has passed and no input since
        self.quiet_since = None         # when input was last seen to stop
        self.pending = False            # a start waits for its probe timer
        self.probing = False            # a probe timer has not fired yet
        self.failures = []
        self.gave_up = False            # it failed too often: the lock screen is left alone until the unlock
        self.serial = 0                 # changes whenever a start that is under way must not happen
        self.ticking = False

    # -- what happens
    def saver_passed(self):
        self.away = True
        self._want()

    def input(self):
        self.away, self.quiet_since = False, None
        self.end()

    def quiet(self):
        self.quiet_since = time.monotonic()

    def lock_state(self, locked):
        if locked == self.locked:
            return
        self.locked = locked
        self.drawn, self.failures, self.gave_up = False, [], False
        self.end()                      # seen locked: the open one goes. Unlocked: the locked one goes
        self.engine.sync_watch()
        if locked:
            self._tick_soon()

    def lock_screen_drawn(self):
        """A lock screen window appeared (also on a new monitor, or after its program restarted)."""
        if not self.locked:
            return
        self.drawn = True
        running = self.picture.view == saver.LOCKED
        if running:
            self.end()
        if running or self.away or self._long_quiet():
            self._want()

    def end(self):
        self.serial += 1
        self.pending = self.probing = False
        self.picture.end()

    def probe_fired(self):
        self.probing = False
        if self.pending:
            self.pending = False
            self._start()

    # -- deciding
    def wants_watch(self):
        return self.engine.settings["saver_start"] > 0 and (self.locked or self.away or bool(self.picture.view))

    def _long_quiet(self):
        return self.quiet_since is not None and time.monotonic() - self.quiet_since >= self.scale

    def _allowed(self):
        e = self.engine
        return e.settings["saver_start"] > 0 and not e.paused and not e.display_off and saver.program() is not None

    def _want(self):
        if self.picture.view or not self._allowed() or (self.locked and self.gave_up):
            return
        self.pending = True
        self._probe()
        self._tick_soon()

    def _probe(self):
        self.probing = True
        self.engine.idle.probe(PROBE_MS)

    def _covers_a_pending_lock(self):
        """The open picture while the lock is asked for and not yet seen: taking it away would show the desktop."""
        return self.picture.view == saver.OPEN and self.keeper.asked and not self.engine.paused

    def _failures(self):
        since = time.monotonic() - RESTART_WINDOW_MINUTES * self.scale
        return [t for t in self.failures if t > since]

    def _may_start(self, view):
        if not self._allowed() or self.picture.view:
            return False
        if view == saver.LOCKED:
            return self.locked and self.drawn and not self.gave_up
        return not self.locked and not self.keeper.asked

    def _start(self):
        view = saver.LOCKED if self.locked else saver.OPEN
        if not self._may_start(view):
            return
        serial = self.serial

        def check():                    # on its own thread: these tools may be slow, the lock must not wait
            held = actions.display_held()
            full = view == saver.OPEN and windows.full_screen()
            self.glib.idle_add(go, held or full)

        def go(blocked):
            if blocked and self.quiet_since is not None:
                self.quiet_since = time.monotonic()         # ask again after another quiet minute, not every second
            if not blocked and serial == self.serial and self._may_start(view) and self.picture.start(view):
                log("picture started (--%s)" % view)
                self.engine.sync_watch()
                self._tick_soon()
            return False

        threading.Thread(target=check, daemon=True).start()

    def _failed(self, view):
        if view == saver.OPEN:
            if self.engine.settings["require_password"] >= 0:
                self.keeper.ask()           # nobody ended it, so nobody is known to be there
        else:
            self.failures = self._failures() + [time.monotonic()]
            if len(self.failures) > RESTARTS:
                self.gave_up = True
                log("the picture failed %d times: the lock screen is left alone until it is unlocked" % len(self.failures))
            self._want()

    # -- once a second while anything is under way
    def _tick_soon(self):
        if not self.ticking:
            self.ticking = True
            self.glib.timeout_add(1000, self.tick)

    def tick(self):
        try:
            if self.picture.view:
                self.picture.check()
            if self.picture.view:
                if self.probing:
                    log("input, or a program keeps the screen awake: the picture ends")
                    self.away = False
                    self.end()
                elif not self._allowed() and not self._covers_a_pending_lock():
                    self.end()
                else:
                    self._probe()
            elif self.locked and self.drawn and self._long_quiet():
                self._want()
        except Exception as e:          # GLib drops a timer that raises
            log("the screensaver timer failed (%s)" % e)
        self.ticking = bool(self.picture.view or self.pending or self.locked)
        return self.ticking
