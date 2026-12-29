"""RED: the agent list store is opened by the app's REAL lifespan (tsk-gs5qe4 P1).

The card's store must be live in the running app, not only in a test that opens
it by hand. app.py's lifespan opens todo_store; the agent list store is attached
eagerly but was never opened, so every route would fail live. This test drives
the app through its real lifespan (``app.router.lifespan_context``), does NOT
init the store in the fixture, and then does one add + read.
"""
from __future__ import annotations

import pytest
import yaml

from tinyagentos.app import create_app


def _make_app(tmp_path):
    config = {
        "server": {"host": "0.0.0.0", "port": 6969},
        "backends": [],
        "qmd": {"url": "http://localhost:7832"},
        "agents": [],
        "metrics": {"poll_interval": 30, "retention_days": 30},
    }
    (tmp_path / "config.yaml").write_text(yaml.dump(config))
    (tmp_path / ".setup_complete").touch()
    return create_app(data_dir=tmp_path)


@pytest.mark.asyncio
async def test_agent_list_store_is_opened_by_the_real_lifespan(tmp_path):
    """No init in the fixture: the lifespan alone must open the store."""
    app = _make_app(tmp_path)
    async with app.router.lifespan_context(app):
        store = app.state.agent_list_store
        # The fixture never called store.init(); the lifespan must have.
        assert store._db is not None, (
            "agent_list_store was never opened by the app lifespan"
        )
        item = await store.add_item(
            agent_id="agent-a", text="task", asked="do the task", added_by="u1"
        )
        items = await store.list_items(agent_id="agent-a")
        assert [i["id"] for i in items] == [item["id"]]
        assert items[0]["text"] == "task"
