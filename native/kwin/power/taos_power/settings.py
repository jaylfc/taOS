# SPDX-License-Identifier: AGPL-3.0-or-later
"""The power and lock settings file (~/.config/taos/power.json) and how a value is written and read.

Minutes are stored as whole numbers. display_off, sleep_ac, sleep_battery: 0 means never.
saver_start: minutes without input before the screensaver starts; 0 is no screensaver.
require_password: minutes after the screensaver starts or the display turns off, whichever is first;
0 is immediately, -1 is never.
beam_*: which orbs with beams the screensaver draws. beam_cpu is one (one orb), cores (one for each core) or off.
Keys this program does not know are kept when it writes the file.

A key that is in the file was set by the person (nothing writes a default into it). While a screensaver is on,
SAVER_DEFAULTS stand in for the keys that are not there; they are never written, so turning it off again brings
the earlier plan back.
"""
import contextlib
import fcntl
import json
import os
import time

DEFAULTS = {
    "display_off": 10,
    "require_password": 0,
    "sleep_ac": 0,
    "sleep_battery": 0,
    "saver_start": 0,
    "keep_on_media": True,
    "dim_before_off": True,
    "oled": True,
    "beam_cpu": "one",
    "beam_gpu": True,
    "beam_ram": True,
    "beam_disk": True,
    "beam_net": False,
    "beam_core": True,
}
SAVER_DEFAULTS = {"require_password": 5, "display_off": 0}
SAVER_FALLBACK = 10     # a saver_start that cannot be understood counts as this, so the PC still locks
KINDS = {"saver_start": "minutes", "display_off": "minutes", "sleep_ac": "minutes", "sleep_battery": "minutes",
         "require_password": "delay", "keep_on_media": "bool", "dim_before_off": "bool", "oled": "bool",
         "beam_cpu": "choice", "beam_gpu": "bool", "beam_ram": "bool", "beam_disk": "bool", "beam_net": "bool",
         "beam_core": "bool"}
CHOICES = {"beam_cpu": ("one", "cores", "off")}
MAX_MINUTES = 1440
LOCK_WAIT_SECONDS = 5
RULES = 3       # published by the service in its runtime file: 3 and up keeps the lock time, with these defaults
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
    if kind == "choice":
        if t in CHOICES[key]:
            return t
        raise ValueError("%s takes %s, not %r" % (key, ", ".join(CHOICES[key]), text))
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
    if kind == "choice":
        return isinstance(value, str) and value in CHOICES[key]
    if isinstance(value, bool) or not isinstance(value, int):
        return False
    lo = -1 if kind == "delay" else 0
    return lo <= value <= MAX_MINUTES


def _whole(key, value):
    """A hand written 10.0 is 10, for saver_start only: the Settings page reads it so."""
    if key == "saver_start" and isinstance(value, float) and value.is_integer():
        return int(value)
    return value


def read_raw(path):
    """(object, error). A missing file is ({}, None); an unreadable one is ({}, why) and is never hidden."""
    try:
        with open(path, "rb") as f:
            data = json.loads(f.read().decode("utf-8"))
    except FileNotFoundError:
        return {}, None
    except (OSError, ValueError, RecursionError) as e:      # absurdly deep nesting must not stop the service
        return {}, "%s could not be read (%s); defaults are in use" % (path, e)
    if not isinstance(data, dict):
        return {}, "%s is not a settings object; defaults are in use" % path
    return data, None


def load(path=None, saver=True):
    """(settings with every key, error text or None). saver=False reads the file as a service from before the
    screensaver rule does: saver_start unknown, so no screensaver and none of its defaults."""
    path = path or config_path()
    raw, err = read_raw(path)
    if not saver:
        raw.pop("saver_start", None)
    out = dict(DEFAULTS)
    bad = []
    for key in DEFAULTS:
        if key in raw:
            if _valid(key, _whole(key, raw[key])):
                out[key] = _whole(key, raw[key])
            else:
                bad.append(key)
    if "saver_start" in bad:            # somebody wanted a screensaver: no delay or display time is assumed for it
        out["saver_start"] = SAVER_FALLBACK
    elif out["saver_start"] > 0:
        out.update((key, value) for key, value in SAVER_DEFAULTS.items() if key not in raw)
    if bad and not err:
        err = "%s has invalid values for %s; defaults are in use for those" % (path, ", ".join(bad))
        if "saver_start" in bad:
            err += " (saver_start counts as %d minutes, so the screen still locks)" % SAVER_FALLBACK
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


@contextlib.contextmanager
def locked(path):
    """Held around read, change and write, by `store` and by the Settings page (filesettings.cpp). An flock on
    <path>.lock, not on the file itself, which a rename replaces. The holder removes the lock file before letting
    go, so whoever waited on a removed one starts again. Raises OSError after LOCK_WAIT_SECONDS."""
    name = path + ".lock"
    os.makedirs(os.path.dirname(path), exist_ok=True)
    end = time.monotonic() + LOCK_WAIT_SECONDS
    while True:
        fd = os.open(name, os.O_RDWR | os.O_CREAT | os.O_CLOEXEC, 0o600)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            if os.stat(name).st_ino == os.fstat(fd).st_ino:
                break
        except (BlockingIOError, FileNotFoundError):
            pass
        os.close(fd)
        if time.monotonic() > end:
            raise TimeoutError("another program is changing the settings (%s)" % name)
        time.sleep(0.01)
    try:
        yield
    finally:
        try:
            os.unlink(name)
        finally:
            os.close(fd)


def store(key, value, path=None):
    """Set one key, keeping every other key. A file that cannot be read is moved aside (power.json.bad), not
    overwritten, and the password is then asked at once: the person's delay is not known any more."""
    path = path or config_path()
    with locked(path):
        raw, err = read_raw(path)
        aside = bool(err) and os.path.exists(path)
        if aside:
            os.replace(path, path + ".bad")
            raw = {"require_password": DEFAULTS["require_password"]}
        raw[key] = value
        try:
            write_atomic(path, raw)
        except BaseException:
            if aside:       # no file at all would read as "nothing chosen": later, with a screensaver on
                os.replace(path + ".bad", path)
            raise
