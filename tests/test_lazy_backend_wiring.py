"""Tests for lazy_backend_wiring — registry-driven LazyBackendProxy setup (#63).

The proxy itself is covered by tests/test_lazy_backend_proxy.py. These tests
cover the integration PR #474 left out: building proxies from backend config
entries that opt in with a ``lazy`` block, TTL sourced from the entry's
registry ``keep_alive_minutes``, manifest -> config plumbing, and an
end-to-end cold start through the public port.
"""

from __future__ import annotations

import asyncio
import logging
import socket
import sys
import time
from urllib.parse import urlparse

import httpx
import pytest

from tinyagentos.config import AppConfig, auto_register_from_manifest
from tinyagentos.lazy_backend_proxy import LazyBackendProxy
from tinyagentos.lazy_backend_wiring import (
    PROJECT_DIR,
    build_lazy_proxies,
    probe_target,
    start_lazy_proxies,
    stop_lazy_proxies,
)


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _lazy_entry(**overrides) -> dict:
    public = _free_port()
    private = _free_port()
    entry = {
        "name": "local-stable-diffusion-cpp",
        "type": "sd-cpp",
        "url": f"http://127.0.0.1:{public}",
        "priority": 99,
        "enabled": True,
        "auto_manage": False,
        "keep_alive_minutes": 5,
        "lazy": {
            "start_cmd": f"{sys.executable} -m http.server {private} --bind 127.0.0.1",
            "backend_url": f"http://127.0.0.1:{private}",
            "health_url": f"http://127.0.0.1:{private}/",
        },
    }
    entry.update(overrides)
    return entry


# -- construction -------------------------------------------------------------


def test_build_creates_proxy_with_registry_ttl():
    """keep_alive_minutes is the registry TTL: 5 minutes -> 300s idle timeout."""
    proxies = build_lazy_proxies([_lazy_entry()])
    assert list(proxies) == ["local-stable-diffusion-cpp"]
    proxy = proxies["local-stable-diffusion-cpp"]
    assert proxy._idle_timeout == 300.0
    assert proxy.url.startswith("http://127.0.0.1:")


def test_build_keep_alive_zero_means_never_evict():
    """0 keeps the codebase-wide 'always-on' meaning: idle timeout disabled."""
    proxies = build_lazy_proxies([_lazy_entry(keep_alive_minutes=0)])
    assert proxies["local-stable-diffusion-cpp"]._idle_timeout == 0.0


def test_build_supports_llama_cpp_entry():
    """The mechanism is type-agnostic: a llama-cpp entry with a lazy block
    (the large-model fallback shape from the issue) gets a proxy too."""
    entry = _lazy_entry(name="local-llama-fallback", type="llama-cpp")
    proxies = build_lazy_proxies([entry])
    assert "local-llama-fallback" in proxies


def test_build_skips_entries_without_lazy_block():
    entry = _lazy_entry()
    del entry["lazy"]
    assert build_lazy_proxies([entry]) == {}


def test_build_skips_disabled_entries():
    assert build_lazy_proxies([_lazy_entry(enabled=False)]) == {}


@pytest.mark.parametrize(
    "lazy",
    [
        {},  # empty block
        {"backend_url": "http://127.0.0.1:9999"},  # no start_cmd
        {"start_cmd": "true"},  # no backend_url
    ],
)
def test_build_skips_malformed_lazy_blocks(lazy):
    entry = _lazy_entry(lazy=lazy)
    assert build_lazy_proxies([entry]) == {}


def test_build_skips_when_public_and_backend_ports_collide():
    entry = _lazy_entry()
    entry["lazy"]["backend_url"] = entry["url"]  # same port -> proxy would loop
    assert build_lazy_proxies([entry]) == {}


def test_project_dir_placeholder_expands_in_start_cmd():
    entry = _lazy_entry()
    entry["lazy"]["start_cmd"] = "{project_dir}/services/stable-diffusion-cpp/run.sh"
    proxy = build_lazy_proxies([entry])["local-stable-diffusion-cpp"]
    assert "{project_dir}" not in proxy._start_cmd
    assert proxy._start_cmd == f"{PROJECT_DIR}/services/stable-diffusion-cpp/run.sh"

