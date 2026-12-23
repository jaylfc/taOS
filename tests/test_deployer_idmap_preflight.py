"""Tests for the deployer's idmap subid preflight (tsk-amwu6a).

Extracted from tests/test_deployer.py so the preflight tests live with the
feature they cover. The conftest autouse fixture stubs
``_idmap_subid_range_ok`` to allowed so deploy tests exercise the deploy path;
these tests call the REAL function directly (the stub is a monkeypatch on the
module attribute, so importing the name and calling it here bypasses the stub).
They cover the parsing contract the fail-fast guard depends on: an exact
``root:<uid>:1`` line, a covering ``root:<start>:<count>`` range, malformed /
non-root / short lines ignored, and a missing file meaning "not ok".
"""
from pathlib import Path

import pytest
from unittest.mock import AsyncMock, patch

from tinyagentos.deployer import (
    deploy_agent,
    DeployRequest,
    _idmap_subid_range_ok,
)


def _req(**overrides) -> DeployRequest:
    defaults = dict(
        name="test",
        framework="smolagents",
        model=None,
        data_dir=Path("/tmp/taos-test-data"),
    )
    defaults.update(overrides)
    defaults["extra_config"] = {"agent_controller_port": 6972, **(defaults.get("extra_config") or {})}
    return DeployRequest(**defaults)


class TestIdmapSubidPreflight:
    """Unit tests for the deployer's idmap subid preflight (tsk-amwu6a).

    The conftest autouse fixture stubs ``_idmap_subid_range_ok`` to allowed so
    deploy tests exercise the deploy path; these tests call the REAL function
    directly (the stub is a monkeypatch on the module attribute, so importing
    the name and calling it here bypasses the stub). They cover the parsing
    contract the fail-fast guard depends on: an exact ``root:<uid>:1`` line, a
    covering ``root:<start>:<count>`` range, malformed / non-root / short lines
    ignored, and a missing file meaning "not ok".
    """

    @staticmethod
    def _write(tmp_path, name, content):
        p = tmp_path / name
        p.write_text(content, encoding="ascii")
        return str(p)

    def test_exact_single_id_line_covers(self, tmp_path):
        subuid = self._write(tmp_path, "subuid", "root:1000:1\n")
        subgid = self._write(tmp_path, "subgid", "root:1000:1\n")
        assert _idmap_subid_range_ok(1000, subuid_path=subuid, subgid_path=subgid) is True

    def test_covering_range_covers_uid_inside(self, tmp_path):
        subuid = self._write(tmp_path, "subuid", "root:100000:65536\n")
        subgid = self._write(tmp_path, "subgid", "root:100000:65536\n")
        assert _idmap_subid_range_ok(100000, subuid_path=subuid, subgid_path=subgid) is True
        assert _idmap_subid_range_ok(165535, subuid_path=subuid, subgid_path=subgid) is True

    def test_covering_range_does_not_cover_uid_outside(self, tmp_path):
        subuid = self._write(tmp_path, "subuid", "root:100000:65536\n")
        subgid = self._write(tmp_path, "subgid", "root:100000:65536\n")
        # 165536 is start+count, one past the end of the range.
        assert _idmap_subid_range_ok(165536, subuid_path=subuid, subgid_path=subgid) is False
        assert _idmap_subid_range_ok(99999, subuid_path=subuid, subgid_path=subgid) is False

    def test_missing_file_is_not_ok(self, tmp_path):
        subuid = self._write(tmp_path, "subuid", "root:1000:1\n")
        missing = str(tmp_path / "does-not-exist")
        assert _idmap_subid_range_ok(1000, subuid_path=subuid, subgid_path=missing) is False
        assert _idmap_subid_range_ok(1000, subuid_path=missing, subgid_path=subuid) is False

    def test_malformed_lines_are_ignored(self, tmp_path):
        # Only the well-formed root: line counts; junk and wrong-user lines do not.
        subuid = self._write(
            tmp_path, "subuid",
            "notroot:1000:1\nroot:abc:def\nroot:1000\nroot:1000:0\n",
        )
        subgid = self._write(tmp_path, "subgid", "root:1000:1\n")
        assert _idmap_subid_range_ok(1000, subuid_path=subuid, subgid_path=subgid) is False

    def test_count_below_one_is_not_ok(self, tmp_path):
        # root:1000:0 grants no ids, so it must not count as covering.
        subuid = self._write(tmp_path, "subuid", "root:1000:0\n")
        subgid = self._write(tmp_path, "subgid", "root:1000:0\n")
        assert _idmap_subid_range_ok(1000, subuid_path=subuid, subgid_path=subgid) is False

    def test_one_file_ok_other_not_is_not_ok(self, tmp_path):
        # Both files must grant the range; a covering subuid alone is not enough.
        subuid = self._write(tmp_path, "subuid", "root:100000:65536\n")
        subgid = self._write(tmp_path, "subgid", "other:1000:1\n")
        assert _idmap_subid_range_ok(1000, subuid_path=subuid, subgid_path=subgid) is False

    @pytest.mark.no_idmap_preflight_stub
    @pytest.mark.asyncio
    async def test_deploy_blocked_when_range_missing(self, tmp_path, monkeypatch):
        """The real preflight blocks a non-root local deploy with no covering range.

        Opts out of the conftest stub so the REAL ``_idmap_subid_range_ok`` runs.
        Points it at empty subuid/subgid files (no covering line) and asserts the
        deploy is refused with the clear one-line fix, and that no container is
        created.
        """
        monkeypatch.setattr("tinyagentos.deployer.os.getuid", lambda: 1000)
        subuid = self._write(tmp_path, "subuid", "")
        subgid = self._write(tmp_path, "subgid", "")
        monkeypatch.setattr(
            "tinyagentos.deployer._idmap_subid_range_ok",
            lambda uid: _idmap_subid_range_ok(uid, subuid_path=subuid, subgid_path=subgid),
        )
        req = _req(data_dir=tmp_path)
        with patch("tinyagentos.deployer.create_container", new_callable=AsyncMock) as mock_create:
            result = await deploy_agent(req)
        assert result["success"] is False
        assert "root:1000:1" in result["error"], result["error"]
        assert "/etc/subuid" in result["error"], result["error"]
        mock_create.assert_not_called()
