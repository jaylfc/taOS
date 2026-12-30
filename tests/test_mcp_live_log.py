"""The log of a running MCP server: its numbers and the live stream."""
from __future__ import annotations

import asyncio

import pytest
import pytest_asyncio

from tinyagentos.mcp.registry import MCPServerStore
from tinyagentos.mcp.supervisor import MCPSupervisor, ServerProcess


@pytest_asyncio.fixture
async def store(tmp_path):
    s = MCPServerStore(tmp_path / "mcp.db")
    await s.init()
    yield s
    await s.close()


@pytest_asyncio.fixture
async def supervisor(store):
    sup = MCPSupervisor(store=store, catalog=None, notif_store=None)
    yield sup
    await sup.stop_all()


@pytest.mark.asyncio
async def test_supervisor_log_idx_stays_unique_after_buffer_wrap(store, supervisor):
    # 1105 lines exceeds the 1000-line ring buffer; idx must not repeat.
    await store.register_server(
        "many-srv", "1.0", "stdio",
        config={"cmd": ["sh", "-c", "for i in $(seq 1 1105); do echo line$i; done; sleep infinity"]},
    )
    await supervisor.start("many-srv")
    for _ in range(60):
        logs = supervisor.logs("many-srv", since_idx=0, limit=2000)
        if logs and logs[-1]["idx"] == 1104:
            break
        await asyncio.sleep(0.1)
    logs = supervisor.logs("many-srv", since_idx=0, limit=2000)
    assert len(logs) == 1000
    idxs = [e["idx"] for e in logs]
    assert len(set(idxs)) == len(idxs)
    assert idxs[-1] == 1104


@pytest.mark.asyncio
async def test_the_live_log_goes_on_past_a_full_buffer_and_a_restart(supervisor):
    def process(first: int, count: int) -> ServerProcess:
        sp = ServerProcess(process=None, transport="stdio")
        for n in range(first, first + count):
            write(sp, n)
        return sp

    def write(sp: ServerProcess, n: int) -> None:
        sp.log_buffer.append({"idx": n, "line": f"line {n}"})
        sp.next_idx = n + 1

    old = supervisor._processes["srv"] = process(0, 1200)
    stream = supervisor.stream_logs("srv")
    waiting = asyncio.ensure_future(anext(stream))
    await asyncio.sleep(0.05)
    write(old, 1200)
    assert (await asyncio.wait_for(waiting, 2))["line"] == "line 1200"

    supervisor._processes["srv"] = process(0, 1)
    assert (await asyncio.wait_for(anext(stream), 2))["line"] == "line 0"
    await stream.aclose()
    supervisor._processes.clear()
