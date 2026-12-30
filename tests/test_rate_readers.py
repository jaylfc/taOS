"""Network and disk rates when two requests read them at once (they run in threads)."""
from __future__ import annotations

import threading
from types import SimpleNamespace

import pytest

from tinyagentos import system_stats


@pytest.mark.parametrize("reader", ["get_network_rates", "get_disk_io_rate"])
def test_two_looks_at_once_both_get_the_right_rate(monkeypatch, reader):
    """The older look is held up while it reads the counters: neither look may take the other's as its past."""
    monkeypatch.setattr(system_stats, "_NET_IO_LAST", {})
    monkeypatch.setattr(system_stats, "_DISK_IO_LAST", {"ts": 0.0, "read": 0, "write": 0})
    held, go = threading.Event(), threading.Event()
    clock = {"MainThread": 10.0, "older": 11.0, "newer": 12.0}

    def now():
        return clock[threading.current_thread().name]

    def counters(**per_card):
        n = int(now() * 1000)   # 1000 bytes a second, all the time
        if threading.current_thread().name == "older":
            held.set()
            go.wait(5)
        io = SimpleNamespace(bytes_recv=n, bytes_sent=n, read_bytes=n, write_bytes=n)
        return {"eth0": io} if per_card else io

    monkeypatch.setattr(system_stats.psutil, "net_io_counters", counters)
    monkeypatch.setattr(system_stats.psutil, "disk_io_counters", counters)
    monkeypatch.setattr(system_stats, "time", SimpleNamespace(time=now))
    read = getattr(system_stats, reader)
    rates = {}

    def look():
        answer = read()
        row = answer[0] if isinstance(answer, list) else answer
        rates[threading.current_thread().name] = row.get("rx_bps", row.get("read_bps"))

    look()
    older = threading.Thread(target=look, name="older")
    newer = threading.Thread(target=look, name="newer")
    older.start()
    assert held.wait(5)
    newer.start()
    newer.join(0.3)   # it waits for the older one; without a lock it is through already
    go.set()
    older.join(5)
    newer.join(5)
    clock["MainThread"] = 13.0
    first = rates.pop("MainThread")
    look()
    assert not first
    assert rates == {"older": 1000, "newer": 1000, "MainThread": 1000}
