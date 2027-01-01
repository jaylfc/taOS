"""Tests for the readonly / idmap bind-mount handling in create_container.

Extracted from tests/test_containers.py (the readonly-mount block) so the
mount tests live with the feature they cover. Behaviour is unchanged: these
drive the real create_container with tinyagentos.containers._run patched.
"""
import pytest
from unittest.mock import patch
from tinyagentos.containers import create_container


class TestReadonlyMounts:
    """Tests for readonly bind mounts with per-install host paths."""

    @pytest.mark.asyncio
    async def test_readonly_mount_yields_incus_disk_with_readonly_true(self):
        """A readonly mount yields an Incus disk device with readonly true
        at the declared container path from the per-install host path."""
        calls = []

        async def mock_run(cmd, timeout=120):
            calls.append(cmd)
            return (0, "")

        with patch("tinyagentos.containers._run", side_effect=mock_run):
            result = await create_container(
                "taos-agent-test",
                mounts=[("/host/models", "/run/media/jay/models/llm", True)],
            )

        assert result["success"] is True
        device_calls = [c for c in calls if "disk" in c and "taos-mount-0" in c]
        assert len(device_calls) == 1
        device_call = device_calls[0]
        assert "readonly=true" in device_call

    @pytest.mark.asyncio
    async def test_missing_per_install_host_path_refuses_install(self):
        """A missing per-install host path refuses install."""
        calls = []

        async def mock_run(cmd, timeout=120):
            calls.append(cmd)
            return (0, "")

        with patch("tinyagentos.containers._run", side_effect=mock_run):
            result = await create_container(
                "taos-agent-test",
                mounts=[("","/run/media/jay/models/llm", True)],  # missing host path
            )

        assert result["success"] is False
        assert "host path" in result.get("error", "").lower() or "missing" in result.get("error", "").lower()

    @pytest.mark.asyncio
    async def test_generated_device_carries_idmap_setting(self):
        """The generated incus device carries the idmap/shift setting."""
        calls = []

        async def mock_run(cmd, timeout=120):
            calls.append(cmd)
            return (0, "")

        with patch("tinyagentos.containers._run", side_effect=mock_run):
            result = await create_container(
                "taos-agent-test",
                mounts=[("/host/models", "/run/media/jay/models/llm", False)],
                host_uid=1000,
            )

        assert result["success"] is True
        # Check that raw.idmap is set when host_uid is provided
        idmap_calls = [c for c in calls if "raw.idmap" in c]
        assert len(idmap_calls) > 0, "expected raw.idmap to be set for host_uid"

    @pytest.mark.asyncio
    async def test_dict_mount_format(self):
        """Dict mount format is parsed correctly with source/path/readonly."""
        calls = []

        async def mock_run(cmd, timeout=120):
            calls.append(cmd)
            return (0, "")

        with patch("tinyagentos.containers._run", side_effect=mock_run):
            result = await create_container(
                "taos-agent-test",
                mounts=[
                    {"source": "/host/models", "path": "/run/media/jay/models/llm", "readonly": True},
                ],
            )

        assert result["success"] is True
        device_calls = [c for c in calls if "disk" in c and "taos-mount-0" in c]
        assert len(device_calls) == 1
        device_call = device_calls[0]
        assert "readonly=true" in device_call
        assert "source=/host/models" in device_call
        assert "path=/run/media/jay/models/llm" in device_call

    @pytest.mark.asyncio
    async def test_dict_mount_format_readwrite(self):
        """Dict mount format with read-write (no readonly) works correctly."""
        calls = []

        async def mock_run(cmd, timeout=120):
            calls.append(cmd)
            return (0, "")

        with patch("tinyagentos.containers._run", side_effect=mock_run):
            result = await create_container(
                "taos-agent-test",
                mounts=[
                    {"source": "/host/models", "path": "/run/media/jay/models/llm"},
                ],
            )

        assert result["success"] is True
        device_calls = [c for c in calls if "disk" in c and "taos-mount-0" in c]
        assert len(device_calls) == 1
        device_call = device_calls[0]
        assert "readonly=true" not in device_call
        assert "source=/host/models" in device_call
        assert "path=/run/media/jay/models/llm" in device_call
