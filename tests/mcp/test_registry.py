from __future__ import annotations

from pathlib import Path

import pytest
import pytest_asyncio

from tinyagentos.mcp.registry import MCPServerStore


@pytest_asyncio.fixture
async def store(tmp_path: Path):
    s = MCPServerStore(tmp_path / "mcp.db")
    await s.init()
    yield s
    await s.close()


@pytest.mark.asyncio
async def test_repeat_register_preserves_attachments_and_runtime(store):
    """CodeRabbit PR #4878 store_install.py:660.

    A repeat v2 install must not replace the MCP registration with
    ``INSERT OR REPLACE``: the replacement deletes attachments through
    ``ON DELETE CASCADE`` and resets the persisted runtime fields. The
    second registration updates the row in place instead.
    """
    await store.register_server("mcp-fetch", "1.0.0", "stdio", {"cmd": ["old"]})
    await store.add_attachment("mcp-fetch", "agent", "bot1", allowed_tools=["fetch_url"])
    await store.mark_running("mcp-fetch", pid=4242)

    # Second install of the same plugin (the repeat the guard must catch).
    await store.register_server("mcp-fetch", "2.0.0", "stdio", {"cmd": ["new"]})

    server = await store.get_server("mcp-fetch")
    assert server["version"] == "2.0.0"
    assert server["config"] == {"cmd": ["new"]}
    # The attachment survived the repeat registration.
    attachments = await store.list_attachments("mcp-fetch")
    assert len(attachments) == 1
    assert attachments[0]["scope_id"] == "bot1"
    # The runtime state survived too.
    assert server["running"] is True
    assert server["pid"] == 4242
