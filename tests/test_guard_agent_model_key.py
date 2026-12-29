# ruff: noqa: F811  (pytest fixtures imported from guard_support)
"""The system agent's model key is never returned, and saving does not lose it."""
from __future__ import annotations

import pytest

from guard_support import _clients, init_stores, w  # noqa: F401

pytestmark = pytest.mark.asyncio

URL = "/api/preferences/taos_agent"


async def test_the_key_is_never_returned_and_survives_a_save(w):
    app, c = w["app"], _clients(w)
    await init_stores(app, "desktop_settings")
    settings = app.state.desktop_settings
    await settings.save_preference("user", "taos_agent", {"model": "m", "llm_key": "INSTALL-KEY"})
    for who in ("alice", "alice_tok", "admin", "host"):
        r = await c[who].get(URL)
        assert r.status_code == 200, who
        assert "INSTALL-KEY" not in r.text and r.json()["model"] == "m", who

    for who in ("admin", "host"):
        body = (await c[who].get(URL)).json()
        body["model"] = f"set-by-{who}"
        assert (await c[who].put(URL, json=body)).status_code == 200
        stored = await settings.get_preference("user", "taos_agent")
        assert stored == {"model": f"set-by-{who}", "llm_key": "INSTALL-KEY"}
