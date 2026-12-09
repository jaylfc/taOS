"""Controller drain endpoint: refuse new work politely, report in-flight work.

``POST /api/system/drain`` switches the controller into draining while ``GET
/api/system/drain`` reports ``{draining, in_flight, oldest_s}``.  While draining,
new non-exempt requests get ``503`` with ``Retry-After: 2`` and a JSON reason
of ``"draining"`` (health and version still answer).  In-flight requests finish
normally.  A middleware counts in-flight requests, excluding the drain and
health routes.
"""

from __future__ import annotations

import asyncio
from unittest.mock import patch

import pytest
from httpx import ASGITransport, AsyncClient
from taos_test_csrf import csrf_event_hooks

from tinyagentos.app import create_app


async def _admin_client(app):
    """Authenticated admin client (session cookie + CSRF double-submit)."""
    app.state.auth.setup_user("admin", "Test Admin", "", "testpass")
    record = app.state.auth.find_user("admin")
    token = app.state.auth.create_session(user_id=record["id"], long_lived=True)
    return AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://test",
        cookies={"taos_session": token},
        event_hooks=csrf_event_hooks(),
    )


async def _member_client(app):
    """Authenticated non-admin member client (session cookie + CSRF double-submit)."""
    auth_mgr = app.state.auth
    invite_code = auth_mgr.add_user_invite("member", "admin")
    auth_mgr.complete_invite("member", invite_code, "Test Member", "", "memberpass123456")
    member = auth_mgr.find_user("member")
    token = auth_mgr.create_session(user_id=member["id"], long_lived=True)
    return AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://test",
        cookies={"taos_session": token},
        event_hooks=csrf_event_hooks(),
    )


def _in_flight(resp):
    """Return the in-flight count from a drain status response, 0 when absent."""
    if resp.status_code != 200:
        return 0
    return resp.json().get("in_flight", 0)


@pytest.mark.asyncio
class TestDrain:
    async def test_drain_blocks_new_work_and_lets_in_flight_finish(self, tmp_path):
        app = create_app(data_dir=tmp_path)
        admin = await _admin_client(app)
        try:
            # A slow, authenticated, non-exempt request keeps the controller busy.
            async def slow_systemctl(*args, **kwargs):
                await asyncio.sleep(0.5)
                return 0, "active"

            with patch("tinyagentos.routes.system._systemctl", new=slow_systemctl):
                slow_task = asyncio.create_task(admin.get("/api/system/session-mode"))

                # Wait for the in-flight counter to observe the slow request.
                in_flight = 0
                for _ in range(300):
                    in_flight = _in_flight(await admin.get("/api/system/drain"))
                    if in_flight >= 1:
                        break
                    await asyncio.sleep(0.01)
                assert in_flight == 1, f"expected 1 in-flight, got {in_flight}"

                # Drain: an admin may switch the controller into draining.
                resp = await admin.post("/api/system/drain")
                assert resp.status_code == 200

                # In-flight work is reported while draining.
                data = (await admin.get("/api/system/drain")).json()
                assert data["draining"] is True
                assert data["in_flight"] == 1
                assert isinstance(data["oldest_s"], (int, float))
                assert data["oldest_s"] >= 0

                # A new ordinary request is refused 503 with Retry-After.
                resp = await admin.get("/api/system/session-mode")
                assert resp.status_code == 503
                assert resp.headers["retry-after"] == "2"
                assert resp.json()["reason"] == "draining"

                # The exempt liveness probes keep answering while draining.
                assert (await admin.get("/api/health")).status_code == 200
                assert (await admin.get("/api/version")).status_code == 200

                # The slow request finishes normally.
                slow_resp = await slow_task
                assert slow_resp.status_code == 200

                # In-flight is back to zero.
                data = (await admin.get("/api/system/drain")).json()
                assert data["in_flight"] == 0
        finally:
            await admin.aclose()

    async def test_non_admin_refused_with_admin_control(self, tmp_path):
        app = create_app(data_dir=tmp_path)
        admin = await _admin_client(app)
        member = await _member_client(app)
        try:
            # Admin control: CSRF passes and an admin may drain.
            resp = await admin.post("/api/system/drain")
            assert resp.status_code == 200
            # A non-admin is refused 403 (authorisation, not CSRF).
            resp = await member.post("/api/system/drain")
            assert resp.status_code == 403
        finally:
            await admin.aclose()
            await member.aclose()
