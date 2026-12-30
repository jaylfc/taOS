# ruff: noqa: F811  (pytest fixtures imported from guard_support)
"""Posting over HTTP follows the same channel rule as the chat socket."""
from __future__ import annotations

import pytest

from guard_support import _clients, init_stores, w  # noqa: F401

pytestmark = pytest.mark.asyncio


async def _dm(w, person):
    app = w["app"]
    await init_stores(app, "chat_channels", "chat_messages")
    channel = await app.state.chat_channels.create_channel(
        name=f"{person}-dm", type="dm", created_by=w[person], members=[w[person], f"{person}-agent"])
    return channel["id"]


async def _post(client, channel_id, content="hello", **extra):
    return await client.post("/api/chat/messages",
                             json={"channel_id": channel_id, "content": content, **extra})


async def test_a_member_cannot_post_into_anothers_conversation(w):
    c = _clients(w)
    channel_id = await _dm(w, "bob")
    for content in ("hello", "/help"):
        r = await _post(c["alice"], channel_id, content)
        assert r.status_code == 403, f"{content}: {r.status_code} {r.text}"
    assert (await _post(c["alice"], "no-such-channel")).status_code == 403
    assert await w["app"].state.chat_messages.count_messages(channel_id) == 0


@pytest.mark.parametrize("who", ["bob", "admin", "host"])
async def test_a_member_of_the_conversation_and_the_administrator_post(w, who):
    c = _clients(w)
    # The host token states its author; a session's is taken from the session.
    extra = {"author_id": "system", "author_type": "system"} if who == "host" else {}
    r = await _post(c[who], await _dm(w, "bob"), **extra)
    assert r.status_code in (200, 201), r.text
