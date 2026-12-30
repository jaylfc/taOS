"""tsk-nu7htk round 7 (lead msg 17730 on eeb3ed4b2): one test per decision.

The eight decisions of the round-7 review, each pinned by its own test that is
RED on the base eeb3ed4b2:

1. a claim right after a release: demand n is None AND the give-back happened
   (the handover test at :44 was rewritten for this);
2. the give-back keeps the card blocked until the engine reports ready AND a
   device report newer than that moment has arrived; a failed load is retried
   once; the marker always ends (worker/adapter gone);
3. the unload request's own HTTP read limit is longer than wait_s (timeout_s +
   UNLOAD_GRACE_S), passed down to _call; other calls keep their limit;
4. docs/file-size-baseline.json carries manager.py at its real size (1439);
5. with a swap in progress a second PLAIN claim on the same card is refused and
   the first claim keeps its lease (claim_card.py);
6. a worker without per-card rows: the aggregate check is repeated against the
   stored leases in the same locked section that stores the lease;
7. a renewal of a lease with an engine hold confirms the engine's renewal
   BEFORE the new expiry is visible; a failed confirmation refuses the renewal
   (expiry stays), it does not report the lease expired;
8. an expired lease the sweep has not taken yet: a claim on that card retires it
   through take_and_give_back under the lease lock, then the returning rule of
   point 2 decides; the give-back is never skipped.

The shared harness lives in test_gpu_claim_swap_round5.py (real StrataCtlAdapter
against a fake engine process that keeps the real strata-ctl rules) and is
imported here, as the round-3/6 files import it.
"""

from __future__ import annotations

import asyncio
import time

import httpx
import pytest

from test_gpu_claim_swap_round5 import (
    BASE_USED_MB,
    CARD_ROWS,
    TOTAL_MB,
    FakeBroker,
    FakeEngine,
    _drain,
    _mgr,
)

from tinyagentos.cluster.gpu_devices import apply_device_report

pytestmark = [pytest.mark.asyncio, pytest.mark.timeout(30)]
R = "local:gpu-cuda-0"
R2 = "local:gpu-cuda-1"


# --------------------------------------------------------------------------
# Point 1 (handover:56): a claim right after a release. The handover test was
# rewritten: demand n is None AND the give-back happened. Pinned here too so the
# decision lives in the round-7 file; the rewritten handover test is the gate.
# --------------------------------------------------------------------------
async def test_claim_right_after_release_is_refused_and_the_engine_goes_back(monkeypatch):
    e = FakeEngine(loaded=True, holder=None)
    m = _mgr(e, monkeypatch)
    a = await m.claim_lease(R, caller="a", ttl_seconds=60, required_vram_mb=6000)
    assert a
    holder = e.unload_calls[0].get("holder", "")
    apply_device_report(m._workers["local"],
                        [{**CARD_ROWS[0], "used_mb": BASE_USED_MB, "free_mb": TOTAL_MB - BASE_USED_MB}],
                        age_ms=0)
    await m.release_lease(a.lease_id, a.epoch)
    n = await m.claim_lease(R, caller="n", ttl_seconds=60, required_vram_mb=6000)
    await asyncio.sleep(0.4)
    await _drain(m)
    assert n is None, "the give-back is still loading the engine: the card is not free yet"
    assert e.load_calls, "the engine was given back"
    assert e.load_calls[0].get("holder") == holder


