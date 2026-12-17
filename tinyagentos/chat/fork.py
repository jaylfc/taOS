"""Conversation fork (copy semantics) for the chat message store.

taOS #142 (tsk-wk65hg): "fork conversation as a copy" creates an INDEPENDENT
new conversation that starts as a copy of the source thread up to the chosen
message. COPY semantics only (Jay 2026-12-09: "fork conversation (copy)"): no
tree visualisation, no branch labelling. The forked conversation is a plain
independent conversation; the source link is recorded in the new channel's
settings (``forked_from``).

The heavy lift lives here (not in message_store.py) to keep that baselined
file within its size budget; ``ChatMessageStore.fork_conversation`` is a thin
delegate to :func:`fork_conversation`.
"""
from __future__ import annotations

import uuid

from tinyagentos.chat.message_store import _parse


async def fork_conversation(
    store,
    source_channel_id: str,
    message_id: str,
    author_id: str,
    channel_store,
    *,
    name: str | None = None,
) -> dict | None:
    """Copy the conversation up to ``message_id`` into a new, independent
    conversation. Returns ``{"channel_id": <new>}`` on success, or ``None``
    when the fork point does not exist in the source channel.

    The fork's messages are new rows with fresh ids, so appending to the fork
    never touches the source. The new channel records a source link
    (``forked_from`` / ``fork_message_id``) in its settings.
    """
    assert store._db is not None
    # Locate the fork point and confirm it belongs to the source channel.
    async with store._db.execute(
        "SELECT * FROM chat_messages WHERE id = ?", (message_id,)
    ) as cursor:
        row = await cursor.fetchone()
        desc = cursor.description
    if row is None:
        return None
    fork_point = _parse(row, desc)
    if fork_point.get("channel_id") != source_channel_id:
        return None

    # Every message in the source channel up to and including the fork point,
    # in chronological order (deleted/ephemeral excluded, like the thread view).
    async with store._db.execute(
        """SELECT * FROM chat_messages
           WHERE channel_id = ? AND deleted_at IS NULL AND ephemeral = 0
             AND created_at <= ?
           ORDER BY created_at ASC""",
        (source_channel_id, fork_point["created_at"]),
    ) as cursor:
        rows = await cursor.fetchall()
        desc = cursor.description
    source_msgs = [_parse(r, desc) for r in rows]
    if not source_msgs:
        return None

    # Create the new, independent conversation with a source link.
    source_channel = await channel_store.get_channel(source_channel_id) or {}
    src_name = source_channel.get("name", "")
    fork_name = name or (f"{src_name} (fork)" if src_name else "Forked conversation")
    new_channel = await channel_store.create_channel(
        name=fork_name,
        type=source_channel.get("type", "group"),
        created_by=author_id,
        members=source_channel.get("members", []),
        description=source_channel.get("description", ""),
        settings={
            "forked_from": source_channel_id,
            "fork_message_id": message_id,
        },
        project_id=source_channel.get("project_id", ""),
    )
    new_channel_id = new_channel["id"]

    # Copy each message into the fork with a fresh id (independent rows).
    for msg in source_msgs:
        new_id = uuid.uuid4().hex[:12]
        await store._db.execute(
            """INSERT INTO chat_messages
               (id, channel_id, thread_id, author_id, author_type, content,
                content_type, content_blocks, embeds, components, attachments,
                reactions, state, pinned, ephemeral, metadata, created_at, expires_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, 0, ?, ?, ?)""",
            (
                new_id, new_channel_id, msg.get("thread_id"), msg["author_id"],
                msg["author_type"], msg["content"], msg.get("content_type", "text"),
                msg.get("content_blocks") or "[]",
                msg.get("embeds") or "[]",
                msg.get("components") or "[]",
                msg.get("attachments") or "[]",
                msg.get("reactions") or "{}",
                msg.get("state", "complete"),
                msg.get("metadata") or "{}",
                msg["created_at"],
                msg.get("expires_at"),
            ),
        )
    await store._db.commit()
    return {"channel_id": new_channel_id}