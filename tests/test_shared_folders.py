from __future__ import annotations

import pytest
import pytest_asyncio

from shared_folders_world import register_configured_agent
from tinyagentos.shared_folder_directory import MACHINE_OWNER, Member
from tinyagentos.shared_folders import SharedFolderManager


@pytest_asyncio.fixture
async def folder_mgr(tmp_path):
    storage_dir = tmp_path / "shared-folders"
    mgr = SharedFolderManager(tmp_path / "shared_folders.db", storage_dir)
    await mgr.init()
    yield mgr
    await mgr.close()


@pytest.mark.asyncio
class TestSharedFolderManager:
    async def test_create_folder(self, folder_mgr):
        fid = await folder_mgr.create_folder("docs", description="Shared docs")
        assert fid is not None
        assert (folder_mgr.storage_dir / "docs").is_dir()

    async def test_rows_start_empty(self, folder_mgr):
        assert await folder_mgr._rows() == []

    async def test_rows_are_by_name(self, folder_mgr):
        await folder_mgr.create_folder("beta")
        await folder_mgr.create_folder("alpha")
        assert [f["name"] for f in await folder_mgr._rows()] == ["alpha", "beta"]

    async def test_create_folder_with_agents(self, folder_mgr):
        fid = await folder_mgr.create_folder("team", agents=["naira-id", "kira-id"])
        rows = await folder_mgr.members(fid)
        assert [(r["member_id"], r["permission"]) for r in rows] == [
            ("kira-id", "change"), ("naira-id", "change")]

    async def test_delete_folder_moves_it_to_the_bin(self, folder_mgr):
        fid = await folder_mgr.create_folder("temp")
        (folder_mgr.storage_dir / "temp" / "kept.txt").write_text("kept")
        assert await folder_mgr.delete_folder(fid) is True
        assert (await folder_mgr.get(fid))["binned_at"] is not None
        # the files do not move, so nothing can go wrong with them on the way
        assert (folder_mgr.storage_dir / "temp" / "kept.txt").read_text() == "kept"
        other = await folder_mgr.create_folder("temp")
        assert (await folder_mgr.get(other))["disk_dir"] != "temp"
        await folder_mgr.rename(other, "another")
        assert await folder_mgr.delete_folder(fid) is False
        assert await folder_mgr.restore(fid) == "temp"
        assert (folder_mgr.storage_dir / "temp" / "kept.txt").read_text() == "kept"

    async def test_a_folder_on_a_drive_that_is_away_stops_nothing(self, folder_mgr, tmp_path):
        fid = await folder_mgr.create_folder("far")
        disk = folder_mgr.storage_dir / "far"
        disk.rmdir()
        disk.symlink_to(tmp_path / "drive")
        await folder_mgr._post_init()  # the start
        assert await folder_mgr.delete_folder(fid) is True
        assert await folder_mgr.restore(fid) == "far"
        assert disk.is_symlink()
        other = await folder_mgr.create_folder("near")
        await folder_mgr.rename(fid, "away")
        assert (await folder_mgr.get(await folder_mgr.create_folder("far")))["disk_dir"] != "far"
        assert (await folder_mgr.get(other))["disk_dir"] == "near"

    async def test_delete_nonexistent_folder(self, folder_mgr):
        deleted = await folder_mgr.delete_folder(999)
        assert deleted is False

    async def test_set_and_remove_member(self, folder_mgr):
        fid = await folder_mgr.create_folder("secret")
        await folder_mgr.set_member(fid, "agent", "naira-id", "view")
        assert (await folder_mgr.member_row(fid, "agent", "naira-id"))["permission"] == "view"
        await folder_mgr.set_member(fid, "agent", "naira-id", "change")
        assert (await folder_mgr.member_row(fid, "agent", "naira-id"))["permission"] == "change"
        assert await folder_mgr.remove_member(fid, "agent", "naira-id") is True
        assert await folder_mgr.member_row(fid, "agent", "naira-id") is None

    async def test_nobody_has_access_without_a_directory(self, folder_mgr):
        fid = await folder_mgr.create_folder("closed", agents=["naira-id"])
        member = Member("agent", "naira-id")
        assert await folder_mgr.allows(member, fid, "view") is False

    async def test_unique_name_constraint(self, folder_mgr):
        await folder_mgr.create_folder("unique")
        with pytest.raises(Exception):
            await folder_mgr.create_folder("unique")


# --- Route tests ---

@pytest.mark.asyncio
async def test_api_list_shared_folders_empty(client):
    resp = await client.get("/api/shared-folders")
    assert resp.status_code == 200
    assert resp.json() == []


@pytest.mark.asyncio
async def test_api_create_shared_folder(client):
    resp = await client.post("/api/shared-folders", json={
        "name": "test-folder",
        "description": "A test folder",
    })
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "created"
    assert "id" in data


@pytest.mark.asyncio
async def test_api_create_and_list_shared_folders(client):
    await client.post("/api/shared-folders", json={"name": "folder-a"})
    await client.post("/api/shared-folders", json={"name": "folder-b"})
    resp = await client.get("/api/shared-folders")
    assert resp.status_code == 200
    folders = resp.json()
    assert len(folders) == 2


