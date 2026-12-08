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
        """Install config with GPU declaration (manifest declares need only)."""
        return {
            "method": "lxc",
            "image": "images:ubuntu/jammy",
            "memory_limit": "4GiB",
            "cpu_limit": 4,
            "gpu": {"kind": "cuda", "count": 2},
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

        # Mock PCI validation to succeed for test addresses
        from pathlib import Path
        original_read_text = Path.read_text

        def mock_read_text(self, *args, **kwargs):
            if "0000:01:00.0" in str(self) and "class" in str(self):
                return "0x030000"
            if "0000:02:00.0" in str(self) and "class" in str(self):
                return "0x030200"
            return original_read_text(self, *args, **kwargs)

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
            patch.object(Path, "read_text", mock_read_text),
        ):
            result = await installer.install(
                "strata",
                gpu_install_config,
                admin_password="secret",
                gpu_pci_addresses=["0000:01:00.0", "0000:02:00.0"],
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

        # Mock PCI validation to succeed for test addresses
        from pathlib import Path
        original_read_text = Path.read_text

        def mock_read_text(self, *args, **kwargs):
            if "0000:01:00.0" in str(self) and "class" in str(self):
                return "0x030000"
            if "0000:02:00.0" in str(self) and "class" in str(self):
                return "0x030200"
            return original_read_text(self, *args, **kwargs)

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
            patch.object(Path, "read_text", mock_read_text),
        ):
            result = await installer.install(
                "strata",
                gpu_install_config,
                admin_password="secret",
                gpu_pci_addresses=["0000:01:00.0", "0000:02:00.0"],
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

        # Mock PCI validation to succeed for test addresses
        from pathlib import Path
        original_read_text = Path.read_text

        def mock_read_text(self, *args, **kwargs):
            if "0000:01:00.0" in str(self) and "class" in str(self):
                return "0x030000"
            if "0000:02:00.0" in str(self) and "class" in str(self):
                return "0x030200"
            return original_read_text(self, *args, **kwargs)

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
            patch.object(Path, "read_text", mock_read_text),
        ):
            result = await installer.install(
                "strata",
                gpu_install_config,
                admin_password="secret",
                gpu_pci_addresses=["0000:01:00.0", "0000:02:00.0"],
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

        # Mock PCI validation to succeed for test addresses
        from pathlib import Path
        original_read_text = Path.read_text

        def mock_read_text(self, *args, **kwargs):
            if "0000:01:00.0" in str(self) and "class" in str(self):
                return "0x030000"
            if "0000:02:00.0" in str(self) and "class" in str(self):
                return "0x030200"
            return original_read_text(self, *args, **kwargs)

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
            patch.object(Path, "read_text", mock_read_text),
        ):
            result = await installer.install(
                "strata",
                gpu_install_config,
                admin_password="secret",
                gpu_pci_addresses=["0000:01:00.0", "0000:02:00.0"],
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

        # Mock PCI validation to succeed for test addresses
        from pathlib import Path
        original_read_text = Path.read_text

        def mock_read_text(self, *args, **kwargs):
            if "0000:01:00.0" in str(self) and "class" in str(self):
                return "0x030000"
            if "0000:02:00.0" in str(self) and "class" in str(self):
                return "0x030200"
            return original_read_text(self, *args, **kwargs)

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
            patch.object(Path, "read_text", mock_read_text),
        ):
            result = await installer.install(
                "strata",
                gpu_install_config,
                admin_password="secret",
                gpu_pci_addresses=["0000:01:00.0", "0000:02:00.0"],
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

        # Mock PCI validation to succeed for test addresses
        from pathlib import Path
        original_read_text = Path.read_text

        def mock_read_text(self, *args, **kwargs):
            if "0000:01:00.0" in str(self) and "class" in str(self):
                return "0x030000"
            if "0000:02:00.0" in str(self) and "class" in str(self):
                return "0x030200"
            return original_read_text(self, *args, **kwargs)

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
            patch.object(Path, "read_text", mock_read_text),
        ):
            result = await installer.install(
                "strata",
                gpu_install_config,
                admin_password="secret",
                gpu_pci_addresses=["0000:01:00.0", "0000:02:00.0"],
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

        # Mock PCI validation to succeed for test addresses
        from pathlib import Path
        original_read_text = Path.read_text

        def mock_read_text(self, *args, **kwargs):
            if "0000:01:00.0" in str(self) and "class" in str(self):
                return "0x030000"
            if "0000:02:00.0" in str(self) and "class" in str(self):
                return "0x030200"
            return original_read_text(self, *args, **kwargs)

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
            patch.object(Path, "read_text", mock_read_text),
        ):
            result = await installer.install(
                "strata",
                gpu_install_config,
                admin_password="secret",
                gpu_pci_addresses=["0000:01:00.0", "0000:02:00.0"],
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

        # Mock PCI validation to succeed for test addresses
        from pathlib import Path
        original_read_text = Path.read_text

        def mock_read_text(self, *args, **kwargs):
            if "0000:01:00.0" in str(self) and "class" in str(self):
                return "0x030000"
            if "0000:02:00.0" in str(self) and "class" in str(self):
                return "0x030200"
            return original_read_text(self, *args, **kwargs)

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
            patch.object(Path, "read_text", mock_read_text),
        ):
            result = await installer.install(
                "strata",
                gpu_install_config,
                admin_password="secret",
                gpu_pci_addresses=["0000:01:00.0", "0000:02:00.0"],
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


class TestGPUManifestValidation:
    """RED tests: manifest-level GPU validation (must fail on current dev)."""

    @pytest.fixture
    def installer(self):
        from tinyagentos.installers.lxc_installer import LXCInstaller
        return LXCInstaller()

    @pytest.mark.asyncio
    async def test_manifest_with_gpu_pci_addresses_is_refused(self, installer):
        """Manifest containing gpu_pci_addresses must be refused; only gpu:{kind,count} allowed."""
        install_config = {
            "method": "lxc",
            "image": "images:ubuntu/jammy",
            "memory_limit": "4GiB",
            "cpu_limit": 4,
            "gpu_pci_addresses": ["0000:01:00.0"],  # Legacy field - should be rejected
        }
        # Current implementation reads gpu_pci_addresses from install_config and proceeds.
        # New behavior: should refuse because manifests may only declare gpu:{kind:"cuda",count:N}.
        # This test expects the installer to reject such a manifest.
        # We simulate by calling install and expecting failure.
        with (
            patch(
                "tinyagentos.installers.lxc_installer.containers.container_exists",
                new_callable=AsyncMock,
                return_value=False,
            ),
            patch(
                "tinyagentos.installers.lxc_installer.containers._run",
                new_callable=AsyncMock,
                return_value=(0, ""),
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
                "test-app",
                install_config,
                admin_password="secret",
            )
        # RED: this assertion will fail on current dev because installer accepts gpu_pci_addresses
        assert result["success"] is False
        assert "gpu_pci_addresses" in result.get("error", "").lower() or \
               "manifest" in result.get("error", "").lower(), \
            f"Expected error about disallowed gpu_pci_addresses in manifest, got: {result}"

    @pytest.mark.asyncio
    async def test_manifest_with_gpu_kind_count_requires_pci_addresses(self, installer):
        """Manifest declaring gpu:{kind:'cuda',count:1} must require PCI addresses at install time."""
        install_config = {
            "method": "lxc",
            "image": "images:ubuntu/jammy",
            "memory_limit": "4GiB",
            "cpu_limit": 4,
            "gpu": {"kind": "cuda", "count": 1},
        }
        # With gpu declared but no gpu_pci_addresses provided, install should fail.
        with (
            patch(
                "tinyagentos.installers.lxc_installer.containers.container_exists",
                new_callable=AsyncMock,
                return_value=False,
            ),
            patch(
                "tinyagentos.installers.lxc_installer.containers._run",
                new_callable=AsyncMock,
                return_value=(0, ""),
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
                "test-app",
                install_config,
                admin_password="secret",
                gpu_pci_addresses=[],  # No GPUs granted at install time
            )
        # Should fail because manifest declares count:1 but 0 addresses granted
        assert result["success"] is False
        assert "count mismatch" in result.get("error", "").lower() or "requires" in result.get("error", "").lower(), \
            f"Expected error about missing GPU addresses, got: {result}"

    @pytest.mark.asyncio
    async def test_manifest_without_gpu_ignores_granted_addresses(self, installer):
        """Manifest without gpu declaration must ignore any granted PCI addresses."""
        install_config = {
            "method": "lxc",
            "image": "images:ubuntu/jammy",
            "memory_limit": "4GiB",
            "cpu_limit": 4,
        }
        # No gpu in manifest, but addresses granted - should be ignored, install succeeds without GPU.
        with (
            patch(
                "tinyagentos.installers.lxc_installer.containers.container_exists",
                new_callable=AsyncMock,
                return_value=False,
            ),
            patch(
                "tinyagentos.installers.lxc_installer.containers._run",
                new_callable=AsyncMock,
                return_value=(0, ""),
            ),
            patch(
                "tinyagentos.installers.lxc_installer.containers.create_container",
                new_callable=AsyncMock,
                return_value={"success": True},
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
                "test-app",
                install_config,
                admin_password="secret",
                gpu_pci_addresses=["0000:01:00.0"],  # Granted but not declared
            )
        # Should succeed without GPU devices
        assert result["success"] is True
        # Verify no GPU devices were created
        call_args = mock_create.call_args
        devices = call_args.kwargs.get("devices", []) if call_args else []
        gpu_devices = [d for d in devices if d.get("type") == "gpu"]
        assert len(gpu_devices) == 0, f"Expected no GPU devices when manifest has no gpu declaration, got: {gpu_devices}"


class TestGPUInstallTimeValidation:
    """RED tests: install-time GPU PCI address validation (must fail on current dev)."""

    @pytest.fixture
    def installer(self):
        from tinyagentos.installers.lxc_installer import LXCInstaller
        return LXCInstaller()

    @pytest.fixture
    def gpu_manifest_config(self):
        """Manifest config with gpu:{kind:'cuda',count:2} but NO gpu_pci_addresses."""
        return {
            "method": "lxc",
            "image": "images:ubuntu/jammy",
            "memory_limit": "4GiB",
            "cpu_limit": 4,
            "gpu": {"kind": "cuda", "count": 2},
            "memlock_limit": "unlimited",
            "swap": False,
            "wait_for_mounts": ["/mnt/models"],
        }

    def _mock_nvidia_checks(self):
        """Helper to mock nvidia-ctk and nvidia-smi as available."""
        async def fake_run(cmd, timeout=120):
            if cmd[:2] == ["nvidia-ctk", "--version"]:
                return (0, "nvidia-ctk version 1.0.0")
            if cmd[:2] == ["nvidia-smi", "-L"]:
                return (0, "GPU 0: NVIDIA GeForce RTX 3090\nGPU 1: NVIDIA GeForce RTX 3060")
            return (0, "")
        return fake_run

    def _mock_container_ops(self, captured_create_args=None):
        """Helper to mock container operations."""
        async def fake_create_container(name, image, memory_limit, cpu_limit, **kwargs):
            if captured_create_args is not None:
                captured_create_args["devices"] = kwargs.get("devices", [])
            return {"success": True, "name": name}
        return fake_create_container

    @pytest.mark.asyncio
    async def test_malformed_pci_address_is_refused(self, installer, gpu_manifest_config):
        """Malformed PCI address (not DDDD:BB:DD.F) must be refused at install time."""
        captured_create_args = {}
        fake_run = self._mock_nvidia_checks()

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
                side_effect=self._mock_container_ops(captured_create_args),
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
            # Malformed addresses
            for bad_addr in ["0000:01:00", "0000:01:00.0.0", "abc", "01:00.0", "0000:GG:00.0"]:
                result = await installer.install(
                    "test-app",
                    gpu_manifest_config,
                    admin_password="secret",
                    gpu_pci_addresses=[bad_addr],
                )
                # RED: current dev accepts any string as PCI address
                assert result["success"] is False, f"Expected failure for malformed address {bad_addr!r}, got success"
                assert "pci" in result.get("error", "").lower() or "address" in result.get("error", "").lower() or "format" in result.get("error", "").lower(), \
                    f"Expected error about malformed PCI address, got: {result}"

    @pytest.mark.asyncio
    async def test_undetected_pci_address_is_refused(self, installer, gpu_manifest_config):
        """PCI address not corresponding to a detected GPU (class != 0x03xxxx) must be refused."""
        captured_create_args = {}
        fake_run = self._mock_nvidia_checks()

        # Mock _is_valid_gpu_pci_address to return False for a specific address
        # We'll test the validation logic directly by mocking the sysfs read
        from pathlib import Path
        original_read_text = Path.read_text

        def mock_read_text(self, *args, **kwargs):
            # Simulate /sys/bus/pci/devices/0000:99:00.0/class returning non-GPU class
            if "0000:99:00.0" in str(self) and "class" in str(self):
                return "0x010000"  # Not a display controller (0x03xxxx)
            return original_read_text(self, *args, **kwargs)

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
                side_effect=self._mock_container_ops(captured_create_args),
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
            patch.object(Path, "read_text", mock_read_text),
        ):
            # Address 0000:99:00.0 is not a GPU (class 0x010000)
            result = await installer.install(
                "test-app",
                gpu_manifest_config,
                admin_password="secret",
                gpu_pci_addresses=["0000:99:00.0"],
            )
            # RED: current dev doesn't validate against sysfs class
            assert result["success"] is False
            assert "gpu" in result.get("error", "").lower() or "class" in result.get("error", "").lower() or "detected" in result.get("error", "").lower(), \
                f"Expected error about undetected GPU, got: {result}"

    @pytest.mark.asyncio
    async def test_valid_pci_address_is_accepted(self, installer, gpu_manifest_config):
        """Valid PCI address for a detected GPU must be accepted and create GPU device."""
        captured_create_args = {}
        fake_run = self._mock_nvidia_checks()

        # Mock _is_valid_gpu_pci_address to return True for a valid GPU address
        from pathlib import Path
        original_read_text = Path.read_text

        def mock_read_text(self, *args, **kwargs):
            # Simulate /sys/bus/pci/devices/0000:01:00.0/class returning GPU class
            if "0000:01:00.0" in str(self) and "class" in str(self):
                return "0x030000"  # Display controller (GPU)
            if "0000:02:00.0" in str(self) and "class" in str(self):
                return "0x030200"  # 3D controller (GPU)
            return original_read_text(self, *args, **kwargs)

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
                side_effect=self._mock_container_ops(captured_create_args),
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
            patch.object(Path, "read_text", mock_read_text),
        ):
            result = await installer.install(
                "test-app",
                gpu_manifest_config,
                admin_password="secret",
                gpu_pci_addresses=["0000:01:00.0", "0000:02:00.0"],
            )
            # RED: current dev doesn't accept gpu_pci_addresses kwarg, reads from install_config
            assert result["success"] is True

            devices = captured_create_args.get("devices", [])
            gpu_devices = [d for d in devices if d.get("type") == "gpu"]
            assert len(gpu_devices) == 2, f"Expected 2 GPU devices, got {len(gpu_devices)}"
            assert gpu_devices[0]["pci"] == "0000:01:00.0"
            assert gpu_devices[1]["pci"] == "0000:02:00.0"
            assert all(d["nvidia.runtime"] is True for d in gpu_devices)

    @pytest.mark.asyncio
    async def test_gpu_count_mismatch_is_refused(self, installer, gpu_manifest_config):
        """Number of granted PCI addresses must match manifest gpu.count."""
        captured_create_args = {}
        fake_run = self._mock_nvidia_checks()

        from pathlib import Path
        original_read_text = Path.read_text

        def mock_read_text(self, *args, **kwargs):
            if "0000:01:00.0" in str(self) and "class" in str(self):
                return "0x030000"
            if "0000:02:00.0" in str(self) and "class" in str(self):
                return "0x030200"
            if "0000:03:00.0" in str(self) and "class" in str(self):
                return "0x030000"
            return original_read_text(self, *args, **kwargs)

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
                side_effect=self._mock_container_ops(captured_create_args),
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
            patch.object(Path, "read_text", mock_read_text),
        ):
            # Manifest declares count:2 but 3 addresses granted
            result = await installer.install(
                "test-app",
                gpu_manifest_config,
                admin_password="secret",
                gpu_pci_addresses=["0000:01:00.0", "0000:02:00.0", "0000:03:00.0"],
            )
            # RED: current dev doesn't validate count
            assert result["success"] is False
            assert "count" in result.get("error", "").lower() or "mismatch" in result.get("error", "").lower(), \
                f"Expected error about GPU count mismatch, got: {result}"