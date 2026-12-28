"""The order of a coding session's answers survives in what is stored: within one
report, over several, with a machine whose clock is ahead, and when an old answer
arrives late."""
from __future__ import annotations

import json
import time
from types import SimpleNamespace

import pytest
from test_activity_model_use import _agent, _coding, _collector, _entry, _feed, _me, _tasks

from tinyagentos.activity import model_switches
from tinyagentos.activity.answers import record_answers
from tinyagentos.activity.model_switches import uses
from tinyagentos.coding_live.wire import parse


def _iso(t):
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t))


def _report(collector_id, session_id, answers, full=False):
    """One coding-session collector report with the given answers."""
    return parse(json.dumps({"full": full, "gone": [], "sessions": [
        {"instance": "i", "run": "r", "id": session_id, "tool": "claude", "project": "p",
         "state": "working", "answers": answers}]}).encode())


async def _rig(app):
    """Store, owner, feed, a linked agent and a collector. Returns (store, me, collector)."""
    store = app.state.agent_registry
    if store._db is None:
        await store.init()
    me = _me(app)
    _feed(app)
    ann = await _agent(store, "Ann", me)
    app.state.config = SimpleNamespace(agents=[_entry("Ann", me, ann)])
    collector = await _collector(await _coding(app), me, "box", link=ann)
    return store, me, collector


async def _stored(app, store, me):
    return {m: t for m, _c, _r, t in await uses(store, me)}


@pytest.mark.asyncio
async def test_a_later_report_keeps_the_order_of_the_answers_across_reports(app, client):
    """16903 point 1: the first report clamps an old answer up to now-20, and a
    later report's genuinely newer answer was stored at its own (older) time, so
    the LATER answer lost. First report at T has A at T-120 (stored T-20); a later
    report adds B at T-60. B answered later than A, so B must be stored newer."""
    store, me, collector = await _rig(app)
    coding = await _coding(app)
    now = time.time()
    first = _report(collector["collector_id"], "s1", [{"model": "A", "at": _iso(now - 120)}], full=True)
    await coding.apply(collector["collector_id"], first)
    await record_answers(app.state, {"collector_id": collector["collector_id"], "user_id": me}, first)
    await _tasks(app.state)
    later = _report(collector["collector_id"], "s1", [{"model": "B", "at": _iso(now - 60)}])
    await coding.apply(collector["collector_id"], later)
    await record_answers(app.state, {"collector_id": collector["collector_id"], "user_id": me}, later)
    await _tasks(app.state)
    rows = await _stored(app, store, me)
    assert rows.get("A") is not None and rows.get("B") is not None, f"answers not recorded: {rows}"
    assert rows["B"] > rows["A"], (
        f"the later answer B was stored behind the earlier answer A (cross-report order lost): {rows}")


@pytest.mark.asyncio
async def test_the_uses_are_written_oldest_first_so_the_cooldown_remembers_the_newest(app, client, monkeypatch):
    """16903 point 2: a first report's uses were written newest-first, so the
    cooldown (model_switches _decided, key (owner, cid, route)) ended remembering
    the OLDEST model and the next real change to it was dropped. The uses must be
    written oldest-first, so the cooldown ends with the NEWEST model. A at T-15,
    B at T-10, then A at T: A is answered twice and keeps its newest time, so the
    two uses are B (older) then A (newest) -- oldest first."""
    store, me, collector = await _rig(app)
    coding = await _coding(app)
    now = time.time()
    message = _report(collector["collector_id"], "s1", [
        {"model": "A", "at": _iso(now - 15)},
        {"model": "B", "at": _iso(now - 10)},
        {"model": "A", "at": _iso(now)},
    ], full=True)
    await coding.apply(collector["collector_id"], message)
    from tinyagentos.activity import answers as answers_mod
    written: list[str] = []
    real_note_use = answers_mod.note_use

    async def capture_note_use(state, owner, cid, model, at=None, route=""):
        written.append(model)
        return await real_note_use(state, owner, cid, model, at, route)

    monkeypatch.setattr(answers_mod, "note_use", capture_note_use)
    await record_answers(app.state, {"collector_id": collector["collector_id"], "user_id": me}, message)
    await _tasks(app.state)
    # The session is linked to Ann, so one write per (session, model): A keeps its
    # newest time (T), B at T-10. Oldest first means B is written, then A, so the
    # cooldown ends remembering A (the newest model). Newest-first would write A
    # then B and end remembering B (the oldest model), dropping the next real
    # change to B.
    assert written == ["B", "A"], (
        f"the uses were not written oldest-first, so the cooldown remembers the "
        f"oldest model and drops the next real change to it: {written}")


