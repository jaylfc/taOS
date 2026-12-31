"""Shared folders have members with view or change, files that can be read and a bin.

Every refusal here stands beside a control that succeeds.
"""
from __future__ import annotations

import asyncio
import json
import os
import stat
from types import SimpleNamespace

import pytest
import pytest_asyncio

from tinyagentos import shared_folder_files
from shared_folders_world import (
    BASE, add_agent, add_member, add_person, bearer, jwt_client, names, session, upload,
)


@pytest_asyncio.fixture
async def w(client):
    app = client._transport.app
    await app.state.agent_registry.init() if app.state.agent_registry._db is None else None
    admin_id = app.state.auth.find_user("admin")["id"]
    alice_id, bob_id = add_person(app, "alice"), add_person(app, "bob")
    scout_id = await add_agent(app, "scout", alice_id)
    drifter_id = await add_agent(app, "drifter", alice_id)
    clients = {
        "alice": session(app, alice_id),
        "bob": session(app, bob_id),
        "scout": bearer(app, app.state.auth.mint_agent_local_token("scout", scout_id)),
        "scout_jwt": jwt_client(app, scout_id, alice_id),
        "drifter": bearer(app, app.state.auth.mint_agent_local_token("drifter", drifter_id)),
        "drifter_jwt": jwt_client(app, drifter_id, alice_id),
    }
    created = await clients["alice"].post(BASE, json={"name": "plans"})
    assert created.status_code == 200, created.text
    fid = created.json()["id"]
    assert (await add_member(clients["alice"], fid, "agent", scout_id, "change")).status_code == 200
    assert (await upload(clients["alice"], "plans", "note.txt", b"first")).status_code == 200
    yield SimpleNamespace(
        app=app, admin=client, fid=fid, admin_id=admin_id, alice_id=alice_id,
        bob_id=bob_id, scout_id=scout_id, drifter_id=drifter_id, **clients)
    for each in clients.values():
        await each.aclose()


def _root(w):
    """The one folder on disk."""
    (only,) = [p for p in w.app.state.shared_folders.storage_dir.iterdir() if p.is_dir()]
    return only


def _every_route(ref, fid, member_id):
    return [
        ("GET", f"{BASE}/{ref}/files", {}),
        ("GET", f"{BASE}/{ref}/files/note.txt", {}),
        ("POST", f"{BASE}/{ref}/upload", {"files": {"file": ("x.txt", b"x")}}),
        ("GET", f"{BASE}/{fid}/access", {}),
        ("POST", f"{BASE}/{fid}/access",
         {"json": {"member_type": "person", "member_id": member_id, "permission": "change"}}),
        ("DELETE", f"{BASE}/{fid}/access/person/{member_id}", {}),
        ("PATCH", f"{BASE}/{fid}", {"json": {"name": "taken"}}),
        ("DELETE", f"{BASE}/{fid}", {}),
        ("POST", f"{BASE}/{fid}/restore", {}),
    ]


@pytest.mark.asyncio
@pytest.mark.parametrize("who", ["bob", "drifter", "drifter_jwt"])
async def test_without_membership_a_folder_looks_missing(w, who):
    client = getattr(w, who)
    real = _every_route("plans", w.fid, w.bob_id)
    missing = _every_route("nothing", 9999, w.bob_id)
    for (method, url, kw), (_, other, other_kw) in zip(real, missing):
        here = await client.request(method, url, **kw)
        there = await client.request(method, other, **other_kw)
        assert here.status_code == 404, f"{method} {url}: {here.status_code} {here.text}"
        assert (there.status_code, there.json()) == (404, here.json()), f"{method} {other}"
    assert await names(client) == []
    # control: a member finds it, and nothing above changed it
    assert await names(w.alice) == ["plans"]
    assert (await w.alice.get(f"{BASE}/plans/files/note.txt")).content == b"first"
    assert not (_root(w) / "x.txt").exists()


