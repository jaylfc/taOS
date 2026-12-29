# ruff: noqa: F811  (pytest fixtures imported from guard_support)
"""The dashboard shows a caller their own notifications, like the bell does."""
from __future__ import annotations

import pytest

from guard_support import _clients, ownerless_token, w  # noqa: F401

pytestmark = pytest.mark.asyncio


async def test_activity_is_scoped_to_the_caller(w):
    app, c = w["app"], _clients(w)
    for person in ("alice", "bob", "admin"):
        await app.state.notifications.add("t", f"NOTE-{person}", user_id=w[person])
    for who, mine in (("alice", "alice"), ("bob", "bob"), ("admin", "admin"), ("host", "admin")):
        text = (await c[who].get("/api/dashboard/activity")).text
        assert f"NOTE-{mine}" in text, who
        for other in {"alice", "bob", "admin"} - {mine}:
            assert f"NOTE-{other}" not in text, f"{who} sees {other}"
    r = await ownerless_token(app).get("/api/dashboard/activity")
    assert r.status_code == 401 and "NOTE-" not in r.text