# --------------------------------------------------------------------------
# Point 2: the give-back keeps the card blocked until the engine reports ready
# AND a device report newer than that moment has arrived. Base: the marker is
# popped the moment load() answers 202, so a claim right after the release is
# granted onto a card whose engine has not come back.
# --------------------------------------------------------------------------
async def test_give_back_keeps_the_card_blocked_until_the_engine_is_ready_and_reported(monkeypatch):
    e = FakeEngine(loaded=True, holder=None)
    m = _mgr(e, monkeypatch)
    a = await m.claim_lease(R, caller="a", ttl_seconds=60, required_vram_mb=6000)
    assert a
    apply_device_report(m._workers["local"],
                        [{**CARD_ROWS[0], "used_mb": BASE_USED_MB, "free_mb": TOTAL_MB - BASE_USED_MB}],
                        age_ms=0)
    # The fake's load leaves the engine "loading". The give-back must keep the
    # card blocked until the engine REPORTS ready and a device report NEWER than
    # that moment has arrived - not merely asked to load (202). The handler gate
    # fires when the settle loop's status read first sees "ready", so the newer
    # report can be applied strictly after that instant.
    ready_seen = asyncio.Event()
    real_status = e.handler

    async def _gate_status(req: httpx.Request) -> httpx.Response:
        if req.url.path == "/engine/status" and e.state == "ready":
            ready_seen.set()
        return await real_status(req)

    e.handler = _gate_status
    await m.release_lease(a.lease_id, a.epoch)
    await asyncio.sleep(0.2)  # the give-back load ran; the engine is still loading
    n = await m.claim_lease(R, caller="n", ttl_seconds=60, required_vram_mb=6000)
    assert n is None, "the card is blocked until the engine reports ready, not merely asked to load"
    assert e.load_calls
    # The engine turns ready; the settle loop observes it; THEN a newer report.
    e.state = "ready"
    e.used_mb = 24092
    await asyncio.wait_for(ready_seen.wait(), timeout=5.0)
    await asyncio.sleep(0.05)  # the settle captured ready_at; the report is strictly newer
    apply_device_report(m._workers["local"],
                        [{**CARD_ROWS[0], "used_mb": 24092, "free_mb": TOTAL_MB - 24092}], age_ms=0)
    await _drain(m)
    assert not m._returning_engines, "the marker always ends: engine ready + newer report"


# --------------------------------------------------------------------------
# Point 3: the unload request's HTTP read limit is longer than wait_s.
# Instrument the client the adapter builds: the unload's timeout must be
# timeout_s + grace; a status call keeps the adapter's own limit.
# --------------------------------------------------------------------------
async def test_unload_request_read_limit_is_longer_than_wait_s(monkeypatch):
    from tinyagentos.gpu_broker import adapters

    engine = FakeEngine(loaded=True, holder=None)
    seen: list[float | None] = []
    real_make = adapters.make_http_client

    def _capturing(**kw):
        seen.append(kw.get("timeout"))
        return real_make(**kw)

    monkeypatch.setattr(adapters, "make_http_client", _capturing)
    mgr = _mgr(engine, monkeypatch, broker=FakeBroker(engine, unload_timeout_s=4.0))
    lease = await mgr.claim_lease(R, caller="bench", ttl_seconds=60, required_vram_mb=6000)
    assert lease is not None
    from tinyagentos.cluster.lease_swap import UNLOAD_GRACE_S

    extended = 4.0 + UNLOAD_GRACE_S
    assert extended in seen, (
        f"the unload request's read limit must be timeout_s + grace ({extended}), saw {seen}")
    assert 30.0 in seen, "the other calls keep the adapter's own limit"


# --------------------------------------------------------------------------
# Point 5: with a swap in progress a second PLAIN claim on the same card is
# refused, and the first claim keeps its lease.
# --------------------------------------------------------------------------
async def test_plain_claim_during_a_swap_is_refused_and_the_first_claim_keeps_its_lease(monkeypatch):
    e = FakeEngine(loaded=True, holder=None, unload_delay_s=0.4)
    m = _mgr(e, monkeypatch)
    # Production wires the built broker onto the manager (service.py
    # _bind_lease_awareness); claim_take_card reads _gpu_broker, not the
    # provider. Wire it so the card-lock refusal is the one under test.
    m._gpu_broker = await m._broker_provider()
    first = asyncio.create_task(
        m.claim_lease(R, caller="first", ttl_seconds=60, required_vram_mb=6000))
    await asyncio.sleep(0.1)  # the swap's unload is in flight (it takes 0.4 s)
    # A plain claim (a card that reads free) while the swap runs: refused.
    second = await m.claim_lease(R, caller="second", ttl_seconds=60, required_vram_mb=10)
    assert second is None, "a plain claim must not run over a swap in progress on the card"
    lease = await first
    assert lease is not None, "the first claim keeps its lease"
    assert e.state == "unloaded"
    assert m.find_existing_lease(R) is lease