@pytest.mark.asyncio
@pytest.mark.parametrize("who", ["scout", "scout_jwt"])
async def test_an_agent_member_works_as_itself_only(w, who):
    client = getattr(w, who)
    assert await names(client) == ["plans"]
    assert (await client.get(f"{BASE}/plans/files/note.txt")).content == b"first"
    assert (await upload(client, "plans", "from-agent.txt")).status_code == 200
    for url in (BASE, f"{BASE}/plans/files", f"{BASE}/plans/files/note.txt"):
        assert (await client.get(url, params={"agent_name": "drifter"})).status_code == 404
        assert (await client.get(url, params={"agent_name": "scout"})).status_code == 200
    other = w.drifter_jwt if who.endswith("jwt") else w.drifter
    assert (await other.get(f"{BASE}/plans/files", params={"agent_name": "scout"})).status_code == 404
    # an agent is never the owner, whoever it belongs to
    assert (await client.get(f"{BASE}/{w.fid}/access")).status_code == 404
    assert (await client.delete(f"{BASE}/{w.fid}")).status_code == 404
    made = await client.post(BASE, json={"name": "mine"})
    assert made.status_code == 200
    listed = (await w.alice.get(f"{BASE}/{made.json()['id']}/access")).json()["members"]
    assert [(m["member_id"], m["owner"]) for m in listed] == [(w.alice_id, True), (w.scout_id, False)]
    assert (await w.alice.get(f"{BASE}/{w.fid}/access")).status_code == 200
    assert (await w.bob.post(BASE, json={"name": "bobs"})).status_code == 200


@pytest.mark.asyncio
async def test_admin_manages_members_and_reads_only_as_a_member(w):
    assert (await w.admin.get(f"{BASE}/plans/files")).status_code == 404
    assert await names(w.admin) == []
    assert await names(w.admin, all="true") == ["plans"]
    assert await names(w.bob, all="true") == []
    assert (await add_member(w.admin, w.fid, "person", w.admin_id)).status_code == 200
    assert (await w.admin.get(f"{BASE}/plans/files")).status_code == 200


@pytest.mark.asyncio
async def test_view_reads_and_change_writes(w):
    assert (await add_member(w.alice, w.fid, "person", w.bob_id, "view")).status_code == 200
    assert (await w.bob.get(f"{BASE}/plans/files/note.txt")).content == b"first"
    assert (await upload(w.bob, "plans", "b.txt")).status_code == 404
    assert (await w.bob.get(f"{BASE}/{w.fid}/access")).status_code == 404
    assert (await add_member(w.alice, w.fid, "person", w.bob_id, "change")).status_code == 200
    assert (await upload(w.bob, "plans", "b.txt")).status_code == 200


@pytest.mark.asyncio
async def test_change_in_one_sub_folder_view_on_the_rest(w):
    assert (await upload(w.alice, "plans", "seed.txt", path="ab")).status_code == 200
    added = await add_member(w.alice, w.fid, "person", w.bob_id, "change", subfolder="a")
    assert added.status_code == 200, added.text
    assert (await upload(w.bob, "plans", "1.txt", path="a")).status_code == 200
    assert (await upload(w.bob, "plans", "2.txt", path="a/deep")).status_code == 200
    os.symlink(_root(w) / "ab", _root(w) / "a" / "link")
    for path in ("", "ab", "a/../ab", "a/link", "/a", "a/./../ab"):
        refused = await upload(w.bob, "plans", "no.txt", path=path)
        assert refused.status_code == 404, f"{path!r}: {refused.status_code}"
    assert not (_root(w) / "ab" / "no.txt").exists()
    assert not (_root(w) / "no.txt").exists()
    assert (await w.bob.get(f"{BASE}/plans/files/ab/seed.txt")).status_code == 200
    listed = await w.bob.get(f"{BASE}/plans/files", params={"path": "a"})
    assert sorted(e["path"] for e in listed.json()) == ["a/1.txt", "a/deep"]
    bad = await add_member(w.alice, w.fid, "person", w.bob_id, "view", subfolder="a")
    assert bad.status_code == 400
    assert (await add_member(w.alice, w.fid, "person", w.bob_id, "change",
                             subfolder="../x")).status_code == 400


