"""The live list under cancellation, removal, clock changes and abuse, and the
guards on its routes."""
from __future__ import annotations

import asyncio
import sqlite3

import pytest
from httpx import ASGITransport, AsyncClient

from tinyagentos.coding_live.store import SyncRefused
from tinyagentos.coding_live.stream import _SessionFeed
from tinyagentos.coding_live.wire import parse

from .conftest import PLAIN, delta, full, row
from .test_live_device import Stream, _session_events, fast  # noqa: F401

_CREDS = "/api/coding-sessions/collector/credentials"


def _message(body: dict):
    import json

    return parse(json.dumps(body).encode())


async def _count(store, sql="SELECT COUNT(*) FROM coding_live_sessions"):
    async with await store._db.execute(sql) as cur:
        return (await cur.fetchone())[0]


@pytest.mark.asyncio
async def test_reading_deletes_nothing(live, clock):
    made = await live.collector(live.admin)
    assert (await live.sync(made["credential"], full(row()))).status_code == 200
    clock.t += 25 * 3600
    store = live.app.state.coding_live_store
    assert await store.list_sessions(live.admin_id) == []
    assert await _count(store) == 1
    other = await live.collector(live.admin, "second")
    assert (await live.sync(other["credential"], full())).status_code == 200
    assert await _count(store) == 0


@pytest.mark.asyncio
async def test_a_sync_cancelled_while_waiting_does_not_wedge_the_store(live, clock):
    made = await live.collector(live.admin)
    store = live.app.state.coding_live_store
    other = sqlite3.connect(store.db_path, isolation_level=None)
    other.execute("BEGIN IMMEDIATE")
    task = asyncio.ensure_future(store.apply(made["collector_id"], _message(full(row()))))
    await asyncio.sleep(0.3)  # waiting for the database
    task.cancel()
    other.execute("ROLLBACK")
    other.close()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert await store.apply(made["collector_id"], _message(full(row("2")))) == 1


@pytest.mark.asyncio
async def test_removing_a_person_drops_their_rows_and_credentials(live, clock):
    bob_id, bob = live.person("bob")
    async with bob:
        made = await live.collector(bob)
        assert (await live.sync(made["credential"], full(row()))).status_code == 200
    mine = await live.collector(live.admin)
    assert (await live.sync(mine["credential"], full(row()))).status_code == 200
    r = await live.admin.delete("/auth/users/bob")
    assert r.status_code == 200, r.text
    store = live.app.state.coding_live_store
    assert await _count(store) == 1
    assert await store.by_credential(made["credential"]) is None
    assert await store.by_credential(mine["credential"]) is not None


@pytest.mark.asyncio
async def test_a_credential_of_a_person_who_no_longer_exists_is_refused(live, clock):
    bob_id, bob = live.person("bob")
    async with bob:
        made = await live.collector(bob)
    # removed without the route, so only the guard on the sync stands
    live.app.state.auth.delete_user("bob", "admin")
    r = await live.sync(made["credential"], full(row()))
    assert r.status_code == 401, r.text


@pytest.mark.asyncio
async def test_the_transaction_checks_the_credential_again(live, clock):
    store = live.app.state.coding_live_store
    made = await live.collector(live.admin, approve=False)
    with pytest.raises(SyncRefused) as refused:
        await store.apply(made["collector_id"], _message(full(row())))
    assert refused.value.status == 403
    await store.approve(live.admin_id, made["collector_id"])
    await store.revoke(live.admin_id, made["collector_id"])
    with pytest.raises(SyncRefused) as refused:
        await store.apply(made["collector_id"], _message(full(row())))
    assert refused.value.status == 401
    assert await _count(store) == 0


