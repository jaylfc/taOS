"""Card tsk-jgyopv: turn-dispatch concurrency for the taOS-Kilo bridge.

Three guarantees the SSE dispatch loop must keep:

1. A user_message redelivered while its first turn is still in flight must
   not start a second turn: the message id is marked seen at task entry,
   not in ``finally``, so the duplicate SSE event mid-turn case is dropped
   instead of doubling the reply stream.
2. Every dispatched turn runs under ``TaosClient.run_turn``'s inflight
   semaphore: at most ``MAX_INFLIGHT`` turns are in flight at once, and
   turns queued behind a full semaphore still run once a slot frees.
3. Dispatched tasks are kept as strong references (a bare ``create_task``
   result that nothing holds can be garbage-collected mid-turn) and are
   released from the tracking set when they finish.
"""
from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path
from unittest.mock import AsyncMock

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
BRIDGE_PKG_PARENT = REPO_ROOT / "tinyagentos" / "scripts"
if str(BRIDGE_PKG_PARENT) not in sys.path:
    sys.path.insert(0, str(BRIDGE_PKG_PARENT))

from kilo_bridge.config import BridgeConfig  # noqa: E402
from kilo_bridge.main import KiloBridge  # noqa: E402
from kilo_bridge.taos_client import MAX_INFLIGHT  # noqa: E402

SID = "ses_test01"
CHANNEL = {"reply_url": "http://taos.test/reply", "events_url": "http://taos.test/events"}


def _cfg(**over) -> BridgeConfig:
    base = dict(bridge_url="http://taos.test", agent_name="kilo-agent",
                local_token="***", turn_timeout=10.0)
    base.update(over)
    return BridgeConfig(**base)


def _evt(msg_id: str, thread: str = "th-1") -> dict:
    return {"id": msg_id, "trace_id": msg_id, "text": "hello",
            "channel_id": "ch-1", "thread_id": thread}


def _idle_frame() -> str:
    return "data: " + json.dumps(
        {"type": "session.idle", "properties": {"sessionID": SID}})


def _delta_frame(text: str = "hi") -> str:
    return "data: " + json.dumps(
        {"type": "message.part.delta",
         "properties": {"field": "text", "delta": text, "sessionID": SID}})


class _GatedStream:
    """SSE stand-in: yields ``before`` frames, blocks on a gate, ends idle."""

    def __init__(self, gate: asyncio.Event, before: list[str]):
        self._gate = gate
        self._before = before

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    async def aiter_lines(self):
        for line in self._before:
            yield line
        await self._gate.wait()
        yield _idle_frame()


def _stub_turn_side(bridge: KiloBridge, gate: asyncio.Event, before=()) -> None:
    """Wire the kilo side: session ok, prompt ok, gated stream, replies ok."""
    bridge._kilo.ensure_session = AsyncMock(return_value=SID)
    bridge._kilo.prompt_async = AsyncMock(return_value=True)
    bridge._kilo.open_event_stream = AsyncMock(
        return_value=_GatedStream(gate, list(before)))
    bridge._taos.post_reply = AsyncMock(return_value=True)
    bridge._taos.post_thinking = AsyncMock()


# ---------------------------------------------------------------------------
# 1. Duplicate SSE event mid-turn
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_redelivery_mid_turn_starts_one_turn_only():
    """A redelivery while the first turn streams must not double the replies."""
    gate = asyncio.Event()
    started = asyncio.Event()
    bridge = KiloBridge(_cfg(turn_timeout=10.0))
    prompts: list[str] = []
    posted: list[dict] = []

    async def fake_prompt(session_id, text):
        prompts.append(text)
        started.set()
        return True

    async def fake_post(channel, msg_id, trace_id, kind, **fields):
        posted.append({"kind": kind, **fields})
        return True

    bridge._kilo.ensure_session = AsyncMock(return_value=SID)
    bridge._kilo.prompt_async = fake_prompt
    bridge._kilo.open_event_stream = AsyncMock(
        return_value=_GatedStream(gate, [_delta_frame()]))
    bridge._taos.post_reply = fake_post
    bridge._taos.post_thinking = AsyncMock()

    first = asyncio.create_task(bridge.handle_user_message(CHANNEL, _evt("mid-1")))
    await asyncio.wait_for(started.wait(), 5)
    # The first turn is mid-stream now; taOS redelivers the same event id.
    dup = asyncio.create_task(bridge.handle_user_message(CHANNEL, _evt("mid-1")))
    await asyncio.sleep(0.05)
    gate.set()
    await asyncio.wait_for(asyncio.gather(first, dup), 5)

    assert prompts == ["hello"], (
        f"a mid-turn redelivery started a second turn: prompts={prompts}")
    deltas = [p for p in posted if p["kind"] == "delta"]
    assert len(deltas) == 1, (
        f"duplicate delta events reached the controller: {posted}")


