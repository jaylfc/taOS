"""Tests for GET /api/storage/summary.

The storage engine (tsk-v4vecx) that records a person's primary home is
blocked, so the route fakes the storage call in tests only via
``tinyagentos.routes.storage._primary_home`` (narrowest scope).
"""
from unittest.mock import patch

import pytest


pytestmark = pytest.mark.asyncio


def _current_user_id(client):
    return client._transport.app.state.auth.find_user("admin")["id"]


class TestStorageSummary:
    """Contract: GET /api/storage/summary returns the signed-in person's
    primary home plus this device's local cache usage. Only the caller's own
    home is ever returned."""

    async def test_no_primary_home_returns_null_and_local_cache(self, client):
        """When the person has no primary home, primary_home is null and the
        UI falls back to local storage as today."""

        async def fake_none(user_id):
            return None

        with patch(
            "tinyagentos.routes.storage._primary_home",
            new=fake_none,
        ):
            resp = await client.get("/api/storage/summary")

        assert resp.status_code == 200, resp.text
        data = resp.json()
        assert data["primary_home"] is None
        local = data["local"]
        assert "cache_used_bytes" in local
        assert "cache_limit_bytes" in local
        assert "device_free_bytes" in local

    async def test_reachable_home_returns_its_numbers(self, client):
        """A reachable primary home is returned with capacity, free space,
        reachable: true, and an as_of timestamp."""
        home = {
            "device_name": "Titan Desktop",
            "capacity_bytes": 10_000_000_000_000,
            "free_bytes": 8_100_000_000_000,
            "reachable": True,
            "as_of": 1_730_000_000,
        }

        async def fake_home(user_id):
            assert user_id == _current_user_id(client)
            return home

        with patch("tinyagentos.routes.storage._primary_home", new=fake_home):
            resp = await client.get("/api/storage/summary")

        assert resp.status_code == 200, resp.text
        data = resp.json()
        assert data["primary_home"] == home
        assert data["primary_home"]["reachable"] is True

    async def test_unreachable_home_returns_last_known_with_reachable_false(
        self, client
    ):
        """When the home is unreachable, the last known values are returned
        with reachable: false and the as_of timestamp."""
        home = {
            "device_name": "Titan Desktop",
            "capacity_bytes": 10_000_000_000_000,
            "free_bytes": 8_100_000_000_000,
            "reachable": False,
            "as_of": 1_729_000_000,
        }

        async def fake_home(user_id):
            return home

        with patch("tinyagentos.routes.storage._primary_home", new=fake_home):
            resp = await client.get("/api/storage/summary")

        assert resp.status_code == 200, resp.text
        data = resp.json()
        assert data["primary_home"]["reachable"] is False
        assert data["primary_home"]["device_name"] == "Titan Desktop"
        assert data["primary_home"]["free_bytes"] == 8_100_000_000_000
        assert data["primary_home"]["as_of"] == 1_729_000_000

    async def test_another_persons_home_never_returned(self, client):
        """The route only ever asks for the caller's own primary home, so
        another person's home is never returned.

        Control: when the owner has a home, it IS returned.
        """
        uid = _current_user_id(client)

        calls = []

        async def fake_home(user_id):
            calls.append(user_id)
            # Only "other-user" has a home; the caller never is, so the
            # caller must not see it.
            if user_id == "other-user":
                return {
                    "device_name": "Other's Home",
                    "capacity_bytes": 5_000_000_000,
                    "free_bytes": 2_000_000_000,
                    "reachable": True,
                    "as_of": 1,
                }
            return None

        with patch("tinyagentos.routes.storage._primary_home", new=fake_home):
            resp = await client.get("/api/storage/summary")

        assert resp.status_code == 200, resp.text
        data = resp.json()
        # Asked for the caller's own id, never for "other-user".
        assert calls == [uid]
        # The other person's home is not leaked.
        assert data["primary_home"] is None

        # Control: the owner's own home IS returned when they have one.
        calls.clear()

        async def fake_home_own(user_id):
            calls.append(user_id)
            if user_id == uid:
                return {
                    "device_name": "Own Home",
                    "capacity_bytes": 5_000_000_000,
                    "free_bytes": 2_000_000_000,
                    "reachable": True,
                    "as_of": 2,
                }
            return None

        with patch("tinyagentos.routes.storage._primary_home", new=fake_home_own):
            resp = await client.get("/api/storage/summary")

        assert resp.status_code == 200, resp.text
        data = resp.json()
        assert calls == [uid]
        assert data["primary_home"]["device_name"] == "Own Home"
