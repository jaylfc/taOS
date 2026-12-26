"""Route tests for /api/calendar/*."""
from __future__ import annotations

import pytest
import pytest_asyncio
from datetime import datetime, timezone
from httpx import ASGITransport, AsyncClient

from taos_test_csrf import csrf_event_hooks


async def _init_calendar_store(app):
    """The ``client`` fixture does not run the app's start-up, so open the store here."""
    from tinyagentos.calendar_store import CalendarStore

    if getattr(app.state, "calendar_store", None) is None:
        app.state.calendar_store = CalendarStore(app.state.data_dir / "calendar.db")
    if app.state.calendar_store._db is None:
        await app.state.calendar_store.init()


@pytest.mark.asyncio
async def test_store_is_open_after_the_real_start(app):
    """The app itself must open the calendar store: without it every request ends in a 500."""
    async with app.router.lifespan_context(app):
        assert await app.state.calendar_store.list_calendars("someone") is not None


@pytest_asyncio.fixture
async def client(client, app):
    """The shared client, with the calendar store open and closed around the test."""
    await _init_calendar_store(app)
    yield client
    await app.state.calendar_store.close()


@pytest.mark.asyncio
async def test_calendar_crud(client, app):
    await _init_calendar_store(app)
    # Create calendar
    resp = await client.post(
        "/api/calendar/calendars",
        json={"name": "Personal", "color": "#3b82f6", "is_default": True},
    )
    assert resp.status_code == 200, resp.text
    cal = resp.json()
    cal_id = cal["id"]
    assert cal["name"] == "Personal"
    assert cal["is_default"] is True

    # List calendars
    resp = await client.get("/api/calendar/calendars")
    assert resp.status_code == 200
    cals = resp.json()
    assert len(cals) == 1
    assert cals[0]["id"] == cal_id

    # Get calendar
    resp = await client.get(f"/api/calendar/calendars/{cal_id}")
    assert resp.status_code == 200
    assert resp.json()["name"] == "Personal"

    # Update calendar
    resp = await client.patch(
        f"/api/calendar/calendars/{cal_id}",
        json={"name": "Updated", "color": "#ef4444"},
    )
    assert resp.status_code == 200
    assert resp.json()["name"] == "Updated"
    assert resp.json()["color"] == "#ef4444"

    # Delete calendar
    resp = await client.delete(f"/api/calendar/calendars/{cal_id}")
    assert resp.status_code == 200
    resp = await client.get("/api/calendar/calendars")
    assert len(resp.json()) == 0


@pytest.mark.asyncio
async def test_event_crud(client, app):
    await _init_calendar_store(app)
    # Create calendar first
    resp = await client.post(
        "/api/calendar/calendars", json={"name": "Cal", "is_default": True}
    )
    cal_id = resp.json()["id"]

    now = datetime.now(timezone.utc)
    start = now.replace(hour=9, minute=0, second=0, microsecond=0).isoformat()
    end = now.replace(hour=10, minute=0, second=0, microsecond=0).isoformat()

    # Create event
    resp = await client.post(
        "/api/calendar/events",
        json={
            "title": "Meeting",
            "start": start,
            "end": end,
            "calendar_id": cal_id,
            "location": "Room A",
            "notes": "Discuss project",
            "attendees": [{"name": "Alice", "email": "alice@example.com", "status": "pending"}],
        },
    )
    assert resp.status_code == 200, resp.text
    evt = resp.json()
    evt_id = evt["id"]
    assert evt["title"] == "Meeting"
    assert evt["location"] == "Room A"
    assert len(evt["attendees"]) == 1

    # List events
    resp = await client.get(
        "/api/calendar/events",
        params={"start": start, "end": end, "calendar_id": cal_id},
    )
    assert resp.status_code == 200, resp.text
    events = resp.json()
    assert len(events) == 1
    assert events[0]["id"] == evt_id

    # Get event
    resp = await client.get(f"/api/calendar/events/{evt_id}")
    assert resp.status_code == 200
    assert resp.json()["title"] == "Meeting"

    # Update event
    new_start = now.replace(hour=11, minute=0, second=0, microsecond=0).isoformat()
    new_end = now.replace(hour=12, minute=0, second=0, microsecond=0).isoformat()
    resp = await client.patch(
        f"/api/calendar/events/{evt_id}",
        json={"title": "Updated Meeting", "start": new_start, "end": new_end},
    )
    assert resp.status_code == 200
    assert resp.json()["title"] == "Updated Meeting"
    assert resp.json()["start"] == datetime.fromisoformat(new_start).timestamp()

    # Move event via /move endpoint (shift_days)
    resp = await client.post(
        f"/api/calendar/events/{evt_id}/move",
        json={"shift_days": 7},
    )
    assert resp.status_code == 200
    moved = resp.json()
    # Should be shifted by 7 days
    expected_start = datetime.fromisoformat(new_start).timestamp() + 7 * 86400
    assert abs(moved["start"] - expected_start) < 1

    # Delete event (soft)
    resp = await client.delete(f"/api/calendar/events/{evt_id}")
    assert resp.status_code == 200
    assert resp.json()["status"] == "deleted"

    # Not in normal list (query with wide range to catch moved event)
    wide_start = now.replace(hour=0, minute=0, second=0, microsecond=0).isoformat()
    wide_end = now.replace(hour=23, minute=59, second=59, microsecond=0).isoformat()
    # Add 8 days to cover the moved event
    from datetime import timedelta
    wide_end_dt = datetime.fromisoformat(wide_end) + timedelta(days=8)
    wide_end = wide_end_dt.isoformat()
    
    resp = await client.get("/api/calendar/events", params={"start": wide_start, "end": wide_end})
    assert len(resp.json()) == 0

    # But in include_deleted
    resp = await client.get(
        "/api/calendar/events", params={"start": wide_start, "end": wide_end, "include_deleted": "true"}
    )
    assert len(resp.json()) == 1
    assert resp.json()[0]["deleted"] is True

    # Restore event
    resp = await client.post(f"/api/calendar/events/{evt_id}/restore")
    assert resp.status_code == 200
    assert resp.json()["status"] == "restored"

    resp = await client.get("/api/calendar/events", params={"start": wide_start, "end": wide_end})
    assert len(resp.json()) == 1


