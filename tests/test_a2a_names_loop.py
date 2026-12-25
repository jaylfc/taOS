"""A fault inside the controller must not end the loop that sends the name list."""
from __future__ import annotations

import pytest

from tinyagentos import a2a_names, a2a_names_sender

from .test_a2a_names_sender import StandIn, _noop, _register, _sender, keypair, store  # noqa: F401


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