def test_two_lazy_backends_do_not_take_each_others_private_port_either_order():
    """A proxy must not bind another backend's private (real server) port."""
    a_public, a_private = 9000, 9001
    b_public, b_private = 30450, 30451
    a = {
        "name": "a1969",
        "type": "sd-cpp",
        "url": f"http://127.0.0.1:{a_public}",
        "enabled": True,
        "keep_alive_minutes": 5,
        "lazy": {
            "start_cmd": f"{sys.executable} -m http.server {a_private} --bind 127.0.0.1",
            "backend_url": f"http://127.0.0.1:{a_private}",
        },
    }
    b = {
        "name": "second",
        "type": "sd-cpp",
        "url": f"http://127.0.0.1:{b_public}",
        "enabled": True,
        "keep_alive_minutes": 5,
        "lazy": {
            "start_cmd": f"{sys.executable} -m http.server {b_private} --bind 127.0.0.1",
            "backend_url": f"http://127.0.0.1:{b_private}",
        },
    }
    for entries in ([a, b], [b, a]):
        import copy
        entries = copy.deepcopy(entries)
        proxies = build_lazy_proxies(entries)
        assert set(proxies) == {"a1969", "second"}
        ports = {name: p._proxy_port for name, p in proxies.items()}
        private_ports = {a_private, b_private}
        for name, port in ports.items():
            assert port not in private_ports, (name, port, private_ports)
        assert len(set(ports.values())) == 2
        assert ports["a1969"] != b_private
        assert ports["second"] != a_private


def test_controller_port_is_never_allocated_to_proxy():
    """The controller listen port is reserved even if it is in the safe range."""
    controller_port = 30450
    entry = _lazy_entry()
    entry["url"] = f"http://127.0.0.1:{controller_port}"
    proxies = build_lazy_proxies([entry], controller_port=controller_port)
    assert "local-stable-diffusion-cpp" in proxies
    proxy = proxies["local-stable-diffusion-cpp"]
    assert proxy._proxy_port != controller_port


# -- probe targeting ------------------------------------------------------------


def test_probe_target_points_at_real_server_for_lazy_entry():
    """Catalog probes must not go through the proxy (they would cold-start
    the backend and keep it warm forever); they probe the real server."""
    entry = _lazy_entry()
    target = probe_target(entry)
    assert target["url"] == entry["lazy"]["backend_url"]
    assert target["name"] == entry["name"]


def test_probe_target_unchanged_without_lazy_block():
    entry = _lazy_entry()
    del entry["lazy"]
    assert probe_target(entry)["url"] == entry["url"]

def test_probe_target_keeps_public_url_when_lazy_block_has_no_start_cmd():
    """Construction rejects a lazy block with backend_url but no start_cmd
    (no proxy is built), so the entry's server — if running — still listens
    on the public URL. probe_target must not retarget the probe at the
    private address anyway: a healthy service recorded offline there, with
    spurious backend.down notifications (CodeRabbit finding on PR #4497)."""
    entry = _lazy_entry(lazy={"backend_url": "http://127.0.0.1:9999"})
    assert build_lazy_proxies([entry]) == {}
    assert probe_target(entry)["url"] == entry["url"]


@pytest.mark.parametrize(
    "mutate",
    [
        # Same port as the public URL (different host): the proxy would
        # forward to itself, so construction rejects the entry.
        lambda e: e["lazy"].update(
            backend_url=e["url"].replace("127.0.0.1", "localhost")
        ),
        # Unusable registry TTL: construction skips the entry.
        lambda e: e.update(keep_alive_minutes="abc"),
    ],
)
def test_probe_target_keeps_public_url_for_other_rejected_lazy_entries(mutate):
    """Eligibility is a single shared decision: ANY lazy entry construction
    rejects keeps its public probe URL, not just the no-start_cmd shape."""
    entry = _lazy_entry()
    mutate(entry)
    assert build_lazy_proxies([entry]) == {}
    assert probe_target(entry)["url"] == entry["url"]


# -- end to end -----------------------------------------------------------------


@pytest.mark.asyncio
async def test_request_through_public_port_cold_starts_backend():
    """First request to the entry's public URL starts the real server via
    the lazy start_cmd; the proxy forwards to it."""
    entry = _lazy_entry()
    proxies = build_lazy_proxies([entry])
    await start_lazy_proxies(proxies)
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(30.0)) as client:
            resp = await client.get(entry["url"] + "/")
        assert resp.status_code == 200
    finally:
        await stop_lazy_proxies(proxies)


