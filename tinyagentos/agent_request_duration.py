"""Human-readable grant durations and the approval-time expiry timestamp.

Kept beside the auth-request routes so that module can stay within its size
budget. The route module re-exports the same names.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

# Upper bound on a requested grant duration: ten years. The create route is
# unauthenticated, so the agent chooses duration_secs; anything larger is
# refused at request time (422) rather than stored and then overflowing
# datetime arithmetic when the request is approved.
MAX_GRANT_DURATION_SECS = 10 * 365 * 24 * 3600


def _human_duration(duration_secs: object) -> str:
    """Format duration_secs to a human-readable string for UI display.

    Returns:
    - "expires N days after approval" for >= 48h
    - "expires N hours after approval" for exact hours >= 1h
    - "expires N hours M minutes after approval" for >= 1h with a minute remainder (M > 0)
    - "expires N minutes after approval" for exact minutes >= 60s
    - "expires N minutes M seconds after approval" for >= 60s with a second remainder
    - "expires in under a minute" for 1 to 59 seconds
    - "no expiry" when duration_secs is None, zero, or invalid
    """
    if type(duration_secs) is int and duration_secs > 0:
        if duration_secs >= 48 * 3600:
            days = duration_secs // (24 * 3600)
            return f"expires {days} day{'s' if days != 1 else ''} after approval"
        elif duration_secs >= 3600:
            hours = duration_secs // 3600
            remainder = duration_secs % 3600
            minutes = remainder // 60
            if minutes == 0:
                return f"expires {hours} hour{'s' if hours != 1 else ''} after approval"
            return (
                f"expires {hours} hour{'s' if hours != 1 else ''} "
                f"{minutes} minute{'s' if minutes != 1 else ''} after approval"
            )
        elif duration_secs >= 60:
            minutes = duration_secs // 60
            remainder = duration_secs % 60
            if remainder == 0:
                return f"expires {minutes} minute{'s' if minutes != 1 else ''} after approval"
            return (
                f"expires {minutes} minute{'s' if minutes != 1 else ''} "
                f"{remainder} second{'s' if remainder != 1 else ''} after approval"
            )
        else:
            return "expires in under a minute"
    return "no expiry"


def _expires_at_from_duration(duration_secs: object) -> str | None:
    """Map a scope request's ``duration_secs`` to a grant expiry timestamp.

    A positive integer yields ``now + duration_secs`` as a timezone-aware ISO
    string; anything else (None, zero, negative, a bool, or a non-int) means
    the grant is unbounded and returns None.

    The create route refuses durations above ``MAX_GRANT_DURATION_SECS``, but a
    row stored before that check existed can still carry one. Such a value is
    clamped to the cap: that only shortens the agent's own requested access,
    never drops the bound, and keeps approval from overflowing into a 500."""
    if type(duration_secs) is int and duration_secs > 0:
        secs = min(duration_secs, MAX_GRANT_DURATION_SECS)
        return (datetime.now(timezone.utc) + timedelta(seconds=secs)).isoformat()
    return None