@pytest.mark.asyncio
async def test_event_timezone_handling(client, app):
    await _init_calendar_store(app)
    # Create calendar
    resp = await client.post(
        "/api/calendar/calendars", json={"name": "Cal", "is_default": True}
    )
    cal_id = resp.json()["id"]

    # Must have timezone - naive datetime should fail
    resp = await client.post(
        "/api/calendar/events",
        json={
            "title": "Bad TZ",
            "start": "2024-01-01T09:00:00",  # no timezone
            "end": "2024-01-01T10:00:00",
            "calendar_id": cal_id,
        },
    )
    assert resp.status_code == 400
    assert "timezone" in resp.json()["error"]

    # Valid with timezone
    resp = await client.post(
        "/api/calendar/events",
        json={
            "title": "Good TZ",
            "start": "2024-01-01T09:00:00+00:00",
            "end": "2024-01-01T10:00:00+00:00",
            "calendar_id": cal_id,
        },
    )
    assert resp.status_code == 200


@pytest.mark.asyncio
async def test_user_isolation(client, app):
    await _init_calendar_store(app)
    # Create second user via invite flow
    invite_code = app.state.auth.add_user_invite("user2", "admin")
    app.state.auth.complete_invite("user2", invite_code, "user2", "", "testpass1")
    rec2 = app.state.auth.find_user("user2")
    token2 = app.state.auth.create_session(user_id=rec2["id"], long_lived=True)

    transport = ASGITransport(app=app)
    client2 = AsyncClient(
        transport=transport,
        base_url="http://test",
        cookies={"taos_session": token2},
        event_hooks=csrf_event_hooks(),
    )

    # User 1 creates calendar and event
    resp = await client.post(
        "/api/calendar/calendars", json={"name": "User1 Cal", "is_default": True}
    )
    cal1_id = resp.json()["id"]

    now = datetime.now(timezone.utc)
    start = now.replace(hour=9, minute=0, second=0, microsecond=0).isoformat()
    end = now.replace(hour=10, minute=0, second=0, microsecond=0).isoformat()

    resp = await client.post(
        "/api/calendar/events",
        json={"title": "User1 Event", "start": start, "end": end, "calendar_id": cal1_id},
    )
    resp.json()["id"]

    # User 2 creates their own
    resp = await client2.post(
        "/api/calendar/calendars", json={"name": "User2 Cal", "is_default": True}
    )
    cal2_id = resp.json()["id"]

    resp = await client2.post(
        "/api/calendar/events",
        json={"title": "User2 Event", "start": start, "end": end, "calendar_id": cal2_id},
    )

    # User 1 sees only their data
    resp = await client.get("/api/calendar/calendars")
    assert len(resp.json()) == 1
    assert resp.json()[0]["name"] == "User1 Cal"

    resp = await client.get("/api/calendar/events", params={"start": start, "end": end})
    assert len(resp.json()) == 1
    assert resp.json()[0]["title"] == "User1 Event"

    # User 2 sees only their data
    resp = await client2.get("/api/calendar/calendars")
    assert len(resp.json()) == 1
    assert resp.json()[0]["name"] == "User2 Cal"

    resp = await client2.get("/api/calendar/events", params={"start": start, "end": end})
    assert len(resp.json()) == 1
    assert resp.json()[0]["title"] == "User2 Event"

    # Cross-access should 404
    resp = await client.get(f"/api/calendar/calendars/{cal2_id}")
    assert resp.status_code == 404

    await client2.aclose()