@pytest.mark.asyncio
@pytest.mark.parametrize("order", [
    ("a", "b", "c", "c"), ("a", "c", "b", "c"), ("b", "a", "c", "c"),
    ("b", "c", "a", "c"), ("c", "a", "b", "c"), ("c", "b", "a", "c"),
    ("c", "c", "a", "b"), ("c", "c", "b", "a"), ("a", "c", "c", "b"),
    ("b", "c", "c", "a"),
])
async def test_all_orders_of_three_answers_keep_their_order_in_one_report(app, client, order):
    """16903: all orders of three answers (a, b, c with c repeated) in ONE report
    keep the order of the answers. The four answers are laid oldest -> newest in
    the given order; c appears twice. A model answered several times keeps its
    NEWEST time, so the stored order must follow the answer order: walking the
    answers oldest -> newest, each model's stored time is its newest slot, and no
    two models tie."""
    store, me, collector = await _rig(app)
    coding = await _coding(app)
    now = time.time()
    slots = [now - 90, now - 60, now - 30, now - 10]  # oldest -> newest
    answers = [{"model": m, "at": _iso(slots[i])} for i, m in enumerate(order)]
    message = _report(collector["collector_id"], "s1", answers, full=True)
    await coding.apply(collector["collector_id"], message)
    await record_answers(app.state, {"collector_id": collector["collector_id"], "user_id": me}, message)
    await _tasks(app.state)
    rows = await _stored(app, store, me)
    assert {"a", "b", "c"} <= set(rows), f"answers not recorded: {rows}"
    # Each model's stored time is its NEWEST slot: strictly newer than every other
    # model whose newest slot is older, and no two models tie.
    newest_slot = {m: max(slots[i] for i, x in enumerate(order) if x == m)
                   for m in set(order)}
    seq = sorted(newest_slot, key=lambda m: newest_slot[m])
    for x, y in zip(seq, seq[1:]):
        assert rows[x] < rows[y], (
            f"the stored order does not follow the answer order: {rows}")
    assert len(set(rows.values())) == len(rows), f"two answers tied in time: {rows}"


@pytest.mark.asyncio
@pytest.mark.parametrize("split", [
    (("a",), ("b", "c", "b")), (("b",), ("a", "c", "a")), (("c",), ("a", "b", "a")),
    (("a", "b"), ("c", "a", "b")), (("c", "a"), ("b", "c", "a")),
])
async def test_all_orders_split_over_two_reports_keep_their_order(app, client, split):
    """16903: the same three answers (one repeated) split over TWO reports keep
    the order across the two reports. The first report holds one or two answers,
    the second the rest; the stored order must still follow the answer order."""
    store, me, collector = await _rig(app)
    coding = await _coding(app)
    now = time.time()
    # Five answer slots oldest -> newest; the repeated model takes slot 0 and slot 4.
    slots = [now - 100, now - 75, now - 50, now - 25, now - 5]
    first_models, second_models = split
    # Build the full answer list in order: first report's answers then second's,
    # with the repeated model at the two ends so its order is unambiguous.
    all_models = list(first_models) + list(second_models)
    # assign times oldest->newest across all_models in list order
    answers_all = [{"model": m, "at": _iso(slots[i])} for i, m in enumerate(all_models)]
    n_first = len(first_models)
    first = _report(collector["collector_id"], "s1", answers_all[:n_first], full=True)
    await coding.apply(collector["collector_id"], first)
    await record_answers(app.state, {"collector_id": collector["collector_id"], "user_id": me}, first)
    await _tasks(app.state)
    second = _report(collector["collector_id"], "s1", answers_all[n_first:])
    await coding.apply(collector["collector_id"], second)
    await record_answers(app.state, {"collector_id": collector["collector_id"], "user_id": me}, second)
    await _tasks(app.state)
    rows = await _stored(app, store, me)
    assert set(rows) >= {"a", "b", "c"}, f"answers not recorded: {rows}"
    # A model answered several times keeps its NEWEST time, so its stored time is
    # the slot of its newest answer. Old answers are clamped to the news window,
    # so the stored time need not equal the answer time; what must hold is that
    # the STORED order follows the ANSWER order (oldest answer -> smallest stored
    # time) with no two tied. That is the one rule across the two reports.
    newest_slot: dict[str, float] = {}
    for i, m in enumerate(all_models):
        newest_slot[m] = slots[i]
    order = sorted(newest_slot, key=lambda m: newest_slot[m])
    for a, b in zip(order, order[1:]):
        assert rows[a] < rows[b], (
            f"the stored order does not follow the answer order across the two "
            f"reports: {rows}")
    assert len(set(rows.values())) == len(rows), f"two answers tied in time: {rows}"


