"""GET /api/device/v1/alerts: cluster alerts (worker.leave, worker.online) for a
paired device, only what its own person has not read, archived or muted."""
from __future__ import annotations

import time
from datetime import UTC, datetime

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient

PATH = "/api/device/v1/alerts"


class Rig:
    def __init__(self, app):
        self.app = app
        self.store = app.state.notifications

    async def device(self, user_id="u1", scopes=("activity:read",)):
        d = await self.app.state.device_store.register(user_id=user_id, platform="ios")
        await self.app.state.device_store.set_scopes(d["device_id"], list(scopes))
        return d

    async def add(self, source="worker.leave", user_id=None, age=0, title=None, message="gone"):
        return await self.store.add(
            title or f"{source} title", message, level="warning", source=source,
            user_id=user_id, webhook=False, timestamp=int(time.time()) - age)

    async def get(self, device=None, params=None, headers=None):
        if headers is None:
            headers = {"Authorization": f"Bearer {device['scoped_token']}"} if device else {}
        async with AsyncClient(transport=ASGITransport(app=self.app), base_url="http://testserver:6969") as c:
            return await c.get(PATH, params=params, headers=headers)

    async def alerts(self, device, params=None):
        r = await self.get(device, params=params)
        assert r.status_code == 200, r.text
        return r.json()["alerts"]


@pytest_asyncio.fixture
async def rig(app, client):
    return Rig(app)


def ids(alerts):
    return [a["id"] for a in alerts]


@pytest.mark.asyncio
async def test_a_stored_worker_leave_comes_back(rig):
    device = await rig.device()
    nid = await rig.add("worker.leave", title="Worker 'gpu' went offline", message="No heartbeat")
    alerts = await rig.alerts(device)
    assert len(alerts) == 1
    a = alerts[0]
    assert set(a) == {"id", "kind", "level", "title", "message", "time"}
    assert a["id"] == nid and a["kind"] == "worker.leave" and a["level"] == "warning"
    assert a["title"] == "Worker 'gpu' went offline" and a["message"] == "No heartbeat"
    when = datetime.strptime(a["time"], "%Y-%m-%dT%H:%M:%SZ")
    assert abs((datetime.now(UTC).replace(tzinfo=None) - when).total_seconds()) < 120


@pytest.mark.asyncio
async def test_worker_online_comes_back_and_own_personal_row_too(rig):
    device = await rig.device(user_id="u1")
    a = await rig.add("worker.online")
    b = await rig.add("worker.leave", user_id="u1")
    assert set(ids(await rig.alerts(device))) == {a, b}


@pytest.mark.asyncio
async def test_newest_first_and_text_is_cut(rig):
    device = await rig.device()
    old = await rig.add(age=600, title="t" * 100, message="m" * 300)
    new = await rig.add("worker.online", age=10)
    alerts = await rig.alerts(device)
    assert ids(alerts) == [new, old]
    assert alerts[1]["title"] == "t" * 80 and alerts[1]["message"] == "m" * 200


@pytest.mark.asyncio
async def test_other_sources_and_another_users_row_never_come_back(rig):
    device = await rig.device(user_id="u1")
    mine = await rig.add("worker.leave")
    await rig.add("task.claimed")
    await rig.add("backend.down")
    await rig.add("worker.leave", user_id="u2")
    await rig.add("worker.online", user_id="u2")
    assert ids(await rig.alerts(device)) == [mine]
    # A query parameter cannot widen the fixed list.
    assert ids(await rig.alerts(device, params={"kind": "task.claimed", "source": "backend.down"})) == [mine]
    # Nor can it name another person.
    assert ids(await rig.alerts(device, params={"user_id": "u2"})) == [mine]


@pytest.mark.asyncio
async def test_read_and_archived_rows_are_gone(rig):
    device = await rig.device(user_id="u1")
    read = await rig.add("worker.leave")
    archived = await rig.add("worker.online")
    own_read = await rig.add("worker.leave", user_id="u1")
    kept = await rig.add("worker.online")
    await rig.store.mark_read(read, "u1")
    await rig.store.archive(archived, "u1")
    await rig.store.mark_read(own_read, "u1")
    assert ids(await rig.alerts(device)) == [kept]
    # Another person's read or archive of a broadcast does not hide it here.
    other = await rig.device(user_id="u2")
    assert set(ids(await rig.alerts(other))) == {read, archived, kept}


@pytest.mark.asyncio
async def test_a_muted_kind_is_gone(rig):
    device = await rig.device(user_id="u1")
    await rig.add("worker.leave")
    online = await rig.add("worker.online")
    await rig.store.set_event_muted("u1", "worker.leave", True)
    assert ids(await rig.alerts(device)) == [online]
    other = await rig.device(user_id="u2")
    assert len(await rig.alerts(other)) == 2


@pytest.mark.asyncio
async def test_six_rows_give_five_and_hidden_rows_take_no_place(rig):
    device = await rig.device(user_id="u1")
    rows = [await rig.add("worker.leave", age=100 - i) for i in range(6)]
    assert ids(await rig.alerts(device)) == list(reversed(rows))[:5]
    # The newest two are read; the next five visible ones fill the answer.
    await rig.store.mark_read(rows[5], "u1")
    await rig.store.mark_read(rows[4], "u1")
    older = [await rig.add("worker.online", age=200 - i) for i in range(2)]
    assert ids(await rig.alerts(device)) == list(reversed(rows[:4])) + [older[1]]


@pytest.mark.asyncio
async def test_a_row_of_25_hours_ago_is_gone(rig):
    device = await rig.device()
    await rig.add(age=25 * 3600)
    fresh = await rig.add(age=23 * 3600)
    assert ids(await rig.alerts(device)) == [fresh]


@pytest.mark.asyncio
async def test_no_token_is_401(rig):
    assert (await rig.get()).status_code == 401
    assert (await rig.get(headers={"Authorization": "Bearer taosdev_not_a_token"})).status_code == 401


@pytest.mark.asyncio
async def test_a_device_without_activity_read_is_403(rig):
    device = await rig.device(scopes=("agents:read",))
    assert (await rig.get(device)).status_code == 403


@pytest.mark.asyncio
async def test_a_revoked_device_is_refused(rig):
    device = await rig.device()
    await rig.app.state.device_store.revoke(device["device_id"])
    assert (await rig.get(device)).status_code == 401