@pytest.mark.asyncio
async def test_listing_with_a_path_shows_folders_too(w):
    assert (await upload(w.alice, "plans", "in.txt", path="sub")).status_code == 200
    plain = (await w.alice.get(f"{BASE}/plans/files")).json()
    assert [e["name"] for e in plain] == ["note.txt"]
    assert plain[0]["size"] == 5 and "size_mb" in plain[0]
    full = (await w.alice.get(f"{BASE}/plans/files", params={"path": ""})).json()
    assert [(e["name"], e["is_dir"]) for e in full] == [("sub", True), ("note.txt", False)]
    by_id = await w.alice.get(f"{BASE}/{w.fid}/files", params={"path": "sub"})
    assert [e["path"] for e in by_id.json()] == ["sub/in.txt"]


@pytest.mark.asyncio
async def test_a_path_or_link_cannot_leave_the_folder(w, tmp_path):
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "secret.txt").write_text("secret")
    os.symlink(outside / "secret.txt", _root(w) / "file-link")
    os.symlink(outside, _root(w) / "dir-link")
    os.mkfifo(_root(w) / "pipe")
    for path in ("file-link", "dir-link/secret.txt", "..%2F..%2Fconfig.yaml",
                 "%2Fetc%2Fhostname", "pipe", "missing.txt"):
        response = await w.alice.get(f"{BASE}/plans/files/{path}")
        assert response.status_code == 404, f"{path}: {response.status_code} {response.text}"
    listed = (await w.alice.get(f"{BASE}/plans/files", params={"path": ""})).json()
    assert [e["name"] for e in listed] == ["note.txt"]
    assert (await w.alice.get(f"{BASE}/plans/files", params={"path": "dir-link"})).status_code == 404
    assert (await upload(w.alice, "plans", "x.txt", path="dir-link")).status_code == 404
    assert not (outside / "x.txt").exists()
    assert (await w.alice.get(f"{BASE}/plans/files/note.txt")).status_code == 200


@pytest.mark.asyncio
@pytest.mark.parametrize("name", ["page.html", "draw.svg", "räksmörgås.txt"])
async def test_a_file_is_served_as_a_download_like_project_files(w, name):
    project = await w.admin.post("/api/projects", json={"name": "Heads", "slug": "heads"})
    assert project.status_code in (200, 201), project.text
    body = b"<script>1</script>"
    assert (await w.admin.post("/api/projects/heads/files/upload",
                               files={"file": (name, body)})).status_code == 200
    assert (await upload(w.alice, "plans", name, body)).status_code == 200
    theirs = await w.admin.get(f"/api/projects/heads/files/{name}")
    ours = await w.alice.get(f"{BASE}/plans/files/{name}")
    assert ours.content == body
    for header in ("content-type", "content-disposition", "content-encoding", "content-length"):
        assert ours.headers.get(header) == theirs.headers.get(header), header
    assert ours.headers["content-disposition"].startswith("attachment")
    assert ours.headers["x-content-type-options"] == "nosniff"


@pytest.mark.asyncio
async def test_upload_replaces_only_when_asked(w):
    again = await upload(w.alice, "plans", "note.txt", b"second")
    assert again.status_code == 409, again.text
    assert (_root(w) / "note.txt").read_bytes() == b"first"
    said = await upload(w.alice, "plans", "note.txt", b"second", overwrite="true")
    assert said.status_code == 200
    assert (_root(w) / "note.txt").read_bytes() == b"second"


@pytest.mark.asyncio
@pytest.mark.parametrize("overwrite", ["false", "true"])
async def test_an_upload_syncs_the_file_and_then_its_folder(w, monkeypatch, overwrite):
    """Without the second one the name can be gone after a power cut."""
    seen, real = [], os.fsync

    def fsync(fd):
        seen.append(("folder" if stat.S_ISDIR(os.fstat(fd).st_mode) else "file",
                     (_root(w) / "kept.txt").exists()))
        return real(fd)

    monkeypatch.setattr(shared_folder_files.os, "fsync", fsync)
    assert (await upload(w.alice, "plans", "kept.txt", b"x", overwrite=overwrite)).status_code == 200
    assert seen[-2:] == [("file", False), ("folder", True)]