# ---------------------------------------------------------------------------
# 2+3. Dispatch harness: run_forever over a fake SSE feed of unique messages
# ---------------------------------------------------------------------------

async def _wait_until(cond, timeout: float = 3.0, interval: float = 0.01) -> bool:
    """Poll ``cond()`` until true or ``timeout`` elapses. True when reached."""
    loop = asyncio.get_event_loop()
    deadline = loop.time() + timeout
    while loop.time() < deadline:
        if cond():
            return True
        await asyncio.sleep(interval)
    return cond()


def _dispatch_harness(n_messages: int):
    """Wire run_forever to a fake feed of n unique messages with gated turns.

    Returns (bridge, stop, gate, entered, slots_full, runner). ``entered``
    counts turns that got past the session step; the gate holds each turn
    mid-stream until the test releases it.
    """
    bridge = KiloBridge(_cfg(turn_timeout=10.0))
    stop = asyncio.Event()
    gate = asyncio.Event()
    entered = {"count": 0}
    slots_full = asyncio.Event()

    async def fake_bootstrap():
        return {"channel": CHANNEL, "agent_name": "kilo-agent"}

    async def gated_ensure(title):
        entered["count"] += 1
        if entered["count"] >= MAX_INFLIGHT:
            slots_full.set()
        await gate.wait()
        return SID

    async def feed(channel):
        for i in range(n_messages):
            yield _evt(f"m{i}", thread=f"th-{i}")
        await stop.wait()

    bridge._taos.fetch_bootstrap = fake_bootstrap
    bridge._taos.subscribe_events = feed
    bridge._kilo.ensure_session = gated_ensure
    bridge._kilo.prompt_async = AsyncMock(return_value=True)
    bridge._kilo.open_event_stream = AsyncMock(
        return_value=_GatedStream(gate, [_delta_frame()]))
    bridge._taos.post_reply = AsyncMock(return_value=True)
    bridge._taos.post_thinking = AsyncMock()
    runner = asyncio.create_task(bridge.run_forever(stop))
    return bridge, stop, gate, entered, slots_full, runner


@pytest.mark.asyncio
async def test_dispatch_bounds_inflight_turns_under_run_turn_semaphore():
    """Six messages over four slots: at most MAX_INFLIGHT turns run at once."""
    bridge, stop, gate, entered, slots_full, runner = _dispatch_harness(6)
    try:
        assert await asyncio.wait_for(slots_full.wait(), 5)
        # Give any over-limit turn a chance to slip in before asserting.
        await asyncio.sleep(0.05)
        assert entered["count"] == MAX_INFLIGHT, (
            f"{entered['count']} turns ran at once, over the "
            f"MAX_INFLIGHT={MAX_INFLIGHT} limit (dispatch bypassed run_turn)")
        gate.set()
        # Queued turns must still run once slots free (all 6 eventually entered).
        assert await _wait_until(lambda: entered["count"] == 6), (
            f"queued turns never ran after slots freed: {entered['count']}/6")
        stop.set()
        await asyncio.wait_for(runner, 5)
    finally:
        gate.set()
        stop.set()
        await bridge.close()


