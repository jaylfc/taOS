"""Registry wiring for the lazy lifecycle wrappers (issue #63).

``LazyBackendProxy`` (tinyagentos/lazy_backend_proxy.py, PR #474) is the
generic wrapper: it listens on a user-facing port, starts the real backend
subprocess on the first inbound connection, forwards traffic, and stops the
subprocess after an idle TTL — for backends that load their model at process
start and have no idle eviction of their own (sd-server, llama-server,
whisper.cpp server). PR #474 deliberately shipped the proxy unwired; this
module is the integration. It builds one proxy per backend config entry that
opts in with a ``lazy`` mapping, so a backend is wrapped by configuration
instead of by per-backend code.

Config shape (produced from a manifest ``lifecycle.lazy`` block by
``auto_register_from_manifest``, or written directly into config.backends):

    {
        "name": "local-stable-diffusion-cpp",
        "type": "sd-cpp",
        "url": "http://127.0.0.1:30450",        # user-facing (the proxy)
        "keep_alive_minutes": 5,                # the registry TTL
        "lazy": {
            "start_cmd": "env TAOS_SD_CPP_PORT=30451 {project_dir}/services/stable-diffusion-cpp/run.sh",
            "backend_url": "http://127.0.0.1:30451",   # the real server
            "health_url": "http://127.0.0.1:30451/sdapi/v1/options",  # optional
            "stop_cmd": "",                             # optional
        },
    }

TTL semantics follow the rest of the registry: the idle timeout is the
entry's ``keep_alive_minutes`` x 60; 0 means never evict (always-on), the
same meaning LifecycleManager gives it.

``{project_dir}`` in start/stop commands expands to the taOS project root
(the parent of the ``tinyagentos`` package — the same PROJECT_DIR app.py
uses), so manifests can name installer-produced run scripts portably.

The proxy binds 127.0.0.1, so a wrapped backend becomes loopback-only even
if the raw server would bind 0.0.0.0. Every in-tree consumer (routes,
gateway) is loopback, and not re-exposing an unauthenticated inference
server on the LAN is the safer default.

Cold-start latency is logged by the proxy itself ("healthy in %.2fs"),
which is the log line the Activity widget surfaces.
"""
from __future__ import annotations

import logging
from pathlib import Path
from urllib.parse import urlparse

from tinyagentos.lazy_backend_proxy import LazyBackendProxy
from tinyagentos.lazy_proxy_port import allocate_lazy_proxy_port, url_with_port

logger = logging.getLogger(__name__)

PROJECT_DIR = Path(__file__).resolve().parent.parent


def _expand_project_dir(cmd: str) -> str:
    return cmd.replace("{project_dir}", str(PROJECT_DIR))


def _port_of(url: str) -> int | None:
    try:
        return urlparse(url).port
    except ValueError:
        return None


def _host_of(url: str) -> str:
    return urlparse(url).hostname or "127.0.0.1"


def build_lazy_proxies(
    backends: list[dict],
    *,
    controller_port: int | None = None,
) -> dict[str, LazyBackendProxy]:
    """Construct (but do not start) a proxy per opted-in backend entry.

    Malformed entries are logged and skipped — one bad lazy block must
    never take down app startup (same posture as auto-register).
    """
    proxies: dict[str, LazyBackendProxy] = {}
    taken: set[int] = set()
    # Reserve every port another part of taOS needs before allocating any
    # proxy port. This includes each enabled backend's public URL port and
    # its lazy private port (the real server), plus the controller listen
    # port, regardless of backend ordering.
    reserved: set[int] = set()
    if controller_port is not None:
        reserved.add(int(controller_port))
    for backend in backends:
        if not backend.get("enabled", True):
            continue
        public_port = _port_of(str(backend.get("url") or ""))
        if public_port is not None:
            reserved.add(public_port)
        lazy = backend.get("lazy")
        if isinstance(lazy, dict):
            private_port = _port_of(str(lazy.get("backend_url") or ""))
            if private_port is not None:
                reserved.add(private_port)

    # Private ports of other backends are never valid proxy listen ports.
    other_private_ports: set[int] = set()
    for backend in backends:
        if not backend.get("enabled", True):
            continue
        lazy = backend.get("lazy")
        if isinstance(lazy, dict):
            private_port = _port_of(str(lazy.get("backend_url") or ""))
            if private_port is not None:
                other_private_ports.add(private_port)

    for backend in backends:
        if not backend.get("enabled", True):
            continue
        lazy = backend.get("lazy")
        if not isinstance(lazy, dict):
            continue
        name = str(backend.get("name") or "").strip()
        if not name:
            logger.warning("lazy wiring: skipping lazy block on a nameless backend entry")
            continue
        own_public = _port_of(str(backend.get("url") or ""))
        own_private = _port_of(str(lazy.get("backend_url") or ""))
        avoid = set(taken) | set(reserved) | set(other_private_ports)
        # A backend may keep its own public port preference when it does not
        # collide with the controller or another backend's private port.
        if (
            own_public is not None
            and own_public != controller_port
            and own_public not in (other_private_ports - ({own_private} if own_private is not None else set()))
        ):
            avoid.discard(own_public)
        if own_private is not None:
            avoid.add(own_private)
        if controller_port is not None:
            avoid.add(int(controller_port))
        proxy = _build_one(name, backend, lazy, avoid)
        if proxy is not None:
            taken.add(proxy._proxy_port)
            proxies[name] = proxy
    return proxies


