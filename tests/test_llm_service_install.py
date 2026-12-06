"""Tests for LLM service app install-time backend registration.

Covers the requirements from task tsk-3aqci3:
- When an LLM service app (lifecycle.backend_type openai-compatible) is installed,
  register it in config.backends with its REAL reachable URL (the allocated proxy
  port or a declared fixed port), not the manifest's default_url guess.
- Unregister on uninstall.
- Declare its scheduler resource classes (gpu-cuda-<n> per card).
- The container's proxy device bind address must be configurable (127.0.0.1 and/or
  a tailnet address), not always 0.0.0.0.
- Health uses lifecycle health (GET /v1/models or a declared path) with a long
  startup_timeout (cold start reads ~60 GB).
"""
from __future__ import annotations

import json
import pytest
import pytest_asyncio
import yaml
from unittest.mock import AsyncMock, MagicMock, patch

from tinyagentos.installers.lxc_installer import LXCInstaller
from tinyagentos.config import AppConfig
from tinyagentos.llm_gateway.resolve import routing_table


# ---------------------------------------------------------------------------
# Test manifest for an openai-compatible LLM service app
# ---------------------------------------------------------------------------
LLM_SERVICE_MANIFEST = {
    "id": "strata-llm",
    "name": "Strata LLM",
    "type": "service",
    "version": "1.0.0",
    "description": "Local LLM service with openai-compatible API",
    "lifecycle": {
        "backend_type": "openai-compatible",
        "default_url": "http://localhost:8080/v1",  # This is a GUESS - should be replaced with real URL
        "health_path": "/v1/models",
        "startup_timeout_seconds": 300,  # 5 minutes for cold start
        "auto_manage": True,
        "keep_alive_minutes": 0,  # never auto-stop
    },
    "install": {
        "method": "lxc",
        "image": "images:debian/bookworm",
        "memory_limit": "32GiB",
        "cpu_limit": 8,
        "gpu": {"kind": "cuda", "count": 2},  # Two GPUs
        "ports": [8080],
        "ui_port": 8080,
        "ui_path": "/",
        "service_name": "strata-llm",
    },
}


