"""A recorded container's credential over time: renewal, ending, what is shown."""
from __future__ import annotations

import asyncio
import hashlib

import pytest

from .conftest import full, row
from .test_worker_containers import (  # noqa: F401  (hub_dir is a fixture)
    _LIST, _cred, _fetch, _lines, _paired, _serves, _take, hub_dir,
)

_HOUR = 3600


def _sha(r) -> str:
    return hashlib.sha256(r.json()["content"].encode()).hexdigest()


async def _working(live):
    """A recorded container that has its file and has sent one list."""
    key = await _paired(live)
    rid = (await _take(live)).json()["id"]
    r = await _fetch(live, key, rid)
    assert (await live.sync(_cred(r), full(row()))).status_code == 200
    return key, rid, r


@pytest.mark.asyncio
async def test_a_new_certificate_or_port_is_not_unchanged(live):
    key, rid, first = await _working(live)
    live.app.state.device_tls_fingerprint = ":".join(["AB"] * 32)
    r = await _fetch(live, key, rid, have=_sha(first))
    assert "AB:AB" in r.json()["content"]


@pytest.mark.asyncio
async def test_a_credential_is_renewed_daily_and_the_old_ends_when_the_new_is_used(live, clock):
    key, rid, first = await _working(live)
    clock.t += 19 * _HOUR
    assert (await _fetch(live, key, rid, have=_sha(first))).json() == {"unchanged": True}
    clock.t += 2 * _HOUR
    second = await _fetch(live, key, rid, have=_sha(first))
    assert _cred(second) != _cred(first)
    assert (await live.sync(_cred(first), full(row()))).status_code == 200  # not yet confirmed
    # the write failed: the file is still the old one, which goes on working
    third = await _fetch(live, key, rid, have=_sha(first))
    assert (await live.sync(_cred(first), full(row()))).status_code == 200
    assert (await live.sync(_cred(third), full(row()))).status_code == 200
    assert (await live.sync(_cred(first), full(row()))).status_code == 401
    assert (await live.sync(_cred(second), full(row()))).status_code == 401
    assert len(await _lines(live)) == 1


@pytest.mark.asyncio
async def test_a_credential_nobody_renews_dies_within_a_day(live, clock):
    key, rid, first = await _working(live)
    clock.t += 24 * _HOUR + 1
    assert (await live.sync(_cred(first), full(row()))).status_code == 401
    again = await _fetch(live, key, rid, have=_sha(first))
    assert (await live.sync(_cred(again), full(row()))).status_code == 200


@pytest.mark.asyncio
async def test_a_failure_that_lasts_is_shown_to_the_owner(live, clock):
    key = await _paired(live)
    rid = (await _take(live)).json()["id"]
    made_at = (await live.app.state.app_containers.get(rid))["created_at"]
    clock.t = made_at + 60
    assert [c["status"] for c in await _lines(live)] == ["setting_up"]
    clock.t = made_at + 700
    [line] = await _lines(live)
    assert line["status"] == "not_sending" and line["reason"]
    r = await _fetch(live, key, rid)  # written again and again, never used
    [line] = await _lines(live)
    assert line["status"] == "not_sending"
    assert (await live.sync(_cred(r), full(row()))).status_code == 200
    assert [c["status"] for c in await _lines(live)] == ["online"]


@pytest.mark.asyncio
async def test_a_line_with_no_credential_yet_can_be_removed(live):
    key = await _paired(live)
    await _take(live)
    [line] = await _lines(live)
    r = await live.admin.delete(f"{_LIST}/{line['collector_id']}")
    assert r.status_code == 200, r.text
    assert [c["status"] for c in await _lines(live)] == ["off"]
    assert await _serves(live, key) == []


@pytest.mark.asyncio
async def test_switched_off_ends_the_credential_whoever_set_it(live):
    _, rid, first = await _working(live)
    await live.app.state.app_containers.set_collector_off(rid, True)
    assert (await live.sync(_cred(first), full(row()))).status_code == 401


@pytest.mark.asyncio
async def test_taken_over_twice_at_once_has_one_winner(live):
    await _paired(live)
    both = await asyncio.gather(_take(live), _take(live))
    assert sorted(r.status_code for r in both) == [201, 409]


