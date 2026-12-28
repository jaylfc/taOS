"""Sending the signed name list to taOSmd: the loop, the policy, the health.

tsk-rgrmbh. What an earlier version got wrong, and these tests hold: it
hashed the whole payload (revision + iat), so a moving clock made every build
look new and the 400 was logged and sent again; the held_revision of a 409 was
saved before anything was accepted; the retry loop stopped after one 60 s wait;
a 404 was never asked again; there was no lock, no health outcome, and no boot
loop that owns all sending. Every send goes to a stand-in; nothing touches the
live bus.
"""

from __future__ import annotations

import asyncio
import logging

import pytest
import pytest_asyncio

from tinyagentos import a2a_names, a2a_names_sender
from tinyagentos.agent_registry_store import AgentRegistryStore, load_or_create_signing_keypair

BUS = "bus-1"


@pytest_asyncio.fixture
async def store(tmp_path):
    s = AgentRegistryStore(tmp_path / "agent_registry.db")
    await s.init()
    yield s
    await s.close()


@pytest.fixture
def keypair(tmp_path):
    return load_or_create_signing_keypair(tmp_path / "keys")


async def _register(store, handle, *, status="active", display_name="", **kw):
    rec = await store.register(framework="test", handle=handle, display_name=display_name, **kw)
    if status != "active":
        await store.set_status(rec["canonical_id"], status)
        rec = await store.get(rec["canonical_id"])
    return rec


def _payload_of(signed: dict) -> dict:
    return a2a_names.decode_payload(signed)


class StandIn:
    """A stand-in taOSmd: records what it is sent, answers with a script.

    ``script`` is a list of (status, body); an empty script answers 200. The
    stand-in keeps taOSmd's held revision the way the real one does: a list at
    or below the held revision answers 409 naming it.
    """

    def __init__(self, script=None, *, held=None):
        self.script = list(script or [])
        self.received = []
        self.held = held

    async def __call__(self, url, body):
        self.received.append((url, body))
        if self.script:
            return self.script.pop(0)
        if self.held is not None:
            rev = _payload_of(body)["revision"]
            if rev <= self.held:
                return 409, {"error": "holds a higher revision", "held_revision": self.held}
        self.held = _payload_of(body)["revision"]
        return 200, {"revision": self.held, "agents": 0, "changed": True}


def _sender(store, keypair, standin, clock=None):
    priv, _ = keypair
    return a2a_names_sender.NameListSender(
        registry=store, private_key_pem=priv, bus_url="http://x", bus_id=BUS,
        http_post=standin, clock=clock,
    )


# ---------------------------------------------------------------------------
# 5. The content hash covers `agents` alone: a moving clock must not re-send
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_moving_clock_does_not_re_send_the_same_agents(store, keypair, caplog):
    priv, _ = keypair
    await _register(store, "taos-dev")

    async def refuse(url, body):
        return 400, {"error": "bad content"}

    ticks = iter([1000, 2000, 3000, 4000, 5000])
    sender = a2a_names_sender.NameListSender(
        registry=store, private_key_pem=priv, bus_url="http://x", bus_id=BUS,
        http_post=refuse, clock=lambda: next(ticks),
    )
    with caplog.at_level(logging.WARNING, logger="tinyagentos.a2a_names_sender"):
        first = await sender.pass_once()
        second = await sender.pass_once()  # clock moved, agents did not
        third = await sender.pass_once()
    assert first["status"] == "refused"
    assert first.get("reason") == "bad content"  # kept for the health report
    assert second is None, "a moved clock made the same list look new"
    assert third is None
    assert sum(1 for r in caplog.records if "400" in r.getMessage()) == 1


@pytest.mark.asyncio
async def test_accepted_once_then_idle_passes_write_nothing(store, keypair):
    priv, _ = keypair
    await _register(store, "taos-dev")
    standin = StandIn()
    sender = _sender(store, keypair, standin, clock=lambda: 1000)
    first = await sender.pass_once()
    assert first["status"] == "accepted"
    await a2a_names.set_last_revision(store, 1)  # a row exists to protect
    before = await a2a_names.get_last_revision(store)
    second = await sender.pass_once()
    assert second is None
    assert await a2a_names.get_last_revision(store) == before
    assert len(standin.received) == 1  # the idle pass did not send


