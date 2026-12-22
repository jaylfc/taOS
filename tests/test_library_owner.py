"""Library items belong to the person who added them.

Real app, real AuthMiddleware and CSRF, signed-in sessions. The database is
written with the schema from before items had an owner, then used through the
routes.
"""
from __future__ import annotations

import io
import sqlite3
import time

import pytest
import pytest_asyncio

from httpx import ASGITransport, AsyncClient
from taos_test_csrf import csrf_event_hooks

def _add_member(app, name):
    auth = app.state.auth
    code = auth.add_user_invite(name, invited_by_username="admin")
    auth.complete_invite(username=name, invite_code=code, full_name=name,
                         email=f"{name}@t.local", password=f"{name}-pass-123")
    return auth.find_user(name)["id"]


def _session(app, uid):
    token = app.state.auth.create_session(user_id=uid, long_lived=True)
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test",
                       cookies={"taos_session": token}, event_hooks=csrf_event_hooks())


def _bearer(app, token):
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test",
                       headers={"Authorization": f"Bearer {token}"})


# library_items as an existing install has it, with no owner column.
OLD_SCHEMA = """
CREATE TABLE library_items (
    id TEXT PRIMARY KEY, kind TEXT NOT NULL,
    source_url TEXT NOT NULL DEFAULT '', title TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'pending', storage_path TEXT NOT NULL DEFAULT '',
    bytes INTEGER NOT NULL DEFAULT 0, meta_json TEXT NOT NULL DEFAULT '{}',
    created_at REAL NOT NULL, updated_at REAL NOT NULL,
    quality TEXT NOT NULL DEFAULT '', auto_download INTEGER NOT NULL DEFAULT 0,
    downloaded_at REAL, download_path TEXT NOT NULL DEFAULT '',
    download_bytes INTEGER NOT NULL DEFAULT 0
);
"""


@pytest_asyncio.fixture
async def w(client, monkeypatch):
    app = client._transport.app

    async def _no_processing(*args, **kwargs):
        return None

    # Both the upload and the reprocess route start this in the background.
    monkeypatch.setattr("tinyagentos.routes.library._ingest_task", _no_processing)

    data = app.state.data_dir
    files = data / "library" / "files"
    files.mkdir(parents=True, exist_ok=True)
    old_file = files / "old-report.txt"
    old_file.write_text("old")
    conn = sqlite3.connect(data / "library.db")
    conn.executescript(OLD_SCHEMA)
    now = time.time()
    conn.execute(
        "INSERT INTO library_items (id, kind, title, status, storage_path, bytes,"
        " created_at, updated_at) VALUES ('old1', 'text', 'old-report', 'ready', ?, 3, ?, ?)",
        (str(old_file), now, now),
    )
    conn.commit()
    conn.close()
    app.state.library_store = None

    alice, bob = _add_member(app, "alice"), _add_member(app, "bob")
    admin = app.state.auth.find_user("admin")["id"]
    app.state._startup_complete = True
    yield {"app": app, "alice": alice, "bob": bob, "admin": admin,
           "data": data, "old_file": old_file}
    store = getattr(app.state, "library_store", None)
    if store is not None:
        await store.close()


def _as(w, who):
    app = w["app"]
    if who == "host":
        return _bearer(app, app.state.auth.get_local_token())
    return _session(app, w[who])


async def _upload(w, who, name, body=b"hello"):
    async with _as(w, who) as c:
        resp = await c.post("/api/library/ingest",
                            files={"file": (name, io.BytesIO(body), "text/plain")})
    assert resp.status_code == 202, resp.text
    return resp.json()["item_id"]


async def _titles(w, who):
    async with _as(w, who) as c:
        resp = await c.get("/api/library/items")
    assert resp.status_code == 200, resp.text
    return sorted(i["title"] for i in resp.json()["items"])


async def _seed_details(w, item_id):
    """Give an item everything that can carry a file location."""
    store = w["app"].state.library_store
    inside = str(w["data"] / "library" / "files" / "secret.bin")
    await store.update_item(item_id, download_path=inside, status="error",
                            meta_json={"error": f"Source file not found: {inside}",
                                       "nested": [{"thumbnail": inside}]})
    await store.add_artifact(item_id, "thumbnail", path=inside, meta={"thumbnail": inside})
    await store.add_artifact(item_id, "metadata", path="https://example.test/v")
    job = await store.create_job(item_id, "heavy_download")
    await store.update_job(job, state="error", error=f"cannot write {inside}")
    return job


@pytest.mark.asyncio
async def test_member_lists_only_their_own_items(w):
    await _upload(w, "alice", "alice.txt")
    await _upload(w, "bob", "bob.txt")
    assert await _titles(w, "alice") == ["alice.txt"]
    assert await _titles(w, "bob") == ["bob.txt"]
    # An agent's own token sees what its owner sees, not the whole library.
    app = w["app"]
    reg = app.state.agent_registry
    if reg._db is None:
        await reg.init()
    rec = await reg.register(framework="openclaw", display_name="alice-agent",
                             handle="alice-agent", user_id=w["alice"])
    app.state.config.agents.append(
        {"name": "alice-agent", "registry_canonical_id": rec["canonical_id"]})
    token = app.state.auth.mint_agent_local_token("alice-agent")
    async with _bearer(app, token) as c:
        items = (await c.get("/api/library/items")).json()["items"]
    assert [i["title"] for i in items] == ["alice.txt"]