@pytest.mark.asyncio
async def test_the_new_routes_need_a_csrf_token(live, clock):
    made = await live.collector(live.admin, approve=False)
    device = await live.device(live.admin_id, right=False)
    token = live.app.state.auth.create_session(user_id=live.admin_id, long_lived=True)
    one = f"{_CREDS}/{made['collector_id']}"
    async with AsyncClient(transport=ASGITransport(app=live.app), base_url=PLAIN,
                           cookies={"taos_session": token}) as forged:
        for method, url, body in (
            ("POST", _CREDS, {"machine": "forged"}),
            ("POST", f"{one}/approve", None),
            ("DELETE", one, None),
            ("PUT", f"/api/devices/{device['device_id']}/sessions-read", {"enabled": True}),
        ):
            r = await forged.request(method, url, json=body)
            assert r.status_code == 403, (method, url, r.text)
    listed = await live.app.state.coding_live_store.list_collectors(live.admin_id)
    assert [c["status"] for c in listed] == ["waiting_approval"]


@pytest.mark.asyncio
@pytest.mark.usefixtures("fast")
async def test_an_error_in_the_session_list_leaves_the_stream_running(live, clock, monkeypatch):
    device = await live.device(live.admin_id)
    calls = []

    async def broken(owner):
        calls.append(owner)
        raise sqlite3.OperationalError("disk I/O error")

    monkeypatch.setattr(live.app.state.coding_live_store, "sessions_and_links", broken)
    stream = Stream(live, device)
    await stream.until(lambda: len(calls) > 1)
    assert not stream.task.done()
    assert len(calls) > 1
    assert _session_events(await stream.end()) == []


@pytest.mark.asyncio
async def test_a_clock_gone_back_does_not_show_a_machine_as_online(live, clock):
    made = await live.collector(live.admin)
    assert (await live.sync(made["credential"], full(row()))).status_code == 200
    clock.t -= 3600
    store = live.app.state.coding_live_store
    assert [s["online"] for s in await store.list_sessions(live.admin_id)] == [False]
    assert (await store.list_collectors(live.admin_id))[0]["status"] == "offline"
    assert (await live.sync(made["credential"], delta())).status_code == 409


@pytest.mark.asyncio
async def test_one_person_holds_at_most_500_sessions(live, clock):
    def many(n):
        return full(*[row(str(i)) for i in range(n)])

    creds = [(await live.collector(live.admin, f"m{i}"))["credential"] for i in range(3)]
    assert (await live.sync(creds[0], many(200))).status_code == 200
    assert (await live.sync(creds[1], many(200))).status_code == 200
    r = await live.sync(creds[2], many(101))
    assert r.status_code == 413, r.text
    assert r.json() == {"error": "too_many_sessions", "limit": 500}
    assert (await live.sync(creds[2], many(100))).status_code == 200
    assert (await live.sync(creds[0], many(200))).status_code == 200  # its own rows count once


@pytest.mark.asyncio
async def test_one_person_has_at_most_20_collectors(live, clock):
    for i in range(20):
        await live.collector(live.admin, f"m{i}", approve=False)
    r = await live.admin.post(_CREDS, json={"machine": "one-more"})
    assert r.status_code == 409, r.text


@pytest.mark.asyncio
async def test_rate_limits_are_per_person(live, clock, monkeypatch):
    import tinyagentos.coding_live.limits as limits

    monkeypatch.setattr(limits, "SYNCS_PER_MINUTE", 3)
    monkeypatch.setattr(limits, "LISTS_PER_MINUTE", 2)
    one = await live.collector(live.admin, "a")
    two = await live.collector(live.admin, "b")
    bob_id, bob = live.person("bob")
    async with bob:
        theirs = await live.collector(bob)
    for cred in (one, two, one):
        assert (await live.sync(cred["credential"], full())).status_code == 200
    r = await live.sync(two["credential"], full())
    assert r.status_code == 429 and int(r.headers["retry-after"]) >= 1, r.text
    assert (await live.sync(theirs["credential"], full())).status_code == 200

    mine = await live.device(live.admin_id)
    for _ in range(2):
        assert (await live.get_list(mine)).status_code == 200
    r = await live.get_list(await live.device(live.admin_id))  # per person, not per device
    assert r.status_code == 429 and int(r.headers["retry-after"]) >= 1, r.text
    assert (await live.get_list(await live.device(bob_id))).status_code == 200