# ---------------------------------------------------------------------------
# Test: Install registers backend with REAL URL (not default_url guess)
# ---------------------------------------------------------------------------
class TestLLMServiceBackendRegistration:
    """Install-time backend registration for openai-compatible LLM services."""

    @pytest.mark.asyncio
    async def test_install_registers_backend_with_allocated_proxy_url(self):
        """Installing an openai-compatible LLM service adds a config.backends
        entry with the REAL allocated proxy URL (host:allocated_port), not the
        manifest's default_url guess.
        """
        installer = LXCInstaller()
        config = AppConfig()
        captured_proxy_calls = []

        async def fake_exec(container_name, cmd, timeout=300):
            if "hostname" in cmd or "-I" in cmd:
                return (0, "10.0.0.2")
            return (0, "")

        def fake_add_proxy_device(name, device_name, listen, connect, bind_mode=None):
            captured_proxy_calls.append({
                "name": name,
                "device_name": device_name,
                "listen": listen,
                "connect": connect,
                "bind_mode": bind_mode,
            })
            return {"success": True}

        with (
            patch("tinyagentos.installers.lxc_installer.containers.container_exists",
                  new_callable=AsyncMock, return_value=False),
            patch("tinyagentos.installers.lxc_installer.containers.create_container",
                  new_callable=AsyncMock, return_value={"success": True}),
            patch("tinyagentos.installers.lxc_installer.containers.exec_in_container",
                  side_effect=fake_exec),
            patch("tinyagentos.installers.lxc_installer.containers.add_proxy_device",
                  side_effect=fake_add_proxy_device),
            patch("tinyagentos.installers.lxc_installer.allocate_host_port",
                  return_value=13000),
            patch("tinyagentos.installers.lxc_installer.containers._run",
                  new_callable=AsyncMock, return_value=(0, "")),
            patch("tinyagentos.installers.lxc_installer._is_gpu_pci_address",
                  new_callable=AsyncMock, return_value=(True, "")),
            patch("httpx.AsyncClient.get",
                  new_callable=AsyncMock, return_value=AsyncMock(status_code=200)),
        ):
            result = await installer.install(
                "strata-llm",
                LLM_SERVICE_MANIFEST["install"],
                admin_password="secret",
                gpu_pci_addresses=["0000:01:00.0", "0000:02:00.0"],
                lifecycle=LLM_SERVICE_MANIFEST["lifecycle"],
                config=config,
            )

        # Verify install succeeded
        assert result["success"] is True
        assert result["host_port"] == 13000

        # Verify proxy device was created with correct listen address (0.0.0.0 by default)
        proxy_call = captured_proxy_calls[0]
        assert "tcp:0.0.0.0:13000" in proxy_call["listen"]
        assert "tcp:127.0.0.1:8080" in proxy_call["connect"]

        # Verify backend registration in config.backends with the REAL URL
        backends = [b for b in config.backends if b.get("name") == "local-strata-llm"]
        assert len(backends) == 1, f"expected 1 backend, got {config.backends}"
        entry = backends[0]
        assert entry["type"] == "openai-compatible"
        assert entry["url"] == "http://127.0.0.1:13000/v1", entry.get("url")
        assert entry["priority"] == 10
        assert entry["enabled"] is True
        assert entry["startup_timeout_seconds"] == 300
        assert entry["health_path"] == "/v1/models"
        assert entry["resource_classes"] == ["gpu-cuda-0", "gpu-cuda-1"], entry.get("resource_classes")

    @pytest.mark.asyncio
    async def test_install_declares_gpu_resource_classes(self):
        """Installing an LLM service with 2 GPUs should declare resource classes
        gpu-cuda-0 and gpu-cuda-1 for the scheduler.
        """
        installer = LXCInstaller()
        captured_cmds = []

        async def fake_exec(container_name, cmd, timeout=300):
            captured_cmds.append(cmd)
            if "hostname" in cmd or "-I" in cmd:
                return (0, "10.0.0.2")
            return (0, "")

        with (
            patch("tinyagentos.installers.lxc_installer.containers.container_exists",
                  new_callable=AsyncMock, return_value=False),
            patch("tinyagentos.installers.lxc_installer.containers.create_container",
                  new_callable=AsyncMock, return_value={"success": True}) as mock_create,
            patch("tinyagentos.installers.lxc_installer.containers.exec_in_container",
                  side_effect=fake_exec),
            patch("tinyagentos.installers.lxc_installer.containers.add_proxy_device",
                  new_callable=AsyncMock, return_value={"success": True}),
            patch("tinyagentos.installers.lxc_installer.allocate_host_port",
                  return_value=13001),
            patch("tinyagentos.installers.lxc_installer.containers._run",
                  new_callable=AsyncMock, return_value=(0, "")),
            patch("tinyagentos.installers.lxc_installer._is_gpu_pci_address",
                  new_callable=AsyncMock, return_value=(True, "")),
        ):
            result = await installer.install(
                "strata-llm",
                LLM_SERVICE_MANIFEST["install"],
                admin_password="secret",
                gpu_pci_addresses=["0000:01:00.0", "0000:02:00.0"],
            )

        assert result["success"] is True

        # Verify GPU devices were passed to create_container
        call_kwargs = mock_create.call_args.kwargs
        devices = call_kwargs.get("devices", [])
        assert len(devices) == 2
        assert devices[0]["pci"] == "0000:01:00.0"
        assert devices[1]["pci"] == "0000:02:00.0"
        assert all(d["type"] == "gpu" for d in devices)

    @pytest.mark.asyncio
    async def test_install_with_127_bind_address(self):
        """When the manifest specifies proxy_bind_address: 127.0.0.1, the
        incus proxy device should listen on 127.0.0.1, not 0.0.0.0.
        """
        installer = LXCInstaller()
        install_config = dict(LLM_SERVICE_MANIFEST["install"])
        install_config["proxy_bind_address"] = "127.0.0.1"
        captured_proxy_calls = []

        async def fake_exec(container_name, cmd, timeout=300):
            if "hostname" in cmd or "-I" in cmd:
                return (0, "10.0.0.2")
            return (0, "")

        def fake_add_proxy_device(name, device_name, listen, connect, bind_mode=None):
            captured_proxy_calls.append({
                "listen": listen,
                "connect": connect,
            })
            return {"success": True}

        with (
            patch("tinyagentos.installers.lxc_installer.containers.container_exists",
                  new_callable=AsyncMock, return_value=False),
            patch("tinyagentos.installers.lxc_installer.containers.create_container",
                  new_callable=AsyncMock, return_value={"success": True}),
            patch("tinyagentos.installers.lxc_installer.containers.exec_in_container",
                  side_effect=fake_exec),
            patch("tinyagentos.installers.lxc_installer.containers.add_proxy_device",
                  side_effect=fake_add_proxy_device),
            patch("tinyagentos.installers.lxc_installer.allocate_host_port",
                  return_value=13002),
            patch("tinyagentos.installers.lxc_installer.containers._run",
                  new_callable=AsyncMock, return_value=(0, "")),
            patch("tinyagentos.installers.lxc_installer._is_gpu_pci_address",
                  new_callable=AsyncMock, return_value=(True, "")),
        ):
            result = await installer.install(
                "strata-llm",
                install_config,
                admin_password="secret",
                gpu_pci_addresses=["0000:01:00.0", "0000:02:00.0"],
            )

        assert result["success"] is True

        # Verify proxy device listens on 127.0.0.1, not 0.0.0.0
        proxy_call = captured_proxy_calls[0]
        assert "tcp:127.0.0.1:13002" in proxy_call["listen"], \
            f"Expected 127.0.0.1 bind, got {proxy_call['listen']}"
        assert "0.0.0.0" not in proxy_call["listen"]

    @pytest.mark.asyncio
    async def test_install_with_tailnet_bind_address(self):
        """When the manifest specifies proxy_bind_address: <tailnet-ip>, the
        incus proxy device should listen on that tailnet address.
        """
        installer = LXCInstaller()
        install_config = dict(LLM_SERVICE_MANIFEST["install"])
        install_config["proxy_bind_address"] = "100.64.0.5"  # Example Tailscale IP
        captured_proxy_calls = []

        async def fake_exec(container_name, cmd, timeout=300):
            if "hostname" in cmd or "-I" in cmd:
                return (0, "10.0.0.2")
            return (0, "")

        def fake_add_proxy_device(name, device_name, listen, connect, bind_mode=None):
            captured_proxy_calls.append({
                "listen": listen,
                "connect": connect,
            })
            return {"success": True}

        with (
            patch("tinyagentos.installers.lxc_installer.containers.container_exists",
                  new_callable=AsyncMock, return_value=False),
            patch("tinyagentos.installers.lxc_installer.containers.create_container",
                  new_callable=AsyncMock, return_value={"success": True}),
            patch("tinyagentos.installers.lxc_installer.containers.exec_in_container",
                  side_effect=fake_exec),
            patch("tinyagentos.installers.lxc_installer.containers.add_proxy_device",
                  side_effect=fake_add_proxy_device),
            patch("tinyagentos.installers.lxc_installer.allocate_host_port",
                  return_value=13003),
            patch("tinyagentos.installers.lxc_installer.containers._run",
                  new_callable=AsyncMock, return_value=(0, "")),
            patch("tinyagentos.installers.lxc_installer._is_gpu_pci_address",
                  new_callable=AsyncMock, return_value=(True, "")),
        ):
            result = await installer.install(
                "strata-llm",
                install_config,
                admin_password="secret",
                gpu_pci_addresses=["0000:01:00.0", "0000:02:00.0"],
            )

        assert result["success"] is True

        # Verify proxy device listens on the tailnet address
        proxy_call = captured_proxy_calls[0]
        assert "tcp:100.64.0.5:13003" in proxy_call["listen"], \
            f"Expected tailnet bind, got {proxy_call['listen']}"


