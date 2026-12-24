"""Machine offline and back online alert text (tsk-db7rfq)."""
from __future__ import annotations

import asyncio
import time
from datetime import datetime, timezone
from unittest.mock import AsyncMock

import pytest

from tinyagentos.cluster.manager import ClusterManager
from tinyagentos.cluster.worker_protocol import WorkerInfo


def _make_worker(name: str, capabilities: list[str] | None = None) -> WorkerInfo:
    return WorkerInfo(
        name=name,
        url="http://localhost:9000",
        capabilities=list(capabilities or []),
        status="online",
        platform="linux",
    )


def _offline_calls(notif, event_type):
    return [c for c in notif.emit_event.await_args_list if c.args and c.args[0] == event_type]


async def _run_monitor_once(mgr):
    task = asyncio.create_task(mgr._monitor_loop())
    try:
        await asyncio.sleep(0.1)
    finally:
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass


async def _offline_alert(name="gpu-box", backends=None, capabilities=None,
                         last_heartbeat=None, status="online"):
    """Register a worker, let it go stale and run one monitor pass.
    Returns the list of worker.leave emit_event calls."""
    notif = AsyncMock()
    mgr = ClusterManager(notifications=notif)
    w = _make_worker(name, capabilities=capabilities)
    w.backends = list(backends or [])
    w.capabilities = list(capabilities or [])
    await mgr.register_worker(w)
    worker = mgr.get_worker(name)
    worker.status = status
    if last_heartbeat is None:
        last_heartbeat = datetime(2026, 12, 24, 14, 5, tzinfo=timezone.utc).timestamp()
    worker.last_heartbeat = last_heartbeat
    notif.reset_mock()
    await _run_monitor_once(mgr)
    return _offline_calls(notif, "worker.leave")


def _backend(name, url="http://localhost:11434"):
    return {"name": name, "type": name.split(":")[0], "url": url,
            "capabilities": ["chat"], "models": []}


def _assert_no_secrets(text):
    for bad in ("://", "http", "localhost", "127.0.0.1", "192.168", "/home", "/var",
                "token", "secret", "@"):
        assert bad not in text, f"{bad!r} leaked into {text!r}"


@pytest.mark.asyncio
class TestMachineOfflineAlertText:
    async def test_offline_title_names_the_machine(self):
        calls = await _offline_alert("gpu-box", backends=[_backend("ollama:11434")])
        assert len(calls) == 1
        assert calls[0].args[1] == "gpu-box went offline"
        assert calls[0].kwargs.get("level") == "warning"

    async def test_offline_message_says_last_seen_utc(self):
        calls = await _offline_alert(backends=[_backend("ollama:11434")])
        assert calls[0].args[2].splitlines()[0] == "Last seen 14:05 UTC."

    async def test_two_backends_names_both(self):
        calls = await _offline_alert(backends=[_backend("ollama:11434"), _backend("kokoro:8880")])
        msg = calls[0].args[2]
        assert "Not available until it is back: ollama, kokoro" in msg.splitlines()
        assert msg == "Last seen 14:05 UTC.\nNot available until it is back: ollama, kokoro"

    async def test_seven_backends_give_five_names_and_two_more(self):
        names = [f"b{i}:800{i}" for i in range(7)]
        calls = await _offline_alert(backends=[_backend(n) for n in names])
        assert "Not available until it is back: b0, b1, b2, b3, b4 and 2 more" in calls[0].args[2]

    async def test_duplicate_backend_types_listed_once(self):
        calls = await _offline_alert(backends=[_backend("ollama:11434"), _backend("ollama:11435")])
        assert "Not available until it is back: ollama" in calls[0].args[2].splitlines()

    async def test_backend_with_url_never_puts_url_in_text(self):
        calls = await _offline_alert(backends=[
            _backend("ollama:11434", url="http://192.168.1.20:11434"),
            {"name": "http://192.168.1.20:8080", "type": "vllm", "url": "http://192.168.1.20:8080"},
            {"name": "llama-cpp@http://localhost:8081", "url": "http://localhost:8081"},
            {"name": "/home/someone/bin/server:9000", "url": "file:///home/someone/bin/server"},
            {"name": "tok=secret-token:1", "url": ""},
        ])
        title, msg = calls[0].args[1], calls[0].args[2]
        _assert_no_secrets(title + "\n" + msg)
        assert "Not available until it is back: ollama, vllm" in msg.splitlines()

    async def test_unexpected_backend_shapes_do_not_break_or_leak(self):
        calls = await _offline_alert(backends=[
            None, "ollama:11434", 42, ["x"], {"url": "http://10.0.0.1:1"},
            {"name": None}, {"name": 7}, {"type": "kokoro", "url": "http://localhost:8880"},
            {"name": "  "},
        ], capabilities=["chat"])
        assert len(calls) == 1
        msg = calls[0].args[2]
        _assert_no_secrets(msg)
        # No usable backend name, so the capabilities are used instead.
        assert "Not available until it is back: chat" in msg.splitlines()

    async def test_no_backends_falls_back_to_capabilities(self):
        calls = await _offline_alert(backends=[], capabilities=["chat", "embed", "chat"])
        assert "Not available until it is back: chat, embed" in calls[0].args[2].splitlines()

    async def test_no_backends_and_no_capabilities_gives_valid_message(self):
        calls = await _offline_alert(backends=[], capabilities=[])
        assert len(calls) == 1
        assert calls[0].args[1] == "gpu-box went offline"
        assert calls[0].args[2] == "Last seen 14:05 UTC."

    async def test_zero_last_heartbeat_leaves_out_last_seen(self):
        calls = await _offline_alert(backends=[_backend("ollama:11434")], last_heartbeat=0)
        assert len(calls) == 1
        assert "Last seen" not in calls[0].args[2]
        assert calls[0].args[2] == "Not available until it is back: ollama"

    async def test_local_worker_gets_no_offline_alert(self):
        calls = await _offline_alert("local", backends=[_backend("ollama:11434")])
        assert calls == []

    async def test_updating_worker_alert_unchanged(self):
        calls = await _offline_alert(backends=[_backend("ollama:11434")], status="updating")
        assert len(calls) == 1
        assert calls[0].args[1] == "Worker 'gpu-box' timed out during update"
        assert calls[0].args[2] == "Worker was stuck in 'updating' state. Forced offline to allow re-onboarding."