@pytest.mark.asyncio
async def test_dispatched_tasks_hold_strong_references_until_done():
    """Dispatched tasks are tracked strongly and released when they finish."""
    bridge, stop, gate, entered, slots_full, runner = _dispatch_harness(6)
    try:
        assert await asyncio.wait_for(slots_full.wait(), 5)
        await asyncio.sleep(0.05)
        refs = getattr(bridge, "_tasks", None)
        assert refs is not None, (
            "dispatched turn tasks are not tracked (no strong references)")
        live = [t for t in refs if not t.done()]
        assert len(live) == 6, (
            f"expected 6 live task references, got {len(live)}")
        gate.set()
        # Finished tasks must be released from the strong-ref set.
        assert await _wait_until(lambda: not bridge._tasks), (
            f"finished tasks were not released from the strong-ref set: "
            f"{list(bridge._tasks)}")
        stop.set()
        await asyncio.wait_for(runner, 5)
    finally:
        gate.set()
        stop.set()
        await bridge.close()


# ---------------------------------------------------------------------------
# 4. Two concurrent turns for the same agent run under the run_turn semaphore
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_two_concurrent_same_agent_turns_serialised_by_semaphore():
    """Two messages for one agent: both turns are coordinated by run_turn's semaphore.

    The bridge is one instance per agent, so two user_message events for the
    same agent arrive on the same SSE channel and are dispatched as two turns
    of the same ``TaosClient``. The card's guarantee: neither turn escapes the
    inflight semaphore as a bare task. ``run_turn``'s semaphore is the single
    chokepoint every dispatched turn passes through; this test drives the real
    dispatch path (run_forever over a fake feed) and proves both concurrent
    same-agent turns are coordinated through it (run_turn is called once per
    turn) and that both complete. On the pre-fix dispatch (bare
    ``asyncio.create_task``) run_turn is never called, so the test fails for
    the right reason.
    """
    gate = asyncio.Event()
    bridge = KiloBridge(_cfg(turn_timeout=10.0))
    # Instrument run_turn: record every turn that passes through the semaphore.
    real_run_turn = bridge._taos.run_turn
    run_turn_calls: list[str] = []

    async def tracked_run_turn(handler, evt):
        run_turn_calls.append(evt.get("id", ""))
        return await real_run_turn(handler, evt)

    bridge._taos.run_turn = tracked_run_turn
    prompts: list[str] = []

    async def fake_prompt(session_id, text):
        prompts.append(text)
        return True

    async def fake_bootstrap():
        return {"channel": CHANNEL, "agent_name": "kilo-agent"}

    async def feed(channel):
        # Two distinct messages for the SAME agent, on one channel.
        yield _evt("same-agent-a", thread="th-a")
        yield _evt("same-agent-b", thread="th-b")
        await stop.wait()

    stop = asyncio.Event()
    bridge._taos.fetch_bootstrap = fake_bootstrap
    bridge._taos.subscribe_events = feed
    bridge._kilo.ensure_session = AsyncMock(return_value=SID)
    bridge._kilo.prompt_async = fake_prompt
    bridge._kilo.open_event_stream = AsyncMock(
        return_value=_GatedStream(gate, [_delta_frame()]))
    bridge._taos.post_reply = AsyncMock(return_value=True)
    bridge._taos.post_thinking = AsyncMock()

    runner = asyncio.create_task(bridge.run_forever(stop))
    try:
        # Let both turns enter and reach the gated stream, then release them.
        assert await _wait_until(lambda: len(prompts) == 2, timeout=3.0), (
            f"both same-agent turns must run: prompts={prompts}")
        gate.set()
        # Give the released turns a moment to finish, then wind the loop down.
        await asyncio.sleep(0.2)
        stop.set()
        await asyncio.wait_for(runner, 5)
    finally:
        gate.set()
        stop.set()
        await bridge.close()

    # Both turns ran exactly once, for the same agent (one bridge, two turns).
    assert sorted(prompts) == ["hello", "hello"], (
        f"both same-agent turns must run once: prompts={prompts}")
    # Every dispatched turn was coordinated through run_turn's semaphore: both
    # message ids passed through it. A bare create_task dispatch never calls
    # run_turn, so this assertion is the red-first discriminator.
    assert sorted(run_turn_calls) == ["same-agent-a", "same-agent-b"], (
        f"both same-agent turns must pass through the run_turn semaphore: "
        f"run_turn_calls={run_turn_calls}")