@pytest.mark.asyncio
async def test_two_uploads_of_one_name_keep_one(w):
    one, two = await asyncio.gather(
        upload(w.alice, "plans", "race.txt", b"a" * 3_000_000),
        upload(w.scout, "plans", "race.txt", b"b" * 3_000_000))
    assert sorted((one.status_code, two.status_code)) == [200, 409]
    winner = b"a" if one.status_code == 200 else b"b"
    assert (_root(w) / "race.txt").read_bytes() == winner * 3_000_000
    assert sorted(os.listdir(_root(w))) == ["note.txt", "race.txt"]


@pytest.mark.asyncio
async def test_upload_has_a_size_limit_and_leaves_nothing(w, monkeypatch):
    monkeypatch.setenv("TAOS_SHARED_UPLOAD_MAX_BYTES", "1000")
    big = await upload(w.alice, "plans", "big.bin", b"x" * 5000)
    assert big.status_code == 413, big.text
    assert os.listdir(_root(w)) == ["note.txt"]
    assert (await upload(w.alice, "plans", "ok.bin", b"x" * 500)).status_code == 200


@pytest.mark.asyncio
async def test_rename_keeps_members_files_and_the_id(w):
    disk = _root(w)
    assert (await w.alice.patch(f"{BASE}/{w.fid}", json={"name": "ideas"})).status_code == 200
    assert _root(w) == disk
    assert await names(w.scout) == ["ideas"]
    assert (await w.scout.get(f"{BASE}/ideas/files/note.txt")).content == b"first"
    assert (await w.scout.get(f"{BASE}/{w.fid}/files/note.txt")).content == b"first"
    assert (await w.scout.get(f"{BASE}/plans/files")).status_code == 404
    again = await w.alice.post(BASE, json={"name": "plans"})
    assert again.status_code == 200
    assert (await w.alice.get(f"{BASE}/plans/files")).json() == []
    assert (await w.alice.patch(f"{BASE}/{w.fid}", json={"name": "plans"})).status_code == 409
    assert (await w.alice.patch(f"{BASE}/{w.fid}", json={"name": "77"})).status_code == 400


@pytest.mark.asyncio
async def test_a_number_in_an_address_means_a_visible_name_first(w):
    store = w.app.state.shared_folders
    other = await w.bob.post(BASE, json={"name": "bobs"})
    bob_folder = other.json()["id"]
    await store._db.execute(
        "UPDATE shared_folders SET name = ? WHERE id = ?", (str(w.fid), bob_folder))
    await store._db.commit()
    # alice cannot see bob's folder, so the number is her folder's id
    assert (await w.alice.get(f"{BASE}/{w.fid}/files/note.txt")).content == b"first"
    assert (await w.bob.get(f"{BASE}/{w.fid}/files")).json() == []


@pytest.mark.asyncio
async def test_the_last_owner_stays(w):
    url = f"{BASE}/{w.fid}/access/person/{w.alice_id}"
    assert (await w.alice.delete(url)).status_code == 409
    demote = await add_member(w.alice, w.fid, "person", w.alice_id, "view", owner=False)
    assert demote.status_code == 409
    assert (await add_member(w.alice, w.fid, "person", w.bob_id, "change",
                             owner=True)).status_code == 200
    assert (await w.alice.delete(url)).status_code == 200
    # her agent is still in the folder, and she sees what it sees, no more
    assert (await w.alice.get(f"{BASE}/plans/files")).status_code == 200
    assert (await w.alice.get(f"{BASE}/{w.fid}/access")).status_code == 404
    assert (await w.bob.delete(f"{BASE}/{w.fid}/access/agent/{w.scout_id}")).status_code == 200
    assert (await w.alice.get(f"{BASE}/plans/files")).status_code == 404
    assert (await w.bob.get(f"{BASE}/plans/files")).status_code == 200


