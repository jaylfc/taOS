"""Clone-from-archive into a NEW identity (jaylfc/taOS#126).

Lives in its own module (lead ruling on tsk-mrtjby, 2026-12-11) so the
baselined ``test_routes_agent_archive.py`` does not grow past its line
baseline. The feature logic is in ``tinyagentos/agent_archive_clone.py``.
"""

import pytest


@pytest.mark.asyncio
class TestCloneFromArchive:
    """jaylfc/taOS#126: clone an archived agent into a NEW identity.

    Binding decision constraints (Jay 2026-12-09): a clone gets a new system
    id, a source link back to the original archive, and its memory database is
    COPIED, not shared or symlinked. Editing the clone must not affect the
    source, and the source archive entry must stay intact.
    """

    async def test_clone_creates_new_identity_with_copied_memory(
        self, client_with_qmd, app_with_qmd, monkeypatch, tmp_path
    ):
        import sqlite3

        config = app_with_qmd.state.config

        # The qmd cache the client_with_qmd fixture seeded (test.sqlite for
        # test-agent's qmd_index "test").
        qmd_cache = next(
            p for p in tmp_path.iterdir() if p.is_dir() and (p / "test.sqlite").exists()
        )
        source_db = qmd_cache / "test.sqlite"
        assert source_db.exists(), "fixture did not seed the source QMD database"

        # Archive test-agent through the real route (container stubbed).
        async def fake_stop(name, force=False):
            return {"success": True, "output": ""}

        async def fake_snapshot_create(name, snapshot_name):
            return {"success": True, "output": ""}

        async def fake_container_exists(name):
            return True

        monkeypatch.setattr("tinyagentos.containers.stop_container", fake_stop)
        monkeypatch.setattr(
            "tinyagentos.containers.snapshot_create", fake_snapshot_create
        )
        monkeypatch.setattr(
            "tinyagentos.containers.container_exists", fake_container_exists
        )

        resp = await client_with_qmd.delete("/api/agents/test-agent")
        assert resp.status_code == 200
        assert resp.json()["status"] == "archived"

        entry = next(e for e in config.archived_agents if e.get("archived_slug") == "test-agent")
        archive_id = entry["id"]
        original_id = entry["original"].get("id")

        # Clone the archived agent into a new identity.
        clone_resp = await client_with_qmd.post(
            f"/api/agents/test-agent/archive/{archive_id}/clone"
        )
        assert clone_resp.status_code == 200, clone_resp.text
        body = clone_resp.json()
        assert body.get("status") == "cloned"

        # 1) NEW system id: the clone is a distinct agent, not the original.
        clone_name = body.get("name")
        assert clone_name, "clone response carries no name"
        assert clone_name != "test-agent"
        clone_agent = next(
            (a for a in config.agents if a["name"] == clone_name), None
        )
        assert clone_agent is not None, "clone was not added to the live agent list"
        clone_id = clone_agent.get("id")
        assert clone_id, "clone has no system id"
        assert clone_id != original_id, "clone reused the source system id"

        # 2) Memory COPIED, not shared or symlinked: a separate file with its
        #    own inode holding the source's content.
        clone_index = clone_agent.get("qmd_index")
        assert clone_index, "clone has no qmd_index"
        assert clone_index != "test", "clone reused the source qmd_index"
        clone_db = qmd_cache / f"{clone_index}.sqlite"
        assert clone_db.exists(), "clone memory database was not created"
        assert not clone_db.is_symlink(), "clone memory is a symlink, not a copy"
        assert clone_db.stat().st_ino != source_db.stat().st_ino, (
            "clone memory shares an inode with the source"
        )
        # Same content as the source (a copy, not an empty or partial db).
        assert clone_db.read_bytes() == source_db.read_bytes(), (
            "clone memory content differs from the source"
        )

        # 3) Source link back to the original archive.
        assert clone_agent.get("cloned_from_archive_id") == archive_id
        assert clone_agent.get("cloned_from_name") == "test-agent"

        # 4) Editing the clone does not affect the source.
        conn = sqlite3.connect(str(clone_db))
        conn.execute("INSERT INTO content VALUES ('clone-only', 'cloned memory', '2026-01-01')")
        conn.commit()
        conn.close()
        src_conn = sqlite3.connect(str(source_db))
        src_rows = [r[0] for r in src_conn.execute("SELECT hash FROM content").fetchall()]
        src_conn.close()
        assert "clone-only" not in src_rows, "editing the clone mutated the source memory"

        # 5) The source archive entry stays intact (clone is non-destructive).
        assert any(e["id"] == archive_id for e in config.archived_agents), (
            "clone removed the source archive entry"
        )
