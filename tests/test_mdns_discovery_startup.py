"""mDNS discovery startup/shutdown contract (#119 fix-forward on PR #4567).

Three properties, all pinned against the controller lifespan:

1. A cold node must NOT mint a hub identity keystore just to advertise the
   mDNS discovery service. The identity behind the fingerprint is resolved
   globally (resolve_data_dir: TAOS_DATA_DIR or the project default), so a
   startup-time load_or_create() writes <project>/data/hub/identity.json on
   the first mDNS-enabled boot -- which the data-guard plugin (tests/
   _data_guard_plugin.py) fails the whole test run for, and which mints
   production keystores as a side effect of advertising. The discovery
   service is only meaningful when there is an identity to verify against,
   so the fingerprint is looked up only when one already exists; without it
   the publisher skips the discovery service and workers fall back to
   manual URL entry (the publisher's documented no-fingerprint path).

2. When an identity DOES exist, its fingerprint still reaches the publisher.

3. App shutdown closes the zeroconf instance and leaves no discovery thread
   alive (the lead's review ask: threading.enumerate + close-called check).
   zeroconf 0.151.5 is asyncio-native (no OS threads), so the thread check
   is a contract guard against a future zeroconf regressing to threads, and
   the close check pins that the lifespan actually stops the publisher.
"""
from __future__ import annotations

import threading
from pathlib import Path
from unittest.mock import AsyncMock, patch

import pytest
import yaml


def _make_app(tmp_path: Path):
    config = {
        "server": {"host": "0.0.0.0", "port": 6969},
        "backends": [],
        "qmd": {"url": "http://localhost:7832"},
        "agents": [],
        "metrics": {"poll_interval": 30, "retention_days": 30},
    }
    config_path = tmp_path / "config.yaml"
    config_path.write_text(yaml.dump(config))
    (tmp_path / ".setup_complete").touch()
    from tinyagentos.app import create_app

    return create_app(data_dir=tmp_path)


class _SpyZeroconf:
    """Stand-in for zeroconf.asyncio.AsyncZeroconf that records closes."""

    instances: list["_SpyZeroconf"] = []

    def __init__(self, *args, **kwargs):
        self.zeroconf = object()  # underlying-instance seam (browser wiring)
        self.closed = 0
        self.registered: list = []
        _SpyZeroconf.instances.append(self)

    async def async_register_service(self, info, **kwargs):
        self.registered.append(info)

    async def async_unregister_service(self, info, **kwargs):
        pass

    async def async_get_service_info(self, *args, **kwargs):
        return None

    async def async_close(self):
        self.closed += 1


class _StubResolver:
    """AddressResolver stand-in: the hostname is available (no answer)."""

    def __init__(self, *args, **kwargs):
        pass

    async def async_request(self, zc, timeout):
        return False


@pytest.fixture
def spy_zeroconf(monkeypatch):
    _SpyZeroconf.instances = []
    import tinyagentos.services.mdns_publisher as mp

    monkeypatch.setattr(mp, "AsyncZeroconf", _SpyZeroconf)
    monkeypatch.setattr(mp, "AddressResolver", _StubResolver)
    monkeypatch.setattr(mp, "_detect_primary_ipv4", lambda: ["127.0.0.1"])
    monkeypatch.setattr(mp, "published_ipv4", lambda own, *_: own)
    return _SpyZeroconf


@pytest.fixture
def isolated_identity(tmp_path, monkeypatch):
    """Point the hub keystore at an empty tmp dir (cold node)."""
    import tinyagentos.hub.identity as identity

    monkeypatch.setattr(identity, "_data_dir", lambda: tmp_path / "identity-data")
    return tmp_path / "identity-data"


@pytest.mark.asyncio
async def test_cold_startup_does_not_mint_hub_identity(
    tmp_path, spy_zeroconf, isolated_identity
):
    """A node with no hub identity must not create one just to advertise.

    RED against the PR head: the lifespan calls signing_fingerprint(), which
    is load-or-create, so a cold boot writes identity.json into the keystore
    dir (in production: the repo data dir on a fresh checkout, which the
    data-guard plugin fails the run for).
    """
    app = _make_app(tmp_path)
    async with app.router.lifespan_context(app):
        pass
    assert not isolated_identity.exists(), (
        "startup minted a hub identity keystore; advertising must not create "
        "one (load_or_create at startup writes the repo data dir on cold "
        "checkouts)"
    )


@pytest.mark.asyncio
async def test_existing_identity_fingerprint_reaches_publisher(
    tmp_path, spy_zeroconf, isolated_identity
):
    """When an identity exists, its fingerprint is still advertised."""
    import tinyagentos.hub.identity as identity

    ident = identity.load_or_create()  # mint into the isolated dir first
    expected = identity.fingerprint(ident["signing_public"])
    # _data_dir() was patched to the isolated dir; the keystore lands there.
    assert (isolated_identity / "hub" / "identity.json").exists()

    app = _make_app(tmp_path)
    async with app.router.lifespan_context(app):
        publisher = app.state.mdns_publisher
        assert publisher is not None
        assert publisher._fingerprint == expected, (
            "an existing hub identity must still feed the discovery service"
        )


@pytest.mark.asyncio
async def test_shutdown_closes_zeroconf_and_leaves_no_discovery_thread(
    tmp_path, spy_zeroconf, isolated_identity
):
    """App shutdown closes the zeroconf instance; no discovery thread survives.

    The close check pins that the lifespan stops the publisher (the lead's
    review ask). The thread check is a contract guard: zeroconf 0.151.5 runs
    asyncio-native with no OS threads (probed), so this passes today and
    fails loudly if a future zeroconf regresses to background threads that
    outlive the app. The identity isolation keeps the run's data guard out of
    this test's teardown (the bug under fix mints a keystore at startup).
    """
    before = {t.name for t in threading.enumerate()}
    app = _make_app(tmp_path)
    async with app.router.lifespan_context(app):
        publisher = app.state.mdns_publisher
        assert publisher is not None and publisher.active
        kept = [i for i in spy_zeroconf.instances if i.registered]
        assert kept, "publisher must register through an AsyncZeroconf instance"
    # Lifespan shutdown ran: the registration instance was closed.
    assert any(i.closed >= 1 for i in kept), (
        "Zeroconf.close was not called on the publisher's instance at shutdown"
    )
    after = {t.name for t in threading.enumerate()}
    new_threads = after - before
    discovery_threads = [n for n in new_threads if "zeroconf" in n.lower()]
    assert not discovery_threads, f"discovery threads left alive: {discovery_threads}"