# ruff: noqa: F811  (pytest fixtures imported from guard_support)
"""Reading chat canvas pages does not hand out their edit tokens."""
from __future__ import annotations

import pytest

from guard_support import _clients, w  # noqa: F401

pytestmark = pytest.mark.asyncio


async def test_reads_carry_no_edit_token_and_the_creator_still_edits(w):
    c = _clients(w)
    made = (await c["bob"].post("/api/canvas/generate", json={"title": "t", "content": "c"})).json()
    cid, token = made["canvas_id"], made["edit_token"]
    for who in ("alice", "alice_tok", "bob", "admin"):
        listing = await c[who].get("/api/canvas")
        data = await c[who].get(f"/api/canvas/{cid}/data")
        assert listing.status_code == data.status_code == 200
        assert token not in listing.text and token not in data.text, who
        assert data.json()["content"] == "c"
    r = await c["bob"].post(f"/api/canvas/{cid}/update", json={"edit_token": token, "content": "new"})
    assert r.status_code == 200, r.text
