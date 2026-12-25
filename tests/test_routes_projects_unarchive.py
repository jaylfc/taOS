"""Bringing an archived project back: POST /api/projects/{id}/unarchive."""

import pytest
from httpx import AsyncClient


@pytest.mark.asyncio
async def test_unarchive_returns_the_project_to_the_active_list(client):
    resp = await client.post("/api/projects", json={"name": "ToUnarchive", "slug": "tounarchive"})
    pid = resp.json()["id"]
    # Archive it first
    await client.post(f"/api/projects/{pid}/archive")
    # Now unarchive it
    resp = await client.post(f"/api/projects/{pid}/unarchive")
    assert resp.status_code == 200
    assert resp.json()["status"] == "active"
    listed = (await client.get("/api/projects", params={"status": "active"})).json()["items"]
    assert pid in [p["id"] for p in listed]
    activity = (await client.get(f"/api/projects/{pid}/activity")).json()["items"]
    assert "project.unarchived" in [entry["kind"] for entry in activity]


@pytest.mark.asyncio
async def test_unarchive_clears_archived_at_and_keeps_cards(client):
    pid = (await client.post("/api/projects", json={"name": "Cards", "slug": "cards"})).json()["id"]
    # Create a card first
    t = (await client.post(f"/api/projects/{pid}/tasks", json={"title": "T"})).json()
    # Archive the project
    await client.post(f"/api/projects/{pid}/archive")
    # Unarchive - should succeed on archived project
    resp = await client.post(f"/api/projects/{pid}/unarchive")
    assert resp.status_code == 200
    # Verify status is now active via response
    assert resp.json()["status"] == "active"
    # Verify archived_at is cleared
    assert resp.json()["archived_at"] is None
    # Verify the card still exists
    t2 = (await client.get(f"/api/projects/{pid}/tasks/{t['id']}")).json()
    assert t2["id"] == t["id"]


@pytest.mark.asyncio
async def test_unarchive_refuses_active_and_deleted_projects(client):
    # Active project should return 409
    pid = (await client.post("/api/projects", json={"name": "ActiveProj", "slug": "active-proj"})).json()["id"]
    resp = await client.post(f"/api/projects/{pid}/unarchive")
    assert resp.status_code == 409
    assert "not archived" in resp.json()["error"].lower()

    # Delete the project, then try unarchive - deleted should also return 409
    await client.post(f"/api/projects/{pid}/archive")
    await client.delete(f"/api/projects/{pid}")
    resp = await client.post(f"/api/projects/{pid}/unarchive")
    assert resp.status_code == 409
    assert "not archived" in resp.json()["error"].lower()


@pytest.mark.asyncio
async def test_unarchive_hides_the_project_from_others(client):
    # Create project as admin and unarchive it
    resp = await client.post("/api/projects", json={"name": "Hidden", "slug": "hidden"})
    pid = resp.json()["id"]

    # --- Test: non-admin non-owner cannot unarchive an archived project ---
    await client.post(f"/api/projects/{pid}/archive")
    # Set up a second user via invite flow (client fixture already configured admin)
    app = client._transport.app
    auth = app.state.auth
    code = auth.add_user_invite("unarchive-tester", "admin")
    auth.complete_invite("unarchive-tester", code, "Unarchive Tester", "", "testpass-unarchive")
    _record = auth.find_user("unarchive-tester")
    _uid = _record["id"] if _record else ""
    _token = auth.create_session(user_id=_uid, long_lived=True)
    from httpx import ASGITransport
    from taos_test_csrf import csrf_event_hooks
    transport = ASGITransport(app=app)
    async with AsyncClient(
        transport=transport,
        base_url="http://test",
        cookies={"taos_session": _token},
        event_hooks=csrf_event_hooks(),
    ) as second_client:
        # Non-admin non-owner should get 404 (existence-hiding gate)
        resp = await second_client.post(f"/api/projects/{pid}/unarchive")
        assert resp.status_code == 404
        assert "not found" in resp.json()["error"].lower()

    # --- Test: administrator who is not the owner can unarchive ---
    # Re-archive the project for the admin test
    await client.post(f"/api/projects/{pid}/archive")
    # Set up a second admin user via invite flow
    code2 = auth.add_user_invite("admin2", "admin")
    auth.complete_invite("admin2", code2, "Second Admin", "", "adminpass2")
    # Mark this user as admin so the _get_owned_project gate grants access
    users = auth._read_users()
    for u in users["users"]:
        if u["username"] == "admin2":
            u["is_admin"] = True
    auth._write_users(users)
    _record2 = auth.find_user("admin2")
    _uid2 = _record2["id"] if _record2 else ""
    _token2 = auth.create_session(user_id=_uid2, long_lived=True)
    transport2 = ASGITransport(app=app)
    async with AsyncClient(
        transport=transport2,
        base_url="http://test",
        cookies={"taos_session": _token2},
        event_hooks=csrf_event_hooks(),
    ) as admin2_client:
        # Admin who is not the owner should get 200
        resp = await admin2_client.post(f"/api/projects/{pid}/unarchive")
        assert resp.status_code == 200
        assert resp.json()["status"] == "active"

    # --- Verify admin (original client) can still see project in list ---
    resp = await client.get("/api/projects")
    assert resp.status_code == 200
    items = resp.json()["items"]
    assert any(p["id"] == pid for p in items)


@pytest.mark.asyncio
async def test_unarchive_never_undoes_a_delete_that_lands_in_between(client, monkeypatch):
    pid = (await client.post("/api/projects", json={"name": "Race", "slug": "race"})).json()["id"]
    await client.post(f"/api/projects/{pid}/archive")
    store = client._transport.app.state.project_store
    real = store.set_status

    async def delete_first(project_id, status, **kwargs):
        await real(project_id, "deleted")
        return await real(project_id, status, **kwargs)

    monkeypatch.setattr(store, "set_status", delete_first)
    resp = await client.post(f"/api/projects/{pid}/unarchive")
    assert resp.status_code == 409
    assert (await store.get_project(pid))["status"] == "deleted"
