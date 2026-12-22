"""The guard against unaddressed slash commands in group channels (#268)."""
from __future__ import annotations

_SLASH_GROUP_GUARD_ERROR = (
    "slash commands in group channels must address an agent: "
    "use @<agent> /<cmd> or @all /<cmd>"
)


def validate_slash_target(
    content: str, channel: dict | None, aliases: dict[str, str] | None = None
) -> str | None:
    """Return an error message if a /cmd message is unaddressed in a non-DM,
    non-A2A group channel; otherwise None.

    Otherwise a framework slash command would broadcast to every agent in
    the channel, producing N different /help outputs and (in some
    frameworks) triggering destructive side effects like /clear on
    unaddressed agents. Applies to HTTP /api/chat/messages and the
    WS "message" branch -- the safety must not be transport-dependent (#268).
    """
    if not content.lstrip().startswith("/"):
        return None
    if not channel or channel.get("type") == "dm":
        return None
    if ((channel.get("settings") or {}).get("kind")) == "a2a":
        return None
    from tinyagentos.chat.mentions import parse_mentions
    members = list(channel.get("members") or [])
    mentions = parse_mentions(content, members, aliases)
    if mentions.explicit or mentions.all:
        return None
    return _SLASH_GROUP_GUARD_ERROR
