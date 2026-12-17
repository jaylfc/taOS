"""Entry routes act only on entries that belong to the note in the path.

Every /api/notes/{doc_id}/entries/{entry_id}... route checks the caller's
role on doc_id. These tests pin that the entry must also belong to doc_id,
so a role on one note (even a note the caller owns) never reaches an entry
of another note.
"""
from __future__ import annotations

import pytest
import pytest_asyncio
import yaml
from httpx import ASGITransport, AsyncClient

from tinyagentos.app import create_app
from tinyagentos.notes.shared_docs_store import SharedDocsStore
from taos_test_csrf import csrf_event_hooks


def _make_config() -> dict:
    return {
        "server": {"host": "0.0.0.0", "port": 6969},
        "backends": [],
        "qmd": {"url": "http://localhost:7832"},
        "agents": [],
        "metrics": {"poll_interval": 30, "retention_days": 30},
    }


@pytest_asyncio.fixture
async def clients(tmp_path):
    """(alice, bob, app): alice is the first user (admin), bob a plain member."""
    (tmp_path / "config.yaml").write_text(yaml.dump(_make_config()))
    (tmp_path / ".setup_complete").touch()
    app = create_app(data_dir=tmp_path)
    store = SharedDocsStore(tmp_path / "shared_docs.db")
    await store.init()
    app.state.shared_docs_store = store

    auth = app.state.auth
    auth.setup_user("alice", "Alice", "", "alicepass")
    alice_token = auth.create_session(user_id=auth.find_user("alice")["id"], long_lived=True)
    invite = auth.add_user_invite("bob", "alice")
    auth.complete_invite("bob", invite, "bob", "", "bobpass123")
    bob_token = auth.create_session(user_id=auth.find_user("bob")["id"], long_lived=True)
    app.state._startup_complete = True

    transport = ASGITransport(app=app)
    async with AsyncClient(
        transport=transport, base_url="http://test",
        cookies={"taos_session": alice_token}, event_hooks=csrf_event_hooks(),
    ) as alice, AsyncClient(
        transport=transport, base_url="http://test",
        cookies={"taos_session": bob_token}, event_hooks=csrf_event_hooks(),
    ) as bob:
        yield alice, bob, app
    await store.close()


async def _alice_note_with_edited_entry(alice):
    doc = (await alice.post("/api/notes", json={"title": "Alice private"})).json()
    entry = (await alice.post(f"/api/notes/{doc['id']}/entries", json={"text": "original"})).json()
    r = await alice.patch(
        f"/api/notes/{doc['id']}/entries/{entry['id']}/text", json={"text": "second"}
    )
    assert r.status_code == 200
    return doc["id"], entry["id"]


async def _entry_text(app, doc_id, entry_id):
    doc = await app.state.shared_docs_store.get_doc(doc_id)
    return next((e["text"] for e in doc["entries"] if e["id"] == entry_id), None)


@pytest.mark.asyncio
async def test_cross_note_entry_edit_refused(clients):
    alice, bob, app = clients
    a_doc, a_entry = await _alice_note_with_edited_entry(alice)
    b_doc = (await bob.post("/api/notes", json={"title": "Bob own"})).json()["id"]

    r = await bob.patch(f"/api/notes/{b_doc}/entries/{a_entry}/text", json={"text": "pwned"})
    assert r.status_code in (403, 404)
    assert await _entry_text(app, a_doc, a_entry) == "second"
    revs = await app.state.shared_docs_store.list_revisions(a_entry)
    assert all(rv["editor_id"] != app.state.auth.find_user("bob")["id"] for rv in revs)


@pytest.mark.asyncio
async def test_cross_note_entry_delete_refused(clients):
    alice, bob, app = clients
    a_doc, a_entry = await _alice_note_with_edited_entry(alice)
    b_doc = (await bob.post("/api/notes", json={"title": "Bob own"})).json()["id"]

    r = await bob.delete(f"/api/notes/{b_doc}/entries/{a_entry}")
    assert r.status_code in (403, 404)
    assert await _entry_text(app, a_doc, a_entry) == "second"


@pytest.mark.asyncio
async def test_cross_note_revision_history_refused(clients):
    alice, bob, _app = clients
    _a_doc, a_entry = await _alice_note_with_edited_entry(alice)
    b_doc = (await bob.post("/api/notes", json={"title": "Bob own"})).json()["id"]

    r = await bob.get(f"/api/notes/{b_doc}/entries/{a_entry}/history")
    assert r.status_code in (403, 404)
    assert "editor_id" not in r.text
    for rev in (0, 1):
        r = await bob.get(f"/api/notes/{b_doc}/entries/{a_entry}/at/{rev}")
        assert r.status_code in (403, 404)
        assert "original" not in r.text and "second" not in r.text


@pytest.mark.asyncio
async def test_viewer_cannot_edit_or_delete_through_own_note(clients):
    """A viewer on alice's note who owns a note of their own still cannot
    edit or delete alice's entries by naming their own note in the path."""
    alice, bob, app = clients
    a_doc, a_entry = await _alice_note_with_edited_entry(alice)
    bob_id = app.state.auth.find_user("bob")["id"]
    r = await alice.post(
        f"/api/notes/{a_doc}/members",
        json={"member_type": "user", "member_id": bob_id, "permission": "viewer"},
    )
    assert r.status_code == 200
    b_doc = (await bob.post("/api/notes", json={"title": "Bob own"})).json()["id"]

    assert (await bob.patch(f"/api/notes/{a_doc}/entries/{a_entry}/text", json={"text": "x"})).status_code == 403
    assert (await bob.delete(f"/api/notes/{a_doc}/entries/{a_entry}")).status_code == 403
    assert (await bob.patch(f"/api/notes/{b_doc}/entries/{a_entry}/text", json={"text": "x"})).status_code in (403, 404)
    assert (await bob.delete(f"/api/notes/{b_doc}/entries/{a_entry}")).status_code in (403, 404)
    assert await _entry_text(app, a_doc, a_entry) == "second"
    # Reading history through the note bob can view is still allowed.
    assert (await bob.get(f"/api/notes/{a_doc}/entries/{a_entry}/history")).status_code == 200


@pytest.mark.asyncio
async def test_admin_entry_routes_still_bind_entry_to_note(clients):
    """Even an admin names the entry's own note; a mismatched pair is a 404."""
    alice, bob, app = clients
    b_doc = (await bob.post("/api/notes", json={"title": "Bob own"})).json()["id"]
    b_entry = (await bob.post(f"/api/notes/{b_doc}/entries", json={"text": "bob text"})).json()["id"]
    a_doc = (await alice.post("/api/notes", json={"title": "Alice"})).json()["id"]

    assert (await alice.delete(f"/api/notes/{a_doc}/entries/{b_entry}")).status_code == 404
    assert await _entry_text(app, b_doc, b_entry) == "bob text"
    assert (await alice.delete(f"/api/notes/{b_doc}/entries/{b_entry}")).status_code == 200


@pytest.mark.asyncio
async def test_unknown_entry_is_404(clients):
    alice, _bob, _app = clients
    a_doc = (await alice.post("/api/notes", json={"title": "Alice"})).json()["id"]
    assert (await alice.delete(f"/api/notes/{a_doc}/entries/ent-missing")).status_code == 404
    assert (await alice.get(f"/api/notes/{a_doc}/entries/ent-missing/history")).status_code == 404