# --------------------------------------------------------------------------
# Point 6: a worker without per-card rows. Two plain claims on different
# resources must not both pass the memory check: the aggregate check is repeated
# against the stored leases in the same locked section that stores the lease.
#
# The defect is a check-vs-store race: claim_lease checks the aggregate in its
# FIRST _lease_lock section, but stores the lease in a SECOND section (via
# grant_lease). Two claims can both pass the check before either stores. This
# test gates the first claim at its store-door (the grant_lease call, the plain
# path's entry) so the second claim checks and stores first, then the first
# claim reaches its store: the aggregate check there must catch the overlap.
# --------------------------------------------------------------------------
async def test_two_plain_claims_on_one_figure_cannot_both_pass(monkeypatch):
    import tinyagentos.cluster.manager as manager_mod
    from tinyagentos.cluster.worker_protocol import WorkerInfo

    mgr = _mgr(FakeEngine(loaded=False), monkeypatch)
    worker = WorkerInfo(name="local", url="http://local:6969", capabilities=["llm-chat"])
    worker.status = "online"
    worker.last_heartbeat = time.time()
    worker.resources = ["gpu-cuda-0", "gpu-cuda-1"]
    worker.free_vram_mb = 8000          # one figure for the node, no per-card rows
    worker.last_vram_report_at = time.time()
    worker.vram_sampled_at = worker.last_vram_report_at
    mgr._workers["local"] = worker

    real_grant = manager_mod.grant_lease
    at_door = asyncio.Event()
    let_store = asyncio.Event()

    async def gated_grant(mgr_arg, *a, **kw):
        # The first claim to reach its store-door waits there (it has already
        # passed the first-section aggregate check) so the other claim can check
        # and store first. That overlap is exactly the defect.
        if not at_door.is_set():
            at_door.set()
            await let_store.wait()
        return await real_grant(mgr_arg, *a, **kw)

    monkeypatch.setattr(manager_mod, "grant_lease", gated_grant)

    first = asyncio.create_task(mgr.claim_lease(R, caller="a", ttl_seconds=60, required_vram_mb=6000))
    await asyncio.wait_for(at_door.wait(), timeout=2.0)   # first claim checked, at its door
    second = await mgr.claim_lease(R2, caller="b", ttl_seconds=60, required_vram_mb=6000)
    let_store.set()
    a = await first
    granted = [lease for lease in (a, second) if lease is not None]
    assert len(granted) == 1, (
        f"exactly one plain claim may pass the {8000} MiB figure, got {len(granted)}: "
        "the aggregate check must run again where the lease is stored")


# --------------------------------------------------------------------------
# Point 7: a renewal of a lease with an engine hold confirms the engine's
# renewal BEFORE the new expiry is visible. A failed confirmation refuses the
# renewal (the expiry stays); it does not report the lease expired.
# --------------------------------------------------------------------------
async def test_renewal_with_a_failed_engine_confirm_refuses_and_keeps_the_expiry(monkeypatch):
    e = FakeEngine(loaded=True, holder=None)
    mgr = _mgr(e, monkeypatch)
    lease = await mgr.claim_lease(R, caller="a", ttl_seconds=60, required_vram_mb=6000)
    assert lease is not None
    before = lease.expires_at

    broker = await mgr._broker_provider()
    adapter = broker.adapters["strata-default"]

    async def _failing_renew(**kw):
        raise httpx.HTTPError("renew refused")

    adapter.renew = _failing_renew
    # Renew PAST the hold already granted (ttl 60 + margin 300 = 360 s), so the
    # skip rule of point 7 does not fire and the engine confirmation is reached.
    renewed = await mgr.renew_lease(lease.lease_id, ttl_seconds=400, epoch=lease.epoch)
    await _drain(mgr)
    assert renewed is None, "a failed engine confirmation refuses the renewal"
    assert mgr._leases[lease.lease_id].expires_at == before, (
        "the expiry stays as it was; the lease is NOT reported expired")
    assert mgr.find_existing_lease(R) is not None, "the lease is still live"


