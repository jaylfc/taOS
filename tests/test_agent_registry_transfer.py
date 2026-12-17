"""Agent registry export / import between two controllers (card tsk-36laop).

A machine that ran its own controller exports its registry; the controller it
joins imports the rows with every canonical_id UNCHANGED (two-ids law), and the
exporter then marks its rows moved so it stops serving them.

Every test builds two real in-process apps, each with its own temp data dir,
and drives them only over HTTP: the exporter and the controller never share a
database.
"""
from __future__ import annotations

from pathlib import Path

import pytest
import pytest_asyncio
import yaml
from httpx import ASGITransport, AsyncClient

from taos_test_csrf import csrf_event_hooks
from tinyagentos.app import create_app

CONTROLLER_URL = "http://controller.test:6969"
SOURCE = "source-machine"


def _data_dir(root: Path) -> Path:
    root.mkdir(parents=True)
    config = {
        "server": {"host": "127.0.0.1", "port": 6969},
        "backends": [],
        "qmd": {"url": "http://localhost:7832"},
        "agents": [],
        "metrics": {"poll_interval": 30, "retention_days": 30},
    }
    (root / "config.yaml").write_text(yaml.dump(config))
    (root / ".setup_complete").touch()
    return root


class _Node:
    """One in-process taOS app with an admin and a member client."""

    def __init__(self, root: Path):
        self.app = create_app(data_dir=_data_dir(root))
        self.store = self.app.state.agent_registry

    async def start(self) -> None:
        if self.store._db is None:
            await self.store.init()
        metrics = self.app.state.metrics
        if metrics._db is None:
            await metrics.init()
        auth = self.app.state.auth
        auth.setup_user("admin", "Test Admin", "", "testpass")
        admin = auth.find_user("admin")
        self.admin_id = admin["id"]
        invite = auth.add_user_invite("member", "admin")
        auth.complete_invite("member", invite, "Member", "", "memberpass12345")
        member = auth.find_user("member")
        self.app.state._startup_complete = True
        self.admin = self._client(auth.create_session(user_id=admin["id"], long_lived=True))
        self.member = self._client(auth.create_session(user_id=member["id"], long_lived=True))

    def _client(self, token: str) -> AsyncClient:
        return AsyncClient(
            transport=ASGITransport(app=self.app),
            base_url="http://test",
            cookies={"taos_session": token},
            event_hooks=csrf_event_hooks(),
        )

    async def stop(self) -> None:
        await self.admin.aclose()
        await self.member.aclose()
        await self.store.close()
        await self.app.state.metrics.close()

    async def row_count(self) -> int:
        cur = await self.store._db.execute("SELECT COUNT(*) FROM agent_registry")
        return (await cur.fetchone())[0]


@pytest_asyncio.fixture
async def nodes(tmp_path):
    exporter = _Node(tmp_path / "exporter")
    controller = _Node(tmp_path / "controller")
    await exporter.start()
    await controller.start()
    yield exporter, controller
    await exporter.stop()
    await controller.stop()


async def _seed_three(exporter: _Node) -> list[dict]:
    rows = []
    for name, framework in (("Quick Fix", "hermes"), ("Neon", "agy"), ("Strata", "hermes")):
        rec = await exporter.store.register(
            framework=framework,
            display_name=name,
            user_id=exporter.admin_id,
            origin="taos-deployed",
            handle=f"@{name.replace(' ', '-')}",
        )
        rows.append(rec)
    await exporter.store.set_sponsorship(rows[0]["canonical_id"], "prj-one", "contact-a")
    return rows


async def _export(exporter: _Node) -> dict:
    resp = await exporter.admin.get("/api/agents/registry/export", params={"source": SOURCE})
    assert resp.status_code == 200, resp.text
    return resp.json()


async def _import(controller: _Node, doc: dict, **extra):
    return await controller.admin.post(
        "/api/agents/registry/import", json={"document": doc, **extra}
    )


