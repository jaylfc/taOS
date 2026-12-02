"""Tests for generic container install with CUDA GPU grants by PCI address.

RED-FIRST: These tests define the expected behavior. They MUST fail before
the implementation is added.
"""
from __future__ import annotations

import pytest
from unittest.mock import AsyncMock, MagicMock, patch


class TestContainerInstallerGPU:
    """Tests for the generic container installer with GPU support."""

    @pytest.fixture
    def installer(self):
        from tinyagentos.installers.lxc_installer import LXCInstaller
        return LXCInstaller()

    @pytest.fixture
    def gpu_install_config(self):
        """Install config with GPU PCI addresses."""
        return {
            "method": "lxc",
            "image": "images:ubuntu/jammy",
            "memory_limit": "4GiB",
            "cpu_limit": 4,
            "gpu_pci_addresses": ["0000:01:00.0", "0000:02:00.0"],
            "memlock_limit": "unlimited",
            "swap": False,
            "wait_for_mounts": ["/mnt/models"],
        }

    @pytest.mark.asyncio
    async def test_two_gpu_pci_addresses_create_two_gpu_devices_in_order(self, installer, gpu_install_config):
        """Two PCI addresses must produce two gpu devices in declared order plus nvidia.runtime."""
        captured_create_args = {}

        async def fake_create_container(name, image, memory_limit, cpu_limit, **kwargs):
            captured_create_args["name"] = name
            captured_create_args["image"] = image
            captured_create_args["memory_limit"] = memory_limit
            captured_create_args["cpu_limit"] = cpu_limit
            captured_create_args["devices"] = kwargs.get("devices", [])
            return {"success": True, "name": name}

        async def fake_run(cmd, timeout=120):
            # Mock nvidia-ctk and nvidia-smi checks to succeed
            if cmd[:2] == ["nvidia-ctk", "--version"]:
                return (0, "nvidia-ctk version 1.0.0")
            if cmd[:2] == ["nvidia-smi", "-L"]:
                return (0, "GPU 0: NVIDIA GeForce RTX 3090\nGPU 1: NVIDIA GeForce RTX 3060")
            return (0, "")

        with (
            patch(
                "tinyagentos.installers.lxc_installer.containers.container_exists",
                new_callable=AsyncMock,
                return_value=False,
            ),
            patch(
                "tinyagentos.installers.lxc_installer.containers._run",
                side_effect=fake_run,
            ),
            patch(
                "tinyagentos.installers.lxc_installer.containers.create_container",
                side_effect=fake_create_container,
            ) as mock_create,
            patch(
                "tinyagentos.installers.lxc_installer.containers.exec_in_container",
                new_callable=AsyncMock,
                return_value=(0, "10.0.0.2"),
            ),
            patch(
                "tinyagentos.installers.lxc_installer.containers.add_proxy_device",
                new_callable=AsyncMock,
                return_value={"success": True},
            ),
            patch(
                "tinyagentos.installers.lxc_installer.allocate_host_port",
                return_value=13000,
            ),
        ):
            result = await installer.install(
                "strata",
                gpu_install_config,
                admin_password="secret",
            )

        assert result["success"] is True

        # Verify the devices passed to create_container
        devices = captured_create_args.get("devices", [])
        gpu_devices = [d for d in devices if d.get("type") == "gpu"]

        assert len(gpu_devices) == 2, f"Expected 2 GPU devices, got {len(gpu_devices)}"

        # First GPU device must match first PCI address
        assert gpu_devices[0]["pci"] == "0000:01:00.0", \
            f"First GPU device PCI mismatch: {gpu_devices[0]}"
        assert gpu_devices[0]["gputype"] == "physical"
        assert gpu_devices[0]["nvidia.runtime"] is True

        # Second GPU device must match second PCI address
        assert gpu_devices[1]["pci"] == "0000:02:00.0", \
            f"Second GPU device PCI mismatch: {gpu_devices[1]}"
        assert gpu_devices[1]["gputype"] == "physical"
        assert gpu_devices[1]["nvidia.runtime"] is True

    @pytest.mark.asyncio
    async def test_missing_nvidia_container_toolkit_refuses_install(self, installer, gpu_install_config):
        """Install must fail with clear error when nvidia-container-toolkit is missing."""
        async def fake_run(cmd, timeout=120):
            if cmd[:2] == ["nvidia-ctk", "--version"]:
                return (1, "nvidia-container-toolkit not found")
            if cmd[:2] == ["nvidia-smi", "-L"]:
                return (0, "GPU 0: NVIDIA GeForce RTX 3090")
            return (0, "")

        with (
            patch(
                "tinyagentos.installers.lxc_installer.containers.container_exists",
                new_callable=AsyncMock,
                return_value=False,
            ),
            patch(
                "tinyagentos.installers.lxc_installer.containers._run",
                side_effect=fake_run,
            ),
            patch(
                "tinyagentos.installers.lxc_installer.containers.create_container",
                new_callable=AsyncMock,
            ) as mock_create,
        ):
            result = await installer.install(
                "strata",
                gpu_install_config,
                admin_password="secret",
            )

        assert result["success"] is False
        assert "nvidia-container-toolkit" in result.get("error", "").lower() or \
               "nvidia container toolkit" in result.get("error", "").lower(), \
            f"Expected error about missing nvidia-container-toolkit, got: {result}"
        mock_create.assert_not_called()

    @pytest.mark.asyncio
    async def test_missing_nvidia_driver_refuses_install(self, installer, gpu_install_config):
        """Install must fail with clear error when nvidia driver is missing."""
        async def fake_run(cmd, timeout=120):
            if cmd[:2] == ["nvidia-ctk", "--version"]:
                return (0, "nvidia-ctk version 1.0.0")
            if cmd[:2] == ["nvidia-smi", "-L"]:
                return (1, "NVIDIA driver not found")
            return (0, "")

        with (
            patch(
                "tinyagentos.installers.lxc_installer.containers.container_exists",
                new_callable=AsyncMock,
                return_value=False,
            ),
            patch(
                "tinyagentos.installers.lxc_installer.containers._run",
                side_effect=fake_run,
            ),
            patch(
                "tinyagentos.installers.lxc_installer.containers.create_container",
                new_callable=AsyncMock,
            ) as mock_create,
        ):
            result = await installer.install(
                "strata",
                gpu_install_config,
                admin_password="secret",
            )

        assert result["success"] is False
        assert "nvidia driver" in result.get("error", "").lower(), \
            f"Expected error about missing NVIDIA driver, got: {result}"
        mock_create.assert_not_called()

    @pytest.mark.asyncio
    async def test_memlock_limit_maps_to_limits_kernel_memlock(self, installer, gpu_install_config):
        """memlock_limit must map to limits.kernel.memlock in incus config."""
        captured_config_sets = []

        async def fake_run(cmd, timeout=120):
            # Mock nvidia-ctk and nvidia-smi checks to succeed
            if cmd[:2] == ["nvidia-ctk", "--version"]:
                return (0, "nvidia-ctk version 1.0.0")
            if cmd[:2] == ["nvidia-smi", "-L"]:
                return (0, "GPU 0: NVIDIA GeForce RTX 3090\nGPU 1: NVIDIA GeForce RTX 3060")
            if "config" in cmd and "set" in cmd:
                captured_config_sets.append(" ".join(cmd))
            return (0, "")

        with (
            patch(
                "tinyagentos.installers.lxc_installer.containers.container_exists",
                new_callable=AsyncMock,
                return_value=False,
            ),
            patch(
                "tinyagentos.installers.lxc_installer.containers._run",
                side_effect=fake_run,
            ),
            patch(
                "tinyagentos.installers.lxc_installer.containers.create_container",
                new_callable=AsyncMock,
                return_value={"success": True},
            ),
            patch(
                "tinyagentos.installers.lxc_installer.containers.exec_in_container",
                new_callable=AsyncMock,
                return_value=(0, "10.0.0.2"),
            ),
            patch(
                "tinyagentos.installers.lxc_installer.containers.add_proxy_device",
                new_callable=AsyncMock,
                return_value={"success": True},
            ),
            patch(
                "tinyagentos.installers.lxc_installer.allocate_host_port",
                return_value=13000,
            ),
        ):
            result = await installer.install(
                "strata",
                gpu_install_config,
                admin_password="secret",
            )

        assert result["success"] is True

        # Check that limits.kernel.memlock was set
        memlock_sets = [s for s in captured_config_sets if "limits.kernel.memlock" in s]
        assert len(memlock_sets) == 1, f"Expected limits.kernel.memlock to be set, got: {captured_config_sets}"
        assert "unlimited" in memlock_sets[0], f"Expected unlimited memlock, got: {memlock_sets[0]}"

    @pytest.mark.asyncio
    async def test_memory_limit_maps_to_limits_memory(self, installer, gpu_install_config):
        """memory_limit must map to limits.memory in incus config."""
        captured_create_args = {}

        async def fake_create_container(name, image, memory_limit, cpu_limit, **kwargs):
            captured_create_args["name"] = name
            captured_create_args["image"] = image
            captured_create_args["memory_limit"] = memory_limit
            captured_create_args["cpu_limit"] = cpu_limit
            captured_create_args["devices"] = kwargs.get("devices", [])
            return {"success": True, "name": name}

        async def fake_run(cmd, timeout=120):
            # Mock nvidia-ctk and nvidia-smi checks to succeed
            if cmd[:2] == ["nvidia-ctk", "--version"]:
                return (0, "nvidia-ctk version 1.0.0")
            if cmd[:2] == ["nvidia-smi", "-L"]:
                return (0, "GPU 0: NVIDIA GeForce RTX 3090\nGPU 1: NVIDIA GeForce RTX 3060")
            return (0, "")

        with (
            patch(
                "tinyagentos.installers.lxc_installer.containers.container_exists",
                new_callable=AsyncMock,
                return_value=False,
            ),
            patch(
                "tinyagentos.installers.lxc_installer.containers._run",
                side_effect=fake_run,
            ),
            patch(
                "tinyagentos.installers.lxc_installer.containers.create_container",
                side_effect=fake_create_container,
            ),
            patch(
                "tinyagentos.installers.lxc_installer.containers.exec_in_container",
                new_callable=AsyncMock,
                return_value=(0, "10.0.0.2"),
            ),
            patch(
                "tinyagentos.installers.lxc_installer.containers.add_proxy_device",
                new_callable=AsyncMock,
                return_value={"success": True},
            ),
            patch(
                "tinyagentos.installers.lxc_installer.allocate_host_port",
                return_value=13000,
            ),
        ):
            result = await installer.install(
                "strata",
                gpu_install_config,
                admin_password="secret",
            )

        assert result["success"] is True

        # Check that create_container was called with the correct memory_limit
        assert captured_create_args.get("memory_limit") == "4GiB", \
            f"Expected 4GiB memory limit, got: {captured_create_args.get('memory_limit')}"

    @pytest.mark.asyncio
    async def test_swap_off_maps_to_limits_memory_swap(self, installer, gpu_install_config):
        """swap: false must map to limits.memory.swap=false in incus config."""
        captured_config_sets = []

        async def fake_run(cmd, timeout=120):
            # Mock nvidia-ctk and nvidia-smi checks to succeed
            if cmd[:2] == ["nvidia-ctk", "--version"]:
                return (0, "nvidia-ctk version 1.0.0")
            if cmd[:2] == ["nvidia-smi", "-L"]:
                return (0, "GPU 0: NVIDIA GeForce RTX 3090\nGPU 1: NVIDIA GeForce RTX 3060")
            if "config" in cmd and "set" in cmd:
                captured_config_sets.append(" ".join(cmd))
            return (0, "")

        with (
            patch(
                "tinyagentos.installers.lxc_installer.containers.container_exists",
                new_callable=AsyncMock,
                return_value=False,
            ),
            patch(
                "tinyagentos.installers.lxc_installer.containers._run",
                side_effect=fake_run,
            ),
            patch(
                "tinyagentos.installers.lxc_installer.containers.create_container",
                new_callable=AsyncMock,
                return_value={"success": True},
            ),
            patch(
                "tinyagentos.installers.lxc_installer.containers.exec_in_container",
                new_callable=AsyncMock,
                return_value=(0, "10.0.0.2"),
            ),
            patch(
                "tinyagentos.installers.lxc_installer.containers.add_proxy_device",
                new_callable=AsyncMock,
                return_value={"success": True},
            ),
            patch(
                "tinyagentos.installers.lxc_installer.allocate_host_port",
                return_value=13000,
            ),
        ):
            result = await installer.install(
                "strata",
                gpu_install_config,
                admin_password="secret",
            )

        assert result["success"] is True

        swap_sets = [s for s in captured_config_sets if "limits.memory.swap" in s]
        assert len(swap_sets) == 1, f"Expected limits.memory.swap to be set, got: {captured_config_sets}"
        assert "false" in swap_sets[0].lower(), f"Expected swap=false, got: {swap_sets[0]}"

    @pytest.mark.asyncio
    async def test_start_hook_waits_for_declared_mounts(self, installer, gpu_install_config):
        """Start hook must wait for declared host mounts to exist before starting."""
        captured_exec_commands = []

        async def fake_exec(container_name, cmd, timeout=300):
            captured_exec_commands.append(" ".join(cmd))
            if "hostname" in cmd or "-I" in cmd:
                return (0, "10.0.0.2")
            return (0, "")

        async def fake_run(cmd, timeout=120):
            # Mock nvidia-ctk and nvidia-smi checks to succeed
            if cmd[:2] == ["nvidia-ctk", "--version"]:
                return (0, "nvidia-ctk version 1.0.0")
            if cmd[:2] == ["nvidia-smi", "-L"]:
                return (0, "GPU 0: NVIDIA GeForce RTX 3090\nGPU 1: NVIDIA GeForce RTX 3060")
            return (0, "")

        with (
            patch(
                "tinyagentos.installers.lxc_installer.containers.container_exists",
                new_callable=AsyncMock,
                return_value=False,
            ),
            patch(
                "tinyagentos.installers.lxc_installer.containers._run",
                side_effect=fake_run,
            ),
            patch(
                "tinyagentos.installers.lxc_installer.containers.create_container",
                new_callable=AsyncMock,
                return_value={"success": True},
            ),
            patch(
                "tinyagentos.installers.lxc_installer.containers.exec_in_container",
                side_effect=fake_exec,
            ),
            patch(
                "tinyagentos.installers.lxc_installer.containers.add_proxy_device",
                new_callable=AsyncMock,
                return_value={"success": True},
            ),
            patch(
                "tinyagentos.installers.lxc_installer.allocate_host_port",
                return_value=13000,
            ),
        ):
            result = await installer.install(
                "strata",
                gpu_install_config,
                admin_password="secret",
            )

        assert result["success"] is True

        # Check that a start hook script was created that waits for mounts
        wait_commands = [c for c in captured_exec_commands if "wait_for_mounts" in c or "mnt/models" in c]
        assert len(wait_commands) > 0, f"Expected wait-for-mounts command, got: {captured_exec_commands}"

    @pytest.mark.asyncio
    async def test_cuda_device_order_follows_declared_card_order(self, installer, gpu_install_config):
        """In-container CUDA device order must follow the declared PCI address order."""
        captured_create_args = {}

        async def fake_create_container(name, image, memory_limit, cpu_limit, **kwargs):
            captured_create_args["name"] = name
            captured_create_args["devices"] = kwargs.get("devices", [])
            return {"success": True, "name": name}

        async def fake_run(cmd, timeout=120):
            # Mock nvidia-ctk and nvidia-smi checks to succeed
            if cmd[:2] == ["nvidia-ctk", "--version"]:
                return (0, "nvidia-ctk version 1.0.0")
            if cmd[:2] == ["nvidia-smi", "-L"]:
                return (0, "GPU 0: NVIDIA GeForce RTX 3090\nGPU 1: NVIDIA GeForce RTX 3060")
            return (0, "")

        with (
            patch(
                "tinyagentos.installers.lxc_installer.containers.container_exists",
                new_callable=AsyncMock,
                return_value=False,
            ),
            patch(
                "tinyagentos.installers.lxc_installer.containers._run",
                side_effect=fake_run,
            ),
            patch(
                "tinyagentos.installers.lxc_installer.containers.create_container",
                side_effect=fake_create_container,
            ),
            patch(
                "tinyagentos.installers.lxc_installer.containers.exec_in_container",
                new_callable=AsyncMock,
                return_value=(0, "10.0.0.2"),
            ),
            patch(
                "tinyagentos.installers.lxc_installer.containers.add_proxy_device",
                new_callable=AsyncMock,
                return_value={"success": True},
            ),
            patch(
                "tinyagentos.installers.lxc_installer.allocate_host_port",
                return_value=13000,
            ),
        ):
            result = await installer.install(
                "strata",
                gpu_install_config,
                admin_password="secret",
            )

        assert result["success"] is True

        devices = captured_create_args.get("devices", [])
        gpu_devices = [d for d in devices if d.get("type") == "gpu"]

        # The order of GPU devices in the container must match the declared order
        # This is achieved by the order they are added to the container config
        assert len(gpu_devices) == 2
        assert gpu_devices[0]["pci"] == "0000:01:00.0"
        assert gpu_devices[1]["pci"] == "0000:02:00.0"


