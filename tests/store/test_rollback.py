from __future__ import annotations

from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
import pytest_asyncio
import yaml
from httpx import ASGITransport, AsyncClient

from taos_test_csrf import csrf_event_hooks
from tinyagentos.app import create_app


@pytest.fixture
def catalog_dir(tmp_path):
    agents = tmp_path / "catalog" / "agents" / "smolagents"
    agents.mkdir(parents=True)
    (agents / "manifest.yaml").write_text(yaml.dump({
        "id": "smolagents", "name": "SmolAgents", "type": "agent-framework",
        "version": "1.0.0", "description": "Code-based agents",
        "requires": {"ram_mb": 256},
        "install": {"method": "pip", "package": "smolagents"},
        "hardware_tiers": {"arm-npu-16gb": "full", "cpu-only": "full"},
    }))
    return tmp_path / "catalog"


@pytest.fixture
def app_with_store(tmp_data_dir, catalog_dir):
    return create_app(data_dir=tmp_data_dir, catalog_dir=catalog_dir)


@pytest_asyncio.fixture
async def store_client(app_with_store):
    store = app_with_store.state.metrics
    if store._db is not None:
        await store.close()
    await store.init()
    await app_with_store.state.qmd_client.init()
    app_with_store.state.auth.setup_user("admin", "Test Admin", "", "testpass")
    _rec = app_with_store.state.auth.find_user("admin")
    _token = app_with_store.state.auth.create_session(user_id=_rec["id"] if _rec else "", long_lived=True)
    transport = ASGITransport(app=app_with_store)
    async with AsyncClient(transport=transport, base_url="http://test", cookies={"taos_session": _token}, event_hooks=csrf_event_hooks()) as c:
        yield c
    await store.close()
    await app_with_store.state.qmd_client.close()
    await app_with_store.state.http_client.aclose()


@pytest.mark.asyncio
async def test_install_rolls_back_files_when_registration_fails(store_client):
    """CodeRabbit PR #4878 store.py:432.

    When the plugin lands but ``register_store_plugin`` fails, the route
    used to return 500 and leave the installed npm files on disk with no
    registry row and no MCP entry -- an orphaned install that a later
    install would then refuse with "already installed". The files must be
    rolled back via the installer's uninstall.
    """
    app = store_client._transport.app
    reg = app.state.registry
    # Add a plugin manifest to the catalog.
    plug_dir = Path(reg.catalog_dir).parent / "catalog" / "plugins" / "orphan-test"
    plug_dir.mkdir(parents=True, exist_ok=True)
    (plug_dir / "manifest.yaml").write_text(
        "id: orphan-test\n"
        "name: Orphan Test\n"
        "type: plugin\n"
        "version: 1.0.0\n"
        "description: test\n"
        "license: MIT\n"
        "install:\n"
        "  method: npm\n"
        "  package: orphan-pkg\n"
    )
    reg.reload()

    mock_installer = MagicMock()
    mock_installer.install = AsyncMock(
        return_value={"success": True, "path": str(plug_dir)},
    )
    mock_installer.uninstall = AsyncMock(return_value={"success": True})
    with (
        patch(
            "tinyagentos.routes.store.get_installer",
            return_value=mock_installer,
        ),
        patch(
            "tinyagentos.installers.packaged.register_store_plugin",
            AsyncMock(return_value="mcp store unavailable"),
        ),
    ):
        resp = await store_client.post(
            "/api/store/install", json={"app_id": "orphan-test"}
        )
    assert resp.status_code == 500
    mock_installer.uninstall.assert_awaited_once_with("orphan-test")
    assert not reg.is_installed("orphan-test")