@pytest.mark.asyncio
async def test_import_keeps_canonical_ids_and_handles(nodes):
    exporter, controller = nodes
    seeded = await _seed_three(exporter)
    doc = await _export(exporter)
    assert doc["version"] == 1
    assert doc["source"] == SOURCE

    resp = await _import(controller, doc)
    assert resp.status_code == 200, resp.text
    outcomes = {r["canonical_id"]: r["outcome"] for r in resp.json()["rows"]}
    assert outcomes == {r["canonical_id"]: "imported" for r in seeded}

    for src in seeded:
        got = await controller.admin.get(f"/api/agents/registry/{src['canonical_id']}")
        assert got.status_code == 200, got.text
        row = got.json()
        for field in ("canonical_id", "handle", "framework", "origin", "user_id",
                      "created_ts", "status", "display_name"):
            assert row[field] == src[field], field
    spons = await controller.store.list_sponsorships_for_identity(seeded[0]["canonical_id"])
    assert [(s["project_id"], s["sponsor_contact_id"]) for s in spons] == [("prj-one", "contact-a")]

    # The controller records which machine each row came from.
    again = await _export(controller)
    assert {r["canonical_id"]: r["imported_from"] for r in again["agents"]} == {
        r["canonical_id"]: SOURCE for r in seeded
    }


@pytest.mark.asyncio
async def test_clashing_canonical_id_is_409_and_nothing_is_written(nodes):
    exporter, controller = nodes
    seeded = await _seed_three(exporter)
    doc = await _export(exporter)
    first = dict(doc, agents=doc["agents"][:1])
    assert (await _import(controller, first)).status_code == 200
    before = await controller.row_count()

    clash = [dict(r) for r in doc["agents"]]
    clash[0]["framework"] = "something-else"
    resp = await _import(controller, dict(doc, agents=clash))
    assert resp.status_code == 409, resp.text
    conflicts = resp.json()["conflicts"]
    assert [c["canonical_id"] for c in conflicts] == [seeded[0]["canonical_id"]]
    assert conflicts[0]["fields"] == ["framework"]
    assert await controller.row_count() == before
    for src in seeded[1:]:
        assert await controller.store.get(src["canonical_id"]) is None


@pytest.mark.asyncio
async def test_handle_held_by_another_agent_is_409_and_never_reassigned(nodes):
    exporter, controller = nodes
    seeded = await _seed_three(exporter)
    held = await controller.store.register(
        framework="hermes", display_name="Local", handle=seeded[1]["handle"],
        origin="taos-deployed",
    )
    before = await controller.row_count()
    resp = await _import(controller, await _export(exporter))
    assert resp.status_code == 409, resp.text
    conflicts = resp.json()["conflicts"]
    assert conflicts == [{
        "canonical_id": seeded[1]["canonical_id"],
        "reason": "handle_taken",
        "handle": seeded[1]["handle"],
        "held_by": held["canonical_id"],
    }]
    assert await controller.row_count() == before
    assert (await controller.store.get(held["canonical_id"]))["handle"] == seeded[1]["handle"]


@pytest.mark.asyncio
async def test_rerunning_the_import_is_a_no_op(nodes):
    exporter, controller = nodes
    seeded = await _seed_three(exporter)
    doc = await _export(exporter)
    assert (await _import(controller, doc)).status_code == 200
    before = await controller.row_count()
    resp = await _import(controller, doc)
    assert resp.status_code == 200, resp.text
    assert {r["outcome"] for r in resp.json()["rows"]} == {"unchanged"}
    assert await controller.row_count() == before
    assert len(await controller.store.list_sponsorships_for_identity(
        seeded[0]["canonical_id"])) == 1


