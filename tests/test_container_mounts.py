"""Tests for the readonly / idmap bind-mount handling in create_container.

Extracted from tests/test_containers.py (the readonly-mount block) so the
mount tests live with the feature they cover. Behaviour is unchanged: these
drive the real create_container with tinyagentos.containers._run patched.
"""
import pytest
from unittest.mock import patch
from tinyagentos.containers import create_container
from tinyagentos.containers.bind_mounts import resolve_manifest_mounts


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
        assert "host_path" in result.get("error", "").lower() or "empty" in result.get("error", "").lower() or "mount spec" in result.get("error", "").lower()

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

    @pytest.mark.asyncio
    async def test_attach_fails_delete_once_error_returned(self):
        """When apply_mounts fails after launch, delete is issued once and error returned."""
        calls = []

        async def mock_run(cmd, timeout=120):
            calls.append(cmd)
            # Fail the mount device add commands (check via joined string to handle
            # element like 'taos-mount-0' vs 'taos-mount-')
            if "taos-mount" in " ".join(cmd) and "disk" in cmd:
                return (1, "failed to attach mount")
            # Success for all other commands (launch, idmap, etc.)
            return (0, "")

        with patch("tinyagentos.containers._run", side_effect=mock_run):
            result = await create_container(
                "taos-agent-test",
                mounts=[("/host/models", "/run/media/jay/models/llm", False)],
                host_uid=1000,
            )

        assert result["success"] is False
        delete_calls = [c for c in calls if c[:2] == ["incus", "delete"]]
        assert len(delete_calls) == 1, f"expected exactly 1 delete call, got {len(delete_calls)}: {delete_calls}"
        # Delete succeeded, so "failed to delete" suffix is not added;
        # the error contains the attach failure message
        assert "failed to attach" in result.get("error", "")

    @pytest.mark.asyncio
    async def test_bad_spec_no_launch(self):
        """Invalid mount spec refuses container creation without launching."""
        calls = []

        async def mock_run(cmd, timeout=120):
            calls.append(cmd)
            if "incus launch" in cmd:
                return (1, "launch failed")
            return (0, "")

        with patch("tinyagentos.containers._run", side_effect=mock_run):
            result = await create_container(
                "taos-agent-test",
                mounts=[("/host/../path", "/run/media/jay/models/llm", True)],
            )

        assert result["success"] is False
        # Mount validation should have caught the ".." before launch
        launch_calls = [c for c in calls if c[:2] == ["incus", "launch"]]
        assert launch_calls == [], f"expected no launch calls, got {launch_calls}"

    @pytest.mark.asyncio
    async def test_pair_mount_with_host_uid_no_shift(self):
        """A plain pair mount with host_uid must not add shift=true (raw.idmap handles it)."""
        calls = []

        async def mock_run(cmd, timeout=120):
            calls.append(cmd)
            return (0, "")

        with patch("tinyagentos.containers._run", side_effect=mock_run):
            result = await create_container(
                "taos-agent-test",
                mounts=[("/host/models", "/run/media/jay/models/llm")],
                host_uid=1000,
            )

        assert result["success"] is True
        # raw.idmap must be set
        idmap_calls = [c for c in calls if "raw.idmap" in c]
        assert len(idmap_calls) > 0, "expected raw.idmap to be set for host_uid"
        # shift must NOT appear in device commands
        device_calls = [c for c in calls if "disk" in c and "taos-mount-0" in c]
        assert len(device_calls) == 1
        device_call = device_calls[0]
        assert "shift=true" not in device_call, f"shift=true should not be in device call: {device_call}"

    @pytest.mark.asyncio
    async def test_refused_paths_all_backends(self):
        """normalise_mount refuses empty, not absolute, .., newline, NUL, colon, space, %."""
        from tinyagentos.containers.bind_mounts import normalise_mount

        # Empty host path
        with pytest.raises(ValueError, match="host_path path is empty"):
            normalise_mount(("", "/container/path"))
        # Empty container path
        with pytest.raises(ValueError, match="container_path path is empty"):
            normalise_mount(("/host/path", ""))
        # Not absolute path
        with pytest.raises(ValueError, match="path is not absolute"):
            normalise_mount(("relative/path", "/container/path"))
        # .. component in path
        with pytest.raises(ValueError, match="contains '..' component"):
            normalise_mount(("/host/../path", "/container/path"))
        # Newline in path
        with pytest.raises(ValueError, match="contains newline or carriage return"):
            normalise_mount(("/host/pat\nh/path", "/container/path"))
        # NUL in path
        with pytest.raises(ValueError, match="contains NUL"):
            normalise_mount(("/host/p\x00ath", "/container/path"))
        # Colon in path
        with pytest.raises(ValueError, match="contains colon"):
            normalise_mount(("/host:p ath", "/container/path"))
        # Space in path
        with pytest.raises(ValueError, match="contains space"):
            normalise_mount(("/host/pat h/path", "/container/path"))
        # Percent in path
        with pytest.raises(ValueError, match="contains %"):
            normalise_mount(("/host/pat%th/path", "/container/path"))

    @pytest.mark.asyncio
    async def test_remote_target_with_mounts_errors_no_launch(self):
        """Remote create with mounts that fail validation errors before launch, no launch command."""
        calls = []

        async def mock_run(cmd, timeout=120):
            calls.append(cmd)
            # Invalid mount path with ".." should be caught by pre-launch validation
            if "incus launch" in cmd:
                return (1, "remote launch failed")
            if "incus list" in cmd:
                return (0, "[]")
            return (0, "")

        with patch("tinyagentos.containers._run", side_effect=mock_run):
            result = await create_container(
                "taos-agent-test",
                remote="some-remote",
                mounts=[("/host/../path", "/container/path", True)],
            )

        assert result["success"] is False
        launch_calls = [c for c in calls if c[:2] == ["incus", "launch"]]
        assert launch_calls == [], f"expected no launch calls for remote with bad mounts, got {launch_calls}"