async def test_renewal_with_a_hold_skips_the_call_when_the_new_expiry_is_inside_the_hold(monkeypatch):
    e = FakeEngine(loaded=True, holder=None, hold_end_s=3600.0)
    mgr = _mgr(e, monkeypatch)
    lease = await mgr.claim_lease(R, caller="a", ttl_seconds=60, required_vram_mb=6000)
    assert lease is not None
    await _drain(mgr)
    calls_before = len(e.renew_calls)
    # A renewal to an expiry that still lands inside the hold already granted
    # (hold = ttl 60 + margin 300) needs no engine call.
    renewed = await mgr.renew_lease(lease.lease_id, ttl_seconds=30, epoch=lease.epoch)
    await _drain(mgr)
    assert renewed is not None
    assert len(e.renew_calls) == calls_before, (
        "a new expiry inside the hold already granted needs no engine renewal call")


# --------------------------------------------------------------------------
# Point 8: an expired lease the sweep has not taken yet. A claim on that card
# first retires it through take_and_give_back under the lease lock; then the
# returning rule of point 2 decides. The give-back is never skipped.
# --------------------------------------------------------------------------
async def test_claim_on_an_unswept_expired_lease_retires_it_and_gives_the_engine_back(monkeypatch):
    e = FakeEngine(loaded=True, holder=None)
    mgr = _mgr(e, monkeypatch)
    lease = await mgr.claim_lease(R, caller="a", ttl_seconds=60, required_vram_mb=6000)
    assert lease is not None
    holder = e.unload_calls[0].get("holder", "")
    lease.expires_at = time.time() - 1  # expired, the sweep has NOT run yet
    # A fresh report so the card reads free; the claim must still retire the
    # expired lease first (give-back), not silently overwrite it.
    apply_device_report(mgr._workers["local"],
                        [{**CARD_ROWS[0], "used_mb": BASE_USED_MB, "free_mb": TOTAL_MB - BASE_USED_MB}],
                        age_ms=0)
    n = await mgr.claim_lease(R, caller="n", ttl_seconds=60, required_vram_mb=6000)
    await _drain(mgr)
    assert n is None, "the returning rule decides after the retire: the engine is on its way back"
    assert e.load_calls, "the expired lease's give-back was never skipped"
    assert e.load_calls[0].get("holder") == holder
    assert mgr.find_existing_lease(R) is None or mgr.find_existing_lease(R) is not lease


# --------------------------------------------------------------------------
# Point 2 addendum (lead msg 17745): when the give-back's wait for a report
# newer than READY runs out, the marker ends but the card's memory figure must
# NOT be used as free. Until a report newer than READY arrives, a claim on the
# card is refused ("figure too old"); when the report comes, the same claim is
# judged on it. Base: the stale figure is used as free, so the claim is granted.
# --------------------------------------------------------------------------
async def test_stale_figure_after_give_back_is_not_used_as_free(monkeypatch):
    e = FakeEngine(loaded=True, holder=None)
    # ready_timeout_s short: the engine never turns ready, so the give-back's
    # wait for a newer report runs out fast and the figure goes stale.
    mgr = _mgr(e, monkeypatch, broker=FakeBroker(e, ready_timeout_s=0.3))
    a = await mgr.claim_lease(R, caller="a", ttl_seconds=60, required_vram_mb=6000)
    assert a
    # The card reads free on a figure from BEFORE the give-back (no engine loaded).
    apply_device_report(mgr._workers["local"],
                        [{**CARD_ROWS[0], "used_mb": BASE_USED_MB, "free_mb": TOTAL_MB - BASE_USED_MB}],
                        age_ms=0)
    await mgr.release_lease(a.lease_id, a.epoch)
    await _drain(mgr)  # the give-back ran; the engine never reported ready
    assert not mgr._returning_engines, "the marker ends when the wait runs out"
    assert R in mgr._stale_figure_cards, "the figure is marked stale: no report newer than READY"
    # A claim that fits the STALE free figure is refused: the figure is too old.
    n = await mgr.claim_lease(R, caller="n", ttl_seconds=60, required_vram_mb=6000)
    assert n is None, "a stale figure must not be used as free"
    # The report newer than READY arrives; the same claim is now judged on it.
    apply_device_report(mgr._workers["local"],
                        [{**CARD_ROWS[0], "used_mb": BASE_USED_MB, "free_mb": TOTAL_MB - BASE_USED_MB}],
                        age_ms=0)
    n2 = await mgr.claim_lease(R, caller="n2", ttl_seconds=60, required_vram_mb=6000)
    assert n2 is not None, "once a newer report arrives the claim is judged on the fresh figure"
