# SPDX-License-Identifier: AGPL-3.0-or-later
"""The decisions: which idle timers to arm now, and what an idle or resume event does.

No sockets and no D-Bus here: the idle client, the actions and the inhibit table are handed in,
so the mapping and the pause rule can be tested on their own.
"""
from . import schedule, settings


class Engine:
    def __init__(self, idle, actions, inhibits, power_state, scale=60, load=settings.load):
        self.idle, self.actions, self.inhibits = idle, actions, inhibits
        self.power_state = power_state          # callable: True while running on battery
        self.scale = scale
        self.load = load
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
        want = [] if self.paused else self.plan.stages
        if force or want != self.armed:
            self.wake()
            self.idle.arm([at for at, _ in want])
            self.armed = want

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
        if self.paused:
            return
        if event == "resumed":
            self.wake()
            return
        stage = self.plan.actions_at(timeout_ms)
        self.actions.perform(stage)
        if "dim" in stage:
            self.dimmed = True
        if "display-off" in stage:
            self.display_off = True
