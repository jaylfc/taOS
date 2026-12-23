"""The server of the person's own tuiui: starting it, and what that would open.

Only the standard library: this runs on the machine where the session starts.
"""
from __future__ import annotations

import json
import logging
import os
import re
import stat
import subprocess
import tomllib
from pathlib import Path

logger = logging.getLogger(__name__)

_PLAIN = re.compile(r"/[A-Za-z0-9_./@+-]*")
_MAX_CONFIG = 1024 * 1024


def tuiui_env(home: str) -> dict[str, str] | None:
    """What tuiui is asked and started with, so that both read the same settings.
    The person's systemd may name another folder for them, and what it starts gets
    that. None: it cannot be asked, or names one we do not understand."""
    env = {"HOME": home, "PATH": f"{home}/.local/bin:/usr/local/bin:/usr/bin:/bin", "LANG": "C.UTF-8", "TERM": "xterm-256color",
           "XDG_RUNTIME_DIR": os.environ.get("XDG_RUNTIME_DIR") or f"/run/user/{os.getuid()}"}
    try:
        said = subprocess.run(["/usr/bin/systemctl", "--user", "show-environment"], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                              stderr=subprocess.DEVNULL, timeout=10, env=env, check=True).stdout.decode(errors="replace")
    except (OSError, subprocess.SubprocessError):
        return None
    for line in said.split("\n"):
        name, _, value = line.partition("=")
        if name == "XDG_CONFIG_HOME":
            if not _PLAIN.fullmatch(value):
                return None
            env[name] = value
    return env


def wake_tuiui(tuiui: str, env: dict[str, str]) -> None:
    """Start tuiui's own server, which ``tuiui launch`` does not do. ``tuiui start``
    makes only one, however often it is asked. It opens more than that: ask
    ``opens_more`` first. The server stays behind in this unit of the person's
    systemd, not in ours: it holds their terminals too."""
    try:
        subprocess.run(["/usr/bin/systemd-run", "--user", "--quiet", "--collect", f"--unit=taos-tuiui-{os.urandom(4).hex()}",
                        "--property=KillMode=process", *(f"--setenv={k}={v}" for k, v in env.items()), tuiui, "start", "--json"],
                       stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=10, env=env, check=True)
    except (OSError, subprocess.SubprocessError) as exc:
        logger.error("tuiui's server could not be started: %s", type(exc).__name__)


def _apps(env: dict[str, str]) -> bool:
    """Does the person's config.toml name programs for a fresh server to open?"""
    path = Path(env.get("XDG_CONFIG_HOME") or f"{env['HOME']}/.config") / "tuiui/config.toml"
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_CLOEXEC)
    except FileNotFoundError:
        return False
    with os.fdopen(fd, "rb") as f:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise ValueError("not a file")
        raw = f.read(_MAX_CONFIG + 1)
    if len(raw) > _MAX_CONFIG:
        raise ValueError("too long")
    return tomllib.loads(raw.decode()).get("apps", []) != []


def opens_more(tuiui: str, env: dict[str, str] | None) -> bool:
    """Would starting tuiui's server open saved seats or the apps of its settings,
    perhaps sessions without checks? A careful start asks for no PIN, so it must
    not. In doubt: yes."""
    if env is None:
        return True
    try:
        got = subprocess.run([tuiui, "seat", "list", "--json"], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                             stderr=subprocess.DEVNULL, timeout=10, env=env)
        seats = json.loads(got.stdout)
        return (got.returncode != 0 or not isinstance(seats, list) or any(seat["enabled"] is not False for seat in seats)
                or _apps(env))
    except (OSError, subprocess.SubprocessError, ValueError, KeyError, TypeError, RecursionError):
        return True