@pytest.mark.asyncio
async def test_a_removed_member_loses_access_at_once(w):
    assert (await w.scout.get(f"{BASE}/plans/files")).status_code == 200
    gone = await w.alice.delete(f"{BASE}/{w.fid}/access/agent/{w.scout_id}")
    assert gone.status_code == 200
    assert (await w.scout.get(f"{BASE}/plans/files")).status_code == 404


@pytest.mark.asyncio
@pytest.mark.parametrize("how", ["archived", "suspended", "purged"])
async def test_an_agent_that_is_gone_has_no_access_and_its_name_gets_none(w, how):
    config = w.app.state.config
    assert (await w.scout_jwt.get(f"{BASE}/plans/files")).status_code == 200
    (entry,) = [a for a in config.agents if a["name"] == "scout"]
    if how == "suspended":
        await w.app.state.agent_registry.set_status(w.scout_id, "suspended")
    else:
        config.agents.remove(entry)
        if how == "archived":
            config.archived_agents.append({"id": "arc1", "original": dict(entry)})
    assert (await w.scout_jwt.get(f"{BASE}/plans/files")).status_code == 404
    assert await names(w.scout_jwt) == []
    if how == "suspended":
        return
    again = (await add_agent(w.app, "scout", w.alice_id, handle="")
             if how == "archived" else None)
    if again:
        async with jwt_client(w.app, again, w.alice_id) as newcomer:
            assert (await newcomer.get(f"{BASE}/plans/files")).status_code == 404


@pytest.mark.asyncio
async def test_a_deleted_person_gives_nothing_to_the_next_one_of_that_name(w):
    assert (await add_member(w.alice, w.fid, "person", w.bob_id, "change")).status_code == 200
    w.app.state.auth.delete_user("bob", "admin")
    assert (await w.bob.get(f"{BASE}/plans/files")).status_code == 401
    listed = (await w.alice.get(f"{BASE}/{w.fid}/access")).json()["members"]
    assert [m["status"] for m in listed if m["member_id"] == w.bob_id] == ["unavailable"]
    async with session(w.app, add_person(w.app, "bob")) as new_bob:
        assert (await new_bob.get(f"{BASE}/plans/files")).status_code == 404
        assert await names(new_bob) == []


@pytest.mark.asyncio
async def test_the_bin_keeps_everything_and_gives_it_back(w):
    assert (await upload(w.alice, "plans", "deep.txt", path="sub")).status_code == 200
    before = (await w.alice.get(f"{BASE}/{w.fid}/access")).json()
    assert (await w.alice.delete(f"{BASE}/{w.fid}")).status_code == 200
    assert await names(w.alice) == [] and await names(w.scout) == []
    assert (await w.alice.get(f"{BASE}/{w.fid}/files")).status_code == 404
    assert (await w.alice.get(f"{BASE}/{w.fid}/access")).status_code == 404
    binned = (await w.alice.get(f"{BASE}/bin")).json()
    assert [(b["id"], b["name"]) for b in binned] == [(w.fid, "plans")]
    assert (await w.bob.get(f"{BASE}/bin")).json() == []
    assert (await w.bob.post(f"{BASE}/{w.fid}/restore")).status_code == 404
    back = await w.alice.post(f"{BASE}/{w.fid}/restore")
    assert back.status_code == 200, back.text
    assert back.json()["name"] == "plans"
    assert (await w.alice.get(f"{BASE}/{w.fid}/access")).json() == before
    assert (await w.scout.get(f"{BASE}/plans/files/sub/deep.txt")).content == b"hello"


@pytest.mark.asyncio
async def test_restore_takes_a_free_name_when_the_old_one_is_in_use(w):
    assert (await w.alice.delete(f"{BASE}/{w.fid}")).status_code == 200
    assert (await w.bob.post(BASE, json={"name": "plans"})).status_code == 200
    back = await w.alice.post(f"{BASE}/{w.fid}/restore")
    assert back.json()["name"] == "plans-2", back.text
    assert (await w.alice.get(f"{BASE}/plans-2/files/note.txt")).content == b"first"
    assert (await w.bob.get(f"{BASE}/plans/files")).json() == []


