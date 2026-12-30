"""Sharing a note with a person, and the names a note carries."""

import pytest

from .test_notes_routes import client, two_user_clients  # noqa: F401


@pytest.mark.asyncio
@pytest.mark.parametrize("by", ["id", "username", "email"])
async def test_a_person_is_found_by_id_username_or_email(two_user_clients, monkeypatch, by):  # noqa: F811
    alice, bob, app = two_user_clients
    bob_id = app.state.auth.find_user("bob")["id"]
    if by == "email":
        users = app.state.auth._read_users()
        next(u for u in users["users"] if u["id"] == bob_id)["email"] = "Bob@example.com"
        monkeypatch.setattr(app.state.auth, "_read_users", lambda: users)
    person = app.state.auth.get_user_by_id(bob_id)
    doc_id = (await alice.post("/api/notes", json={"title": "Shared"})).json()["id"]
    resp = await alice.post(
        f"/api/notes/{doc_id}/members", json={"member_type": "user", "member_id": person[by], "permission": "viewer"}
    )
    assert resp.status_code == 200
    row = next(m for m in resp.json() if m["member_id"] == bob_id)
    assert row["name"] == (person["full_name"] or person["username"])
    assert (await bob.get(f"/api/notes/{doc_id}")).json()["access"] == "viewer"


@pytest.mark.asyncio
@pytest.mark.parametrize("who", ["nobody@example.com", "nobody", "", " "])
async def test_sharing_with_an_unknown_person_is_refused(client, who):  # noqa: F811
    doc_id = (await client.post("/api/notes", json={"title": "N"})).json()["id"]
    before = (await client.get(f"/api/notes/{doc_id}/members")).json()
    resp = await client.post(f"/api/notes/{doc_id}/members", json={"member_type": "user", "member_id": who})
    assert (resp.status_code, resp.json()) == (404, {"error": "person not found"})
    assert (await client.get(f"/api/notes/{doc_id}/members")).json() == before


@pytest.mark.asyncio
async def test_a_note_and_its_history_carry_names(two_user_clients):  # noqa: F811
    alice, bob, app = two_user_clients
    bob_id = app.state.auth.find_user("bob")["id"]
    person = app.state.auth.get_user_by_id(bob_id)
    name = person["full_name"] or person["username"]
    doc_id = (await alice.post("/api/notes", json={"title": "Shared"})).json()["id"]
    assert (await alice.get(f"/api/notes/{doc_id}")).json()["access"] == "owner"
    await alice.post(f"/api/notes/{doc_id}/members", json={"member_type": "user", "member_id": bob_id})
    await alice.post(f"/api/notes/{doc_id}/members", json={"member_type": "agent", "member_id": "atlas"})
    entry = (await bob.post(f"/api/notes/{doc_id}/entries", json={"text": "hello"})).json()

    doc = (await bob.get(f"/api/notes/{doc_id}")).json()
    assert doc["access"] == "contributor"
    assert (doc["entries"][0]["author"], doc["entries"][0]["author_name"]) == (bob_id, name)
    assert {m["member_id"]: m["name"] for m in doc["members"]}["atlas"] == "atlas"
    versions = (await bob.get(f"/api/notes/{doc_id}/entries/{entry['id']}/history")).json()
    assert [v["editor_name"] for v in versions] == [name]


@pytest.mark.asyncio
async def test_an_email_of_two_people_is_refused(two_user_clients, monkeypatch):  # noqa: F811
    alice, _bob, app = two_user_clients
    auth = app.state.auth
    people = [{**u, "email": "same@example.com"} for u in auth.list_users()]
    monkeypatch.setattr(auth, "list_users", lambda: people)
    doc_id = (await alice.post("/api/notes", json={"title": "Shared"})).json()["id"]
    resp = await alice.post(f"/api/notes/{doc_id}/members", json={"member_type": "user", "member_id": "Same@example.com"})
    assert resp.status_code == 409
    assert "more than one person" in resp.json()["error"]
    assert len((await alice.get(f"/api/notes/{doc_id}/members")).json()) == 1  # only the owner


@pytest.mark.asyncio
async def test_sharing_again_does_not_change_the_rights(two_user_clients):  # noqa: F811
    alice, _bob, app = two_user_clients
    bob = app.state.auth.find_user("bob")
    doc_id = (await alice.post("/api/notes", json={"title": "Shared"})).json()["id"]
    url = f"/api/notes/{doc_id}/members"
    first = await alice.post(url, json={"member_type": "user", "member_id": bob["id"], "permission": "editor"})
    assert first.status_code == 200
    again = await alice.post(url, json={"member_type": "user", "member_id": "bob", "permission": "viewer"})
    assert again.status_code == 409
    assert again.json() == {"error": "this person has access already"}
    assert [m["permission"] for m in (await alice.get(url)).json() if m["member_id"] == bob["id"]] == ["editor"]
