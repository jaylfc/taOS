"""Device side of the coding sessions live list: the right, the list, the stream."""
from __future__ import annotations

import asyncio
import json
from unittest.mock import ANY

import pytest
from httpx import ASGITransport, AsyncClient

from .conftest import LIST, TLS, bearer, delta, full, row

EVENTS = "/api/device/v1/events"


def _switch(device) -> str:
    return f"/api/devices/{device['device_id']}/sessions-read"


@pytest.fixture
def fast(monkeypatch):
    from tinyagentos.routes import device_state

    monkeypatch.setattr(device_state, "_POLL_INTERVAL_S", 0.05)
    monkeypatch.setattr(device_state, "_SLEEP_STEP_S", 0.01)
    device_state._owner_buffers.clear()


class Stream:
    """The real /events route through the whole app. httpx hands the body over
    only when the response ends, so revoking the device ends it. What the app
    has sent so far is kept in ``sent``, for tests that wait for an event."""

    def __init__(self, live, device, last_event_id=None):
        self.live, self.device = live, device
        self.sent = b""
        headers = bearer(device["scoped_token"])
        if last_event_id is not None:
            headers["Last-Event-ID"] = str(last_event_id)

        async def app(scope, receive, send):
            async def keep(message):
                if message["type"] == "http.response.body":
                    self.sent += message.get("body", b"")
                await send(message)

            await live.app(scope, receive, keep)

        async def run():
            async with AsyncClient(transport=ASGITransport(app=app), base_url=TLS) as c:
                return await c.get(EVENTS, headers=headers)

        self.task = asyncio.ensure_future(run())

    async def settle(self):
        """Time for something that must NOT come. For an event that must come
        use ``events``: a busy machine can take longer than this."""
        await asyncio.sleep(0.4)

    async def events(self, count: int):
        """Wait until ``count`` session events were sent."""
        await self.until(lambda: len(_session_events(self.sent.decode())) >= count)

    async def until(self, seen, timeout=10):
        """Wait for ``seen()`` to be true, polling every 0.01 s, instead of
        sleeping a fixed time that a busy machine can outlast. Fails with a
        clear text after ``timeout``."""
        loop = asyncio.get_running_loop()
        deadline = loop.time() + timeout
        while not seen():
            if loop.time() >= deadline:
                raise AssertionError(
                    "the event stream did not produce the expected event "
                    f"within {timeout} seconds")
            await asyncio.sleep(0.01)

    async def end(self) -> str:
        await self.live.app.state.device_store.revoke(self.device["device_id"])
        r = await asyncio.wait_for(self.task, timeout=10)
        assert r.status_code == 200, r.text
        return r.text


def _session_events(text: str) -> list[tuple[str, dict]]:
    out = []
    for frame in text.split("\n\n"):
        lines = dict(ln.split(": ", 1) for ln in frame.splitlines() if ": " in ln)
        if lines.get("event", "").startswith("coding_session"):
            assert "id" not in lines, "session frames must not move Last-Event-ID"
            out.append((lines["event"], json.loads(lines["data"])))
    return out


@pytest.mark.asyncio
@pytest.mark.parametrize("platform", ["embedded", "ios", "android", "watchos", "wearos", "linux"])
async def test_no_platform_has_the_right_by_default(live, platform):
    device = await live.app.state.device_store.register(user_id=live.admin_id, platform=platform)
    r = await live.get_list(device)
    assert r.status_code == 403, r.text
    assert r.json()["detail"] == {"error": "device_scope_missing", "scope": "sessions:read"}


@pytest.mark.asyncio
async def test_owner_switches_the_right_on_and_off(live, clock):
    store = live.app.state.device_store
    device = await live.device(live.admin_id, right=False, platform="ios")
    # a phone paired before scopes existed: NULL column
    await store._db.execute("UPDATE devices SET scopes = NULL WHERE device_id = ?",
                            (device["device_id"],))
    await store._db.commit()
    assert (await live.get_list(device)).status_code == 403

    r = await live.admin.put(_switch(device), json={"enabled": True})
    assert r.status_code == 200, r.text
    from tinyagentos.device_scopes import LEGACY_SCOPES
    assert r.json() == {"device_id": device["device_id"], "sessions_read": True,
                        "scopes": sorted(LEGACY_SCOPES | {"sessions:read"})}
    assert (await live.get_list(device)).status_code == 200

    r = await live.admin.put(_switch(device), json={"enabled": False})
    assert r.json()["scopes"] == sorted(LEGACY_SCOPES)
    assert (await live.get_list(device)).status_code == 403


