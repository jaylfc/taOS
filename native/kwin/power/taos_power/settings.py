# SPDX-License-Identifier: AGPL-3.0-or-later
"""The power and lock settings file (~/.config/taos/power.json) and how a value is written and read.

Minutes are stored as whole numbers. display_off, sleep_ac, sleep_battery: 0 means never.
require_password: minutes after the display turns off; 0 is immediately, -1 is never.
Keys this program does not know are kept when it writes the file.
"""
import json
import os

DEFAULTS = {
    "display_off": 10,
    "require_password": 0,
    "sleep_ac": 0,
    "sleep_battery": 0,
    "keep_on_media": True,
    "dim_before_off": True,
}
KINDS = {"display_off": "minutes", "sleep_ac": "minutes", "sleep_battery": "minutes",
         "require_password": "delay", "keep_on_media": "bool", "dim_before_off": "bool"}
MAX_MINUTES = 1440
_TRUE = {"true", "on", "yes", "1"}
_FALSE = {"false", "off", "no", "0"}


def config_path():
    explicit = os.environ.get("TAOS_POWER_CONFIG")
    if explicit:
        return explicit
    base = os.environ.get("XDG_CONFIG_HOME") or os.path.join(os.path.expanduser("~"), ".config")
    return os.path.join(base, "taos", "power.json")


def _minutes(text):
    t = text.strip().lower()
    for suffix, mult in (("hours", 60), ("hour", 60), ("h", 60), ("minutes", 1), ("minute", 1), ("mins", 1), ("min", 1), ("m", 1)):
        if t.endswith(suffix) and t[:-len(suffix)].strip().isdigit():
            return int(t[:-len(suffix)]) * mult
    if t.isdigit():
        return int(t)
    raise ValueError("not a number of minutes: %r" % text)


def parse(key, text):
    """The stored value for `text` typed for `key`. Raises ValueError with a plain message."""
    if key not in KINDS:
        raise ValueError("unknown setting %r (known: %s)" % (key, ", ".join(sorted(KINDS))))
    kind = KINDS[key]
    t = str(text).strip().lower()
    if kind == "bool":
        if t in _TRUE:
            return True
        if t in _FALSE:
            return False
        raise ValueError("%s takes on or off, not %r" % (key, text))
    if kind == "minutes":
        if t in ("never", "off"):
            return 0
        n = _minutes(t)
        if n == 0:
            return 0
    else:
        if t == "never":
            return -1
        if t in ("immediately", "now"):
            return 0
        n = _minutes(t)
        if n == 0:
            return 0
    if not 1 <= n <= MAX_MINUTES:
        raise ValueError("%s must be between 1 and %d minutes (or never)" % (key, MAX_MINUTES))
    return n


def _valid(key, value):
    kind = KINDS[key]
    if kind == "bool":
        return isinstance(value, bool)
    if isinstance(value, bool) or not isinstance(value, int):
        return False
    lo = -1 if kind == "delay" else 0
    return lo <= value <= MAX_MINUTES


def read_raw(path):
    """(object, error). A missing file is ({}, None); an unreadable one is ({}, why) and is never hidden."""
    try:
        with open(path, "rb") as f:
            data = json.loads(f.read().decode("utf-8"))
    except FileNotFoundError:
        return {}, None
    except (OSError, ValueError) as e:
        return {}, "%s could not be read (%s); defaults are in use" % (path, e)
    if not isinstance(data, dict):
        return {}, "%s is not a settings object; defaults are in use" % path
    return data, None


def load(path=None):
    """(settings with every key, error text or None)."""
    path = path or config_path()
    raw, err = read_raw(path)
    out = dict(DEFAULTS)
    bad = []
    for key in DEFAULTS:
        if key in raw:
            if _valid(key, raw[key]):
                out[key] = raw[key]
            else:
                bad.append(key)
    if bad and not err:
        err = "%s has invalid values for %s; defaults are in use for those" % (path, ", ".join(bad))
    return out, err


def write_atomic(path, obj):
    """Write `obj` as JSON: temp file next to it, fsync, rename, fsync the folder; the temp file never survives an error."""
    folder = os.path.dirname(path)
    os.makedirs(folder, exist_ok=True)
    tmp = os.path.join(folder, ".%s.%d.tmp" % (os.path.basename(path), os.getpid()))
    try:
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(obj, f, indent=2, sort_keys=True)
            f.write("\n")
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
        fd = os.open(folder, os.O_RDONLY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)
    except BaseException:
        try:
            os.unlink(tmp)
        except FileNotFoundError:
            pass
        raise


def store(key, value, path=None):
    """Set one key, keeping every other key. A file that cannot be read is moved aside (power.json.bad), not overwritten."""
    path = path or config_path()
    raw, err = read_raw(path)
    if err and os.path.exists(path):
        os.replace(path, path + ".bad")
        raw = {}
    raw[key] = value
    write_atomic(path, raw)
