"""Library files, source rules and totals are kept per member.

Two members and an admin, signed in, through the real routes, ingest and
download pipeline. Only yt-dlp is replaced, by stubs that name files by video
id as the real one does.
"""
from __future__ import annotations

import asyncio
import io
import sqlite3
import time
from pathlib import Path

import pytest
import pytest_asyncio

from httpx import ASGITransport, AsyncClient
from taos_test_csrf import csrf_event_hooks
from test_library_owner import OLD_SCHEMA, _add_member, _bearer, _session

VIDEO = "vid123"
URL = f"https://www.youtube.com/watch?v={VIDEO}"
DOWNLOAD_BYTES = 20

# The artifacts table as an existing install has it.
OLD_ARTIFACTS = """
CREATE TABLE library_artifacts (
    id TEXT PRIMARY KEY,
    item_id TEXT NOT NULL REFERENCES library_items(id) ON DELETE CASCADE,
    kind TEXT NOT NULL, path TEXT NOT NULL DEFAULT '',
    meta_json TEXT NOT NULL DEFAULT '{}', created_at REAL NOT NULL
);
"""


@pytest.fixture(autouse=True)
def _stub_downloader(monkeypatch):
    async def fetch(url, media_dir):
        media_dir = Path(media_dir)
        media_dir.mkdir(parents=True, exist_ok=True)
        thumb = media_dir / f"{VIDEO}.png"
        thumb.write_bytes(b"png")
        (media_dir / f"{VIDEO}.en.vtt").write_text("WEBVTT\n")
        return {"title": "clip", "thumbnail": str(thumb),
                "metadata": {"video_id": VIDEO}}

    async def download_video(url, quality="720", output_dir="."):
        out = Path(output_dir) / f"{VIDEO}.mp4"
        out.write_bytes(b"v" * DOWNLOAD_BYTES)
        return str(out)

    async def no_handoff(*args, **kwargs):
        return 0

    monkeypatch.setattr("tinyagentos.knowledge_fetchers.youtube.fetch", fetch)
    monkeypatch.setattr(
        "tinyagentos.knowledge_fetchers.youtube.download_video", download_video)
    monkeypatch.setattr(
        "tinyagentos.library_ingest.handoff_to_collections", no_handoff)


def _old_database(data: Path) -> dict:
    """A library from before items had owners or their own folders: two
    items that downloaded the same video into the shared folders."""
    downloads = data / "library" / "downloads"
    thumbs = data / "library" / "youtube"
    downloads.mkdir(parents=True, exist_ok=True)
    thumbs.mkdir(parents=True, exist_ok=True)
    video, thumb = downloads / f"{VIDEO}.mp4", thumbs / f"{VIDEO}.png"
    video.write_bytes(b"v" * DOWNLOAD_BYTES)
    thumb.write_bytes(b"png")
    conn = sqlite3.connect(data / "library.db")
    conn.executescript(OLD_SCHEMA + OLD_ARTIFACTS)
    now = time.time()
    for item_id in ("old1", "old2"):
        conn.execute(
            "INSERT INTO library_items (id, kind, source_url, title, status,"
            " bytes, download_path, download_bytes, created_at, updated_at)"
            " VALUES (?, 'url:youtube', ?, ?, 'ready', ?, ?, ?, ?, ?)",
            (item_id, URL, item_id, DOWNLOAD_BYTES, str(video), DOWNLOAD_BYTES,
             now, now),
        )
        for kind, path in (("download", video), ("thumbnail", thumb)):
            conn.execute(
                "INSERT INTO library_artifacts (id, item_id, kind, path,"
                " created_at) VALUES (?, ?, ?, ?, ?)",
                (f"{item_id}-{kind}", item_id, kind, str(path), now),
            )
    conn.commit()
    conn.close()
    return {"video": video, "thumb": thumb}


@pytest_asyncio.fixture
async def w(client):
    app = client._transport.app
    data = app.state.data_dir
    shared = _old_database(data)
    app.state.library_store = None
    alice, bob = _add_member(app, "alice"), _add_member(app, "bob")
    admin = app.state.auth.find_user("admin")["id"]
    app.state._startup_complete = True
    yield {"app": app, "alice": alice, "bob": bob, "admin": admin,
           "data": data, **shared}
    store = getattr(app.state, "library_store", None)
    if store is not None:
        await store.close()