@pytest.mark.asyncio
async def test_only_the_signed_in_owner_can_switch_it(live):
    bob_id, bob = live.person("bob")
    async with bob:
        theirs = await live.device(bob_id, right=False)
        mine = await live.device(live.admin_id, right=False)
        # no admin bypass, no reach across people
        assert (await live.admin.put(_switch(theirs), json={"enabled": True})).status_code == 404
        assert (await bob.put(_switch(mine), json={"enabled": True})).status_code == 404
        auth = live.app.state.auth
        for token in (auth.get_local_token(), auth.mint_agent_local_token("helper"),
                      mine["scoped_token"]):
            async with live.anon() as c:
                r = await c.put(_switch(mine), json={"enabled": True}, headers=bearer(token))
            assert r.status_code in (401, 403), r.text
        for body in ({"enabled": "yes"}, {"enabled": 1}, {}, {"enabled": True, "scopes": []}):
            assert (await live.admin.put(_switch(mine), json=body)).status_code == 422, body
    for device in (mine, theirs):
        stored = await live.app.state.device_store.get(device["device_id"])
        assert "sessions:read" not in stored["scopes"]


@pytest.mark.asyncio
async def test_list_shape_and_embedded_needs_the_tls_listener(live, clock):
    cred = (await live.collector(live.admin))["credential"]
    await live.sync(cred, full(row()))
    device = await live.device(live.admin_id)
    r = await live.get_list(device)
    body = r.json()
    assert set(body) == {"sessions", "cursor"}
    assert body["cursor"].isdigit()
    assert body["sessions"] == [{
        "id": body["sessions"][0]["id"], "machine": "workbench", "tool": "claude",
        "project": "myproject", "state": "working", "state_since": "2026-12-22T10:00:00Z",
        "agent_id": None, "agents": [], "online": True, "activity": None, "activity_since": None,
    }]
    r = await live.get_list(device, base="http://testserver:6969")
    assert r.status_code == 403
    assert r.json()["detail"] == {"error": "device_tls_required"}
    async with live.anon(TLS) as c:
        assert (await c.get(LIST)).status_code == 401
    assert (await live.admin.get(LIST)).status_code == 401  # a session is not a device


@pytest.mark.asyncio
async def test_two_people_never_see_each_other(live, clock, fast):
    bob_id, bob = live.person("bob")
    async with bob:
        bob_cred = (await live.collector(bob, machine="shared-name"))["credential"]
    admin_cred = (await live.collector(live.admin, machine="shared-name"))["credential"]
    await live.sync(bob_cred, full(row(project="bobs-secret")))
    await live.sync(admin_cred, full(row(project="admins-own")))

    admin_dev = await live.device(live.admin_id)
    bob_dev = await live.device(bob_id)
    assert [s["project"] for s in (await live.get_list(admin_dev)).json()["sessions"]] == ["admins-own"]
    assert [s["project"] for s in (await live.get_list(bob_dev)).json()["sessions"]] == ["bobs-secret"]

    admin_stream, bob_stream = Stream(live, admin_dev), Stream(live, bob_dev)
    await admin_stream.events(1)
    await bob_stream.events(1)
    await live.sync(bob_cred, delta(row(project="bobs-secret", state="waiting")))
    await bob_stream.events(2)
    await admin_stream.settle()
    admin_text, bob_text = await admin_stream.end(), await bob_stream.end()
    assert "bobs-secret" not in admin_text and "admins-own" not in bob_text
    assert [e for e, _ in _session_events(admin_text)] == ["coding_sessions.snapshot"]
    assert [e for e, _ in _session_events(bob_text)] == [
        "coding_sessions.snapshot", "coding_session.upsert"]