@pytest.mark.asyncio
async def test_idle_backend_is_stopped_after_registry_ttl():
    """With a tiny registry TTL the subprocess is evicted once idle, and the
    private port stops answering."""
    entry = _lazy_entry(keep_alive_minutes=0.02)  # 1.2s, test-scale TTL
    backend_url = entry["lazy"]["backend_url"]
    proxies = build_lazy_proxies([entry])
    proxy = proxies["local-stable-diffusion-cpp"]
    await start_lazy_proxies(proxies)
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(30.0)) as client:
            resp = await client.get(entry["url"] + "/")
            assert resp.status_code == 200
            assert proxy._proc is not None and proxy._proc.poll() is None
            # Let the idle TTL lapse with no further requests.
            deadline = time.monotonic() + 15
            while time.monotonic() < deadline:
                if proxy._proc is None:
                    break
                await asyncio.sleep(0.2)
            assert proxy._proc is None, "backend not evicted after idle TTL"
            with pytest.raises(httpx.TransportError):
                await client.get(backend_url + "/", timeout=2.0)
    finally:
        await stop_lazy_proxies(proxies)


@pytest.mark.parametrize("bad", ["abc", None, -5, float("nan")])
def test_build_skips_invalid_keep_alive_minutes(bad):
    """An invalid keep_alive_minutes must not raise at start-up (jaylfc
    review): the entry's lazy wrapping is skipped with a warning instead
    of taking the whole app down."""
    assert build_lazy_proxies([_lazy_entry(keep_alive_minutes=bad)]) == {}


# -- shipped manifests ---------------------------------------------------------


_CATALOG_MANIFESTS = (
    __import__("pathlib").Path(__file__).resolve().parents[1]
    / "app-catalog"
    / "services"
)


def test_shipped_whisper_manifest_yields_lazy_proxy_llama_cpp_yields_none():
    """The whisper manifest opts into the lazy lifecycle wrapper and must
    register a backend entry and produce a LazyBackendProxy. The llama-cpp
    manifest runs in router mode and is always-on by design (keep_alive_minutes: 0,
    no lazy block), so it must not produce a proxy."""
    # whisper should yield a proxy
    config = AppConfig()
    added = auto_register_from_manifest(
        _CATALOG_MANIFESTS / "whisper" / "manifest.yaml", config
    )
    assert added is True
    proxies = build_lazy_proxies(config.backends)
    assert len(proxies) == 1
    proxy = next(iter(proxies.values()))
    assert isinstance(proxy, LazyBackendProxy)
    assert proxy._idle_timeout == 300.0  # 5 minutes from whisper manifest

    # llama-cpp should yield NO proxy (no lazy block, keep_alive_minutes: 0)
    config2 = AppConfig()
    added2 = auto_register_from_manifest(
        _CATALOG_MANIFESTS / "llama-cpp" / "manifest.yaml", config2
    )
    assert added2 is True
    proxies2 = build_lazy_proxies(config2.backends)
    assert proxies2 == {}, "llama-cpp must not produce a LazyBackendProxy"


def _hold_safe_range_port() -> tuple[socket.socket, int]:
    """Bind the first free port in the taOS safe range and keep it."""
    for port in range(30000, 32768):
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            sock.bind(("127.0.0.1", port))
        except OSError:
            sock.close()
            continue
        return sock, port
    raise RuntimeError("no free port in 30000-32767")


@pytest.mark.asyncio
async def test_held_port_picks_another_free_port_in_range(caplog):
    """A configured proxy port that is already taken must not be bound.

    The listener moves to another free port in the safe range (30000-32767),
    the choice is logged, and the backend entry's public URL follows it.
    """
    held_sock, held = _hold_safe_range_port()
    entry = _lazy_entry(name="local-whisper")
    entry["url"] = f"http://127.0.0.1:{held}"
    caplog.set_level(logging.INFO)
    try:
        proxies = build_lazy_proxies([entry])
        assert "local-whisper" in proxies
        proxy = proxies["local-whisper"]
        await start_lazy_proxies(proxies)
        try:
            assert proxy._running, "proxy did not bind a free port"
            port = proxy._proxy_port
            assert port != held
            assert 30000 <= port <= 32767
            assert urlparse(entry["url"]).port == port
            assert urlparse(proxy.url).port == port
            logged = [
                r.getMessage()
                for r in caplog.records
                if r.levelno < logging.ERROR and str(port) in r.getMessage()
            ]
            assert logged, f"chosen port {port} was not logged"
            assert not any(
                r.exc_info for r in caplog.records if "local-whisper" in r.getMessage()
            )
        finally:
            await stop_lazy_proxies(proxies)
    finally:
        held_sock.close()