@pytest.mark.asyncio
async def test_a_renewal_that_fails_half_way_is_done_again(live, clock, monkeypatch):
    key, rid, first = await _working(live)
    clock.t += 21 * _HOUR
    store = live.app.state.coding_live_store

    async def broken(*args, **kw):
        raise OSError("disk")

    for part, name in ((store, "renew"), (live.app.state.app_containers, "next_serial")):
        with monkeypatch.context() as m:
            m.setattr(part, name, broken)
            try:
                await _fetch(live, key, rid, have=_sha(first))
            except OSError:
                pass
        r = await _fetch(live, key, rid, have=_sha(first))
        assert "content" in r.json(), name
    assert (await live.sync(_cred(r), full(row()))).status_code == 200


@pytest.mark.asyncio
async def test_a_paired_device_cannot_hold_a_container(live):
    await _paired(live)
    db = live.app.state.cluster_pairing._db
    await db.execute("UPDATE cluster_pairings SET kind = 'device'")
    await db.commit()
    assert (await _take(live)).status_code == 404


@pytest.mark.asyncio
async def test_a_record_with_no_owner_can_be_taken_over(live):
    key = await _paired(live)
    made = await live.app.state.app_containers.create(
        name="leads", runtime="lxc", node="box", backend_ref="leads", project="default",
        created_by="user")
    r = await _take(live)
    assert r.status_code == 201, r.text
    assert (r.json()["id"], r.json()["owner_id"]) == (made["id"], live.admin_id)
    assert (await _fetch(live, key, made["id"])).status_code == 200
    assert (await _take(live)).status_code == 409


@pytest.mark.asyncio
async def test_an_owner_who_is_no_longer_admin_loses_what_they_took_over(live):
    key, rid, first = await _working(live)
    other, _ = live.person("other")
    store = live.app.state.app_containers
    await store._db.execute("UPDATE app_containers SET owner_id = ? WHERE id = ?", (other, rid))
    await store._db.commit()
    assert (await live.sync(_cred(first), full(row()))).status_code == 401
    assert (await _fetch(live, key, rid)).status_code == 409


@pytest.mark.asyncio
async def test_a_container_taos_made_is_quiet_until_it_has_a_credential(live, clock):
    key = await _paired(live)
    store = live.app.state.app_containers
    made = await store.create(
        name="app", runtime="lxc", node="box", backend_ref="app", project="default",
        created_by="user", owner_id=live.admin_id,
        pairing_fp=hashlib.sha256(key).hexdigest()[:16])
    clock.t = made["created_at"] + 700
    assert await _lines(live) == []
    await _fetch(live, key, made["id"])
    clock.t += 700
    assert [c["status"] for c in await _lines(live)] == ["not_sending"]


@pytest.mark.asyncio
async def test_a_machine_that_never_asks_is_named_as_the_reason(live, clock):
    key = await _paired(live)
    await _take(live)
    made_at = (await live.app.state.app_containers.list())[0]["created_at"]
    clock.t = made_at + 700
    [line] = await _lines(live)
    assert "has not asked" in line["reason"]
    await _serves(live, key)
    [line] = await _lines(live)
    assert line["status"] == "not_sending" and "has not asked" not in line["reason"]


@pytest.mark.asyncio
@pytest.mark.parametrize("renewing", [False, True])
async def test_removed_while_issuing_leaves_no_credential(live, clock, monkeypatch, renewing):
    key, rid, first = await _working(live)
    clock.t += 21 * _HOUR if renewing else 1
    [line] = await _lines(live)
    records = live.app.state.app_containers
    real = records.next_serial

    async def remove_then(container_id):
        r = await live.admin.delete(f"{_LIST}/{line['collector_id']}")
        assert r.status_code == 200, r.text
        return await real(container_id)

    monkeypatch.setattr(records, "next_serial", remove_then)
    have = _sha(first) if renewing else ""
    assert (await _fetch(live, key, rid, have=have)).status_code == 404
    assert await live.app.state.coding_live_store.container_line(rid) is None
    assert [c["status"] for c in await _lines(live)] == ["off"]


@pytest.mark.asyncio
async def test_remove_of_a_line_replaced_meanwhile_still_switches_off(live):
    key, rid, first = await _working(live)
    [line] = await _lines(live)
    await _fetch(live, key, rid)  # no file there any more: a new line
    r = await live.admin.delete(f"{_LIST}/{line['collector_id']}")
    assert r.status_code == 200, r.text
    assert await live.app.state.coding_live_store.container_line(rid) is None
    assert await _serves(live, key) == []
