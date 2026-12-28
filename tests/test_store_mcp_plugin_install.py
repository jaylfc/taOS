"""Store install of catalog MCP plugins (npm and remote).

The desktop and mobile Store both POST /api/store/install-v2. The cloudflare
test drives that route with the on-disk cloudflare-mcp manifest, not a stand-in.
Registry and npm calls are stubbed so the suite does not need a network.
"""

from __future__ import annotations

import base64
import hashlib
import json
import shutil
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import AsyncMock, patch

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient

from taos_test_csrf import csrf_event_hooks
from tinyagentos.app import create_app

_REPO = Path(__file__).resolve().parents[1]
_CLOUDFLARE = _REPO / "app-catalog" / "plugins" / "cloudflare-mcp" / "manifest.yaml"
_TARBALL = b"cloudflare-mcp-tarball"
_INTEGRITY = "sha512-" + base64.b64encode(hashlib.sha512(_TARBALL).digest()).decode("ascii")
_VERSION = "9.9.9"
_PACKAGE = "@cloudflare/mcp-server-cloudflare"


@pytest.fixture
def catalog_dir(tmp_path):
    dest = tmp_path / "catalog" / "plugins" / "cloudflare-mcp"
    dest.mkdir(parents=True)
    shutil.copy(_CLOUDFLARE, dest / "manifest.yaml")
    hosted = tmp_path / "catalog" / "plugins" / "hosted-mcp"
    hosted.mkdir(parents=True)
    (hosted / "manifest.yaml").write_text(
        "\n".join(
            [
                "id: hosted-mcp",
                "name: Hosted MCP",
                "type: plugin",
                "version: 1.0.0",
                "description: hosted endpoint",
                "license: Proprietary",
                "install:",
                "  method: remote",
                "  url: https://mcp.example.com/mcp",
                "  transport: streamable-http",
                "",
            ]
        )
    )
    return tmp_path / "catalog"


@pytest.fixture
def app_with_store(tmp_data_dir, catalog_dir):
    return create_app(data_dir=tmp_data_dir, catalog_dir=catalog_dir)


@pytest_asyncio.fixture
async def store_client(app_with_store):
    metrics = app_with_store.state.metrics
    if metrics._db is not None:
        await metrics.close()
    await metrics.init()
    await app_with_store.state.qmd_client.init()
    await app_with_store.state.installed_apps.init()
    mcp = app_with_store.state.mcp_store
    if mcp._db is not None:
        await mcp.close()
    await mcp.init()
    licences = app_with_store.state.license_acceptances
    if licences._db is not None:
        await licences.close()
    await licences.init()
    app_with_store.state.auth.setup_user("admin", "Test Admin", "", "testpass")
    rec = app_with_store.state.auth.find_user("admin")
    token = app_with_store.state.auth.create_session(
        user_id=rec["id"] if rec else "",
        long_lived=True,
    )
    transport = ASGITransport(app=app_with_store)
    async with AsyncClient(
        transport=transport,
        base_url="http://test",
        cookies={"taos_session": token},
        event_hooks=csrf_event_hooks(),
    ) as client:
        yield client
    await metrics.close()
    await mcp.close()
    await licences.close()
    await app_with_store.state.qmd_client.close()
    await app_with_store.state.http_client.aclose()


@contextmanager
def _npm_stubs(*, tarball=_TARBALL):
    async def packument(name):
        assert name == _PACKAGE
        leaf = name.split("/")[-1]
        return {
            "dist-tags": {"latest": _VERSION},
            "versions": {
                _VERSION: {
                    "dist": {
                        "tarball": f"https://registry.npmjs.org/{name}/-/{leaf}-{_VERSION}.tgz",
                        "integrity": _INTEGRITY,
                    }
                }
            },
        }

    async def download(url, dest):
        assert url.startswith("https://registry.npmjs.org/")
        dest.write_bytes(tarball)
        return tarball

    runner = AsyncMock(return_value=(0, ""))
    with (
        patch("tinyagentos.installers.npm_installer.fetch_packument", packument),
        patch("tinyagentos.installers.npm_installer.download_tarball", download),
        patch("tinyagentos.installers.npm_installer.run_cmd", runner),
        patch("tinyagentos.installers.npm_installer.resolve_npm", return_value="/usr/bin/npm"),
        patch("tinyagentos.installers.npm_installer.resolve_bwrap", return_value=None),
    ):
        yield runner


def _app(client):
    return client._transport.app


