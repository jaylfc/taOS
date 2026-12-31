"""The figures a worker measures must reach its heartbeat."""
from __future__ import annotations

import time

from tinyagentos.worker import heartbeat_stats as hs


def _finish(sampler):
    thread = sampler._inflight
    if thread is not None:
        thread.join(5)


def test_the_first_figures_are_sent_with_their_age(monkeypatch):
    monkeypatch.setattr(hs._device_stats, "device_sample", lambda _h: ({"cpu": {}}, time.monotonic()))
    sampler = hs.HeartbeatStatsSampler()
    assert sampler.maybe_start({}) == (None, None)   # the first beat does not wait for them
    _finish(sampler)
    figures, age_ms = sampler.maybe_start({})
    assert figures == {"cpu": {}}
    assert 0 <= age_ms < 5000


def test_figures_grow_older_until_the_next_look(monkeypatch):
    monkeypatch.setattr(hs._device_stats, "device_sample", lambda _h: ({"n": 1}, time.monotonic() - 3))
    sampler = hs.HeartbeatStatsSampler()
    sampler.maybe_start({})
    _finish(sampler)
    assert 3000 <= sampler.maybe_start({})[1] < 5000


def test_a_failed_look_keeps_the_last_figures_and_their_age(monkeypatch):
    clock = [100.0]
    monkeypatch.setattr(hs.time, "monotonic", lambda: clock[0])
    answers = [({"n": 1}, 100.0), (None, None)]
    monkeypatch.setattr(hs._device_stats, "device_sample", lambda _h: answers.pop(0))
    sampler = hs.HeartbeatStatsSampler()
    sampler.maybe_start({})
    _finish(sampler)
    clock[0] = 106.0
    sampler.maybe_start({})
    _finish(sampler)
    assert not answers
    assert sampler.maybe_start({}) == ({"n": 1}, 6000)
