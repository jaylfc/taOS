"""Tests for ChatMessageStore's extend_content_blocks and concurrency safety."""
from __future__ import annotations

import asyncio

import pytest
import pytest_asyncio

from tinyagentos.chat.channel_store import ChatChannelStore
from tinyagentos.chat.message_store import ChatMessageStore


@pytest_asyncio.fixture
async def store(tmp_path):
    s = ChatMessageStore(tmp_path / "chat.db")
    await s.init()
    yield s
    await s.close()


async def _send(store, channel_id="ch1", author_id="user1", content="hello", **kw):
    return await store.send_message(
        channel_id=channel_id,
        author_id=author_id,
        author_type=kw.pop("author_type", "user"),
        content=content,
        **kw,
    )


@pytest.mark.asyncio
async def test_extend_content_blocks_concurrent_with_append_keeps_both(store):
    """Concurrent append_content_block and extend_content_blocks must not lose blocks."""
    msg = await _send(store)
    mid = msg["id"]

    # Start with empty content_blocks
    assert msg["content_blocks"] == []

    decision_block = {"kind": "decision", "decision_id": "d1"}
    text_block = [{"kind": "text", "text": "hi"}]

    await asyncio.gather(
        store.append_content_block(mid, decision_block),
        store.extend_content_blocks(mid, text_block),
    )

    fetched = await store.get_message(mid)
    blocks = fetched["content_blocks"]
    # Both blocks should be present (order not asserted)
    assert len(blocks) == 2
    assert decision_block in blocks
    assert text_block[0] in blocks


@pytest.mark.asyncio
async def test_extend_content_blocks_respects_cap_and_keeps_existing(store):
    """extend_content_blocks with 49 existing blocks and 3 new -> stored length 50, existing 49 intact."""
    msg = await _send(store)
    mid = msg["id"]

    # Pre-populate with 49 blocks
    existing_blocks = [{"kind": "text", "text": str(i)} for i in range(49)]
    await store.update_content_blocks(mid, existing_blocks)
    fetched = await store.get_message(mid)
    assert len(fetched["content_blocks"]) == 49

    # Try to add 3 blocks, but cap is 50, so only 1 can be added
    new_blocks = [{"kind": "text", "text": f"new{i}"} for i in range(3)]
    result = await store.extend_content_blocks(mid, new_blocks, cap=50)
    assert len(result) == 50  # 49 existing + 1 new

    # Verify the stored blocks
    fetched = await store.get_message(mid)
    stored = fetched["content_blocks"]
    assert len(stored) == 50
    # First 49 should be the original existing blocks
    assert stored[:49] == existing_blocks
    # The 50th should be the first new block (since we can only add one)
    assert stored[49] == new_blocks[0]


# ------------------------------------------------------------------ */
#  fork_conversation - copy semantics (taOS #142, tsk-wk65hg)        */
# ------------------------------------------------------------------ */


@pytest_asyncio.fixture
async def fork_stores(tmp_path):
    msgs = ChatMessageStore(tmp_path / "chat.db")
    await msgs.init()
    chans = ChatChannelStore(tmp_path / "chat.db")
    await chans.init()
    yield msgs, chans
    await msgs.close()
    await chans.close()


async def _seed_thread(store, channel_id, n):
    """Send n messages (message 1..N) into a channel; return their ids."""
    ids = []
    for i in range(1, n + 1):
        msg = await store.send_message(
            channel_id=channel_id,
            author_id="user1",
            author_type="user",
            content=f"message {i}",
        )
        ids.append(msg["id"])
    return ids


@pytest.mark.asyncio
async def test_fork_copies_thread_up_to_message_independently(fork_stores):
    """Fork at message N: the new conversation has messages 1..N, and is
    independent - appending to the fork does not change the source."""
    msgs, chans = fork_stores
    source_ch = "src-channel"
    ids = await _seed_thread(msgs, source_ch, 5)
    fork_at = ids[2]  # fork after the 3rd message (messages 1..3)

    result = await msgs.fork_conversation(
        source_channel_id=source_ch,
        message_id=fork_at,
        author_id="user1",
        channel_store=chans,
    )

    assert result is not None, "fork_conversation returned None"
    fork_channel_id = result["channel_id"] if isinstance(result, dict) else result
    assert fork_channel_id != source_ch, "fork must be a new conversation"

    # The fork has messages 1..3 (up to and including the fork point).
    fork_msgs = await msgs.get_messages(fork_channel_id, limit=100)
    assert len(fork_msgs) == 3, f"fork should have 3 messages, got {len(fork_msgs)}"
    assert [m["content"] for m in fork_msgs] == ["message 1", "message 2", "message 3"]

    # Appending to the fork does NOT change the source.
    await msgs.send_message(
        channel_id=fork_channel_id,
        author_id="user1",
        author_type="user",
        content="fork-only message",
    )
    src_after = await msgs.get_messages(source_ch, limit=100)
    assert len(src_after) == 5, "appending to the fork must not change the source"
    assert all(m["content"] != "fork-only message" for m in src_after)

    # The source still has its original 5 messages unchanged.
    assert [m["content"] for m in src_after] == [
        "message 1", "message 2", "message 3", "message 4", "message 5",
    ]


@pytest.mark.asyncio
async def test_fork_records_source_link(fork_stores):
    """The forked conversation records a source link back to the original."""
    msgs, chans = fork_stores
    source_ch = "src-channel"
    ids = await _seed_thread(msgs, source_ch, 3)
    fork_at = ids[1]

    result = await msgs.fork_conversation(
        source_channel_id=source_ch,
        message_id=fork_at,
        author_id="user1",
        channel_store=chans,
    )
    fork_channel_id = result["channel_id"] if isinstance(result, dict) else result

    channel = await chans.get_channel(fork_channel_id)
    assert channel is not None
    settings = channel.get("settings") or {}
    linked = (
        settings.get("forked_from") == source_ch
        or settings.get("fork_source") == source_ch
        or settings.get("source_channel_id") == source_ch
    )
    assert linked, f"fork channel must record a source link, settings={settings}"


@pytest.mark.asyncio
async def test_fork_at_first_message_copies_one(fork_stores):
    """Forking at the first message copies just that one message."""
    msgs, chans = fork_stores
    source_ch = "src-channel"
    ids = await _seed_thread(msgs, source_ch, 4)

    result = await msgs.fork_conversation(
        source_channel_id=source_ch,
        message_id=ids[0],
        author_id="user1",
        channel_store=chans,
    )
    fork_channel_id = result["channel_id"] if isinstance(result, dict) else result
    fork_msgs = await msgs.get_messages(fork_channel_id, limit=100)
    assert len(fork_msgs) == 1
    assert fork_msgs[0]["content"] == "message 1"


@pytest.mark.asyncio
async def test_fork_unknown_message_returns_none(fork_stores):
    """Forking at a message id that does not exist returns None (no fork)."""
    msgs, chans = fork_stores
    source_ch = "src-channel"
    await _seed_thread(msgs, source_ch, 2)

    result = await msgs.fork_conversation(
        source_channel_id=source_ch,
        message_id="no-such-message",
        author_id="user1",
        channel_store=chans,
    )
    assert result is None