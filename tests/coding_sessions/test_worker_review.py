"""Containers on paired workers: cases found in review."""
from __future__ import annotations

import subprocess
import sys

import pytest

from tinyagentos.container_record import recorder

from .conftest import full, row
from .test_worker_containers import (  # noqa: F401  (hub_dir is a fixture)
    _LIST, _cred, _fetch, _lines, _paired, _take, hub_dir,
)
from .test_worker_renewal import _working

_HOUR = 3600


async def _gone_key(live):
    """A recorded, supplied container whose worker no longer holds a key."""
    _, rid, _ = await _working(live)
    await live.app.state.cluster_pairing.revoke("box")
    return rid


async def _kept(live, rid) -> bool:
    return (await live.app.state.app_containers.get(rid) is not None
            and await live.app.state.coding_live_store.container_line(rid) is not None)


@pytest.mark.asyncio
@pytest.mark.parametrize("method,path", [
    ("DELETE", "/api/cluster/workers/box"),
    ("POST", "/api/cluster/workers/box/revoke"),
    ("POST", "/api/cluster/workers/box/block"),
])
async def test_a_refused_call_forgets_nothing(live, method, path):
    rid = await _gone_key(live)
    other_id, other = live.person("other")
    users = live.app.state.auth._read_users()
    for u in users["users"]:
        if u["id"] == other_id:
            u["is_admin"] = False
    live.app.state.auth._write_users(users)
    async with live.anon() as nobody:
        assert (await nobody.request(method, path)).status_code in (401, 403)
    assert await _kept(live, rid)
    async with other:
        assert (await other.request(method, path)).status_code == 403
    assert await _kept(live, rid)
    async with live.anon() as forged:  # an admin's cookie, no CSRF header
        forged.cookies.set("taos_session", live.admin.cookies.get("taos_session"))
        assert (await forged.request(method, path)).status_code == 403
    assert await _kept(live, rid)


@pytest.mark.asyncio
async def test_an_admins_unregister_of_an_unlisted_worker_forgets_it(live):
    rid = await _gone_key(live)
    r = await live.admin.delete("/api/cluster/workers/box")
    assert r.status_code == 404, r.text
    assert await live.app.state.app_containers.get(rid) is None
    assert await live.app.state.coding_live_store.container_line(rid) is None


@pytest.mark.asyncio
async def test_a_remade_container_ends_the_old_line(live):
    await _paired(live)
    state = live.app.state
    record = recorder(state.app_containers, state.cluster_pairing, state)
    await record("leads", "box", "default", "")
    [old] = await state.app_containers.list(node="box")

    async def yes():
        return True

    await state.coding_live_store.issue_container(
        live.admin_id, old["id"], worker="box", key_fp="k", container="leads",
        credential="taoscol_x", file_sha="", pin="", allowed=yes)
    await record("leads", "box", "default", "")
    assert await state.coding_live_store.container_line(old["id"]) is None


@pytest.mark.asyncio
async def test_two_lines_with_one_name_keep_their_own_rows(live):
    key = await _paired(live)
    creds = []
    for project, instance in (("default", "aaaa"), ("two", "bbbb")):
        rid = (await _take(live, project=project)).json()["id"]
        creds.append(_cred(await _fetch(live, key, rid, instance=instance)))
    creds.append((await live.collector(live.admin, "leads on box"))["credential"])
    for cred in creds:
        assert (await live.sync(cred, full(row()))).status_code == 200
    rows = await live.app.state.coding_live_store.list_sessions(live.admin_id)
    assert [r["machine"] for r in rows] == ["leads on box"] * 3


@pytest.mark.asyncio
async def test_a_hand_made_name_cannot_clash_with_a_container(live):
    key = await _paired(live)
    rid = (await _take(live)).json()["id"]
    await live.collector(live.admin, rid)
    assert (await _fetch(live, key, rid)).status_code == 200
    other = (await _take(live, container="two")).json()["id"]
    assert (await _fetch(live, key, other)).status_code == 200
    await live.collector(live.admin, other)