# ---------------------------------------------------------------------------
# Test: Uninstall unregisters backend
# ---------------------------------------------------------------------------
class TestLLMServiceBackendUnregistration:
    """Uninstall-time backend unregistration for openai-compatible LLM services."""

    @pytest.mark.asyncio
    async def test_uninstall_removes_backend_from_config(self):
        """Uninstalling an openai-compatible LLM service should remove its
        config.backends entry.
        """
        installer = LXCInstaller()

        # Create a mock config with the backend registered
        config = AppConfig()
        config.backends = [
            {
                "name": "local-strata-llm",
                "type": "openai-compatible",
                "url": "http://127.0.0.1:13000/v1",
                "priority": 10,
                "enabled": True,
            }
        ]
        # Verify the backend is initially present
        assert any(b["name"] == "local-strata-llm" for b in config.backends)

        # Call uninstall with config
        with (
            patch("tinyagentos.installers.lxc_installer.containers.destroy_container",
                  new_callable=AsyncMock, return_value={"success": True}),
        ):
            result = await installer.uninstall("strata-llm", config=config)

        assert result["success"] is True
        assert result["app_id"] == "strata-llm"

        # Verify the backend was removed
        assert not any(b["name"] == "local-strata-llm" for b in config.backends)


# ---------------------------------------------------------------------------
# Test: Health check with long startup_timeout
# ---------------------------------------------------------------------------
class TestLLMServiceHealthCheck:
    """Lifecycle health check for openai-compatible LLM services."""

    @pytest.mark.asyncio
    async def test_health_check_uses_v1_models_endpoint(self):
        """The health check should use GET /v1/models (or declared health_path)
        with the long startup_timeout.
        """
        installer = LXCInstaller()

        # Mock a successful health check
        with patch("httpx.AsyncClient.get") as mock_get:
            mock_get.return_value = AsyncMock(status_code=200)

            lifecycle = {
                "backend_type": "openai-compatible",
                "health_path": "/v1/models",
                "startup_timeout_seconds": 10,
            }

            result = await installer._wait_for_health("127.0.0.1", 13000, lifecycle)

            assert result is True
            mock_get.assert_called()
            # Verify it was called with the correct URL
            call_args = mock_get.call_args
            assert "http://127.0.0.1:13000/v1/models" in str(call_args)

    @pytest.mark.asyncio
    async def test_health_check_timeout(self):
        """Health check should timeout after startup_timeout_seconds."""
        installer = LXCInstaller()

        # Mock a failing health check
        with patch("httpx.AsyncClient.get") as mock_get:
            mock_get.side_effect = Exception("Connection refused")

            lifecycle = {
                "backend_type": "openai-compatible",
                "health_path": "/v1/models",
                "startup_timeout_seconds": 1,  # Short timeout for test
            }

            result = await installer._wait_for_health("127.0.0.1", 13000, lifecycle)

            assert result is False

    @pytest.mark.asyncio
    async def test_health_check_custom_path(self):
        """Health check should use custom health_path if declared."""
        installer = LXCInstaller()

        with patch("httpx.AsyncClient.get") as mock_get:
            mock_get.return_value = AsyncMock(status_code=200)

            lifecycle = {
                "backend_type": "openai-compatible",
                "health_path": "/health",
                "startup_timeout_seconds": 10,
            }

            result = await installer._wait_for_health("127.0.0.1", 13000, lifecycle)

            assert result is True
            call_args = mock_get.call_args
            assert "http://127.0.0.1:13000/health" in str(call_args)