@pytest.mark.asyncio
async def test_stream_carries_snapshot_then_changes(live, clock, fast):
    cred = (await live.collector(live.admin))["credential"]
    await live.sync(cred, full(row()))
    device = await live.device(live.admin_id)
    listed = (await live.get_list(device)).json()
    sid = listed["sessions"][0]["id"]
    stream = Stream(live, device, last_event_id=listed["cursor"])
    await stream.events(1)
    await live.sync(cred, delta(row(state="waiting")))
    await stream.events(2)
    clock.t += 61
    await stream.events(3)
    await live.sync(cred, full())
    await stream.events(4)
    events = _session_events(await stream.end())
    assert [e for e, _ in events] == [
        "coding_sessions.snapshot", "coding_session.upsert",
        "coding_session.upsert", "coding_session.remove"]
    assert events[0][1] == {"sessions": listed["sessions"]}
    assert events[1][1]["state"] == "waiting" and events[1][1]["online"] is True
    assert events[2][1]["online"] is False
    assert events[3][1] == {"id": sid}


@pytest.mark.asyncio
async def test_resume_shows_what_ended_while_disconnected(live, clock, fast):
    cred = (await live.collector(live.admin))["credential"]
    await live.sync(cred, full(row()))
    device = await live.device(live.admin_id)
    cursor = (await live.get_list(device)).json()["cursor"]
    await live.sync(cred, full())  # ends while no stream is open
    stream = Stream(live, device, last_event_id=cursor)
    await stream.events(1)
    assert _session_events(await stream.end()) == [("coding_sessions.snapshot", {"sessions": []})]


@pytest.mark.asyncio
async def test_device_without_the_right_gets_no_session_event(live, clock, fast):
    """Also with a sibling device of the same owner that has the right, and
    also on resume from the shared replay buffer."""
    cred = (await live.collector(live.admin))["credential"]
    await live.sync(cred, full(row(project="quiet-project")))
    allowed = await live.device(live.admin_id)
    plain = await live.device(live.admin_id, right=False)
    a, b = Stream(live, allowed), Stream(live, plain)
    await a.events(1)
    await live.sync(cred, delta(row(project="quiet-project", state="waiting")))
    await a.events(2)
    await b.settle()
    text = await b.end()
    assert _session_events(text) == [] and "quiet-project" not in text
    assert len(_session_events(await a.end())) == 2
    resumed = await live.device(live.admin_id, right=False)
    c = Stream(live, resumed, last_event_id=1)
    await c.settle()
    text = await c.end()
    assert _session_events(text) == [] and "quiet-project" not in text


@pytest.mark.asyncio
async def test_switching_the_right_off_stops_a_running_stream(live, clock, fast):
    cred = (await live.collector(live.admin))["credential"]
    await live.sync(cred, full(row()))
    device = await live.device(live.admin_id)
    stream = Stream(live, device)
    await stream.events(1)
    r = await live.admin.put(_switch(device), json={"enabled": False})
    assert r.status_code == 200, r.text
    await live.sync(cred, delta(row(state="waiting")))
    await stream.settle()
    assert [e for e, _ in _session_events(await stream.end())] == ["coding_sessions.snapshot"]


@pytest.mark.asyncio
async def test_only_known_activities_of_a_session_that_works_are_kept(live):
    made = await live.collector(live.admin)
    began = "2026-12-22T10:00:00Z"
    for over, shown in (
        ({"activity": "command", "activity_since": began}, ("command", began)),
        ({"activity": "rm -rf /home/me", "activity_since": began}, (None, None)),
        ({"activity": 5}, (None, None)),
        ({"activity": "edit"}, ("edit", None)),
        ({"activity": "edit", "activity_since": "2999-01-01T00:00:00Z"}, ("edit", ANY)),
        ({"activity": "edit", "activity_since": began, "state": "idle"}, (None, None)),
    ):
        r = await live.sync(made["credential"], full(row(**over)))
        assert r.status_code == 200 and "activity" in r.json()["takes"], r.text
        got = (await live.get_list(await live.device(live.admin_id))).json()["sessions"][0]
        assert (got["activity"], got["activity_since"]) == shown, over
        assert (got["activity_since"] or "") < "2999"


@pytest.mark.asyncio
async def test_what_a_silent_machine_did_is_not_shown(live, clock):
    made = await live.collector(live.admin)
    await live.sync(made["credential"], full(row(activity="command")))
    clock.t += 300
    got = (await live.get_list(await live.device(live.admin_id))).json()["sessions"][0]
    assert (got["online"], got["activity"]) == (False, None)
