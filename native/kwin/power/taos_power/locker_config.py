# SPDX-License-Identifier: AGPL-3.0-or-later
"""KWin's own screen locker locks before sleep (LockOnResume in kscreenlockerrc) unless the password is never.

Chosen over logind's PrepareForSleep in this service: KWin holds the sleep delay itself, so it also works for
sleep from a menu or a closed lid while this service is dead or being restarted. Only that one key is written.
"""
import os

from . import state


def path():
    base = os.environ.get("XDG_CONFIG_HOME") or os.path.join(os.path.expanduser("~"), ".config")
    return os.path.join(base, "kscreenlockerrc")


def _with(text, value):
    lines = text.split("\n")
    line = "LockOnResume=%s" % value
    group, after = None, None
    for i, old in enumerate(lines):
        if old.startswith("["):
            group = old.strip()
        if group == "[Daemon]" and old.strip():
            after = i
            if old.split("=", 1)[0].strip() == "LockOnResume":
                lines[i] = line
                return "\n".join(lines)
    if after is None:
        return text + ("\n" if text and not text.endswith("\n") else "") + "[Daemon]\n%s\n" % line
    lines.insert(after + 1, line)
    return "\n".join(lines)


def apply(require_password):
    """Write the key if it differs. True when the file changed (KWin must then read it again)."""
    name = os.path.realpath(path())
    try:
        with open(name, encoding="utf-8") as f:
            text = f.read()
    except FileNotFoundError:
        text = ""
    except (OSError, ValueError) as e:
        state.log("%s could not be read (%s): locking before sleep is not set" % (name, e))
        return False
    new = _with(text, "true" if require_password >= 0 else "false")
    if new == text:
        return False
    tmp = "%s.%d.tmp" % (name, os.getpid())
    try:
        os.makedirs(os.path.dirname(name), exist_ok=True)
        with open(tmp, "w", encoding="utf-8") as f:
            f.write(new)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, name)
    except OSError as e:
        state.log("%s could not be written (%s): locking before sleep is not set" % (name, e))
        if os.path.exists(tmp):
            os.unlink(tmp)
        return False
    return True
