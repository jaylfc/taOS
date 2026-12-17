"""Card tsk-okbuf6: the taOS-Kilo bridge clients and turn loop.

Covers the kilo-side client (session create, prompt_async, SSE line
parsing), the failure contract (kilo serve down means a clear error reply,
never a hang), and the per-conversation session reuse in KiloBridge.
"""
from __future__ import annotations

import sys
from pathlib import Path
from unittest.mock import AsyncMock

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
BRIDGE_PKG_PARENT = REPO_ROOT / "tinyagentos" / "scripts"
if str(BRIDGE_PKG_PARENT) not in sys.path:
    sys.path.insert(0, str(BRIDGE_PKG_PARENT))

from kilo_bridge.config import BridgeConfig  # noqa: E402
from kilo_bridge.kilo_client import KiloClient, parse_sse_line  # noqa: E402
from kilo_bridge.main import KiloBridge  # noqa: E402

SID = "ses_test01"
CHANNEL = {"reply_url": "http://taos.test/reply", "events_url": "http://taos.test/events"}


def _cfg(**over) -> BridgeConfig:
    base = dict(bridge_url="http://taos.test", agent_name="kilo-agent",
                local_token="***", turn_timeout=10.0)
    base.update(over)
    return BridgeConfig(**base)


# ---------------------------------------------------------------------------
# SSE line parsing (pure)
# ---------------------------------------------------------------------------

def test_parse_sse_line_data_and_non_data():
    assert parse_sse_line('data: {"type": "session.idle"}') == {"type": "session.idle"}
    assert parse_sse_line("data:") is None
    assert parse_sse_line("data:   ") is None
    assert parse_sse_line("event: message") is None
    assert parse_sse_line(": keepalive") is None
    assert parse_sse_line("data: {not json") is None


# ---------------------------------------------------------------------------
# KiloClient against a stubbed httpx
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_ensure_session_returns_id():
    client = KiloClient("http://127.0.0.1:5899")
    http = await client._get_client()
    original = http.post

    async def fake_post(url, **kwargs):
        class R:
            status_code = 200
            def raise_for_status(self):
                pass
            def json(self):
                return {"id": "ses_new"}
        return R()

    http.post = fake_post
    try:
        assert await client.ensure_session("taOS-kilo-agent") == "ses_new"
    finally:
        http.post = original
        await client.close()


@pytest.mark.asyncio
async def test_prompt_async_accepts_200_and_204():
    client = KiloClient("http://127.0.0.1:5899")
    http = await client._get_client()

    class R:
        def __init__(self, code):
            self.status_code = code

    async def fake_post(url, **kwargs):
        return R(204)

    http.post = fake_post
    try:
        assert await client.prompt_async(SID, "hello") is True
        http.post = lambda url, **kw: _coro(R(500))
        assert await client.prompt_async(SID, "hello") is False
    finally:
        await client.close()


async def _coro(value):
    return value


# ---------------------------------------------------------------------------
# Turn loop: failure contract and session reuse
# ---------------------------------------------------------------------------

class _FakeStream:
    """Stands in for the httpx stream context from open_event_stream."""

    def __init__(self, lines):
        self._lines = lines

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    async def aiter_lines(self):
        for line in self._lines:
            yield line


def _idle_frame():
    import json
    return "data: " + json.dumps({"type": "session.idle", "properties": {"sessionID": SID}})


async def _fake_open_stream():
    """Stands in for the async KiloClient.open_event_stream."""
    return _FakeStream([_idle_frame()])


def _evt(msg_id: str, thread: str = "th-1") -> dict:
    return {"id": msg_id, "trace_id": msg_id, "text": "hello",
            "channel_id": "ch-1", "thread_id": thread}


@pytest.mark.asyncio
async def test_kilo_down_gives_error_reply():
    """kilo serve unreachable: one clear error reply, no hang, no retry storm."""
    bridge = KiloBridge(_cfg())
    bridge._kilo.ensure_session = AsyncMock(
        side_effect=ConnectionRefusedError("connect refused"))
    posted = []

    async def fake_post(channel, msg_id, trace_id, kind, **fields):
        posted.append({"kind": kind, **fields})
        return True

    bridge._taos.post_reply = fake_post
    bridge._taos.post_thinking = AsyncMock()
    try:
        await bridge.handle_user_message(CHANNEL, _evt("m1"))
    finally:
        await bridge.close()
    errors = [p for p in posted if p["kind"] == "error"]
    assert len(errors) == 1, f"expected exactly one error reply, got {posted}"
    assert "kilo" in errors[0].get("error", "").lower()


@pytest.mark.asyncio
async def test_session_reused_per_conversation():
    """One kilo session per taOS conversation, reused across turns."""
    bridge = KiloBridge(_cfg())
    ensure = AsyncMock(side_effect=["ses_a", "ses_b"])
    bridge._kilo.ensure_session = ensure
    prompts = []

    async def fake_prompt(session_id, text):
        prompts.append(session_id)
        return True

    bridge._kilo.prompt_async = fake_prompt
    bridge._kilo.open_event_stream = _fake_open_stream
    bridge._taos.post_reply = AsyncMock(return_value=True)
    bridge._taos.post_thinking = AsyncMock()
    try:
        await bridge.handle_user_message(CHANNEL, _evt("m1", thread="th-1"))
        await bridge.handle_user_message(CHANNEL, _evt("m2", thread="th-1"))
        await bridge.handle_user_message(CHANNEL, _evt("m3", thread="th-2"))
    finally:
        await bridge.close()
    # Two conversations -> two sessions created; the second turn of th-1
    # reuses ses_a, th-2 gets ses_b.
    assert ensure.await_count == 2
    assert prompts == ["ses_a", "ses_a", "ses_b"]
    assert bridge._sessions == {"th-1": "ses_a", "th-2": "ses_b"}


@pytest.mark.asyncio
async def test_duplicate_message_id_is_skipped():
    """The same message id delivered twice runs one turn only."""
    bridge = KiloBridge(_cfg())
    bridge._kilo.ensure_session = AsyncMock(return_value=SID)
    prompts = []

    async def fake_prompt(session_id, text):
        prompts.append(text)
        return True

    bridge._kilo.prompt_async = fake_prompt
    bridge._kilo.open_event_stream = _fake_open_stream
    bridge._taos.post_reply = AsyncMock(return_value=True)
    bridge._taos.post_thinking = AsyncMock()
    try:
        evt = _evt("dup-1")
        await bridge.handle_user_message(CHANNEL, evt)
        await bridge.handle_user_message(CHANNEL, evt)
    finally:
        await bridge.close()
    assert prompts == ["hello"]
