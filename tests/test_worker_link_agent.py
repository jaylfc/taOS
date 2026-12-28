"""The worker agent starts the worker link only when the controller offers it,
and its heartbeat loop never waits on the link (tsk-aytibe)."""
from __future__ import annotations

import asyncio
import json
from unittest.mock import AsyncMock, Mock, patch

import pytest

from tinyagentos.worker.agent import WorkerAgent


def _client(reply: dict):
    class _Client:
        def __init__(self, *a, **kw):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            pass

        async def post(self, url, **kw):
            json.loads(kw["content"])
            resp = Mock()
            resp.status_code = 200
            resp.json.return_value = reply
            return resp

    return _Client


async def _register(tmp_path, reply: dict) -> WorkerAgent:
    agent = WorkerAgent("http://controller.test:1", name="w1", worker_port=1, state_dir=tmp_path)
    with patch("tinyagentos.worker.pairing.load_signing_key", return_value=b"k" * 32), \
            patch("httpx.AsyncClient", _client(reply)), \
            patch.object(agent, "detect_backends", new_callable=AsyncMock, return_value=[]), \
            patch.object(agent, "detect_kv_quant_support", return_value={}):
        assert await agent.register() is True
    return agent


@pytest.mark.asyncio
async def test_register_reads_the_controllers_worker_link_offer(tmp_path):
    offered = await _register(tmp_path / "a", {"status": "registered", "generation": 1, "worker_link": True})
    legacy = await _register(tmp_path / "b", {"status": "registered", "generation": 1})
    assert offered._link_offered is True and legacy._link_offered is False


@pytest.mark.asyncio
async def test_heartbeat_keeps_ticking_while_the_link_blocks(tmp_path):
    agent = WorkerAgent("http://controller.test:1", name="w1", worker_port=1, state_dir=tmp_path)
    link_runs, beats, link_cancelled = [], [], asyncio.Event()

    async def fake_link_run(self):
        link_runs.append(self)
        try:
            await asyncio.Event().wait()  # a link that never returns
        finally:
            link_cancelled.set()

    async def fake_register():
        agent._registered, agent._link_offered = True, True
        return True

    async def fake_heartbeat(**kw):
        beats.append(1)
        agent._running = len(beats) < 3
        return 200

    real_sleep = asyncio.sleep

    async def fake_sleep(n):
        await real_sleep(0)

    with patch("tinyagentos.worker.link.WorkerLink.run", fake_link_run), \
            patch("tinyagentos.worker.update_check.WorkerUpdateService.start", new_callable=AsyncMock), \
            patch("tinyagentos.worker.update_check.WorkerUpdateService.stop", new_callable=AsyncMock), \
            patch.object(agent, "register", side_effect=fake_register), \
            patch.object(agent, "heartbeat", side_effect=fake_heartbeat), \
            patch.object(agent, "_check_update_trigger", new_callable=AsyncMock), \
            patch.object(agent, "_maybe_start_requested_benchmark", new_callable=AsyncMock), \
            patch.object(agent, "_schedule_post_update_hook"), \
            patch("tinyagentos.worker.agent.asyncio.sleep", side_effect=fake_sleep):
        await asyncio.wait_for(agent.run(), 2.0)
        await asyncio.wait_for(link_cancelled.wait(), 1.0)
    assert len(beats) == 3 and len(link_runs) == 1
