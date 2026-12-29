"""Shared by the AI limits tests. Every one works in a temporary home: the
``home`` fixture (conftest) points HOME there, and every child process is given it."""
from __future__ import annotations

import json
import os
import shlex
import subprocess
import sys
import time
from pathlib import Path

from tinyagentos.session_collector import limits_line

SCRIPT = Path(limits_line.__file__)


def state(home: Path) -> Path:
    return home / ".local/state/taos/ai-limits"


def share(home: Path) -> Path:
    return home / ".local/share/taos/ai-limits"


def readings(home: Path) -> list[Path]:
    return sorted(state(home).glob("*.json"))


def claude_input(session="s-1", week=(16.0, None), five=(9, None), **extra) -> dict:
    now = int(time.time())
    limits = {}
    if five is not None:
        limits["five_hour"] = {"used_percentage": five[0], "resets_at": five[1] or now + 3600}
    if week is not None:
        limits["seven_day"] = {"used_percentage": week[0], "resets_at": week[1] or now + 86400 * 3}
    return {"session_id": session, "model": {"id": "SENTINEL-MODEL"}, "cwd": "/SENTINEL/dir",
            "email": "SENTINEL@example.org", "rate_limits": limits, **extra}


def run_line(home: Path, tool="claude", data=None, script: Path = SCRIPT, **env):
    """The status line command as a real process."""
    raw = data if isinstance(data, bytes) else json.dumps(data or claude_input()).encode()
    return subprocess.run(
        [sys.executable, "-I", str(script), tool], input=raw, capture_output=True, timeout=60,
        env={"HOME": str(home), "PATH": os.environ["PATH"], **env})


def our_command(home: Path, tool: str) -> str:
    return f"python3 {shlex.quote(str(share(home) / 'limits_line.py'))} {tool}"
