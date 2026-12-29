"""The part of the controller start that begins delivering turns to taOSmd."""
from __future__ import annotations

import asyncio
from types import SimpleNamespace

import pytest

from tinyagentos import turn_ingest as ti


@pytest.mark.asyncio
async def test_start_turn_ingest_delivers_through_the_client_of_the_app(tmp_path, monkeypatch):
    """What the controller start calls: one running worker, kept on the state."""
    monkeypatch.setattr(ti, "source_id_dedup_supported", lambda: False)
    q = ti.TurnIngestQueue(tmp_path / "q.db")
    await q.init()
    await q.enqueue("chat:1|agent-a", "agent-a", {"role": "user", "content": "hello"})
    posted = asyncio.Event()
    urls = []

    class Client:
        async def post(self, url, json, timeout):
            urls.append((url, json["text"]))
            posted.set()
            return SimpleNamespace(status_code=200)

    state = SimpleNamespace(http_client=Client(), taosmd_url="http://memory.test")
    ti.start_turn_ingest(state, q)
    try:
        await asyncio.wait_for(posted.wait(), 5)
        assert urls == [("http://memory.test/ingest", "hello")]
    finally:
        await state.turn_ingest_worker.stop()
        await q.close()
