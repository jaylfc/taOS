"""The invite link handed to an invited agent."""

from __future__ import annotations

from urllib.parse import urlsplit


def relay_fit_for_invites(relay_url: str) -> bool:
    """Return True when a cloud agent can be sent an invite link on *relay_url*.

    Stricter than the general credential check: plain http is refused even on
    a loopback address, because a cloud agent can never reach it, and a query
    or fragment is refused because the invite path is added to the end.
    """
    if "?" in relay_url or "#" in relay_url:
        return False
    try:
        parts = urlsplit(relay_url)
        return parts.scheme == "https" and bool(parts.hostname)
    except ValueError:
        return False


def invite_url_for(kind: str, relay_url: str, invite_id: str) -> str | None:
    # A cloud agent cannot reach this machine's own address, so it gets
    # the invite link on the checked relay address instead.
    if kind != "cloud_agent":
        return None
    return f"{relay_url.rstrip('/')}/i/{invite_id}"
