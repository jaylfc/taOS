from __future__ import annotations

import asyncio
from pathlib import Path

import pytest
import pytest_asyncio

from tinyagentos.mcp.registry import MCPServerStore
from tinyagentos.mcp.supervisor import MCPSupervisor


@pytest_asyncio.fixture
async def store(tmp_path: Path):
    s = MCPServerStore(tmp_path / "mcp.db")
    await s.init()
    yield s
    await s.close()


@pytest_asyncio.fixture
async def supervisor(store):
    sup = MCPSupervisor(store=store, catalog=None, notif_store=None)
    yield sup


@pytest.mark.asyncio
async def test_supervisor_spawns_in_the_config_cwd(store, supervisor, tmp_path):
    """CodeRabbit PR #4878 npm_installer.py:273.

    A stored ``cmd`` such as ``npm exec --prefix <dir> -- <package>`` must
    launch from the app directory, not the controller's working directory:
    npm resolves a scoped package's bin by name only inside the prefix, so
    launching from anywhere else exits 127 ("command not found"). The
    supervisor honours a ``cwd`` key in the server config and passes it to
    the spawn.
    """
    work = tmp_path / "work"
    work.mkdir()
    marker = tmp_path / "cwd-marker.txt"
    await store.register_server(
        "cwd-srv",
        "1.0",
        "stdio",
        config={"cmd": ["sh", "-c", "pwd > cwd-marker.txt; exit 7"], "cwd": str(work)},
    )
    assert await supervisor.start("cwd-srv") is True
    # Wait for the child to exit (it writes the marker then exits 7), so the
    # assertion is not a race against the shell's write.
    sp = supervisor._processes["cwd-srv"]
    await asyncio.wait_for(sp.process.wait(), timeout=5)
    await supervisor.stop("cwd-srv")
    # The child ran with cwd=work, so the marker landed there.
    assert marker.exists() is False
    assert (work / "cwd-marker.txt").read_text().strip() == str(work)


@pytest.mark.asyncio
async def test_supervisor_ignores_a_non_string_cwd(store, supervisor, tmp_path):
    """A ``cwd`` that is not a string is ignored, not passed through."""
    await store.register_server(
        "cwd-bad",
        "1.0",
        "stdio",
        # Long-running: a command that exits at once can be gone before the
        # running check below.
        config={"cmd": ["sleep", "30"], "cwd": 42},
    )
    assert await supervisor.start("cwd-bad") is True
    assert supervisor.get_status("cwd-bad")["running"] is True
    await supervisor.stop("cwd-bad")