@pytest.mark.asyncio
async def test_a_grant_by_agent_name_is_stored_by_id(w):
    response = await w.alice.post(f"{BASE}/{w.fid}/access",
                                  json={"agent_name": "drifter", "permission": "readwrite"})
    assert response.status_code == 200, response.text
    members = (await w.alice.get(f"{BASE}/{w.fid}/access")).json()["members"]
    assert w.drifter_id in [m["member_id"] for m in members]
    nobody = await w.alice.post(f"{BASE}/{w.fid}/access", json={"agent_name": "no-one"})
    assert nobody.status_code == 403
    nobody = await w.admin.post(f"{BASE}/{w.fid}/access", json={"agent_name": "no-one"})
    assert nobody.status_code == 400
    assert (await w.drifter.get(f"{BASE}/plans/files")).status_code == 200


@pytest.mark.asyncio
async def test_the_host_token_is_the_owner_of_this_computer_and_a_bad_token_is_nobody(w):
    async with bearer(w.app, w.app.state.auth.get_local_token()) as host:
        assert await names(host) == []
        assert await names(host, all="true") == ["plans"]
        assert (await add_member(host, w.fid, "person", w.admin_id)).status_code == 200
        assert await names(host) == ["plans"]
    async with bearer(w.app, "not.a.token") as stranger:
        for url in (BASE, f"{BASE}/plans/files", f"{BASE}/plans/files/note.txt"):
            assert (await stranger.get(url)).status_code == 401, url


@pytest.mark.asyncio
async def test_a_broken_upload_is_refused_and_leaves_nothing(w):
    for body, kind in ((b"--zz\r\nnot a header", "multipart/form-data; boundary=zz"),
                       (b"junk", "multipart/form-data; boundary=zz"),
                       (b"hello", "text/plain")):
        response = await w.alice.post(f"{BASE}/plans/upload", content=body,
                                      headers={"Content-Type": kind})
        assert response.status_code == 400, (body, response.status_code, response.text)
    assert os.listdir(_root(w)) == ["note.txt"]


@pytest.mark.asyncio
async def test_an_agent_that_only_has_a_registry_identity_can_be_a_member(w):
    registry = w.app.state.agent_registry
    record = await registry.register(framework="coding-session", display_name="outside",
                                     handle="outside", user_id=w.alice_id)
    async with jwt_client(w.app, record["canonical_id"], w.alice_id) as outside:
        assert (await outside.get(f"{BASE}/plans/files")).status_code == 404
        assert (await add_member(w.alice, w.fid, "agent", record["canonical_id"])).status_code == 200
        assert (await outside.get(f"{BASE}/plans/files/note.txt")).content == b"first"
        await registry.set_status(record["canonical_id"], "suspended")
        assert (await outside.get(f"{BASE}/plans/files")).status_code == 404


@pytest.mark.asyncio
async def test_an_agent_named_like_another_ones_id_opens_nothing(w):
    """bob's own agent carries the id of alice's agent as its name."""
    await add_agent(w.app, w.scout_id, w.bob_id, handle="other")
    fid = (await w.bob.post(BASE, json={"name": "bobs"})).json()["id"]
    added = await w.bob.post(f"{BASE}/{fid}/access", json={"agent_name": w.scout_id})
    assert added.status_code == 403, added.text
    made = await w.bob.post(BASE, json={"name": "more", "agents": [w.scout_id]})
    assert made.status_code == 403, made.text
    found = {}
    for who in ("alice", "bob"):
        answer = (await getattr(w, who).get("/api/search", params={"q": "plan"})).json()
        found[who] = '"plans"' in json.dumps(answer["results"])
    assert found == {"alice": True, "bob": False}


@pytest.mark.asyncio
async def test_a_stopped_agent_can_be_taken_out_by_name(w):
    registry = w.app.state.agent_registry
    await registry.set_status(w.scout_id, "suspended")
    url = f"{BASE}/{w.fid}/access"
    assert (await w.alice.delete(f"{url}/drifter")).status_code == 404
    assert (await w.alice.delete(f"{url}/scout")).status_code == 200
    await registry.set_status(w.scout_id, "active")
    assert (await w.scout.get(f"{BASE}/plans/files")).status_code == 404
