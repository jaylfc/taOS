"""HTTP route for forking a conversation (copy semantics; taOS #142).

Separate module so the fork endpoint does not grow the baselined
``tinyagentos/routes/chat.py``. Mounted in ``routes/__init__.py`` alongside the
other chat routers.

POST /api/chat/channels/{channel_id}/fork
  body: {"message_id": <fork-point message id>, "name": <optional>}
  -> {"channel_id": <new conversation id>} or 404 when the fork point is absent.
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request

from tinyagentos.auth_context import current_user

router = APIRouter()


@router.post("/api/chat/channels/{channel_id}/fork")
async def fork_channel(
    request: Request,
    channel_id: str,
    user=Depends(current_user),
):
    """Copy the conversation up to the chosen message into a new, independent
    conversation. The fork is a plain copy (Jay 2026-12-09: "fork conversation
    (copy)"); the new channel records a source link in its settings."""
    body = await request.json()
    message_id = body.get("message_id")
    if not message_id:
        raise HTTPException(status_code=400, detail="message_id is required")

    msg_store = request.app.state.chat_messages
    ch_store = request.app.state.chat_channels
    author_id = str(user.user_id)

    result = await msg_store.fork_conversation(
        source_channel_id=channel_id,
        message_id=message_id,
        author_id=author_id,
        channel_store=ch_store,
        name=body.get("name"),
    )
    if result is None:
        raise HTTPException(
            status_code=404,
            detail="Fork point message not found in this channel",
        )
    return result