async def _call(w, who, method, url, **kw):
    async with _session(w["app"], w[who]) as c:
        return await c.request(method, url, **kw)


async def _until(w, item_id, ready):
    """Wait for a background task to finish, as the UI does by polling."""
    for _ in range(200):
        detail = (await _call(w, "admin", "GET", f"/api/library/items/{item_id}")).json()
        if ready(detail):
            return detail
        await asyncio.sleep(0.05)
    raise AssertionError(f"timed out: {detail}")


def _ingested(detail):
    return detail["item"]["status"] == "ready"


async def _add_video(w, who, download=True):
    resp = await _call(w, who, "POST", "/api/library/ingest", data={"url": URL})
    assert resp.status_code == 202, resp.text
    item_id = resp.json()["item_id"]
    await _until(w, item_id, _ingested)
    if download:
        resp = await _call(w, who, "POST", f"/api/library/items/{item_id}/download")
        assert resp.status_code == 202, resp.text
        await _until(w, item_id, lambda d: any(
            j["stage"] == "heavy_download" and j["state"] == "done"
            for j in d["jobs"]))
    return item_id


async def _files_of(w, item_id):
    """Every on-disk file an item records."""
    detail = (await _call(w, "admin", "GET", f"/api/library/items/{item_id}")).json()
    paths = [a["path"] for a in detail["artifacts"]]
    paths += [detail["item"]["download_path"], detail["item"]["storage_path"]]
    return {Path(p) for p in paths if p and not p.startswith("http")}


async def _remove(w, who, how, item_id):
    if how == "delete":
        resp = await _call(w, who, "DELETE", f"/api/library/items/{item_id}")
        assert resp.status_code == 200, resp.text
    else:
        resp = await _call(w, who, "POST", f"/api/library/items/{item_id}/reprocess")
        assert resp.status_code == 202, resp.text
        await _until(w, item_id, _ingested)


# -- files ----------------------------------------------------------------


@pytest.mark.asyncio
@pytest.mark.parametrize("how", ["delete", "reprocess"])
async def test_one_members_item_does_not_take_the_others_files(w, how):
    mine, theirs = await _add_video(w, "alice"), await _add_video(w, "bob")
    kept = await _files_of(w, theirs)
    assert len(kept) >= 2  # the video and the thumbnail
    await _remove(w, "alice", how, mine)
    assert all(p.exists() for p in kept), kept


@pytest.mark.asyncio
async def test_new_downloads_have_a_folder_per_item_and_it_goes_with_the_item(w):
    item = await _add_video(w, "alice")
    library = w["data"] / "library"
    assert await _files_of(w, item) == {
        library / "downloads" / item / f"{VIDEO}.mp4",
        library / "youtube" / item / f"{VIDEO}.png",
    }
    await _remove(w, "alice", "delete", item)
    assert not (library / "downloads" / item).exists()
    assert not (library / "youtube" / item).exists()
    assert w["video"].exists() and w["thumb"].exists()


@pytest.mark.asyncio
@pytest.mark.parametrize("how", ["delete", "reprocess"])
async def test_upgrade_keeps_a_file_two_items_share_until_the_last_one(w, how):
    await _remove(w, "admin", how, "old1")
    assert w["video"].exists() and w["thumb"].exists()
    detail = (await _call(w, "admin", "GET", "/api/library/items/old2")).json()
    assert detail["item"]["download_path"] == str(w["video"])
    if how == "reprocess":
        # old1 gave the download up, so it no longer holds the file.
        old1 = (await _call(w, "admin", "GET",
                            "/api/library/items/old1/download/status")).json()
        assert old1["downloaded"] is False and old1["download_bytes"] == 0
    await _remove(w, "admin", "delete", "old2")
    assert not w["video"].exists() and not w["thumb"].exists()