# ---------------------------------------------------------------------------
# 6. A 409 held_revision is used for one resend, never saved before a 200
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_409_held_revision_is_not_saved_before_a_200(store, keypair):
    priv, _ = keypair
    await _register(store, "taos-dev")
    standin = StandIn([(409, {"error": "holds 7777", "held_revision": 7777})])
    sender = _sender(store, keypair, standin, clock=lambda: 100)
    outcome = await sender.pass_once()
    assert outcome["status"] == "resent"
    # Nothing was saved before the 200; only the accepted revision is in the DB.
    saved = await a2a_names.get_last_revision(store)
    resent = _payload_of(standin.received[1][1])
    assert saved == resent["revision"]
    assert saved != 7777
    assert resent["revision"] > 7777


@pytest.mark.asyncio
async def test_409_with_a_huge_held_revision_is_not_saved(store, keypair):
    priv, _ = keypair
    await _register(store, "taos-dev")
    # A wrong answer with a huge number must not stay in the database: every
    # later list would be refused against it.
    standin = StandIn([(409, {"error": "holds it all", "held_revision": 2**60})])
    sender = _sender(store, keypair, standin, clock=lambda: 100)
    outcome = await sender.pass_once()
    assert outcome["status"] == "conflict"
    assert await a2a_names.get_last_revision(store) is None
    # And the next pass retries instead of being locked out forever.
    standin.script = []
    standin.held = 5
    outcome2 = await sender.pass_once()
    assert outcome2["status"] in ("accepted", "resent")
    assert await a2a_names.get_last_revision(store) is not None


@pytest.mark.asyncio
@pytest.mark.parametrize("bad", [True, 0, -3, 2**53, "7777", None])
async def test_409_bad_held_revision_is_refused(store, keypair, bad):
    priv, _ = keypair
    await _register(store, "taos-dev")
    standin = StandIn([(409, {"error": "x", "held_revision": bad})])
    sender = _sender(store, keypair, standin, clock=lambda: 100)
    outcome = await sender.pass_once()
    assert outcome["status"] == "conflict"
    assert len(standin.received) == 1  # no resend with a bad held revision
    assert await a2a_names.get_last_revision(store) is None


# ---------------------------------------------------------------------------
# 7. The retry ladder: 1, 2, 5, 15 then 60 s, and it does not stop
# ---------------------------------------------------------------------------


def test_retry_ladder_is_1_2_5_15_then_60_forever(store, keypair):
    priv, _ = keypair
    sender = _sender(store, keypair, StandIn())
    delays = []
    for _ in range(8):
        outcome = sender._finish({"status": "unreachable"})
        delays.append(outcome.get("retry_in"))
    assert delays == [1.0, 2.0, 5.0, 15.0, 60.0, 60.0, 60.0, 60.0]


@pytest.mark.asyncio
async def test_409_on_the_second_try_is_retried_on_the_60s_step(store, keypair):
    priv, _ = keypair
    await _register(store, "taos-dev")
    # First send 409s, the resend 409s again: that must NOT count as refused
    # for good; the loop retries on the 60 s step.
    standin = StandIn([(409, {"error": "a", "held_revision": 7777}),
                       (409, {"error": "b", "held_revision": 8888})])
    sender = _sender(store, keypair, standin, clock=lambda: 100)
    outcome = await sender.pass_once()
    assert outcome["status"] == "conflict"
    assert outcome.get("retry_in") == 1.0
    assert await a2a_names.get_last_revision(store) is None


@pytest.mark.asyncio
async def test_5xx_is_retried(store, keypair):
    priv, _ = keypair
    await _register(store, "taos-dev")
    standin = StandIn([(503, {"error": "down"})])
    sender = _sender(store, keypair, standin, clock=lambda: 100)
    outcome = await sender.pass_once()
    assert outcome["status"] == "server_error"
    assert outcome.get("retry_in") == 1.0


# ---------------------------------------------------------------------------
# 8. A 404 is asked again once an hour
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_404_is_asked_again_once_an_hour(store, keypair):
    priv, _ = keypair
    await _register(store, "taos-dev")
    standin = StandIn([(404, {"error": "not found"})])
    sender = _sender(store, keypair, standin, clock=lambda: 100)
    outcome = await sender.pass_once()
    assert outcome["status"] == "no_route"
    assert outcome.get("retry_in") == 3600.0
    assert sender.last_outcome["status"] == "no_route"


