# SPDX-License-Identifier: AGPL-3.0-or-later
"""The decisions: which idle timers to arm now, and what an idle or resume event does.

No sockets and no D-Bus here: the idle client, the actions and the inhibit table are handed in,
so the mapping and the pause rule can be tested on their own.
"""
from . import schedule, state, settings

WATCH_MS = 250          # the timer that is never armed anew, so that input is seen whatever else happens


class Engine:
    def __init__(self, idle, actions, inhibits, power_state, scale=60, load=settings.load, keeper=None):
        self.idle, self.actions, self.inhibits = idle, actions, inhibits
        self.power_state = power_state          # callable: True while running on battery
        self.scale = scale
        self.load = load
        self.keeper = keeper                    # holds the lock time once the screensaver start has passed
        self.show = None                        # the screensaver picture (show.Show), when the service has one
        self.settings, self.settings_error = load()
        self.plan = schedule.build(self.settings, False, scale)
        self.armed = None                       # stages behind the armed timers (None: nothing armed yet)
        self.dimmed = False
        self.display_off = False
        self.sleep_moved = False                # a request was held since the last input: not the armed sleep time
        self.sleep_counts = False               # ... but one of its own, running since the last request went

    @property
    def paused(self):
        """A video is playing: every timer waits."""
        return self.settings["keep_on_media"] and self.inhibits.has_video()

    @property
    def sleep_held(self):
        """Something runs that sleep would cut off: a video, a call, music, a download."""
        return self.settings["keep_on_media"] and len(self.inhibits) > 0

    def reload(self):
        self.settings, self.settings_error = self.load()
        self.reconcile()

    def reconcile(self, force=False):
        """Arm exactly the timers the settings and the inhibits call for now."""
        self.plan = schedule.build(self.settings, self.power_state(), self.scale)
        if self.show and self.paused and not self.show.locked:
            self.show.end()                     # a video ends the show; a kept lock stays. Nobody watches behind a lock
        # Compare times and actions, so that the armed timers always match the whole plan.
        want = [] if self.paused else self._timers()
        if self.keeper:
            self.keeper.tighten(self.plan.lock_ms, self.plan.saver_ms)
        if force or want != self.armed:
            self.wake()
            self.idle.arm([at for at, _ in want])
            self.armed = want
        self._move_sleep()
        self.sync_watch()

    def _move_sleep(self):
        """Sleep comes a full sleep time after the last request went, so that the gap between two songs is not the
        end. It has a timer of its own: arming all of them again would wake the display."""
        if self.sleep_held:
            self.sleep_moved, self.sleep_counts = True, False
        elif self.sleep_moved and not self.sleep_counts and self.plan.sleep_ms is not None:
            self.sleep_counts = True
            self.idle.later(self.plan.sleep_ms)

    def _timers(self):
        stages = list(self.plan.stages)
        saver = self.plan.saver_ms
        if saver and saver not in self.plan.timeouts():
            stages = sorted(stages + [(saver, [])])
        return stages

    def sync_watch(self):
        if self.keeper:
            wanted = self.keeper.due is not None or (self.show is not None and self.show.wants_watch())
            self.idle.watch(WATCH_MS if wanted else 0)

    def wake(self):
        """Undo a dim or a display-off (an idle episode whose resume event can no longer come)."""
        self.sleep_moved, self.sleep_counts = self.sleep_held, False
        if hasattr(self.actions, "cancel_pending"):
            self.actions.cancel_pending()
        if self.display_off:
            self.actions.display_on()
            self.display_off = False
        if self.dimmed:
            self.actions.undim()
            self.dimmed = False

    def on_event(self, timeout_ms, event):
        """timeout_ms 0 is the watch timer, -1 the probe, -2 the pulse, -3 the moved sleep.
        KWin sends `resumed` for input, and for a program that claims activity."""
        if event == "resumed":
            # With the open picture up, input does not take the kept lock back: the show moves it.
            if not (self.show and self.show.input()) and self.keeper:
                self.keeper.input()
            self.sync_watch()
        if timeout_ms <= 0:
            if event == "idled" and self.show and timeout_ms == 0:
                self.show.quiet(WATCH_MS / 1000.0)
            elif event == "idled" and self.show and timeout_ms == -1:
                self.show.probe_fired()
            elif event == "idled" and timeout_ms == -3 and self.sleep_counts and not self.sleep_held:
                self.sleep_moved = self.sleep_counts = False
                self._run(["sleep"])
            return
        if self.paused:
            return
        if event == "resumed":
            self.wake()
            return
        stage = self.plan.actions_at(timeout_ms)
        if self.sleep_held or self.sleep_moved:
            stage = [a for a in stage if a != "sleep"]
        self._run(stage)
        if "lock" in stage and self.keeper:
            self.keeper.requested()
        if self.keeper and timeout_ms == self.plan.saver_ms:
            self.keeper.passed(self.plan.saver_ms, self.plan.lock_ms)
            self.sync_watch()
        if self.show and timeout_ms == self.plan.saver_ms:
            self.show.saver_passed()
            self.sync_watch()
        if "dim" in stage:
            self.dimmed = True
        if "display-off" in stage:
            self.display_off = True

    def _run(self, stage):
        # The picture goes before the display or the machine does. Where the same stage locks, it stays until the
        # lock is seen instead (ending it first would show the desktop), and lock_state() ends it then.
        if self.show and "lock" not in stage and ("display-off" in stage or "sleep" in stage):
            try:
                self.show.end()
            except Exception as e:              # the stage must run whatever the picture does
                state.log("the picture could not be ended (%s)" % e)
        self.actions.perform(stage)