async def _return_alert(prev_status="offline", ago=None, name="gpu-box", same_object=False):
    notif = AsyncMock()
    mgr = ClusterManager(notifications=notif)
    first = _make_worker(name)
    await mgr.register_worker(first)
    stored = mgr.get_worker(name)
    stored.status = prev_status
    if ago is not None:
        stored.last_heartbeat = time.time() - ago
    notif.reset_mock()
    again = stored if same_object else _make_worker(name)
    ok, _ = await mgr.register_worker(again)
    assert ok
    return _offline_calls(notif, "worker.online")


@pytest.mark.parametrize("name, shown", [
    ("ollama:11434", "ollama"), ("vllm", "vllm"),
    ("2001:db8::1", None), ("2001:db8::1:8080", None), ("C:\\models\\server.exe", None), ("ollama:latest", None),
])
def test_only_a_port_is_taken_off_a_name(name, shown):
    from tinyagentos.cluster.offline_alert import _alert_name

    assert _alert_name(name) == shown


@pytest.mark.asyncio
class TestMachineBackOnlineAlertText:
    async def test_return_alert_does_not_count_the_time_it_takes_to_save(self, monkeypatch):
        now = [1_800_000_000.0]
        monkeypatch.setattr("tinyagentos.cluster.manager.time.time", lambda: now[0])
        notif = AsyncMock()
        mgr = ClusterManager(notifications=notif)
        await mgr.register_worker(_make_worker("gpu-box"))
        stored = mgr.get_worker("gpu-box")
        stored.status, stored.last_heartbeat = "offline", now[0] - 119

        async def slow(info):
            now[0] += 2

        mgr._registry_store = object()
        monkeypatch.setattr(mgr, "_persist_worker", slow)
        notif.reset_mock()
        await mgr.register_worker(_make_worker("gpu-box"))
        assert _offline_calls(notif, "worker.online")[0].args[2].startswith("Was offline for 1 min.")

    async def test_return_alert_has_minutes(self):
        calls = await _return_alert(ago=12 * 60 + 30)
        assert len(calls) == 1
        assert calls[0].args[1] == "Worker 'gpu-box' came back online"
        assert calls[0].args[2].startswith("Was offline for 12 min.")
        assert "Platform: linux" in calls[0].args[2]
        assert calls[0].kwargs.get("level") == "info"

    async def test_return_alert_reads_old_heartbeat_when_same_object_reregisters(self):
        calls = await _return_alert(ago=5 * 60 + 10, same_object=True)
        assert len(calls) == 1
        assert calls[0].args[2].startswith("Was offline for 5 min.")

    async def test_return_alert_after_stale(self):
        calls = await _return_alert(prev_status="stale", ago=3 * 60 + 1)
        assert len(calls) == 1
        assert calls[0].args[2].startswith("Was offline for 3 min.")

    @pytest.mark.parametrize("bad", [0, None, "x"])
    async def test_return_alert_unknown_time_keeps_old_message(self, bad):
        notif = AsyncMock()
        mgr = ClusterManager(notifications=notif)
        await mgr.register_worker(_make_worker("gpu-box"))
        mgr.get_worker("gpu-box").status = "offline"
        mgr.get_worker("gpu-box").last_heartbeat = bad
        notif.reset_mock()
        await mgr.register_worker(_make_worker("gpu-box"))
        calls = _offline_calls(notif, "worker.online")
        assert len(calls) == 1
        assert "Was offline" not in calls[0].args[2]
        assert calls[0].args[2].startswith("Platform: linux")

    async def test_local_worker_gets_no_return_alert(self):
        calls = await _return_alert(ago=600, name="local")
        assert calls == []


def test_offline_alert_text_helper_handles_bad_last_heartbeat():
    """None, a string and NaN never reach the monitor loop's subtraction safely,
    so check them on the pure text helper directly."""
    from tinyagentos.cluster.offline_alert import offline_alert_text

    for bad in (None, "yesterday", float("nan"), float("inf"), -5):
        w = _make_worker("gpu-box", capabilities=["chat"])
        w.last_heartbeat = bad
        title, msg = offline_alert_text(w)
        assert title == "gpu-box went offline"
        assert msg == "Not available until it is back: chat"


def test_offline_duration_prefix_unknown_time():
    from tinyagentos.cluster.offline_alert import offline_duration_prefix

    now = time.time()
    for bad in (None, "x", 0, float("nan")):
        assert offline_duration_prefix(bad, now) == ""
    assert offline_duration_prefix(now + 60, now) == ""  # clock went backwards
    assert offline_duration_prefix(now - 125, now) == "Was offline for 2 min.\n"


def test_offline_alert_text_helper_drops_address_backends_field_shapes():
    from tinyagentos.cluster.offline_alert import offline_alert_text

    w = _make_worker("gpu-box", capabilities=["embed"])
    w.backends = [{"name": "192.168.1.20:11434"}, {"name": "10.0.0.3"}]
    w.last_heartbeat = 0
    assert offline_alert_text(w)[1] == "Not available until it is back: embed"
    w.backends = "ollama:11434"  # not a list
    assert offline_alert_text(w)[1] == "Not available until it is back: embed"
