# SPDX-License-Identifier: AGPL-3.0-or-later
"""Battery and mains from /sys/class/power_supply (the folder can be moved for tests with TAOS_POWER_SUPPLY_ROOT)."""
import os


def root():
    return os.environ.get("TAOS_POWER_SUPPLY_ROOT", "/sys/class/power_supply")


def _read(path):
    try:
        with open(path, encoding="utf-8") as f:
            return f.read().strip()
    except OSError:
        return ""


def _devices():
    try:
        names = sorted(os.listdir(root()))
    except OSError:
        return []
    return [(n, _read(os.path.join(root(), n, "type")), os.path.join(root(), n)) for n in names]


def has_battery():
    return any(t == "Battery" and _read(os.path.join(p, "scope")) != "Device" for _, t, p in _devices())


def on_battery():
    """True when there is a battery and no mains supply is online. A desktop (no battery) is never on battery."""
    if not has_battery():
        return False
    mains = [p for _, t, p in _devices() if t in ("Mains", "USB")]
    if not mains:
        return True
    return not any(_read(os.path.join(p, "online")) == "1" for p in mains)
