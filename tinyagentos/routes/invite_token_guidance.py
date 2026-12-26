"""The token refresh/rotation guidance every connection bundle carries (#5016).

Kept out of ``project_invites.py`` so that module stays within its size
baseline; the bundle builders there import these helpers.
"""
from __future__ import annotations

from tinyagentos.agent_registry_store import (
    AGENT_TOKEN_REFRESH_GRACE_SECONDS,
    AGENT_TOKEN_TTL_SECONDS,
)

# The two routes that keep an invited agent's token working. They are in
# every bundle's `apis` and in both guides: they need no extra scope (the
# agent presents its own token), and an agent that only reads the bundle
# otherwise stops working the day its token expires (#5016).
TOKEN_REFRESH_PATH = "/api/agents/registry/refresh-token"
TOKEN_ROTATE_PATH = "/api/agents/registry/{canonical_id}/rotate-tokens"


def _token_apis(apis: dict) -> dict:
    apis["token_refresh"] = TOKEN_REFRESH_PATH
    apis["token_rotate"] = TOKEN_ROTATE_PATH
    return apis


def _token_lifetime_lines() -> list[str]:
    """The guide section on refresh vs rotation.

    The numbers come from the store's constants, never from text typed
    here, so the guide cannot drift from the routes it describes.
    """
    ttl_days = AGENT_TOKEN_TTL_SECONDS // 86400
    grace_days = AGENT_TOKEN_REFRESH_GRACE_SECONDS // 86400
    return [
        "## Your token: refresh and rotation",
        "",
        f"Your agent token expires {ttl_days} days after it is issued. Two routes keep "
        "this identity working; both are in your bundle's `apis` and need no extra scope:",
        "",
        f"- **Refresh** — `POST {TOKEN_REFRESH_PATH}` with your current token as the "
        f"Bearer credential. Do it well before day {ttl_days}: you get a new token for "
        "the same identity, and the one you are running with keeps working until its "
        "own expiry, so a refresh never strands you. A token that has just lapsed can "
        f"still be refreshed for {grace_days} days after it expires.",
        f"- **Rotate** — `POST {TOKEN_ROTATE_PATH}` when the token may have been seen "
        "by somebody else. Rotation supersedes the old token at once and returns a "
        "replacement on the same identity. Refreshing a token that may have leaked "
        "only extends the leak.",
        "",
    ]


def _grok_storage_lines(check_interval_secs: int) -> list[str]:
    """The Grok token-storage section, worded to agree with the guidance the
    token itself arrives with (TOKEN_STORAGE_GUIDANCE in agent_registry_store):
    a secret store if the bot has one, otherwise the 0600-file rule — never a
    flat 'never write it to a file', which contradicts that guidance."""
    return [
        "## TOKEN STORAGE AND POLLING (Grok-specific)",
        "",
        "Store the taOS agent token in TWO locations that survive a machine "
        "migration — the rule the token itself arrives with. A secret store if "
        "you have one (the Grok secure form) is one of them; a file copy must "
        "have mode 0600 inside a folder with mode 0700, outside any git "
        "checkout. Never put the token in a chat message or in your own memory.",
        f"Set a Grok routine to poll the taOS status endpoint every {check_interval_secs} seconds. "
        "Polling is for onboarding only (to retrieve your token). "
        "Ongoing messages and @mentions arrive on the A2A bus, and ready tasks are found by the timed check of `tasks/ready`.",
        "This token is readable by every bot on this Grok account. "
        "Treat it as a shared secret.",
        "",
    ]