@pytest.mark.asyncio
async def test_a_late_confirmation_keeps_the_credential_before(live, monkeypatch):
    key, rid, first = await _working(live)
    store = live.app.state.coding_live_store

    async def yes():
        return True

    line = await store.container_line(rid)
    await store.renew(line["collector_id"], "taoscol_b", "sha-b", "", held=line["file_sha"],
                      allowed=yes)
    real, done = store._write, []

    async def renewed_first(work, *, what):
        if what == "confirm collector credential" and not done:
            done.append(True)
            await store.renew(line["collector_id"], "taoscol_c", "sha-c", "", held="sha-b",
                              allowed=yes)
        return await real(work, what=what)

    monkeypatch.setattr(store, "_write", renewed_first)
    assert await store.by_credential("taoscol_b")
    assert done and await store.by_credential("taoscol_b")


@pytest.mark.asyncio
async def test_two_renewals_at_once_keep_what_the_worker_holds(live):
    key, rid, first = await _working(live)
    store = live.app.state.coding_live_store
    line = await store.container_line(rid)

    async def yes():
        return True

    for new in ("b", "c"):  # both asked holding the first file
        await store.renew(line["collector_id"], f"taoscol_{new}", f"sha-{new}", "",
                          held=line["file_sha"], allowed=yes)
    assert await store.by_credential(_cred(first))


@pytest.mark.asyncio
async def test_a_record_removed_while_issuing_is_a_plain_refusal(live, monkeypatch):
    key = await _paired(live)
    rid = (await _take(live)).json()["id"]
    records = live.app.state.app_containers
    real = records.next_serial

    async def removed_first(container_id):
        await records.delete(container_id)
        return await real(container_id)

    monkeypatch.setattr(records, "next_serial", removed_first)
    assert (await _fetch(live, key, rid)).status_code == 404


@pytest.mark.asyncio
async def test_claiming_a_record_takes_what_the_admin_gave(live):
    await _paired(live)
    await live.app.state.app_containers.create(
        name="leads", runtime="lxc", node="box", backend_ref="leads", project="default",
        created_by="user")
    r = await _take(live, uid=2001, gid=3001, instance_uuid="abcd")
    assert (r.json()["uid"], r.json()["gid"], r.json()["instance_uuid"]) == (2001, 3001, "abcd")


@pytest.mark.asyncio
async def test_claiming_keeps_what_the_admin_left_out(live):
    await _paired(live)
    await live.app.state.app_containers.create(
        name="leads", runtime="lxc", node="box", backend_ref="leads", project="default",
        instance_uuid="abcd", uid=2001, gid=3001, created_by="user")
    r = await _take(live)
    assert (r.json()["uid"], r.json()["gid"], r.json()["instance_uuid"]) == (2001, 3001, "abcd")


@pytest.mark.asyncio
async def test_switched_off_and_on_again_shows_rows(live):
    key = await _paired(live)
    rid = (await _take(live)).json()["id"]
    store = live.app.state.coding_live_store
    for _ in range(2):
        cred = _cred(await _fetch(live, key, rid))
        assert (await live.sync(cred, full(row()))).status_code == 200
        assert len(await store.list_sessions(live.admin_id)) == 1
        await store.end_where("container_id", rid)
        assert await store.list_sessions(live.admin_id) == []


@pytest.mark.asyncio
async def test_the_list_says_who_may_continue(live):
    await _paired(live)
    rid = (await _take(live)).json()["id"]
    await live.app.state.app_containers.suspend(rid, "the instance changed")
    [line] = await _lines(live)
    assert line["can_resume"] is True


@pytest.mark.parametrize("module", ["container_lines", "store"])
def test_either_module_can_be_imported_first(module):
    subprocess.run([sys.executable, "-c", f"import tinyagentos.coding_live.{module}"], check=True)
