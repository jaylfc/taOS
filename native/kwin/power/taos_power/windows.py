# SPDX-License-Identifier: AGPL-3.0-or-later
"""Is a window full screen? Asked of `taos-window list --json`, found under the installed prefix like the picture."""
import json
import os
import subprocess

from .state import log


def tool():
    here = os.path.dirname(os.path.realpath(__file__))
    for folder, name in (("session-bin", "taos-window"), ("bin", "taos-kwin-bridge"), ("bridge", "taos-kwin-bridge")):
        path = os.path.normpath(os.path.join(here, "..", "..", folder, name))
        if os.path.isfile(path) and os.access(path, os.X_OK):
            return path
    return None


def full_screen():
    """True when a window is full screen and not minimised, and also when that cannot be told: a film is not
    covered on a guess. (The lock does not depend on this.)"""
    path = tool()
    if path is None:
        return True
    try:
        out = subprocess.run([path, "list", "--json"], capture_output=True, text=True, timeout=5, check=True).stdout
        return any(w.get("fullscreen") and not w.get("minimised") for w in json.loads(out))
    except (OSError, subprocess.SubprocessError, ValueError, TypeError, AttributeError) as e:
        log("the window list could not be read (%s): no screensaver this time" % e)
        return True