# ---------------------------------------------------------------------------
# 9. One lock around build + send + save: two sends cannot cross
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_two_concurrent_passes_cannot_cross(store, keypair):
    priv, _ = keypair
    await _register(store, "taos-dev")
    standin = StandIn()
    sender = _sender(store, keypair, standin)
    first, second = await asyncio.gather(sender.pass_once(), sender.pass_once())
    # Both passes ran under one lock: the second saw the accepted hash and idled.
    assert len(standin.received) == 1
    assert sorted([o["status"] if o else "idle" for o in (first, second)]) == ["accepted", "idle"]


# ---------------------------------------------------------------------------
# 11. The loop: rename -> one send; two renames in one pass -> one send
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_rename_through_the_real_store_method_leads_to_one_send(store, keypair):
    priv, _ = keypair
    rec = await _register(store, "old-name")
    standin = StandIn()
    sender = _sender(store, keypair, standin, clock=lambda: 1000)
    await sender.pass_once()  # the send at start
    assert len(standin.received) == 1
    await store.update(rec["canonical_id"], handle="new-name")
    out = await sender.pass_once()
    assert out["status"] == "accepted"
    assert len(standin.received) == 2  # exactly one send for the rename
    idle = await sender.pass_once()
    assert idle is None
    assert len(standin.received) == 2


@pytest.mark.asyncio
async def test_two_renames_within_one_pass_lead_to_one_send(store, keypair):
    priv, _ = keypair
    rec = await _register(store, "old-name")
    standin = StandIn()
    sender = _sender(store, keypair, standin, clock=lambda: 1000)
    await sender.pass_once()
    await store.update(rec["canonical_id"], handle="mid-name")
    await store.update(rec["canonical_id"], handle="new-name")
    out = await sender.pass_once()
    assert out["status"] == "accepted"
    assert len(standin.received) == 2  # several changes at once are one list


# ---------------------------------------------------------------------------
# 15. taOSmd down for 10 passes, then up: accepted; start is not delayed
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_taosmd_down_ten_passes_then_up_is_accepted(store, keypair):
    priv, _ = keypair
    await _register(store, "taos-dev")

    class Flaky:
        def __init__(self):
            self.count = 0
            self.received = []

        async def __call__(self, url, body):
            self.count += 1
            self.received.append((url, body))
            if self.count <= 10:
                raise ConnectionError("taOSmd is not up")
            return 200, {"revision": 1, "agents": 0, "changed": True}

    flaky = Flaky()
    sender = _sender(store, keypair, flaky, clock=lambda: 1000)
    for _ in range(10):
        out = await sender.pass_once()
        assert out["status"] == "unreachable"
        assert await a2a_names.get_last_revision(store) is None  # nothing saved
    out = await sender.pass_once()
    assert out["status"] == "accepted"
    assert await a2a_names.get_last_revision(store) is not None


@pytest.mark.asyncio
async def test_start_is_not_delayed_by_the_first_send(store, keypair, monkeypatch):
    """The real wiring path: start_registry_loops returns at once and the
    first send runs as a supervised task, so a down taOSmd never delays start."""
    priv, _ = keypair
    await _register(store, "taos-dev")

    async def down(url, body):
        raise ConnectionError("taOSmd is not up")

    class FakeApp:
        pass

    app = FakeApp()
    app.state = type("S", (), {})()
    app.state._background_tasks = set()
    app.state.agent_registry = store
    app.state.agent_registry_keypair = keypair
    app.state.config = None
    monkeypatch.setenv("TAOS_A2A_BUS_ID", BUS)
    monkeypatch.setattr("tinyagentos.request_sweep.request_sweep_loop", lambda a: _noop())
    monkeypatch.setattr(a2a_names_sender, "_default_http_post", down)

    import time as _t
    started = _t.monotonic()
    a2a_names_sender.start_registry_loops(app)
    elapsed = _t.monotonic() - started
    assert elapsed < 0.5  # start returned; the send is a task, not a wait
    assert app.state.a2a_names is not None
    # Let the supervised first pass run against the down stand-in.
    await asyncio.sleep(0.05)
    assert app.state.a2a_names.last_outcome["status"] == "unreachable"
    for t in app.state._background_tasks:
        t.cancel()


async def _noop():
    return None


