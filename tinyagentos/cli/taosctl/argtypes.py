"""Shared argparse `type=` validators for taosctl command groups.

Pagination arguments (`--limit`, `--offset`) are uniform across the command
groups: a limit must be a positive count and an offset a non-negative index.
Validating at parse time rejects 0/negative input in the CLI instead of
forwarding a guaranteed-invalid value to the server.
"""
from __future__ import annotations

import argparse
import json
import math
import time


def positive_int(value: str) -> int:
    """An integer > 0 (e.g. a result limit). Rejects 0 and negatives."""
    iv = int(value)
    if iv <= 0:
        raise argparse.ArgumentTypeError("must be a positive integer")
    return iv


def nonneg_int(value: str) -> int:
    """An integer >= 0 (e.g. a pagination offset). Rejects negatives."""
    iv = int(value)
    if iv < 0:
        raise argparse.ArgumentTypeError("must be a non-negative integer")
    return iv


def when(value: str) -> float:
    """A time as Unix seconds, or how long ago: ``30m``, ``12h``, ``7d``."""
    units = {"m": 60, "h": 3600, "d": 86400}
    try:
        seconds = float(value[:-1]) * units[value[-1]] if value[-1:] in units else None
        at = float(value) if seconds is None else time.time() - seconds
    except ValueError:
        at = math.nan
    if not math.isfinite(at):
        raise argparse.ArgumentTypeError("must be Unix seconds or an age such as 30m, 12h or 7d")
    return at


def json_array(value: str) -> list:
    """A JSON array argument (e.g. a decision's options list). Rejects malformed
    JSON and non-array JSON at parse time so the handler receives a guaranteed
    list and the user gets a clean ``error:`` line instead of a traceback."""
    try:
        parsed = json.loads(value)
    except json.JSONDecodeError as exc:
        raise argparse.ArgumentTypeError(f"not valid JSON: {exc}")
    if not isinstance(parsed, list):
        raise argparse.ArgumentTypeError("expected a JSON array")
    return parsed