def _mount(name: str, path: str, readonly: bool = False) -> dict:
    return {"name": name, "path": path, "readonly": readonly}


class TestResolveManifestMountsMissingName:
    def test_missing_name_returns_error(self):
        result = resolve_manifest_mounts([_mount("", "/data")], {"foo": "/host/foo"})
        assert isinstance(result, str)
        assert "missing 'name'" in result

    def test_name_key_absent_returns_error(self):
        result = resolve_manifest_mounts([{"path": "/data"}], {"foo": "/host/foo"})
        assert isinstance(result, str)
        assert "missing 'name'" in result


class TestResolveManifestMountsMissingPath:
    def test_missing_path_returns_error(self):
        result = resolve_manifest_mounts([_mount("foo", "")], {"foo": "/host/foo"})
        assert isinstance(result, str)
        assert "missing 'path'" in result

    def test_path_key_absent_returns_error(self):
        result = resolve_manifest_mounts([{"name": "foo"}], {"foo": "/host/foo"})
        assert isinstance(result, str)
        assert "missing 'path'" in result


class TestResolveManifestMountsNoHostPath:
    def test_no_host_mounts_mapping_returns_error(self):
        result = resolve_manifest_mounts([_mount("foo", "/data")], None)
        assert isinstance(result, str)
        assert "no host path" in result

    def test_mount_name_not_in_host_mounts_returns_error(self):
        result = resolve_manifest_mounts([_mount("foo", "/data")], {"bar": "/host/bar"})
        assert isinstance(result, str)
        assert "no host path" in result


class TestResolveManifestMountsEmptyHostPath:
    def test_empty_host_path_returns_error(self):
        result = resolve_manifest_mounts([_mount("foo", "/data")], {"foo": ""})
        assert isinstance(result, str)
        assert "empty host path" in result


class TestResolveManifestMountsReadonlyAndWritable:
    def test_readonly_mount(self):
        result = resolve_manifest_mounts([_mount("foo", "/data", readonly=True)], {"foo": "/host/foo"})
        assert result == [("/host/foo", "/data", True)]

    def test_writable_mount(self):
        result = resolve_manifest_mounts([_mount("foo", "/data")], {"foo": "/host/foo"})
        assert result == [("/host/foo", "/data", False)]

    def test_mixed_mounts(self):
        result = resolve_manifest_mounts(
            [_mount("ro", "/ro", readonly=True), _mount("rw", "/rw")],
            {"ro": "/host/ro", "rw": "/host/rw"},
        )
        assert result == [("/host/ro", "/ro", True), ("/host/rw", "/rw", False)]