@pytest.mark.asyncio
async def test_attendee_validation(client, app):
    await _init_calendar_store(app)
    # Create calendar
    resp = await client.post(
        "/api/calendar/calendars", json={"name": "Cal", "is_default": True}
    )
    cal_id = resp.json()["id"]

    now = datetime.now(timezone.utc)
    start = now.replace(hour=9, minute=0, second=0, microsecond=0).isoformat()
    end = now.replace(hour=10, minute=0, second=0, microsecond=0).isoformat()

    # Missing name/email should fail
    resp = await client.post(
        "/api/calendar/events",
        json={
            "title": "Test",
            "start": start,
            "end": end,
            "calendar_id": cal_id,
            "attendees": [{"name": "Alice"}],  # missing email
        },
    )
    assert resp.status_code == 400
    assert "attendee" in resp.json()["error"]

    # Valid attendee
    resp = await client.post(
        "/api/calendar/events",
        json={
            "title": "Test",
            "start": start,
            "end": end,
            "calendar_id": cal_id,
            "attendees": [{"name": "Alice", "email": "alice@example.com"}],
        },
    )
    assert resp.status_code == 200
    assert resp.json()["attendees"][0]["status"] == "pending"  # default


@pytest.mark.asyncio
async def test_move_event_shift_days(client, app):
    """Test the one-click Move to Next Week feature (shift_days=7)."""
    await _init_calendar_store(app)
    # Create calendar
    resp = await client.post(
        "/api/calendar/calendars", json={"name": "Cal", "is_default": True}
    )
    cal_id = resp.json()["id"]

    now = datetime.now(timezone.utc)
    start = now.replace(hour=9, minute=0, second=0, microsecond=0).isoformat()
    end = now.replace(hour=10, minute=0, second=0, microsecond=0).isoformat()

    resp = await client.post(
        "/api/calendar/events",
        json={"title": "Weekly", "start": start, "end": end, "calendar_id": cal_id},
    )
    evt_id = resp.json()["id"]
    original_start = resp.json()["start"]

    # Move to next week
    resp = await client.post(
        f"/api/calendar/events/{evt_id}/move",
        json={"shift_days": 7},
    )
    assert resp.status_code == 200
    moved = resp.json()
    assert abs(moved["start"] - (original_start + 7 * 86400)) < 1


async def _new_event(client, start="2026-12-22T09:00:00+00:00", end="2026-12-22T10:00:00+00:00"):
    cal = (await client.post("/api/calendar/calendars", json={"name": "C"})).json()
    resp = await client.post(
        "/api/calendar/events",
        json={"calendar_id": cal["id"], "title": "T", "start": start, "end": end},
    )
    assert resp.status_code == 200, resp.text
    return resp.json()


@pytest.mark.asyncio
async def test_an_agent_does_not_get_its_owners_calendar(client, app):
    """There is no calendar permission for agents yet, so an agent gets 403."""
    evt = await _new_event(client)
    registry = app.state.agent_registry
    if getattr(registry, "_db", None) is None:
        await registry.init()
    rec = await registry.register(framework="none", display_name="helper", user_id=evt["user_id"])
    app.state.config.agents.append(
        {"name": "helper", "host": "", "qmd_index": "helper", "registry_canonical_id": rec["canonical_id"]}
    )
    token = app.state.auth.mint_agent_local_token("helper", rec["canonical_id"])
    async with AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://test",
        headers={"Authorization": f"Bearer {token}"},
    ) as agent:
        for method, path in (
            ("GET", "/api/calendar/calendars"),
            ("GET", f"/api/calendar/events/{evt['id']}"),
            ("DELETE", f"/api/calendar/events/{evt['id']}"),
        ):
            resp = await agent.request(method, path)
            assert resp.status_code == 403, f"{method} {path}: {resp.status_code} {resp.text}"
    assert (await client.get(f"/api/calendar/events/{evt['id']}")).status_code == 200