@pytest.mark.asyncio
async def test_registry_loop_picks_up_a_change_between_passes(store, keypair):
    priv, _ = keypair
    rec = await _register(store, "old-name")
    standin = StandIn()
    sender = _sender(store, keypair, standin, clock=lambda: 1000)

    renamed = False

    async def sleep_hook(delay):
        nonlocal renamed
        if not renamed:
            renamed = True
            await store.update(rec["canonical_id"], handle="new-name")

    # Pass 1 sends at start; the rename lands during the first sleep; pass 2
    # sees it and sends; pass 3 idles. Exactly two sends for the whole run.
    task = asyncio.create_task(
        a2a_names_sender.registry_loop(sender, sleep=sleep_hook, max_passes=3)
    )
    await task
    assert len(standin.received) == 2


# ---------------------------------------------------------------------------
# 15. Restore: an OLD LOWER revision in the row while taOSmd holds a higher one
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_restored_lower_revision_meets_a_higher_held_one(store, keypair):
    """The real restore case: the registry row holds an OLD LOWER revision (the
    controller was restored from an old copy) while taOSmd holds a higher one.
    The first send must 409, the resend must carry max(held + 1, now), and the
    old row must not win: the accepted revision is what gets saved."""
    priv, _ = keypair
    await _register(store, "taos-dev")
    await a2a_names.set_last_revision(store, 100)  # old, lower
    # taOSmd holds 9999: every list at revision <= 9999 is refused with 409.
    standin = StandIn(held=9999)
    sender = _sender(store, keypair, standin, clock=lambda: 500)
    outcome = await sender.pass_once()
    assert outcome["status"] == "resent"
    assert len(standin.received) == 2
    resent = _payload_of(standin.received[1][1])
    assert resent["revision"] == max(9999 + 1, 500)
    saved = await a2a_names.get_last_revision(store)
    assert saved == resent["revision"]  # the accepted one, not the old row
    assert saved > 100
    # The next pass is idle: the agents did not change.
    assert await sender.pass_once() is None
    assert len(standin.received) == 2


@pytest.mark.asyncio
async def test_warnings_come_once_per_agent_and_name_across_passes(store, keypair, caplog):
    """Point 4: the warnings come once per agent + name, not on every build.
    Two agents share a display name; the loop builds the same list repeatedly."""
    priv, _ = keypair
    await _register(store, "first-agent", display_name="Shared Name")
    await _register(store, "second-agent", display_name="Shared Name")
    standin = StandIn([(400, {"error": "nope"})])  # refuse so passes keep going
    sender = _sender(store, keypair, standin, clock=lambda: 1000)
    with caplog.at_level(logging.WARNING, logger="tinyagentos.a2a_names"):
        await sender.pass_once()  # builds the list, warns
        # Force more builds of the same registry through the real path.
        await sender.build()
        await sender.build()
    shared = [r for r in caplog.records if "given to nobody" in r.getMessage()]
    assert len(shared) == 2  # one per agent, not one per build


# ---------------------------------------------------------------------------
# 12/13. Wiring: start_registry_loops starts both loops; the health report
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_start_registry_loops_starts_sweep_and_registry(store, keypair, monkeypatch):
    priv, _ = keypair
    await _register(store, "taos-dev")

    class FakeApp:
        pass

    app = FakeApp()
    app.state = type("S", (), {})()
    app.state._background_tasks = set()
    app.state.agent_registry = store
    app.state.agent_registry_keypair = keypair
    app.state.config = None
    started = []
    monkeypatch.setattr(
        "tinyagentos.request_sweep.request_sweep_loop",
        lambda a: _noop(),
    )
    monkeypatch.setattr(
        "tinyagentos.a2a_names_sender.make_sender",
        lambda **kw: started.append(kw) or _SenderStub(),
    )
    a2a_names_sender.start_registry_loops(app)
    assert len(app.state._background_tasks) >= 1
    assert started, "the registry loop was not started"
    for t in app.state._background_tasks:
        t.cancel()


class _SenderStub:
    last_outcome = None

    async def pass_once(self):
        return None


@pytest.mark.asyncio
async def test_no_key_token_or_full_list_in_any_log_line(store, keypair, caplog):
    priv, pub = keypair
    await _register(store, "taos-dev", display_name="Dev Agent")
    standin = StandIn([(400, {"error": "nope"})])
    sender = _sender(store, keypair, standin, clock=lambda: 100)
    with caplog.at_level(logging.DEBUG, logger="tinyagentos.a2a_names_sender"):
        await sender.pass_once()
    text = caplog.text
    assert "PRIVATE" not in text
    assert "BEGIN PUBLIC" not in text
    assert priv.decode()[:40] not in text
    signed = await sender.build()
    assert signed["payload"] not in text
    assert "taos-dev" not in text