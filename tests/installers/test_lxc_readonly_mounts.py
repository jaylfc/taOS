"""RED tests for readonly bind mounts with per-install host paths.

Task tsk-4b3fyp: Container apps declare mounts in the manifest by NAME and
container path, and the HOST path is a per-install setting. Mounts support
readonly=true and read-write, map to Incus disk devices (readonly: "true"),
and honour uid mapping so a non-root service in the container can read host
files owned by the installing user (raw.idmap or shift). Model files are
never copied.
"""
from __future__ import annotations

import pytest
from unittest.mock import AsyncMock, patch


def _install_config():
    return {
        "method": "lxc",
        "image": "images:ubuntu/jammy",
        "memory_limit": "4GiB",
        "cpu_limit": 4,
        "service_name": "strata",
        "ports": [8080],
        "ui_port": 8080,
        "mounts": [
            {
                "name": "models",
                "path": "/run/media/jay/models/llm",
                "readonly": True,
            }
        ],
    }


def _host_mounts():
    return {"models": "/host/models/llm"}


class FakeIncus:
    """Minimal fake incus that records commands and returns success."""

    def __init__(self):
        self.calls: list[list[str]] = []

    async def run(self, cmd, timeout=120):
        self.calls.append(list(cmd))
        # container_exists / incus info checks
        if cmd[:2] == ["incus", "info"]:
            return (1, "not found")
        # hostname -I for network readiness
        if cmd[:3] == ["incus", "exec"] and "hostname" in cmd:
            return (0, "10.0.0.5\n")
        # nvidia checks not needed here
        return (0, "")

    def device_add_calls(self):
        return [c for c in self.calls if len(c) > 4 and c[1:4] == ["config", "device", "add"]]


@pytest.fixture
def installer():
    from tinyagentos.installers.lxc_installer import LXCInstaller
    return LXCInstaller()


class TestReadonlyBindMounts:
    @pytest.mark.asyncio
    async def test_readonly_mount_yields_incus_disk_device(self, installer):
        """A readonly mount yields an Incus disk device with readonly true
        at the declared container path from the per-install host path."""
        fake = FakeIncus()

        async def fake_create_container(name, image, memory_limit, cpu_limit, **kwargs):
            return {"success": True, "name": name}

        with (
            patch("tinyagentos.installers.lxc_installer.containers.container_exists",
                  new_callable=AsyncMock, return_value=False),
            patch("tinyagentos.installers.lxc_installer.containers._run", side_effect=fake.run),
            patch("tinyagentos.installers.lxc_installer.containers.create_container",
                  side_effect=fake_create_container),
            patch("tinyagentos.installers.lxc_installer.containers.exec_in_container",
                  new_callable=AsyncMock, return_value=(0, "10.0.0.5")),
            patch("tinyagentos.installers.lxc_installer.containers.add_proxy_device",
                  new_callable=AsyncMock, return_value={"success": True}),
            patch("tinyagentos.installers.lxc_installer.allocate_host_port", return_value=13001),
        ):
            result = await installer.install(
                "strata",
                _install_config(),
                admin_password="secret",
                host_mounts=_host_mounts(),
            )

        assert result["success"] is True

        disk_devices = [c for c in fake.device_add_calls() if "disk" in c]
        mount_devices = [c for c in disk_devices if any("path=/run/media/jay/models/llm" in part for part in c)]
        assert mount_devices, f"no disk device for declared container path, calls: {fake.device_add_calls()}"
        dev = mount_devices[0]
        assert any(part == "source=/host/models/llm" for part in dev)
        assert any(part == "path=/run/media/jay/models/llm" for part in dev)
        assert any(part == "readonly=true" for part in dev)

    @pytest.mark.asyncio
    async def test_missing_per_install_host_path_refuses_install(self, installer):
        """A missing per-install host path refuses install."""
        fake = FakeIncus()

        async def fake_create_container(name, image, memory_limit, cpu_limit, **kwargs):
            return {"success": True, "name": name}

        with (
            patch("tinyagentos.installers.lxc_installer.containers.container_exists",
                  new_callable=AsyncMock, return_value=False),
            patch("tinyagentos.installers.lxc_installer.containers._run", side_effect=fake.run),
            patch("tinyagentos.installers.lxc_installer.containers.create_container",
                  side_effect=fake_create_container),
            patch("tinyagentos.installers.lxc_installer.containers.exec_in_container",
                  new_callable=AsyncMock, return_value=(0, "10.0.0.5")),
            patch("tinyagentos.installers.lxc_installer.containers.add_proxy_device",
                  new_callable=AsyncMock, return_value={"success": True}),
            patch("tinyagentos.installers.lxc_installer.allocate_host_port", return_value=13001),
        ):
            result = await installer.install(
                "strata",
                _install_config(),
                admin_password="secret",
                host_mounts={},  # missing required host path
            )

        assert result["success"] is False
        err = str(result.get("error", "")).lower()
        assert "models" in err
        assert "host" in err or "mount" in err or "path" in err

    @pytest.mark.asyncio
    async def test_generated_device_carries_idmap_or_shift(self, installer):
        """The generated device carries the idmap/shift setting."""
        fake = FakeIncus()

        async def fake_create_container(name, image, memory_limit, cpu_limit, **kwargs):
            return {"success": True, "name": name}

        with (
            patch("tinyagentos.installers.lxc_installer.containers.container_exists",
                  new_callable=AsyncMock, return_value=False),
            patch("tinyagentos.installers.lxc_installer.containers._run", side_effect=fake.run),
            patch("tinyagentos.installers.lxc_installer.containers.create_container",
                  side_effect=fake_create_container),
            patch("tinyagentos.installers.lxc_installer.containers.exec_in_container",
                  new_callable=AsyncMock, return_value=(0, "10.0.0.5")),
            patch("tinyagentos.installers.lxc_installer.containers.add_proxy_device",
                  new_callable=AsyncMock, return_value={"success": True}),
            patch("tinyagentos.installers.lxc_installer.allocate_host_port", return_value=13001),
        ):
            result = await installer.install(
                "strata",
                _install_config(),
                admin_password="secret",
                host_mounts=_host_mounts(),
                host_uid=1000,
            )

        assert result["success"] is True
        disk_devices = [c for c in fake.device_add_calls() if "disk" in c]
        mount_devices = [c for c in disk_devices if any("path=/run/media/jay/models/llm" in part for part in c)]
        assert mount_devices, f"no disk device for declared container path, calls: {fake.device_add_calls()}"
        dev = mount_devices[0]
        has_shift = any(part == "shift=true" or part.startswith("shift=") for part in dev)
        has_raw_idmap = any("raw.idmap" in part for part in dev)
        has_uid_gid = any(part.startswith("uid=") for part in dev) or any(part.startswith("gid=") for part in dev)
        assert has_shift or has_raw_idmap or has_uid_gid, (
            f"device missing idmap/shift setting: {dev}"
        )

    @pytest.mark.asyncio
    @pytest.mark.integration
    @pytest.mark.skipif(True, reason="requires real Incus; skipped in CI")
    async def test_writes_to_readonly_mount_fail_inside(self):
        """Writes to a readonly mount fail inside (integration test)."""
        # This test is intentionally skipped in CI. It documents the required
        # behavior: a readonly disk device must reject writes from inside the
        # container.
        pass