async def _send(app, me, collector, *reports):
    """The reports, one after the other, as the collector sends them."""
    coding = await _coding(app)
    for n, answers in enumerate(reports):
        message = _report(collector["collector_id"], "s1",
                          [{"model": m, "at": _iso(t)} for m, t in answers], full=n == 0)
        await coding.apply(collector["collector_id"], message)
        await record_answers(app.state, {"collector_id": collector["collector_id"], "user_id": me}, message)
        await _tasks(app.state)


@pytest.mark.asyncio
async def test_a_clock_that_is_ahead_ties_no_two_models(app, client):
    """Every answer lies in the future here, so all are stored as now: the order
    must still be a, b, c, also when b answered twice."""
    store, me, collector = await _rig(app)
    now = time.time() + 60
    await _send(app, me, collector, [("a", now - 9), ("b", now - 6), ("b", now - 3), ("c", now)])
    rows = await _stored(app, store, me)
    assert rows["a"] < rows["b"] < rows["c"], f"two models tied: {rows}"


@pytest.mark.asyncio
async def test_a_late_old_answer_does_not_drop_the_next_change(app, client):
    """b is the newest, then an older a arrives late, then a really answers: that
    last one is a change of model and must be stored, inside the minute too."""
    store, me, collector = await _rig(app)
    now = time.time()
    await _send(app, me, collector, [("b", now - 20)], [("a", now - 30)], [("a", now - 5)])
    rows = await _stored(app, store, me)
    assert rows["a"] > rows["b"], f"the change back to a was dropped: {rows}"


@pytest.mark.asyncio
async def test_nothing_is_remembered_per_answer(app, client):
    """The table holds the times. A second memory of them would never shrink."""
    store, me, collector = await _rig(app)
    now = time.time()
    await _send(app, me, collector, [("a", now - 9)], [("b", now - 3)])
    assert not hasattr(app.state, "activity_answer_times")


@pytest.mark.asyncio
async def test_a_late_old_answer_after_the_minute_does_not_drop_the_next_change(app, client, monkeypatch):
    """The same more than a minute later: the older b is stored, but a stays the
    remembered model, so that the real change to b right after it is stored."""
    store, me, _collector_ = await _rig(app)
    start = time.time()
    clock = SimpleNamespace(now=start)
    monkeypatch.setattr(model_switches, "time", SimpleNamespace(time=lambda: clock.now))
    for passed, model, at in [(0, "a", 0), (61, "b", -10), (62, "b", 62)]:
        clock.now = start + passed
        await model_switches.note_use(app.state, me, "", model, start + at, route="session")
        await _tasks(app.state)
    rows = await _stored(app, store, me)
    assert rows == {"a": start, "b": start + 62}, f"the change to b was dropped: {rows}"


@pytest.mark.asyncio
@pytest.mark.parametrize("through", ["note", "note_use"])
async def test_a_skipped_newer_answer_still_beats_a_late_older_one(app, client, monkeypatch, through):
    """a at 0 is stored, a at 20 is skipped by the one-minute cooldown, then b
    from 10 arrives late: a answered last, so a must stay the newest stored."""
    store, me, _collector_ = await _rig(app)
    start = time.time()
    clock = SimpleNamespace(now=start)
    monkeypatch.setattr(model_switches, "time", SimpleNamespace(time=lambda: clock.now))
    for passed, model, at in [(0, "a", 0), (20, "a", 20), (25, "b", 10), (26, "b", 9)]:
        clock.now = start + passed
        if through == "note":
            model_switches.note(app.state, "x", "Ann", model_switches.PREFIX + model, at=start + at, route="gateway")
        else:
            await model_switches.note_use(app.state, me, "", model, start + at, route="session")
        await _tasks(app.state)
    rows = await _stored(app, store, me)
    assert rows == {"a": start + 20, "b": start + 10}, f"the late b hides the newer a: {rows}"