@pytest.mark.asyncio
async def test_shared_file_stays_when_members_own_the_two_items(w):
    await _call(w, "admin", "GET", "/api/library/items")  # runs the upgrade
    store = w["app"].state.library_store
    for item_id, who in (("old1", "alice"), ("old2", "bob")):
        await store._db.execute(
            "UPDATE library_items SET user_id = ? WHERE id = ?", (w[who], item_id))
    await store._db.commit()
    await _remove(w, "alice", "delete", "old1")
    assert w["video"].exists() and w["thumb"].exists()
    status = (await _call(w, "bob", "GET", "/api/library/items/old2/download/status")).json()
    assert status["downloaded"] is True


@pytest.mark.asyncio
async def test_deleting_both_sharers_at_once_removes_the_file_once(w):
    await asyncio.gather(_remove(w, "admin", "delete", "old1"),
                         _remove(w, "admin", "delete", "old2"))
    assert not w["video"].exists() and not w["thumb"].exists()


@pytest.mark.asyncio
async def test_a_folder_that_cannot_be_removed_does_not_block_delete(w, monkeypatch):
    item = await _add_video(w, "alice")

    def refuse(self):
        raise PermissionError(13, "Permission denied", str(self))

    monkeypatch.setattr(Path, "rmdir", refuse)
    await _remove(w, "alice", "delete", item)
    gone = await _call(w, "admin", "GET", f"/api/library/items/{item}")
    assert gone.status_code == 404


# -- source rules ---------------------------------------------------------


async def _agent_client(w, name):
    app = w["app"]
    reg = app.state.agent_registry
    if reg._db is None:
        await reg.init()
    rec = await reg.register(framework="openclaw", display_name=name,
                             handle=name, user_id=w["alice"])
    app.state.config.agents.append(
        {"name": name, "registry_canonical_id": rec["canonical_id"]})
    return _bearer(app, app.state.auth.mint_agent_local_token(name))


@pytest.mark.asyncio
async def test_only_an_admin_changes_source_rules(w):
    # The app decides which controls to offer from this answer.
    for who, expected in (("alice", False), ("admin", True)):
        status = (await _call(w, who, "GET", "/auth/status")).json()
        assert status["user"]["is_admin"] is expected
    made = await _call(w, "admin", "POST", "/api/library/rules",
                       data={"source_pattern": "*.example.test/*"})
    assert made.status_code == 201, made.text
    rule = made.json()["rule_id"]
    for who in ("alice", "bob"):
        resp = await _call(w, who, "POST", "/api/library/rules",
                           data={"source_pattern": "*", "quality": "best",
                                 "auto_download": "true"})
        assert resp.status_code == 403, resp.text
        resp = await _call(w, who, "DELETE", f"/api/library/rules/{rule}")
        assert resp.status_code == 403, resp.text
    async with await _agent_client(w, "alice-agent") as c:
        assert (await c.delete(f"/api/library/rules/{rule}")).status_code == 403
        resp = await c.put("/api/library/settings", json={"storage_cap_bytes": 1})
        assert resp.status_code == 403, resp.text
    for who in ("alice", "bob"):
        resp = await _call(w, who, "PUT", "/api/library/settings",
                           json={"storage_cap_bytes": 1})
        assert resp.status_code == 403, resp.text
    listed = (await _call(w, "alice", "GET", "/api/library/rules")).json()
    assert [r["id"] for r in listed["rules"]] == [rule]
    gone = await _call(w, "admin", "DELETE", f"/api/library/rules/{rule}")
    assert gone.status_code == 200, gone.text


# -- totals ---------------------------------------------------------------


async def _upload(w, who, body):
    resp = await _call(w, who, "POST", "/api/library/ingest",
                       files={"file": ("a.txt", io.BytesIO(body), "text/plain")})
    assert resp.status_code == 202, resp.text
    await _until(w, resp.json()["item_id"], _ingested)


@pytest.mark.asyncio
async def test_member_totals_count_only_their_own_items(w):
    item = await _add_video(w, "alice", download=False)
    await _upload(w, "alice", b"x" * 7)
    status_url = f"/api/library/items/{item}/download/status"
    before = (await _call(w, "alice", "GET", status_url)).json()
    await _upload(w, "bob", b"x" * 12345)
    after = (await _call(w, "alice", "GET", status_url)).json()
    assert before["total_bytes"] == 7 == after["total_bytes"]
    usage = (await _call(w, "alice", "GET", "/api/library/usage")).json()
    assert usage["total_bytes"] == 7
    whole = (await _call(w, "admin", "GET", status_url)).json()
    assert whole["total_bytes"] == 2 * DOWNLOAD_BYTES + 7 + 12345


