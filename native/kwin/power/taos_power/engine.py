# SPDX-License-Identifier: AGPL-3.0-or-later
"""The decisions: which idle timers to arm now, and what an idle or resume event does.

No sockets and no D-Bus here: the idle client, the actions and the inhibit table are handed in,
so the mapping and the pause rule can be tested on their own.
"""
from . import schedule, settings

WATCH_MS = 250          # the timer that is never armed anew, so that input is seen whatever else happens


class Engine:
    def __init__(self, idle, actions, inhibits, power_state, scale=60, load=settings.load, keeper=None):
        self.idle, self.actions, self.inhibits = idle, actions, inhibits
        self.power_state = power_state          # callable: True while running on battery
        self.scale = scale
        self.load = load
        self.keeper = keeper                    # holds the lock time once the screensaver start has passed
        self.settings, self.settings_error = load()
        self.plan = schedule.build(self.settings, False, scale)
        self.armed = None                       # stages behind the armed timers (None: nothing armed yet)
        self.dimmed = False
        self.display_off = False

    @property
    def paused(self):
        return self.settings["keep_on_media"] and len(self.inhibits) > 0

    def reload(self):
        self.settings, self.settings_error = self.load()
        self.reconcile()

    def reconcile(self, force=False):
        """Arm exactly the timers the settings and the inhibits call for now."""
        self.plan = schedule.build(self.settings, self.power_state(), self.scale)
        # Compare times and actions, so that the armed timers always match the whole plan.
        want = [] if self.paused else self._timers()
        if self.keeper:
            self.keeper.tighten(self.plan.lock_ms)
        if force or want != self.armed:
            self.wake()
            self.idle.arm([at for at, _ in want])
            self.armed = want
        self.sync_watch()

    def _timers(self):
        stages = list(self.plan.stages)
        saver = self.plan.saver_ms
        if saver and saver not in self.plan.timeouts():
            stages = sorted(stages + [(saver, [])])
        return stages

    def sync_watch(self):
        if self.keeper:
            self.idle.watch(WATCH_MS if self.keeper.due is not None else 0)

    def wake(self):
        """Undo a dim or a display-off (an idle episode whose resume event can no longer come)."""
        if hasattr(self.actions, "cancel_pending"):
            self.actions.cancel_pending()
        if self.display_off:
            self.actions.display_on()
            self.display_off = False
        if self.dimmed:
            self.actions.undim()
            self.dimmed = False

    def on_event(self, timeout_ms, event):
        """timeout_ms 0 is the watch timer. KWin sends `resumed` for input, and for a program that claims activity."""
        if event == "resumed" and self.keeper:
            self.keeper.input()
            self.sync_watch()
        if not timeout_ms or self.paused:
            return
        if event == "resumed":
            self.wake()
            return
        stage = self.plan.actions_at(timeout_ms)
        self.actions.perform(stage)
        if "lock" in stage and self.keeper:
            self.keeper.requested()
        if self.keeper and timeout_ms == self.plan.saver_ms:
            self.keeper.passed(self.plan.saver_ms, self.plan.lock_ms)
            self.sync_watch()
        if "dim" in stage:
            self.dimmed = True
        if "display-off" in stage:
            self.display_off = True
