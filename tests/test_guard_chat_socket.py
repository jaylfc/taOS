# ruff: noqa: F811  (pytest fixtures imported from guard_support)
"""/ws/chat applies the channel read rule to every frame."""
from __future__ import annotations

import asyncio
import json

import pytest
import pytest_asyncio

from guard_support import _clients, init_stores, w  # noqa: F401

pytestmark = pytest.mark.asyncio


class Socket:
    """A websocket through the whole app, on the test's own loop."""

    def __init__(self, app, user_id):
        token = app.state.auth.create_session(user_id=user_id, long_lived=True)
        self.i, self.o = asyncio.Queue(), asyncio.Queue()
        # A session is bound to the User-Agent it was made with (""), so send that.
        headers = [(b"host", b"test"), (b"user-agent", b""),
                   (b"cookie", f"taos_session={token}".encode())]
        scope = {"type": "websocket", "asgi": {"version": "3.0"}, "scheme": "ws", "path": "/ws/chat",
                 "raw_path": b"/ws/chat", "query_string": b"", "headers": headers,
                 "client": ("192.0.2.9", 1), "server": ("test", 80), "subprotocols": []}
        self.i.put_nowait({"type": "websocket.connect"})
        self.task = asyncio.create_task(app(scope, self.i.get, self.o.put))

    async def open(self):
        assert (await asyncio.wait_for(self.o.get(), 10))["type"] == "websocket.accept"
        return self

    async def send(self, **frame):
        await self.i.put({"type": "websocket.receive", "text": json.dumps(frame)})

    async def until_marker(self, channel_id, user_id):
        """Frames received before this user's typing frame on *channel_id*."""
        got = []
        while True:
            frame = json.loads((await asyncio.wait_for(self.o.get(), 10))["text"])
            if (frame.get("type"), frame.get("channel_id"), frame.get("user_id")) == ("typing", channel_id, user_id):
                return got
            got.append(frame)

    async def close(self):
        await self.i.put({"type": "websocket.disconnect", "code": 1000})
        await asyncio.wait_for(self.task, 10)


@pytest_asyncio.fixture
async def room(w):
    app = w["app"]
    await init_stores(app, "chat_channels", "chat_messages")
    make = app.state.chat_channels.create_channel
    private = await make(name="bob dm", type="dm", created_by=w["bob"], members=[w["bob"], "bob-agent"])
    own = await make(name="alice dm", type="dm", created_by=w["alice"], members=[w["alice"], "alice-agent"])
    shared = await make(name="both", type="group", created_by=w["bob"], members=[w["bob"], w["alice"]])
    send = app.state.chat_messages.send_message
    old = await send(channel_id=private["id"], author_id=w["bob"], author_type="user", content="old")
    theirs = await send(channel_id=shared["id"], author_id=w["bob"], author_type="user", content="bobs")
    mine = await send(channel_id=shared["id"], author_id=w["alice"], author_type="user", content="mine")
    return {**w, "private": private["id"], "own": own["id"], "shared": shared["id"],
            "old": old, "theirs": theirs, "mine": mine}


async def _message(room, key):
    return await room["app"].state.chat_messages.get_message(room[key]["id"])


async def _alice(room):
    ws = await Socket(room["app"], room["alice"]).open()
    await ws.send(type="join", channel_id=room["own"])
    return ws


async def _flush(ws, room):
    """Everything sent so far has been handled; returns what came back."""
    await ws.send(type="typing", channel_id=room["own"])
    return await ws.until_marker(room["own"], room["alice"])


async def test_an_outsider_neither_hears_nor_touches_a_private_channel(room):
    app, private = room["app"], room["private"]
    alice = await _alice(room)
    bob = await Socket(app, room["bob"]).open()
    await bob.send(type="join", channel_id=private)
    await bob.send(type="typing", channel_id=private)
    await bob.until_marker(private, room["bob"])

    await alice.send(type="join", channel_id=private)
    await alice.send(type="message", channel_id=private, content="intruding")
    await alice.send(type="typing", channel_id=private)
    await alice.send(type="reaction", message_id=room["old"]["id"], emoji="x")
    await alice.send(type="edit", message_id=room["old"]["id"], content="changed")
    await alice.send(type="delete", message_id=room["old"]["id"])
    await alice.send(type="mark_read", channel_id=private, message_id=room["old"]["id"])
    await alice.send(type="component_action", channel_id=private, message_id=room["old"]["id"], action="ok")
    answers = await _flush(alice, room)
    assert answers and all(f["type"] == "error" for f in answers), answers

    await bob.send(type="typing", channel_id=private)
    assert await bob.until_marker(private, room["bob"]) == []
    old = await _message(room, "old")
    assert old["content"] == "old" and not old.get("deleted_at") and not old.get("reactions")
    assert len(await app.state.chat_messages.get_messages(private)) == 1
    async with app.state.chat_channels._db.execute(
        "SELECT COUNT(*) FROM chat_read_positions WHERE user_id = ? AND channel_id = ?",
        (room["alice"], private),
    ) as cur:
        assert (await cur.fetchone())[0] == 0, "no read position was written"
    assert await _flush(alice, room) == [], "nothing from bob's channel reaches the outsider"
    await alice.close()
    await bob.close()


async def test_only_the_author_or_an_administrator_deletes(room):
    alice = await _alice(room)
    await alice.send(type="delete", message_id=room["theirs"]["id"])
    await _flush(alice, room)
    assert not (await _message(room, "theirs")).get("deleted_at")
    await alice.send(type="delete", message_id=room["mine"]["id"])
    await _flush(alice, room)
    assert (await _message(room, "mine")) is None or (await _message(room, "mine")).get("deleted_at")
    await alice.close()

    admin = await Socket(room["app"], room["admin"]).open()
    await admin.send(type="join", channel_id=room["private"])
    await admin.send(type="delete", message_id=room["old"]["id"])
    await admin.send(type="typing", channel_id=room["private"])
    await admin.until_marker(room["private"], room["admin"])
    old = await _message(room, "old")
    assert old is None or old.get("deleted_at")
    await admin.close()


async def test_a_member_still_uses_a_channel_they_are_in(room):
    app, shared = room["app"], room["shared"]
    alice = await Socket(app, room["alice"]).open()
    await alice.send(type="join", channel_id=shared)
    await alice.send(type="message", channel_id=shared, content="hello")
    await alice.send(type="reaction", message_id=room["theirs"]["id"], emoji="y")
    await alice.send(type="edit", message_id=room["mine"]["id"], content="edited")
    await alice.send(type="mark_read", channel_id=shared, message_id=room["theirs"]["id"])
    await alice.send(type="typing", channel_id=shared)
    got = await alice.until_marker(shared, room["alice"])
    assert [f["type"] for f in got if f["type"] in ("message", "reaction_update", "message_edit", "error")] == [
        "message", "reaction_update", "message_edit"], got
    assert (await _message(room, "mine"))["content"] == "edited"
    await alice.close()


async def test_a_legacy_single_password_owner_keeps_the_socket(room, monkeypatch):
    app = room["app"]
    from tinyagentos.chat.socket_access import frame_refusal
    monkeypatch.setattr(app.state.auth, "is_legacy_single_password", lambda: True)
    frame = {"type": "join", "channel_id": room["private"]}
    assert await frame_refusal(app.state, "", frame) is None
    monkeypatch.setattr(app.state.auth, "is_legacy_single_password", lambda: False)
    assert await frame_refusal(app.state, "", frame) is not None