@pytest.mark.asyncio
async def test_a_patch_of_one_end_is_checked_against_the_other(client):
    evt = await _new_event(client)
    url = f"/api/calendar/events/{evt['id']}"
    resp = await client.patch(url, json={"start": "2026-12-22T11:00:00+00:00"})
    assert resp.status_code == 400, resp.text
    resp = await client.patch(url, json={"end": "2026-12-22T12:00:00+00:00"})
    assert resp.status_code == 200, resp.text


@pytest.mark.asyncio
async def test_a_colour_must_be_hex(client):
    for bad in ("#ggg", "#zzzzzz", "red"):
        resp = await client.post("/api/calendar/calendars", json={"name": "C", "color": bad})
        assert resp.status_code == 422, bad
    cal = (await client.post("/api/calendar/calendars", json={"name": "C", "color": "#FFF"})).json()
    resp = await client.patch(f"/api/calendar/calendars/{cal['id']}", json={"color": "#ggg"})
    assert resp.status_code == 422


@pytest.mark.asyncio
async def test_deleting_a_calendar_that_has_events_answers_409(client):
    evt = await _new_event(client)
    cal = f"/api/calendar/calendars/{evt['calendar_id']}"
    assert (await client.delete(cal)).status_code == 409
    await client.delete(f"/api/calendar/events/{evt['id']}")
    assert (await client.delete(cal)).status_code == 200
    resp = await client.post(f"/api/calendar/events/{evt['id']}/restore")
    assert resp.status_code == 409, resp.text


# -------------------------------------------------------------------
# 1) patch_calendar must 404 when the calendar is gone by the time
#    update_calendar runs (deleted between the check and the update).
# -------------------------------------------------------------------

@pytest.mark.asyncio
async def test_patching_a_calendar_deleted_between_check_and_update_answers_404(client, app, monkeypatch):
    await _init_calendar_store(app)
    resp = await client.post("/api/calendar/calendars", json={"name": "C", "is_default": True})
    assert resp.status_code == 200, resp.text
    cal_id = resp.json()["id"]

    async def fake_update(*args, **kwargs):
        return None  # the calendar was deleted between the get check and the update

    monkeypatch.setattr(app.state.calendar_store, "update_calendar", fake_update)

    resp = await client.patch(f"/api/calendar/calendars/{cal_id}", json={"name": "Renamed"})
    assert resp.status_code == 404, resp.text


# -------------------------------------------------------------------
# 2) shift_days is bounded; start/end are validated in create and update.
# -------------------------------------------------------------------

@pytest.mark.asyncio
async def test_shift_days_out_of_range_is_422(client, app):
    await _init_calendar_store(app)
    evt = await _new_event(client)
    url = f"/api/calendar/events/{evt['id']}/move"
    for bad in (-36501, 36501):
        resp = await client.post(url, json={"shift_days": bad})
        assert resp.status_code == 422, f"{bad}: {resp.status_code} {resp.text}"
    for good in (-36500, 36500):
        resp = await client.post(url, json={"shift_days": good})
        assert resp.status_code == 200, f"{good}: {resp.status_code} {resp.text}"


@pytest.mark.asyncio
async def test_shift_event_store_error_turns_into_400(client, app, monkeypatch):
    await _init_calendar_store(app)
    evt = await _new_event(client)
    url = f"/api/calendar/events/{evt['id']}/move"

    async def fake_shift(*args, **kwargs):
        raise ValueError("shift_days must be between -36500 and 36500")

    monkeypatch.setattr(app.state.calendar_store, "shift_event", fake_shift)
    resp = await client.post(url, json={"shift_days": 7})
    assert resp.status_code == 400, resp.text


@pytest.mark.asyncio
async def test_create_event_rejects_out_of_range_window(client, app):
    await _init_calendar_store(app)
    cal = (await client.post("/api/calendar/calendars", json={"name": "C"})).json()
    cal_id = cal["id"]
    for start, end in (
        ("1899-12-31T23:59:59+00:00", "1900-01-01T00:00:00+00:00"),  # start before 1900
        ("2200-12-31T23:59:59+00:00", "2201-01-01T00:00:00+00:00"),  # end after 2200
        ("2026-12-22T10:00:00+00:00", "2026-12-22T09:00:00+00:00"),  # end before start
    ):
        resp = await client.post(
            "/api/calendar/events",
            json={"title": "T", "start": start, "end": end, "calendar_id": cal_id},
        )
        assert resp.status_code == 400, f"{start} -> {end}: {resp.status_code} {resp.text}"
    resp = await client.post(
        "/api/calendar/events",
        json={"title": "T", "start": "1900-01-01T00:00:00+00:00", "end": "2200-12-31T23:59:59+00:00", "calendar_id": cal_id},
    )
    assert resp.status_code == 200, resp.text


