"""Who may read a chat channel, and what each ``/ws/chat`` frame needs.

One read rule for HTTP, the unread fanout and the socket. A socket frame has no
middleware behind it, so every acting frame is checked here before it is
handled; editing a message stays author-only in the handler itself.
"""
from __future__ import annotations

_CHANNEL_FRAMES = frozenset({"join", "message", "typing", "mark_read", "component_action"})
_MESSAGE_FRAMES = frozenset({"reaction", "edit", "delete"})


def user_can_read_channel(channel: dict, user_id: str, is_admin: bool = False) -> bool:
    """Shared channel-read rule (taOStalk P1a): one implementation, three callers.

    ``caller_can_read_channel`` (request-based), the background unread_tick
    fanout and the chat socket all delegate here, so the membership and
    legacy-DM owner rules cannot drift between them.

    ``user_id`` may be ``None``/empty (an id-less caller): only admins and the
    legacy ``"user"`` member token pass for such callers.
    """
    if is_admin:
        return True
    members = [str(m) for m in (channel.get("members") or [])]
    if user_id is not None and str(user_id) in members:
        return True
    # An agent DM lists the literal "user" as a member; the agent's registry
    # owner is recorded on the channel (migrations/agent_dm_owner.py).
    owner = (channel.get("settings") or {}).get("owner_user_id")
    return bool(owner) and "user" in members and str(owner) == str(user_id)


async def frame_refusal(state, user_id: str, data: dict) -> dict | None:
    """The error frame to send instead of handling *data*, or None to handle it.

    The channel comes from the stored message for message frames, never from
    the client. Deleting also needs authorship or an administrator.
    """
    kind = data.get("type")
    if kind not in _CHANNEL_FRAMES and kind not in _MESSAGE_FRAMES:
        return None
    # The owner of a legacy single-password install has no user record.
    if user_id == "":
        is_admin = state.auth.is_legacy_single_password() is True
    else:
        record = state.auth.get_user_by_id(user_id)
        is_admin = bool(record and record.get("is_admin"))
    refusal = {"type": "error", "channel_id": data.get("channel_id"), "error": "forbidden"}
    message = None
    if kind in _MESSAGE_FRAMES:
        message_id = data.get("message_id")
        message = await state.chat_messages.get_message(message_id) if message_id else None
        if message is None:
            return refusal
        channel_id = message["channel_id"]
    else:
        channel_id = data.get("channel_id")
    if is_admin:
        return None
    channel = await state.chat_channels.get_channel(channel_id) if channel_id else None
    if channel is None or not user_can_read_channel(channel, user_id):
        return refusal
    if kind == "delete" and message["author_id"] != user_id:
        return refusal
    return None
