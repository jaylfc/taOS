# SPDX-License-Identifier: AGPL-3.0-or-later
"""When the picture is up, and in which view.

Not locked: from the screensaver start (--open). That picture takes its own input: it stays while the pointer
moves (the kept lock moves with the last input) and leaves with code 0 on a key, a click or a touch. Code 0 is
believed, and the kept lock taken back, only if input was seen just before or just after; any other end locks.
Locked: once the lock screen is drawn, and again after a quiet minute (--locked). Any input ends that one. The lock
never waits for any of this.

Before each start, and every second while it is up, a new short idle timer is armed: KWin lets it fire only when
there is no input and no Wayland idle inhibitor, which it would otherwise hide from this service.
"""
import threading
import time

from . import actions, saver, windows
from .state import log

PROBE_MS = 300          # longer than the watch timer, so that input is already being seen when it fires
MOVING_SECONDS = 1.5    # input seen this recently: a person is there (the pulse renews it every second)
BELIEF_SECONDS = 2      # an exit code 0 counts with input seen at most this long before it
AFTER_EXIT_MS = 1000    # ... or this long after it
RESTARTS = 3
RESTART_WINDOW_MINUTES = 10


class Show:
    def __init__(self, glib, engine, keeper, scale=60):
        self.glib, self.engine, self.keeper, self.scale = glib, engine, keeper, scale
        self.picture = saver.Picture(glib, self._ended)
        self.locked = self.drawn = False
        self.away = False               # the screensaver start has passed and no input since
        self.quiet_since = None         # when input was last seen to stop (None: it has not since)
        self.seen = None                # when input was last seen
        self.verdict = None             # the open picture left with code 0 and no input yet: the timer that decides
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
        """True: the open picture is up, so the kept lock is moved here and must not be taken back."""
        self.seen, self.quiet_since = time.monotonic(), None
        if self.verdict is not None:
            self._left_by_hand()
        elif self.picture.view == saver.OPEN:
            self.keeper.moved(self._after_input())
        else:
            self.away = False
            self.end()
            return False
        return True

    def quiet(self, ago):
        """No input for `ago` seconds."""
        if self.quiet_since is None and self.picture.view == saver.OPEN and self._input_within(MOVING_SECONDS):
            self.keeper.moved(self._after_input(), ago)
        self.quiet_since = time.monotonic()

    def _input_within(self, seconds):
        return self.seen is not None and time.monotonic() - self.seen <= seconds

    def _after_input(self):
        """How long after the last input the lock comes, the screensaver start having passed."""
        plan = self.engine.plan
        if plan.lock_ms is None or plan.saver_ms is None:
            return None
        return max(0, plan.lock_ms - plan.saver_ms) / 1000.0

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
        return self.engine.settings["saver_start"] > 0 and (
            self.locked or self.away or bool(self.picture.view) or self.verdict is not None)

    def _long_quiet(self):
        return self.quiet_since is not None and time.monotonic() - self.quiet_since >= self.scale

    def _allowed(self):
        e = self.engine
        return e.settings["saver_start"] > 0 and (self.locked or not e.paused) and not e.display_off and saver.program() is not None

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

    def _left_by_hand(self):
        """The person dismissed the open picture: as any input, it takes the kept lock back."""
        if self.verdict is not None:
            self.glib.source_remove(self.verdict)
            self.verdict = None
        self.away, self.quiet_since = False, None
        self.keeper.input()
        self.engine.sync_watch()

    def _lock_for_open(self):
        if self.engine.settings["require_password"] >= 0:
            self.keeper.ask()           # nobody ended it, so nobody is known to be there

    def _no_input(self):
        self.verdict = None
        if not self.locked:
            self._lock_for_open()
        return False

    def _ended(self, view, code=None):
        if view == saver.OPEN:
            if code != 0:
                self._lock_for_open()
            elif self._input_within(BELIEF_SECONDS):
                self._left_by_hand()
            else:
                self.verdict = self.glib.timeout_add(AFTER_EXIT_MS, self._no_input)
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
                if self.picture.view == saver.OPEN:
                    self.engine.idle.pulse()
                if self.probing and self.picture.view == saver.OPEN and (
                        self._input_within(MOVING_SECONDS) or self._covers_a_pending_lock()):
                    self._probe()           # somebody is moving the pointer (or the desktop must stay covered)
                elif self.probing:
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