@pytest.mark.asyncio
async def test_update_event_rejects_out_of_range_window(client, app):
    await _init_calendar_store(app)
    evt = await _new_event(client)
    url = f"/api/calendar/events/{evt['id']}"
    for patch in (
        {"start": "1899-12-31T23:59:59+00:00"},
        {"end": "2201-01-01T00:00:00+00:00"},
        {"start": "2026-12-22T10:00:00+00:00", "end": "2026-12-22T09:00:00+00:00"},
    ):
        resp = await client.patch(url, json=patch)
        assert resp.status_code == 400, f"{patch}: {resp.status_code} {resp.text}"


# -------------------------------------------------------------------
# 3) _people_only refuses every kind of agent: agent_token,
#    agent_bound_name and registry_jwt.  Each condition is exercised
#    with a real client request, for a read (GET /api/calendar/calendars)
#    and for a write (POST /api/calendar/calendars or PATCH on an event).
#    Every route in this router runs _people_only, so an agent is refused
#    calendar access end to end.  The per-condition proof runs (each
#    condition removed from _people_only one at a time) are in the PR
#    body.
# -------------------------------------------------------------------


async def _agent_tokens(app, client):
    """Register an agent and return (agent local token, registry JWT, event id)."""
    await _init_calendar_store(app)
    evt = await _new_event(client)
    registry = app.state.agent_registry
    if getattr(registry, "_db", None) is None:
        await registry.init()
    rec = await registry.register(framework="none", display_name="helper", user_id=evt["user_id"])
    app.state.config.agents.append(
        {"name": "helper", "host": "", "qmd_index": "helper", "registry_canonical_id": rec["canonical_id"]}
    )
    agent_token = app.state.auth.mint_agent_local_token("helper", rec["canonical_id"])
    from tinyagentos.agent_registry_store import mint_registry_token

    priv, _pub = app.state.agent_registry_keypair
    registry_jwt = mint_registry_token(rec["canonical_id"], priv, user_id=evt["user_id"], framework="none")
    return agent_token, registry_jwt, evt


@pytest.mark.asyncio
async def test_agent_token_refuses_calendar_read_and_write(client, app):
    """A per-agent local token (via == "agent_token") is refused calendar read and write."""
    agent_token, _registry_jwt, _evt = await _agent_tokens(app, client)
    async with AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://test",
        headers={"Authorization": f"Bearer {agent_token}"},
        event_hooks=csrf_event_hooks(),
    ) as agent:
        resp = await agent.get("/api/calendar/calendars")
        assert resp.status_code == 403, resp.text
        resp = await agent.post("/api/calendar/calendars", json={"name": "Helper Cal"})
        assert resp.status_code == 403, resp.text


@pytest.mark.asyncio
async def test_bound_agent_name_refuses_calendar_read_and_write(client, app):
    """An agent bound by name (agent_bound_name) is refused calendar read
    and write.  A per-agent token is bound to its agent's name, so the
    bound name is one of the refusing signals."""
    agent_token, _registry_jwt, evt = await _agent_tokens(app, client)
    async with AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://test",
        headers={"Authorization": f"Bearer {agent_token}"},
        event_hooks=csrf_event_hooks(),
    ) as agent:
        resp = await agent.get("/api/calendar/calendars")
        assert resp.status_code == 403, resp.text
        resp = await agent.patch(
            f"/api/calendar/events/{evt['id']}", json={"title": "Hacked"}
        )
        assert resp.status_code == 403, resp.text


@pytest.mark.asyncio
async def test_registry_jwt_refuses_calendar_read_and_write(client, app):
    """An agent bearing a registry JWT (via.startswith("registry_jwt"))
    is refused calendar read and write.  Calendar routes are not on the
    registry-JWT allowlist, so the auth gate refuses these requests with
    401 before the calendar router runs; _people_only's registry_jwt
    branch is defence in depth."""
    _agent_token, registry_jwt, _evt = await _agent_tokens(app, client)
    async with AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://test",
        headers={"Authorization": f"Bearer {registry_jwt}"},
        event_hooks=csrf_event_hooks(),
    ) as agent:
        resp = await agent.get("/api/calendar/calendars")
        assert resp.status_code == 401, resp.text
        resp = await agent.post("/api/calendar/calendars", json={"name": "Helper Cal"})
        assert resp.status_code == 401, resp.text

