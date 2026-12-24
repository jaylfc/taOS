"""Text for the alerts sent when a cluster machine goes offline and comes back."""
from __future__ import annotations

import math
import re
from datetime import datetime, timezone
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from tinyagentos.cluster.worker_protocol import WorkerInfo

# A backend or capability name shown in an alert: letters, digits, dot,
# dash, underscore or plus, starting with a letter or digit. Anything
# else (a URL, an address, a path, a token) is left out.
_ALERT_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._+-]{0,63}$")
_MAX_ALERT_NAMES = 5
_IPV4_RE = re.compile(r"^\d{1,3}(?:\.\d{1,3}){3}$")


def _alert_name(value) -> str | None:
    """Return a safe display name, or None when it cannot be shown."""
    if not isinstance(value, str):
        return None
    name = value.strip()
    if "://" in name or "@" in name:
        return None
    name = re.sub(r":\d{1,5}$", "", name)  # only a port: what is left of an address must not pass for a name
    if not _ALERT_NAME_RE.match(name) or _IPV4_RE.match(name):
        return None
    return name


def _alert_names(worker: WorkerInfo) -> list[str]:
    """Names of what the worker offers: its backends, else its capabilities."""
    names: list[str] = []
    backends = getattr(worker, "backends", None)
    if isinstance(backends, (list, tuple)):
        for backend in backends:
            if not isinstance(backend, dict):
                continue
            raw = backend.get("name")
            name = _alert_name(raw)
            if name is None and isinstance(raw, str) and "://" in raw:
                # The name itself is a URL: use the backend type instead.
                name = _alert_name(backend.get("type"))
            if name is not None and name not in names:
                names.append(name)
    if not names:
        caps = getattr(worker, "capabilities", None)
        if isinstance(caps, (list, tuple)):
            for cap in caps:
                name = _alert_name(cap)
                if name is not None and name not in names:
                    names.append(name)
    return names


def _known_heartbeat(value) -> float | None:
    """The heartbeat time as a float, or None when missing, zero or invalid."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    if not math.isfinite(value) or value <= 0:
        return None
    try:
        datetime.fromtimestamp(value, timezone.utc)
    except (OverflowError, OSError, ValueError):
        return None
    return float(value)


def offline_alert_text(worker: WorkerInfo) -> tuple[str, str]:
    """Title and message for the alert sent when a worker stops heartbeating."""
    title = f"{worker.name} went offline"
    lines: list[str] = []
    seen = _known_heartbeat(getattr(worker, "last_heartbeat", None))
    if seen is not None:
        lines.append(datetime.fromtimestamp(seen, timezone.utc).strftime("Last seen %H:%M UTC."))
    names = _alert_names(worker)
    if names:
        shown = ", ".join(names[:_MAX_ALERT_NAMES])
        if len(names) > _MAX_ALERT_NAMES:
            shown += f" and {len(names) - _MAX_ALERT_NAMES} more"
        lines.append(f"Not available until it is back: {shown}")
    return title, "\n".join(lines)


def offline_duration_prefix(last_heartbeat, now: float) -> str:
    """'Was offline for <N> min.' plus a newline, or '' when the time is unknown."""
    seen = _known_heartbeat(last_heartbeat)
    if seen is None or not math.isfinite(now) or now < seen:
        return ""
    return f"Was offline for {int((now - seen) // 60)} min.\n"