def _parse_lazy_entry(backend: dict, lazy: dict) -> tuple[dict | None, str | None]:
    """Validate a lazy block once, for construction and probing alike.

    Returns (fields, None) when a proxy can be built for the entry, or
    (None, reason) when it must be skipped. probe_target shares this
    decision: an entry rejected here is not wrapped, so its server — if
    running — still listens on the entry's public URL, and probing must
    not be retargeted at the private backend_url (a healthy service would
    record offline there and could emit spurious backend.down events).
    """
    start_cmd = str(lazy.get("start_cmd") or "").strip()
    backend_url = str(lazy.get("backend_url") or "").strip()
    public_url = str(backend.get("url") or "").strip()
    if not start_cmd or not backend_url or not public_url:
        return None, (
            "a lazy block needs start_cmd, backend_url and a public url "
            "on the entry"
        )
    proxy_port = _port_of(public_url)
    backend_port = _port_of(backend_url)
    if proxy_port is None or backend_port is None:
        return None, f"could not parse ports from {public_url!r} / {backend_url!r}"
    if proxy_port == backend_port:
        return None, (
            f"public and backend ports are both {proxy_port}; the proxy "
            "would forward to itself"
        )
    keep_alive_minutes = backend.get("keep_alive_minutes", 10)
    try:
        idle_timeout = float(keep_alive_minutes) * 60.0
    except (TypeError, ValueError):
        return None, f"keep_alive_minutes {keep_alive_minutes!r} is not a number"
    if not idle_timeout >= 0:  # negative or NaN
        return None, (
            f"keep_alive_minutes {keep_alive_minutes!r} does not give a "
            "usable idle timeout"
        )
    return {
        "start_cmd": start_cmd,
        "backend_url": backend_url,
        "public_url": public_url,
        "proxy_port": proxy_port,
        "backend_port": backend_port,
        "idle_timeout": idle_timeout,
    }, None


def _build_one(
    name: str,
    backend: dict,
    lazy: dict,
    avoid: set[int],
) -> LazyBackendProxy | None:
    fields, reason = _parse_lazy_entry(backend, lazy)
    if fields is None:
        logger.warning("lazy wiring: %s skipped — %s", name, reason)
        return None
    # The manifest port is a preference. Bind a free port in the safe range
    # and point the backend entry at it so callers do not keep using a
    # hardcoded low port such as whisper's 9000.
    port = allocate_lazy_proxy_port(name, fields["proxy_port"], avoid=avoid)
    if port is None:
        return None
    if port != fields["proxy_port"]:
        backend["url"] = url_with_port(fields["public_url"], port)
    return LazyBackendProxy(
        proxy_port=port,
        backend_host=_host_of(fields["backend_url"]),
        backend_port=fields["backend_port"],
        start_cmd=_expand_project_dir(fields["start_cmd"]),
        stop_cmd=_expand_project_dir(str(lazy.get("stop_cmd") or "")),
        idle_timeout_seconds=fields["idle_timeout"],
        health_url=str(lazy.get("health_url") or "") or None,
    )


def probe_target(backend: dict) -> dict:
    """Return the backend dict the catalog should health-probe.

    For a lazy entry the public URL is the proxy: probing it would
    cold-start the backend on the first poll and keep it warm forever,
    defeating the wrapper. Probe the real server instead — a stopped
    lazy backend then reads in the catalog exactly like a stopped
    auto-managed one (status error, no models), and a warm one reads ok.

    Only entries _build_one would actually wrap are retargeted —
    eligibility is shared via _parse_lazy_entry, so a rejected lazy
    block (e.g. backend_url without start_cmd) keeps its public URL.
    """
    lazy = backend.get("lazy")
    if isinstance(lazy, dict):
        fields, _reason = _parse_lazy_entry(backend, lazy)
        if fields is not None:
            return {**backend, "url": fields["backend_url"]}
    return backend


async def start_lazy_proxies(proxies: dict[str, LazyBackendProxy]) -> None:
    """Start listening on every proxy. Never raises: a proxy that cannot
    bind (e.g. port already taken by the raw service) is logged, and the
    app — and the other proxies — carry on."""
    for name, proxy in proxies.items():
        try:
            await proxy.start()
        except Exception:
            logger.exception("lazy wiring: proxy for %s failed to start", name)


async def stop_lazy_proxies(proxies: dict[str, LazyBackendProxy]) -> None:
    """Stop every proxy and its backend subprocess. Never raises."""
    for name, proxy in proxies.items():
        try:
            await proxy.stop()
        except Exception:
            logger.exception("lazy wiring: proxy for %s failed to stop", name)