@pytest.mark.asyncio
async def test_the_certificate_and_port_come_with_the_credential(live, clock, monkeypatch):
    monkeypatch.setenv("TAOS_DEVICE_TLS_PORT", "7443")
    live.app.state.device_tls_fingerprint = "ab:cd:ef"
    pin = {"server_cert_fingerprint": "ab:cd:ef", "tls_port": 7443}
    made = await live.collector(live.admin, approve=False)
    assert {k: made[k] for k in pin} == pin
    r = await live.admin.post(f"{_CREDS}/{made['collector_id']}/approve")
    assert r.status_code == 200 and r.json() == {"approved": True, **pin}


@pytest.mark.asyncio
async def test_without_a_certificate_there_is_no_credential(live, clock):
    live.app.state.device_tls_fingerprint = None
    r = await live.admin.post(_CREDS, json={"machine": "workbench"})
    assert r.status_code == 503
    assert (await live.admin.get(_CREDS)).json() == {"collectors": []}


@pytest.mark.asyncio
@pytest.mark.usefixtures("fast")
async def test_a_change_is_not_lost_to_one_read_error(live, clock, monkeypatch):
    made = await live.collector(live.admin)
    assert (await live.sync(made["credential"], full(row()))).status_code == 200
    device = await live.device(live.admin_id)
    stream = Stream(live, device)
    await stream.events(1)

    # One failure of the check that runs after the changed list was read.
    real, failed = _SessionFeed._allowed, []

    # Keep-alive frames ask with ``needed``: they pass, or the stream would end here.
    async def allowed(feed, needed=None):
        if needed is None and not failed and feed.sent and any(r["state"] == "waiting" for r in feed.sent.values()):
            failed.append(1)
            raise sqlite3.OperationalError("disk I/O error")
        return await real(feed, needed)

    monkeypatch.setattr(_SessionFeed, "_allowed", allowed)
    assert (await live.sync(made["credential"], delta(row(state="waiting")))).status_code == 200

    def states(events):
        return [r["state"] for _, d in events for r in d.get("sessions", [d])]

    await stream.until(lambda: "waiting" in states(_session_events(stream.sent.decode())))
    assert failed
    events = _session_events(await stream.end())
    assert states(events)[-1] == "waiting", events


@pytest.mark.asyncio
async def test_no_credential_is_handed_out_while_the_secure_port_is_off(live):
    made = await live.collector(live.admin, approve=False)
    error = {"error": "the secure device port is not running"}
    for running in (None, lambda: False):
        live.app.state.device_tls_running = running
        r = await live.admin.post(_CREDS, json={"machine": "second"})
        assert (r.status_code, r.json()) == (503, error)
        r = await live.admin.post(f"{_CREDS}/{made['collector_id']}/approve")
        assert (r.status_code, r.json()) == (503, error)
    listed = (await live.admin.get(_CREDS)).json()["collectors"]
    assert [c["status"] for c in listed] == ["waiting_approval"]


def test_the_server_runner_says_whether_the_secure_port_runs(monkeypatch):
    from types import SimpleNamespace

    from tinyagentos import __main__ as runner

    seen = {}

    async def serve(main_server, proxy_server=None, *, sidecars=(), tls_server=None):
        seen["tls"] = tls_server
        return True

    monkeypatch.setattr(runner, "_serve_until_first_exit", serve)
    app = SimpleNamespace(state=SimpleNamespace(device_tls_cert_path="c", device_tls_key_path="k"))
    runner._serve_dual_port(app, host="127.0.0.1", port=30001, proxy_port=0, tls_port=30002)
    assert app.state.device_tls_running() is False  # not bound yet
    seen["tls"].started = True
    assert app.state.device_tls_running() is True
    seen["tls"].should_exit = True
    assert app.state.device_tls_running() is False
