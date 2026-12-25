"""The invite link handed to an invited agent."""

from __future__ import annotations


def invite_url_for(kind: str, relay_url: str, invite_id: str) -> str | None:
    # A cloud agent cannot reach this machine's own address, so it gets
    # the invite link on the checked relay address instead.
    if kind != "cloud_agent":
        return None
    return f"{relay_url.rstrip('/')}/i/{invite_id}"