@pytest.mark.asyncio
async def test_non_admin_gets_403(nodes):
    exporter, controller = nodes
    await _seed_three(exporter)
    doc = await _export(exporter)
    assert (await exporter.member.get("/api/agents/registry/export")).status_code == 403
    resp = await controller.member.post("/api/agents/registry/import", json={"document": doc})
    assert resp.status_code == 403, resp.text
    assert await controller.row_count() == 0
    moved = await exporter.member.post(
        "/api/agents/registry/mark-moved",
        json={"controller": CONTROLLER_URL, "canonical_ids": [doc["agents"][0]["canonical_id"]]},
    )
    assert moved.status_code == 403, moved.text
    # The same import as an admin succeeds, so the 403 is the auth gate.
    assert (await _import(controller, doc)).status_code == 200


@pytest.mark.asyncio
async def test_exporter_rows_read_moved_after_import(nodes):
    exporter, controller = nodes
    seeded = await _seed_three(exporter)
    doc = await _export(exporter)
    result = (await _import(controller, doc)).json()
    ids = [r["canonical_id"] for r in result["rows"] if r["outcome"] in ("imported", "unchanged")]
    resp = await exporter.admin.post(
        "/api/agents/registry/mark-moved",
        json={"controller": CONTROLLER_URL, "canonical_ids": ids},
    )
    assert resp.status_code == 200, resp.text
    assert {r["outcome"] for r in resp.json()["rows"]} == {"moved"}

    for src in seeded:
        rec = await exporter.store.get(src["canonical_id"])
        assert rec["status"] == "moved"
        assert rec["handle"] == src["handle"]
        # The exporter's resolver points at the controller instead of serving it.
        got = await exporter.admin.get(f"/api/agents/registry/{src['canonical_id']}")
        assert got.status_code == 410, got.text
        assert got.json()["moved_to"] == CONTROLLER_URL
        assert await exporter.store.get_by_handle(src["handle"]) is None

    # A second export still carries the original lifecycle status, so running
    # the whole flow again after the move changes nothing on the controller.
    before = await controller.row_count()
    redo = await _import(controller, await _export(exporter))
    assert redo.status_code == 200, redo.text
    assert {r["outcome"] for r in redo.json()["rows"]} == {"unchanged"}
    assert await controller.row_count() == before


@pytest.mark.asyncio
async def test_inactive_rows_are_skipped_unless_asked(nodes):
    exporter, controller = nodes
    seeded = await _seed_three(exporter)
    await exporter.store.set_status(seeded[2]["canonical_id"], "suspended")
    doc = await _export(exporter)

    resp = await _import(controller, doc)
    assert resp.status_code == 200, resp.text
    outcomes = {r["canonical_id"]: r["outcome"] for r in resp.json()["rows"]}
    assert outcomes[seeded[2]["canonical_id"]] == "skipped_inactive"
    assert await controller.store.get(seeded[2]["canonical_id"]) is None

    resp = await _import(controller, doc, include_inactive=True)
    outcomes = {r["canonical_id"]: r["outcome"] for r in resp.json()["rows"]}
    assert outcomes[seeded[2]["canonical_id"]] == "imported"
    assert (await controller.store.get(seeded[2]["canonical_id"]))["status"] == "suspended"


@pytest.mark.asyncio
async def test_inactive_row_never_reuses_a_handle_held_here(nodes):
    exporter, controller = nodes
    seeded = await _seed_three(exporter)
    await exporter.store.set_status(seeded[2]["canonical_id"], "suspended")
    held = await controller.store.register(
        framework="hermes", display_name="Local", handle=seeded[2]["handle"],
        origin="taos-deployed",
    )
    before = await controller.row_count()
    resp = await _import(controller, await _export(exporter), include_inactive=True)
    assert resp.status_code == 409, resp.text
    assert resp.json()["conflicts"] == [{
        "canonical_id": seeded[2]["canonical_id"],
        "reason": "handle_taken",
        "handle": seeded[2]["handle"],
        "held_by": held["canonical_id"],
    }]
    assert await controller.row_count() == before