@pytest.mark.asyncio
async def test_api_delete_shared_folder(client):
    resp = await client.post("/api/shared-folders", json={"name": "to-delete"})
    fid = resp.json()["id"]
    resp = await client.delete(f"/api/shared-folders/{fid}")
    assert resp.status_code == 200
    assert resp.json()["status"] == "deleted"


@pytest.mark.asyncio
async def test_api_delete_nonexistent_folder(client):
    resp = await client.delete("/api/shared-folders/999")
    assert resp.status_code == 404


@pytest.mark.asyncio
async def test_api_list_folder_files(client):
    await client.post("/api/shared-folders", json={"name": "file-test"})
    resp = await client.get("/api/shared-folders/file-test/files")
    assert resp.status_code == 200
    assert resp.json() == []


@pytest.mark.asyncio
async def test_api_upload_to_folder(client):
    await client.post("/api/shared-folders", json={"name": "upload-test"})
    resp = await client.post(
        "/api/shared-folders/upload-test/upload",
        files={"file": ("hello.txt", b"hello world", "text/plain")},
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "uploaded"
    assert data["name"] == "hello.txt"

    # Verify file appears in listing
    resp = await client.get("/api/shared-folders/upload-test/files")
    files = resp.json()
    assert len(files) == 1
    assert files[0]["name"] == "hello.txt"


@pytest.mark.asyncio
async def test_api_upload_to_nonexistent_folder(client):
    resp = await client.post(
        "/api/shared-folders/nonexistent/upload",
        files={"file": ("test.txt", b"data", "text/plain")},
    )
    assert resp.status_code == 404


@pytest.mark.asyncio
async def test_api_grant_access(client):
    await register_configured_agent(client._transport.app)
    resp = await client.post("/api/shared-folders", json={
        "name": "access-test",
    })
    fid = resp.json()["id"]
    resp = await client.post(f"/api/shared-folders/{fid}/access", json={
        "agent_name": "test-agent",
        "permission": "read",
    })
    assert resp.status_code == 200
    assert resp.json()["status"] == "granted"

    # Verify via filtered listing
    resp = await client.get("/api/shared-folders?agent_name=test-agent")
    folders = resp.json()
    assert len(folders) == 1
    assert folders[0]["permission"] == "view"


@pytest.mark.asyncio
async def test_api_duplicate_folder_returns_409(client):
    await client.post("/api/shared-folders", json={"name": "dup"})
    resp = await client.post("/api/shared-folders", json={"name": "dup"})
    assert resp.status_code == 409


@pytest.mark.asyncio
class TestSharedFolderTraversal:
    """A folder name or filename must never escape storage_dir (path traversal)."""

    async def test_create_folder_rejects_pure_traversal_name(self, folder_mgr):
        # Names with no real basename (bare traversal) are rejected outright.
        for bad in ("..", ".", ""):
            with pytest.raises(ValueError):
                await folder_mgr.create_folder(bad)

    async def test_create_folder_contains_slashy_traversal(self, folder_mgr):
        # A traversal-looking name that has a basename is flattened to it and
        # stays inside the storage root; nothing escapes.
        await folder_mgr.create_folder("../../etc/evil")
        assert (folder_mgr.storage_dir / "evil").is_dir()
        assert not (folder_mgr.storage_dir.parent / "evil").exists()
        # every escape variant normalizes to the same contained basename
        for variant in ("../evil", "/etc/evil", "..\\evil"):
            assert folder_mgr._safe_label(variant) == "evil"

    async def test_create_folder_flattens_slashy_name(self, folder_mgr):
        # A nested-looking name collapses to its basename, staying contained.
        await folder_mgr.create_folder("a/b/docs")
        assert (folder_mgr.storage_dir / "docs").is_dir()
        assert not (folder_mgr.storage_dir / "a").exists()

    async def test_safe_label_blocks_escape(self, folder_mgr):
        assert folder_mgr._safe_label("../../etc/passwd") == "passwd"
        with pytest.raises(ValueError):
            folder_mgr._safe_label("..")
        with pytest.raises(ValueError):
            folder_mgr._safe_label("")


class _Computer:
    """A directory for a computer that may not have accounts yet."""

    def __init__(self):
        self.primary = None

    def owner_id(self):
        return self.primary


@pytest.mark.asyncio
async def test_folders_of_a_computer_without_accounts_pass_to_the_first_account(folder_mgr):
    fid = await folder_mgr.create_folder("early")
    folder_mgr.directory = computer = _Computer()
    await folder_mgr.bind()
    assert [m["member_id"] for m in await folder_mgr.members(fid)] == [MACHINE_OWNER]
    computer.primary = "person-1"
    await folder_mgr.bind()
    await folder_mgr.bind()
    assert [(m["member_id"], m["owner"]) for m in await folder_mgr.members(fid)] == [
        ("person-1", True)]