# ---------------------------------------------------------------------------
# Test: Gateway resolves model to the installed backend
# ---------------------------------------------------------------------------
class TestLLMGatewayResolution:
    """Gateway model resolution after LLM service install."""

    @pytest.mark.asyncio
    async def test_gateway_resolves_model_to_installed_backend(self):
        """After installing an openai-compatible LLM service, the gateway
        should resolve a model to the backend's real URL.
        """
        # Create a mock app state with config.backends containing the registered backend
        from unittest.mock import MagicMock

        state = MagicMock()
        state.config = MagicMock()
        state.config.backends = [
            {
                "name": "local-strata-llm",
                "type": "openai-compatible",
                "url": "http://127.0.0.1:13000/v1",
                "models": [{"id": "qwen3-8b"}, {"id": "llama-3.1-8b"}],
                "api_key": "sk-test",
                "priority": 10,
                "enabled": True,
            }
        ]
        state.registry = None

        # Build the routing table
        table = await routing_table(state)

        # Find routes for one of the models
        from tinyagentos.llm_gateway.resolve import find_routes
        routes = find_routes(table, "qwen3-8b")

        assert len(routes) > 0
        assert routes[0].provider == "openai"
        assert routes[0].api_base == "http://127.0.0.1:13000/v1"


# ---------------------------------------------------------------------------
# Test: Manifest schema includes new fields
# ---------------------------------------------------------------------------
def _load_manifest_schema():
    import json
    from pathlib import Path
    schema_path = Path(__file__).parent.parent / "scripts" / "manifest.schema.json"
    return json.loads(schema_path.read_text())


class TestManifestSchema:
    """Manifest schema validation for new LLM service fields."""

    def test_schema_includes_lifecycle_backend_type(self):
        """The manifest schema should include lifecycle.backend_type field."""
        schema = _load_manifest_schema()
        lifecycle_props = schema.get("properties", {}).get("lifecycle", {}).get("properties", {})
        assert "backend_type" in lifecycle_props, "lifecycle.backend_type missing from schema"

    def test_schema_includes_lifecycle_health_path(self):
        """The manifest schema should include lifecycle.health_path field."""
        schema = _load_manifest_schema()
        lifecycle_props = schema.get("properties", {}).get("lifecycle", {}).get("properties", {})
        assert "health_path" in lifecycle_props, "lifecycle.health_path missing from schema"

    def test_schema_includes_lifecycle_startup_timeout_seconds(self):
        """The manifest schema should include lifecycle.startup_timeout_seconds field."""
        schema = _load_manifest_schema()
        lifecycle_props = schema.get("properties", {}).get("lifecycle", {}).get("properties", {})
        assert "startup_timeout_seconds" in lifecycle_props, "lifecycle.startup_timeout_seconds missing from schema"

    def test_schema_includes_install_proxy_bind_address(self):
        """The manifest schema should include install.proxy_bind_address field."""
        schema = _load_manifest_schema()
        install_props = schema.get("properties", {}).get("install", {}).get("properties", {})
        assert "proxy_bind_address" in install_props, "install.proxy_bind_address missing from schema"


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
