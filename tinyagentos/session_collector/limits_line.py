#!/usr/bin/env python3
"""The status line command that notes how much of an AI plan is used.

``limits_line.py claude|antigravity``, with the tool's JSON on stdin. It keeps
the tool, its usage windows and the time in a small file, and nothing else.
It prints nothing of its own. A status line the person had before is run with
the same input, and its output and exit code are passed on. Every fault of ours
is silent: a tool may switch off a status line that keeps failing.

Standard library only and no network: it runs on whatever Python there is.
"""
import hashlib
import json
import math
import os
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timezone

LIMIT = 256 * 1024
_NESTED = "TAOS_LIMITS_LINE"  # set for their line: one that calls us gets nothing
_AGY = {"gemini-5h": ("gemini", "5h"), "gemini-weekly": ("gemini", "week"),
        "3p-5h": ("other", "5h"), "3p-weekly": ("other", "week")}


def _number(v):
    return v if type(v) in (int, float) and math.isfinite(v) else None


def _claude(data):
    limits = data.get("rate_limits")
    for name, kind in (("five_hour", "5h"), ("seven_day", "week")):
        one = limits.get(name) if isinstance(limits, dict) else None
        if isinstance(one, dict):
            yield "main", kind, _number(one.get("used_percentage")), _number(one.get("resets_at"))


def _antigravity(data):
    quota = data.get("quota")
    for name, (bucket, kind) in _AGY.items():
        one = quota.get(name) if isinstance(quota, dict) else None
        if not isinstance(one, dict) or one.get("disabled") is True:
            continue
        left, reset = _number(one.get("remaining_fraction")), one.get("reset_time")
        if left is None or not isinstance(reset, str):
            continue
        try:
            when = datetime.fromisoformat(reset.replace("Z", "+00:00"))
        except ValueError:
            continue
        if when.tzinfo is None:
            when = when.replace(tzinfo=timezone.utc)
        yield bucket, kind, (1 - left) * 100, int(when.timestamp())


def _record(tool, raw):
    if len(raw) > LIMIT:
        return
    data = json.loads(raw)
    read = {"claude": _claude, "antigravity": _antigravity}[tool]
    windows = [
        {"bucket": bucket, "kind": kind, "used": min(max(used, 0), 100), "resets_at": reset}
        for bucket, kind, used, reset in read(data) if used is not None and reset is not None]
    if not windows:
        return
    session = str(data.get("session_id") or data.get("conversation_id") or "")
    name = f"{tool}-{hashlib.sha256(session.encode('utf-8', 'replace')).hexdigest()[:16]}.json"
    folder = os.path.join(os.path.expanduser("~"), ".local", "state", "taos", "ai-limits")
    os.makedirs(folder, mode=0o700, exist_ok=True)
    os.chmod(folder, 0o700)
    fd, temporary = tempfile.mkstemp(prefix=".tmp-limits-", dir=folder)  # mode 600
    try:
        with os.fdopen(fd, "w") as out:
            json.dump({"tool": tool, "time": int(time.time()), "windows": windows}, out)
            out.flush()
            os.fsync(out.fileno())
        os.replace(temporary, os.path.join(folder, name))  # atomic-io-exempt: runs without taOS, synced above
    except BaseException:
        os.unlink(temporary)
        raise


def _their_command(tool):
    """The command of the status line that was there before ours, or None."""
    here = os.path.dirname(os.path.abspath(__file__))
    with open(os.path.join(here, f"before-{tool}.json"), encoding="utf-8") as saved:
        line = json.load(saved)["statusLine"]
    command = line.get("command")
    if not isinstance(command, str) or not command.strip() or line.get("enabled") is False \
            or os.path.abspath(__file__) in command:
        return None
    return command


def _pass_on(command, first):
    """Run theirs with all of the input. Its exit code."""
    child = subprocess.Popen(
        command, shell=True, stdin=subprocess.PIPE, env={**os.environ, _NESTED: "1"})
    try:
        chunk = first
        while chunk:
            child.stdin.write(chunk)
            chunk = sys.stdin.buffer.read(65536)
        child.stdin.close()
    except OSError:  # it does not read its input
        try:
            child.stdin.close()
        except OSError:
            pass
    code = child.wait()
    return code if code >= 0 else 128 - code


def main(argv):
    try:
        tool = argv[0]
        raw = sys.stdin.buffer.read(LIMIT + 1)
    except BaseException:
        return 0
    try:
        _record(tool, raw)
    except BaseException:  # ours must never show or stop theirs
        pass
    try:
        command = None if os.environ.get(_NESTED) or tool not in ("claude", "antigravity") \
            else _their_command(tool)
        return 0 if command is None else _pass_on(command, raw)
    except BaseException:
        return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
