"""Review findings on the live list: each was red before its fix.

Also: a slow session list must not hold the agent events, and removing an
account stays repeatable when the clean-up of its sessions fails."""
from __future__ import annotations

import asyncio
import hashlib
import sqlite3
import threading
from datetime import UTC, datetime
from types import SimpleNamespace

import pytest

from tinyagentos.coding_live.store import CodingLiveStore
from tinyagentos.coding_live.stream import with_session_events
from tinyagentos.request_sweep import sweep_requests

from .conftest import bearer, full, row
from .test_live_collector import CREDS, _rows
from .test_live_device import Stream, fast  # noqa: F401  (fixture)


def _at(t: float) -> str:
    return datetime.fromtimestamp(t, UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


@pytest.mark.asyncio
async def test_a_skewed_time_stays_cut_after_the_controller_caught_up(live, clock):
    made = await live.collector(live.admin)
    start = clock.t
    message = full(row(state_since=_at(start + 20)))
    for later in (0, 10, 30):
        clock.t = start + later
        assert (await live.sync(made["credential"], message)).status_code == 200
        assert (await _rows(live))[0]["state_since"] == _at(start), later
    # a new transition brings its own time
    clock.t = start + 60
    await live.sync(made["credential"], full(row(state_since=_at(start + 50))))
    assert (await _rows(live))[0]["state_since"] == _at(start + 50)


@pytest.mark.asyncio
async def test_a_database_without_the_reported_time_gains_it(tmp_path):
    path = tmp_path / "coding_sessions.db"
    store = CodingLiveStore(path)
    await store.init()
    await store.close()
    db = sqlite3.connect(path)
    db.execute("ALTER TABLE coding_live_sessions DROP COLUMN reported_since")
    db.commit()
    db.close()
    await store.init()
    cur = await store._db.execute("PRAGMA table_info(coding_live_sessions)")
    assert "reported_since" in {r[1] for r in await cur.fetchall()}
    await store.close()


@pytest.mark.asyncio
@pytest.mark.parametrize("bad", [b"nonsense", b'{"full": true, "sessions": [1]}'])
async def test_a_refusal_yields_to_a_list_accepted_meanwhile(live, clock, monkeypatch, bad):
    from tinyagentos.coding_live import wire
    from tinyagentos.routes import coding_collectors

    made = await live.collector(live.admin)
    assert (await live.sync(made["credential"], full(row()))).status_code == 200
    real = coding_collectors._capped_body

    async def overtaken(request):
        await real(request)
        clock.t += 1
        await live.app.state.coding_live_store.apply(made["collector_id"], wire.parse(
            b'{"full": true, "sessions": []}'))
        return bad

    clock.t += 1
    monkeypatch.setattr(coding_collectors, "_capped_body", overtaken)
    assert (await live.sync(made["credential"], full(row()))).status_code == 422
    listed = (await live.admin.get(CREDS)).json()["collectors"]
    assert listed[0]["status"] == "online"


@pytest.mark.asyncio
async def test_no_frame_leaves_after_the_device_is_gone(live):
    store = live.app.state.device_store
    device = await live.device(live.admin_id, right=False)
    request = SimpleNamespace(app=live.app, headers=bearer(device["scoped_token"]))
    request.headers = {"authorization": request.headers["Authorization"]}

    async def inner():
        yield b"one"
        yield b"two"

    stream = with_session_events(request, live.admin_id, inner(), poll=60, step=0.05)
    assert await anext(stream) == b"one"  # agents:read alone is enough
    await store.revoke(device["device_id"])
    with pytest.raises(StopAsyncIteration):
        await anext(stream)


@pytest.mark.asyncio
async def test_agent_events_go_on_while_the_session_list_hangs(live, clock, fast, monkeypatch):  # noqa: F811
    device = await live.device(live.admin_id)
    asked = asyncio.Event()

    async def hang(user_id):
        asked.set()
        await asyncio.Event().wait()

    monkeypatch.setattr(live.app.state.coding_live_store, "sessions_and_links", hang)
    stream = Stream(live, device)
    # The owner buffer is filled before the frame is sent, so wait for the
    # frame gate: count may_pass calls that came after "late-one" was buffered.
    from tinyagentos.coding_live import stream as live_stream
    from tinyagentos.routes import device_state

    def late_in_buffer() -> bool:
        return any(
            "late-one" in data
            for buf in device_state._owner_buffers.values()
            for _eid, _etype, data in buf["events"])

    real_may_pass = live_stream._SessionFeed.may_pass
    sent_after_late = []

    async def counting_may_pass(self):
        allowed = await real_may_pass(self)
        if late_in_buffer():
            sent_after_late.append(1)
        return allowed

    monkeypatch.setattr(live_stream._SessionFeed, "may_pass", counting_may_pass)
    try:
        await asyncio.wait_for(asked.wait(), timeout=5)
        live.app.state.config.agents = [
            {"name": "late-one", "framework": "openclaw", "user_id": live.admin_id}]
        await stream.until(lambda: bool(sent_after_late))
        # revoking ends the agent events, and with them the whole stream
        assert "late-one" in await stream.end()
    finally:
        stream.task.cancel()


@pytest.mark.asyncio
async def test_a_failed_clean_up_leaves_the_account_to_delete_again(live, clock, monkeypatch):
    bob_id, bob = live.person("bob")
    async with bob:
        made = await live.collector(bob)
    await live.sync(made["credential"], full(row()))
    store = live.app.state.coding_live_store
    real = store.remove_user

    async def fail(user_id):
        monkeypatch.setattr(store, "remove_user", real)
        raise RuntimeError("database is locked")

    monkeypatch.setattr(store, "remove_user", fail)
    with pytest.raises(RuntimeError):
        await live.admin.delete("/auth/users/bob")
    assert live.app.state.auth.find_user("bob") is not None
    r = await live.admin.delete("/auth/users/bob")
    assert r.status_code == 200, r.text
    assert await store.list_sessions(bob_id) == []
    assert await store.by_credential(made["credential"]) is None


@pytest.mark.asyncio
async def test_a_refused_deletion_touches_no_sessions(live, clock):
    made = await live.collector(live.admin)
    await live.sync(made["credential"], full(row()))
    r = await live.admin.delete("/auth/users/admin")
    assert r.status_code == 400, r.text
    store = live.app.state.coding_live_store
    assert len(await store.list_sessions(live.admin_id)) == 1
    assert await store.by_credential(made["credential"]) is not None


@pytest.mark.asyncio
async def test_a_deletion_that_is_refused_meanwhile_touches_nothing(live, clock, monkeypatch):
    """Two admins delete each other: the second is refused, and the one who
    stays keeps their sessions and collectors."""
    bob_id, bob = live.person("bob")
    auth = live.app.state.auth
    data = auth._read_users()
    next(u for u in data["users"] if u["id"] == bob_id)["is_admin"] = True
    auth._write_users(data)
    store = live.app.state.coding_live_store
    real = store.remove_user

    async def slow(user_id):
        await asyncio.sleep(0.2)
        return await real(user_id)

    async with bob:
        made = {"admin": await live.collector(live.admin), "bob": await live.collector(bob)}
        monkeypatch.setattr(store, "remove_user", slow)
        first, second = await asyncio.gather(
            live.admin.delete("/auth/users/bob"), bob.delete("/auth/users/admin"))
    assert sorted([first.status_code, second.status_code])[0] == 200
    assert max(first.status_code, second.status_code) in (400, 401, 403)
    stays = "admin" if first.status_code == 200 else "bob"
    assert auth.find_user(stays) is not None
    assert await store.by_credential(made[stays]["credential"]) is not None


@pytest.mark.asyncio
async def test_no_other_write_fits_inside_a_deletion(live, monkeypatch):
    """A write that read the accounts before the deletion, and saved after it,
    would bring the account back."""
    _, bob = live.person("bob")
    await bob.aclose()
    auth = live.app.state.auth
    writer = threading.Thread(
        target=auth.update_profile, args=("admin", "Changed Meanwhile", None))
    real = auth.revoke_user_sessions
    fitted_in = []

    def in_the_middle(user_id):
        writer.start()
        writer.join(0.5)
        fitted_in.append(not writer.is_alive())
        return real(user_id)

    monkeypatch.setattr(auth, "revoke_user_sessions", in_the_middle)
    auth.delete_user("bob", "admin")
    writer.join(5)
    assert fitted_in == [False]
    assert auth.find_user("bob") is None
    assert auth.find_user("admin")["full_name"] == "Changed Meanwhile"


@pytest.mark.asyncio
async def test_removing_a_person_ends_their_open_collector_requests(live, clock):
    bob_id, bob = live.person("bob")
    await bob.aclose()
    store = live.app.state.coding_live_store
    hashed = hashlib.sha256(b"secret").hexdigest()
    allowed, _ = await store.add_request(bob_id, "workbench", hashed, clock.t)
    assert await store.answer_request(allowed, bob_id, True, clock.t) == ("workbench", [])
    waiting, _ = await store.add_request(bob_id, "laptop", hashed, clock.t)
    r = await live.admin.delete("/auth/users/bob")
    assert r.status_code == 200, r.text
    # an allowed one is refused; an open one is marked so that its card is ended
    for request_id, status in ((allowed, "denied"), (waiting, "replaced")):
        found = await store.read_request(request_id, "secret", clock.t)
        assert found["status"] == status, found
    assert not await store.collect_request(allowed)


async def _open_card(live, owner_id, machine, clock):
    """An unanswered request with its Decision card and notification."""
    state = live.app.state
    hashed = hashlib.sha256(b"secret").hexdigest()
    request_id, _ = await state.coding_live_store.add_request(owner_id, machine, hashed, clock.t)
    card = await state.decision_store.create(
        from_agent="@taOSc", question=f"Show {machine}?", type="approve_deny",
        priority="blocking", project_id=None, user_id=owner_id,
        metadata={"_server_raised": True, "kind": "coding-collector-request",
                  "collector_request_id": request_id})
    await state.coding_live_store.set_request_decision(request_id, card["id"])
    await state.notifications.add(
        title="Coding sessions", message=machine, level="warning", source="decisions",
        user_id=owner_id, data={"decision_id": card["id"]})
    return card["id"]


@pytest.mark.asyncio
@pytest.mark.parametrize("fails_first", [False, True])
async def test_removing_a_person_ends_their_open_request_cards(live, clock, monkeypatch, fails_first):
    bob_id, bob = live.person("bob")
    await bob.aclose()
    state = live.app.state
    card = await _open_card(live, bob_id, "laptop", clock)
    real = state.decision_store.supersede_if_pending

    async def locked(decision_id):
        monkeypatch.setattr(state.decision_store, "supersede_if_pending", real)
        raise RuntimeError("database is locked")

    if fails_first:
        monkeypatch.setattr(state.decision_store, "supersede_if_pending", locked)
    r = await live.admin.delete("/auth/users/bob")
    assert r.status_code == 200, r.text
    if fails_first:
        assert (await state.decision_store.get(card))["status"] == "pending"
        await sweep_requests(live.app)
    assert (await state.decision_store.get(card))["status"] == "superseded"
    assert await state.notifications.list(limit=100, user_id=bob_id) == []
    assert await state.coding_live_store.replaced_requests() == []