@pytest.mark.asyncio
async def test_install_v2_cloudflare_mcp_installs(store_client):
    """The Store install route must install the real cloudflare-mcp plugin."""
    with _npm_stubs():
        resp = await store_client.post(
            "/api/store/install-v2",
            json={"app_id": "cloudflare-mcp"},
        )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body.get("status") == "installed"
    assert body.get("app_id") == "cloudflare-mcp"
    app = _app(store_client)
    row = await app.state.mcp_store.get_server("cloudflare-mcp")
    assert row is not None
    assert row["transport"] == "stdio"
    config = row["config"]
    assert config["source"] == "store"
    assert config["package"] == _PACKAGE
    assert config["version"] == _VERSION
    assert "--ignore-scripts" in config["cmd"]
    assert "--offline" in config["cmd"]
    pin_path = Path(app.state.data_dir) / "apps" / "cloudflare-mcp" / "taos-npm-pin.json"
    pin = json.loads(pin_path.read_text())
    assert pin["version"] == _VERSION
    assert pin["integrity"] == _INTEGRITY
    assert pin["version"] != "0.1.0"


@pytest.mark.asyncio
async def test_install_v1_cloudflare_mcp_registers_cmd(store_client):
    with _npm_stubs():
        resp = await store_client.post(
            "/api/store/install",
            json={"app_id": "cloudflare-mcp"},
        )
    assert resp.status_code == 200, resp.text
    assert resp.json()["status"] == "installed"
    row = await _app(store_client).state.mcp_store.get_server("cloudflare-mcp")
    assert row["config"]["cmd"][0] == "/usr/bin/npm"


@pytest.mark.asyncio
async def test_uninstall_v1_removes_npm_plugin(store_client):
    from tinyagentos.mcp.supervisor import MCPSupervisor

    app = _app(store_client)
    with _npm_stubs():
        installed = await store_client.post(
            "/api/store/install-v2",
            json={"app_id": "cloudflare-mcp"},
        )
    assert installed.status_code == 200, installed.text
    app.state.mcp_supervisor = MCPSupervisor(app.state.mcp_store, app.state.registry, None)
    removed = await store_client.post(
        "/api/store/uninstall",
        json={"app_id": "cloudflare-mcp"},
    )
    assert removed.status_code == 200, removed.text
    assert await app.state.mcp_store.get_server("cloudflare-mcp") is None
    assert not (Path(app.state.data_dir) / "apps" / "cloudflare-mcp").exists()


@pytest.mark.asyncio
async def test_npm_integrity_mismatch_does_not_mark_installed(store_client):
    runner_box = {}
    with _npm_stubs(tarball=b"tampered") as runner:
        runner_box["runner"] = runner
        resp = await store_client.post(
            "/api/store/install-v2",
            json={"app_id": "cloudflare-mcp"},
        )
        legacy = await store_client.post(
            "/api/store/install",
            json={"app_id": "cloudflare-mcp"},
        )
    assert resp.status_code == 400, resp.text
    assert legacy.status_code == 400, legacy.text
    assert "integrity" in resp.text
    assert "integrity" in legacy.text
    runner_box["runner"].assert_not_awaited()
    app = _app(store_client)
    assert await app.state.mcp_store.get_server("cloudflare-mcp") is None
    assert app.state.registry.is_installed("cloudflare-mcp") is False


@pytest.mark.asyncio
async def test_remote_proprietary_requires_terms_then_registers_url(store_client):
    runner = AsyncMock()
    with patch("tinyagentos.installers.base.run_cmd", runner):
        refused = await store_client.post(
            "/api/store/install-v2",
            json={"app_id": "hosted-mcp"},
        )
        assert refused.status_code == 412, refused.text
        assert refused.json()["needs_license_acceptance"] is True
        app = _app(store_client)
        assert await app.state.mcp_store.get_server("hosted-mcp") is None
        accepted = await store_client.post(
            "/api/store/install-v2",
            json={"app_id": "hosted-mcp", "accepted": True},
        )
    assert accepted.status_code == 200, accepted.text
    assert accepted.json()["status"] == "installed"
    row = await app.state.mcp_store.get_server("hosted-mcp")
    assert row["transport"] == "streamable-http"
    assert row["config"]["url"] == "https://mcp.example.com/mcp"
    assert row["config"]["source"] == "store"
    assert "cmd" not in row["config"]
    runner.assert_not_awaited()
    assert not (Path(app.state.data_dir) / "apps" / "hosted-mcp").exists()
