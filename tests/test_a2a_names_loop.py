"""A fault inside the controller must not end the loop that sends the name list."""
from __future__ import annotations

import pytest

from tinyagentos import a2a_names, a2a_names_sender

from test_a2a_names_sender import StandIn, _noop, _register, _sender, keypair, store  # noqa: F401


@pytest.mark.asyncio
async def test_a_fault_of_the_registry_does_not_end_the_loop(store, keypair, monkeypatch):  # noqa: F811
    await _register(store, "taos-dev")
    standin = StandIn()
    sender = _sender(store, keypair, standin)
    real, calls, waits, seen = store.list_all, [], [], []

    async def list_all():
        calls.append(1)
        if len(calls) < 3:
            raise OSError("database is locked")
        return await real()

    async def sleep(seconds):
        waits.append(seconds)
        seen.append(sender.last_outcome["status"])

    monkeypatch.setattr(store, "list_all", list_all)
    await a2a_names_sender.registry_loop(sender, sleep=sleep, max_passes=3)
    assert waits == [1.0, 2.0]
    assert seen == ["local_error", "local_error"]
    assert len(standin.received) == 1
    assert sender.last_outcome["status"] == "accepted"


@pytest.mark.asyncio
async def test_a_list_that_could_not_be_recorded_is_sent_again(store, keypair, monkeypatch):  # noqa: F811
    await _register(store, "taos-dev")
    standin = StandIn()
    sender = _sender(store, keypair, standin)
    real, calls = a2a_names_sender.set_last_revision, []

    async def record(registry, revision):
        calls.append(revision)
        if len(calls) == 1:
            raise OSError("disk full")
        await real(registry, revision)

    monkeypatch.setattr(a2a_names_sender, "set_last_revision", record)
    await a2a_names_sender.registry_loop(sender, sleep=lambda s: _noop(), max_passes=2)
    assert sender.last_outcome["status"] in ("accepted", "resent")
    assert await a2a_names.get_last_revision(store) == standin.held


@pytest.mark.asyncio
async def test_a_name_taken_back_is_sent_when_the_list_between_was_not_recorded(store, keypair, monkeypatch):  # noqa: F811
    """taOSmd holds list B, the record of B failed, the agent gets its old name back: A must go out again."""
    cid = await _register(store, "taos-dev")
    standin = StandIn()
    sender = _sender(store, keypair, standin)
    await sender.pass_once()
    first = await store.list_all()
    real = a2a_names_sender.set_last_revision

    async def full(registry, revision):
        raise OSError("disk full")

    renamed = [dict(row, display_name="Another Name") for row in first]

    async def list_renamed():
        return renamed

    monkeypatch.setattr(a2a_names_sender, "set_last_revision", full)
    real_list = store.list_all
    monkeypatch.setattr(store, "list_all", list_renamed)
    with pytest.raises(OSError):
        await sender.pass_once()
    monkeypatch.setattr(a2a_names_sender, "set_last_revision", real)
    monkeypatch.setattr(store, "list_all", real_list)
    outcome = await sender.pass_once()
    assert outcome is not None and outcome["status"] in ("accepted", "resent"), cid


@pytest.mark.asyncio
@pytest.mark.parametrize("status, whole", [("no_route", 3600.0), ("server_error", 60.0)])
async def test_a_change_during_a_long_wait_is_sent_within_five_seconds(status, whole):
    """Unchanged: the whole wait passes, in steps of five seconds. Changed: the wait ends at the next step."""

    class Sender:
        def __init__(self, change_after):
            self.passes, self.looks, self.change_after = 0, 0, change_after

        async def pass_once(self):
            self.passes += 1
            return {"status": status, "retry_in": whole}

        async def changed_since_last_try(self):
            self.looks += 1
            return self.looks == self.change_after

    async def run(sender):
        waits = []

        async def sleep(seconds):
            waits.append(seconds)

        await a2a_names_sender.registry_loop(sender, sleep=sleep, max_passes=2)
        return waits

    same = await run(Sender(change_after=0))
    assert sum(same) == whole and max(same) == 5.0
    assert await run(Sender(change_after=2)) == [5.0, 5.0]


@pytest.mark.asyncio
async def test_the_sender_sees_a_change_since_its_last_try(store, keypair, monkeypatch):  # noqa: F811
    await _register(store, "taos-dev")

    async def no_route(url, body):
        return 404, {}

    sender = _sender(store, keypair, no_route)
    assert (await sender.pass_once())["status"] == "no_route"
    assert await sender.changed_since_last_try() is False
    await _register(store, "second")
    assert await sender.changed_since_last_try() is True

    async def broken():
        raise OSError("database is locked")

    monkeypatch.setattr(store, "list_all", broken)
    assert await sender.changed_since_last_try() is False


def test_a_name_with_spaces_around_it_is_left_out_and_takes_nothing():
    rows = [
        {"canonical_id": "one", "handle": " ok ", "display_name": " Alpha ", "status": "active"},
        {"canonical_id": "two", "handle": "ok", "display_name": "Alpha", "status": "active"},
    ]
    assert a2a_names.filter_colliding_names(rows) == [
        {"agent_id": "one", "names": ["one"]},
        {"agent_id": "two", "names": ["two", "ok", "Alpha"]},
    ]


@pytest.mark.asyncio
async def test_a_refused_list_is_asked_again_after_another_list_was_taken(store, keypair, monkeypatch):  # noqa: F811
    """A refused, B accepted, back to A: taOSmd holds B, so A must be sent, once."""
    await _register(store, "taos-dev")
    standin = StandIn(script=[(400, {"error": "bad name"})])
    sender = _sender(store, keypair, standin)
    list_a = await store.list_all()
    list_b = [dict(row, display_name="Another Name") for row in list_a]
    current = [list_a]

    async def list_all():
        return current[0]

    monkeypatch.setattr(store, "list_all", list_all)
    assert (await sender.pass_once())["status"] == "refused"
    assert await sender.pass_once() is None
    current[0] = list_b
    assert (await sender.pass_once())["status"] == "accepted"
    current[0] = list_a
    outcome = await sender.pass_once()
    assert outcome is not None and outcome["status"] == "accepted"
    assert await sender.pass_once() is None


@pytest.mark.asyncio
async def test_a_resend_refused_with_400_is_not_sent_again(store, keypair, caplog):  # noqa: F811
    await _register(store, "taos-dev")
    standin = StandIn([(409, {"held_revision": 7777}), (400, {"error": "bad name"})])
    sender = _sender(store, keypair, standin, clock=lambda: 100)
    outcome = await sender.pass_once()
    assert (outcome["status"], outcome["reason"]) == ("refused", "bad name")
    # The same agents are not offered again; a changed list is.
    assert await sender.pass_once() is None
    assert len(standin.received) == 2
    assert sum("refused the list" in r.getMessage() for r in caplog.records) == 1
    await _register(store, "another-agent")
    assert (await sender.pass_once())["status"] == "accepted"