@pytest.mark.asyncio
@pytest.mark.parametrize("who", ["admin", "host"])
async def test_admin_keeps_everything_including_old_items(w, who):
    await _upload(w, "alice", "alice.txt")
    assert await _titles(w, who) == ["alice.txt", "old-report"]
    async with _as(w, who) as c:
        detail = (await c.get("/api/library/items/old1")).json()
        assert detail["item"]["storage_path"] == str(w["old_file"])
        assert (await c.delete("/api/library/items/old1")).status_code == 200
    assert not w["old_file"].exists()


@pytest.mark.asyncio
async def test_old_items_are_not_shown_to_members_after_upgrade(w):
    assert await _titles(w, "alice") == []
    async with _as(w, "alice") as c:
        assert (await c.get("/api/library/items/old1")).status_code == 404
        assert (await c.delete("/api/library/items/old1")).status_code == 404
    assert w["old_file"].exists()
    # Opening the upgraded database a second time is clean.
    await w["app"].state.library_store.close()
    w["app"].state.library_store = None
    assert await _titles(w, "admin") == ["old-report"]


@pytest.mark.asyncio
@pytest.mark.parametrize("method,suffix", [
    ("GET", ""), ("DELETE", ""), ("POST", "/reprocess"),
    ("POST", "/download"), ("GET", "/download/status"),
])
async def test_another_persons_item_answers_like_an_unknown_one(w, method, suffix):
    item = await _upload(w, "bob", "bob.txt")
    await _seed_details(w, item)
    store = w["app"].state.library_store
    await store.update_item(item, kind="url:youtube")
    before = await store.get_item(item)
    async with _as(w, "alice") as c:
        resp = await c.request(method, f"/api/library/items/{item}{suffix}")
    assert resp.status_code == 404, resp.text
    assert resp.json() == {"error": f"Item {item!r} not found"}
    assert await store.get_item(item) == before
    assert len(await store.get_artifacts(item)) == 2


@pytest.mark.asyncio
async def test_jobs_and_usage_are_scoped(w):
    theirs = await _upload(w, "bob", "bob-private.txt", b"x" * 50)
    job = await _seed_details(w, theirs)
    await _upload(w, "alice", "alice.txt", b"x" * 7)
    async with _as(w, "alice") as c:
        assert (await c.get("/api/library/jobs")).json() == {"jobs": [], "count": 0}
        assert (await c.post(f"/api/library/jobs/{job}/retry")).status_code == 404
        usage = (await c.get("/api/library/usage")).json()
    assert [i["title"] for i in usage["items"]] == ["alice.txt"]
    assert usage["total_count"] == 1 and usage["total_bytes"] == 7
    assert usage["by_kind"] == {"text": {"count": 1, "bytes": 7}}
    async with _as(w, "admin") as c:
        assert (await c.get("/api/library/jobs")).json()["count"] == 1
        assert (await c.get("/api/library/usage")).json()["total_count"] == 3
    async with _as(w, "bob") as c:
        assert (await c.post(f"/api/library/jobs/{job}/retry")).status_code == 200


@pytest.mark.asyncio
async def test_member_responses_carry_no_file_locations(w):
    item = await _upload(w, "alice", "alice.txt")
    await _seed_details(w, item)
    base = str(w["data"])
    async with _as(w, "alice") as c:
        for url in ("/api/library/items", f"/api/library/items/{item}",
                    f"/api/library/items/{item}/download/status",
                    "/api/library/jobs", "/api/library/usage"):
            resp = await c.get(url)
            assert resp.status_code == 200, (url, resp.text)
            assert base not in resp.text, url
        detail = (await c.get(f"/api/library/items/{item}")).json()
        status = (await c.get(f"/api/library/items/{item}/download/status")).json()
    assert detail["item"]["storage_path"] == "" == detail["item"]["download_path"]
    assert sorted(a["path"] for a in detail["artifacts"]) == ["", "https://example.test/v"]
    assert status["downloaded"] is True and status["download_path"] == ""
    async with _as(w, "admin") as c:
        assert base in (await c.get(f"/api/library/items/{item}")).text


@pytest.mark.asyncio
async def test_device_upload_belongs_to_the_device_owner(w):
    device = await w["app"].state.device_store.register(
        user_id=w["alice"], platform="ios", display_name="phone")
    async with _bearer(w["app"], device["scoped_token"]) as c:
        resp = await c.post("/api/library/ingest", data={"url": "https://example.test/a"})
    assert resp.status_code == 202, resp.text
    assert await _titles(w, "alice") == ["https://example.test/a"]
    assert await _titles(w, "bob") == []