class TestContainerInstallerNonGPU:
    """Regression tests: non-GPU manifest must be unchanged."""

    @pytest.fixture
    def installer(self):
        from tinyagentos.installers.lxc_installer import LXCInstaller
        return LXCInstaller()

    @pytest.fixture
    def non_gpu_install_config(self):
        """Install config WITHOUT GPU settings."""
        return {
            "method": "lxc",
            "image": "images:debian/bookworm",
            "memory_limit": "512MiB",
            "cpu_limit": 1,
        }

    @pytest.mark.asyncio
    async def test_non_gpu_manifest_unchanged(self, installer, non_gpu_install_config):
        """A manifest without GPU config must install without GPU devices."""
        captured_create_args = {}

        async def fake_create_container(name, image, memory_limit, cpu_limit, **kwargs):
            captured_create_args["name"] = name
            captured_create_args["devices"] = kwargs.get("devices", [])
            return {"success": True, "name": name}

        async def fake_run(cmd, timeout=120):
            # Mock incus config set calls
            if "config" in cmd and "set" in cmd:
                return (0, "")
            return (0, "")

        with (
            patch(
                "tinyagentos.installers.lxc_installer.containers.container_exists",
                new_callable=AsyncMock,
                return_value=False,
            ),
            patch(
                "tinyagentos.installers.lxc_installer.containers._run",
                side_effect=fake_run,
            ),
            patch(
                "tinyagentos.installers.lxc_installer.containers.create_container",
                side_effect=fake_create_container,
            ),
            patch(
                "tinyagentos.installers.lxc_installer.containers.exec_in_container",
                new_callable=AsyncMock,
                return_value=(0, "10.0.0.2"),
            ),
            patch(
                "tinyagentos.installers.lxc_installer.containers.add_proxy_device",
                new_callable=AsyncMock,
                return_value={"success": True},
            ),
            patch(
                "tinyagentos.installers.lxc_installer.allocate_host_port",
                return_value=13000,
            ),
        ):
            result = await installer.install(
                "generic-app",
                non_gpu_install_config,
                admin_password="secret",
            )

        assert result["success"] is True

        # No GPU devices should be added
        devices = captured_create_args.get("devices", [])
        gpu_devices = [d for d in devices if d.get("type") == "gpu"]
        assert len(gpu_devices) == 0, f"Expected no GPU devices for non-GPU manifest, got: {gpu_devices}"