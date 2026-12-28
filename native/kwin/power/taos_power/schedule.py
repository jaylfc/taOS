# SPDX-License-Identifier: AGPL-3.0-or-later
"""Settings to idle timers: which action runs after how long without input.

Actions, in the order they run within one stage: dim, lock, display-off, sleep.
A setting of never has no stage at all (no timeout is armed for it).
The lock counts from the screensaver start or the display turning off, whichever is first, so a display that
never turns off still locks. Nothing here starts the screensaver itself.
`scale` is seconds per minute (60; tests use a smaller number).
"""
ORDER = ("dim", "lock", "display-off", "sleep")
DIM_LEAD_MIN = 0.5          # the screen dims half a minute before it turns off
DIM_MIN_DISPLAY_OFF = 2     # a one minute display timeout is too short to dim first


class Plan:
    def __init__(self, stages, lock_before_sleep, saver_ms=None):
        self.stages = stages                    # [(at_ms, [action, ...])] in time order
        self.lock_before_sleep = lock_before_sleep
        self.saver_ms = saver_ms                # when the screensaver starts (None: no screensaver)
        self.lock_ms = next((at for at, acts in stages if "lock" in acts), None)
        self.sleep_ms = next((at for at, acts in stages if "sleep" in acts), None)

    def timeouts(self):
        return [at for at, _ in self.stages]

    def actions_at(self, at_ms):
        for at, actions in self.stages:
            if at == at_ms:
                return actions
        return []

    def to_json(self):
        def secs(ms):
            return ms // 1000 if ms % 1000 == 0 else ms / 1000
        return {"stages": [{"at": secs(at), "actions": list(a)} for at, a in self.stages],
                "lock_before_sleep": self.lock_before_sleep}


def build(settings, on_battery=False, scale=60):
    ms = lambda minutes: int(round(minutes * scale * 1000))
    stages = {}

    def add(at, action):
        stages.setdefault(at, set()).add(action)

    off = settings["display_off"]
    delay = settings["require_password"]
    sleep = settings["sleep_battery" if on_battery else "sleep_ac"]
    lock_at = None
    if off > 0:
        off_at = ms(off)
        add(off_at, "display-off")
        if settings["dim_before_off"] and off >= DIM_MIN_DISPLAY_OFF:
            add(off_at - ms(DIM_LEAD_MIN), "dim")
    starts = [m for m in (settings["saver_start"], off) if m > 0]
    if starts and delay >= 0:
        lock_at = ms(min(starts)) + ms(delay)
        add(lock_at, "lock")
    lock_before_sleep = delay >= 0
    if sleep > 0:
        sleep_at = ms(sleep)
        add(sleep_at, "sleep")
        if lock_before_sleep and (lock_at is None or lock_at > sleep_at):
            add(sleep_at, "lock")
    ordered = [(at, [a for a in ORDER if a in acts]) for at, acts in sorted(stages.items())]
    saver = settings["saver_start"]
    return Plan(ordered, lock_before_sleep, ms(saver) if saver > 0 else None)