@pytest.mark.asyncio
@pytest.mark.parametrize("trigger", ["manual", "auto"])
async def test_pause_at_the_cap_tells_a_member_no_library_numbers(w, trigger):
    await _upload(w, "bob", b"x" * 12345)
    resp = await _call(w, "admin", "PUT", "/api/library/settings",
                       json={"storage_cap_bytes": 100})
    assert resp.status_code == 200, resp.text
    if trigger == "auto":
        await _call(w, "admin", "POST", "/api/library/rules",
                    data={"source_pattern": "*youtube*", "auto_download": "true"})
    item = await _add_video(w, "alice", download=False)
    if trigger == "manual":
        reply = (await _call(w, "alice", "POST",
                             f"/api/library/items/{item}/download")).json()
        assert reply["status"] == "paused" and reply["cap_bytes"] == 100
        assert reply["total_bytes"] == 0
    await _until(w, item, lambda d: any(j["state"] == "paused" for j in d["jobs"]))
    for url in (f"/api/library/items/{item}", "/api/library/jobs",
                f"/api/library/items/{item}/download/status"):
        text = (await _call(w, "alice", "GET", url)).text
        assert "Storage cap reached" in text and "12345" not in text
        assert "bytes used" not in text, url
    status = (await _call(w, "alice", "GET",
                          f"/api/library/items/{item}/download/status")).json()
    assert status["paused_at_cap"] is True and status["total_bytes"] == 0


@pytest.mark.asyncio
async def test_pause_text_already_in_the_database_is_cleaned_for_members(w):
    item = await _add_video(w, "alice", download=False)
    store = w["app"].state.library_store
    job = await store.create_job(item, "heavy_download")
    stored = "Storage cap reached: 987654 of 100 bytes used; download paused."
    await store.update_job(job, state="paused", error=stored)
    text = (await _call(w, "alice", "GET", "/api/library/jobs")).text
    assert "987654" not in text and "Storage cap reached" in text
    assert "987654" in (await _call(w, "admin", "GET", "/api/library/jobs")).text


@pytest.mark.asyncio
async def test_single_password_owner_manages_source_rules_and_settings(app):
    app.state.auth.set_password("legacypass123")
    app.state.library_store = None
    app.state._startup_complete = True
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test",
                           event_hooks=csrf_event_hooks()) as c:
        login = await c.post("/auth/login", json={"password": "legacypass123"})
        assert login.status_code == 200, login.text
        status = (await c.get("/auth/status")).json()
        assert status["user"]["legacy"] is True
        made = await c.post("/api/library/rules",
                            data={"source_pattern": "*.example.test/*"})
        assert made.status_code == 201, made.text
        gone = await c.delete(f"/api/library/rules/{made.json()['rule_id']}")
        assert gone.status_code == 200, gone.text
        saved = await c.put("/api/library/settings", json={
            "preferred_quality": "480", "storage_cap_bytes": 1234})
        assert saved.status_code == 200, saved.text
        assert (await c.get("/api/library/settings")).json() == {
            "preferred_quality": "480", "storage_cap_bytes": 1234}
    await app.state.library_store.close()


@pytest.mark.asyncio
async def test_summary_pause_flag_matches_the_total_it_returns(w, monkeypatch):
    await _call(w, "admin", "PUT", "/api/library/settings",
                json={"storage_cap_bytes": 1000})
    store = w["app"].state.library_store

    async def moved_on():  # an upload landed between the two queries
        return {"cap_bytes": 1000, "total_bytes": 1100, "paused_at_cap": True}

    monkeypatch.setattr(store, "storage_cap_status", moved_on)
    whole = (await _call(w, "admin", "GET", "/api/library/usage")).json()
    assert whole["total_bytes"] < 1000 and whole["paused_at_cap"] is False
    own = (await _call(w, "alice", "GET", "/api/library/usage")).json()
    assert own["paused_at_cap"] is True
