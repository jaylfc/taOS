"""npm and remote Store installers. No network and no real npm."""

from __future__ import annotations

import base64
import hashlib
import json
from pathlib import Path
from unittest.mock import AsyncMock, patch

import pytest

from tinyagentos.installers.base import get_installer
from tinyagentos.installers.npm_installer import (
    NpmInstaller,
    registry_packument_url,
)
from tinyagentos.installers.remote_installer import RemoteInstaller

_TARBALL = b"pinned-tarball-bytes"
_INTEGRITY = "sha512-" + base64.b64encode(hashlib.sha512(_TARBALL).digest()).decode("ascii")
_PACKAGE = "@cloudflare/mcp-server-cloudflare"


def _packument(version="1.2.3", integrity=_INTEGRITY, tarball=None):
    if tarball is None:
        tarball = "https://registry.npmjs.org/@cloudflare/mcp-server-cloudflare/-/mcp-server-cloudflare-1.2.3.tgz"
    return {
        "dist-tags": {"latest": version},
        "versions": {
            version: {"dist": {"tarball": tarball, "integrity": integrity}},
        },
    }


def _installer(tmp_path: Path) -> NpmInstaller:
    return NpmInstaller(apps_dir=tmp_path / "apps")


@pytest.mark.asyncio
async def test_get_installer_returns_npm_and_remote(tmp_path):
    npm = get_installer("npm", apps_dir=tmp_path)
    remote = get_installer("remote", apps_dir=tmp_path)
    assert isinstance(npm, NpmInstaller)
    assert isinstance(remote, RemoteInstaller)


def test_registry_url_encodes_scope_slash():
    assert registry_packument_url(_PACKAGE) == ("https://registry.npmjs.org/@cloudflare%2Fmcp-server-cloudflare")


@pytest.mark.asyncio
async def test_npm_rejects_ranges_without_calling_the_registry(tmp_path):
    fetch = AsyncMock()
    installer = _installer(tmp_path)
    with patch("tinyagentos.installers.npm_installer.fetch_packument", fetch):
        for version in ("^1.2.3", "~1.2.3", "latest", "*", "1.2"):
            result = await installer.install("cloudflare-mcp", {"package": _PACKAGE, "version": version})
            assert result["success"] is False
            assert result["status_code"] == 400
    fetch.assert_not_awaited()


@pytest.mark.asyncio
async def test_npm_pins_latest_and_confines_the_prefix(tmp_path):
    installer = _installer(tmp_path)
    runner = AsyncMock(return_value=(0, ""))

    async def download(url, dest):
        dest.write_bytes(_TARBALL)
        return _TARBALL

    with (
        patch("tinyagentos.installers.npm_installer.fetch_packument", AsyncMock(return_value=_packument())),
        patch("tinyagentos.installers.npm_installer.download_tarball", download),
        patch("tinyagentos.installers.npm_installer.run_cmd", runner),
        patch("tinyagentos.installers.npm_installer.resolve_npm", return_value="/usr/bin/npm"),
        patch("tinyagentos.installers.npm_installer.resolve_bwrap", return_value=None),
    ):
        result = await installer.install("cloudflare-mcp", {"package": _PACKAGE})
    assert result["success"] is True
    assert result["version"] == "1.2.3"
    assert result["sandbox"] == "prefix"
    app_dir = tmp_path / "apps" / "cloudflare-mcp"
    apps = tmp_path / "apps"
    cmd = runner.await_args.args[0]
    assert cmd[0] == "/usr/bin/npm"
    assert "--ignore-scripts" in cmd
    assert "--prefix" in cmd
    # The npm prefix is confined to apps/ (it is the per-attempt staging dir,
    # renamed into app_dir on success).
    prefix = Path(cmd[cmd.index("--prefix") + 1])
    assert prefix.is_relative_to(apps)
    assert "-g" not in cmd
    env = runner.await_args.kwargs["env"]
    assert Path(env["HOME"]).is_relative_to(apps)
    assert Path(env["npm_config_prefix"]).is_relative_to(apps)
    assert Path(env["npm_config_cache"]).is_relative_to(apps)
    assert env["npm_config_ignore_scripts"] == "true"
    # The registry is pinned so a hostile or misconfigured npmrc cannot
    # redirect dependency fetches (CodeRabbit PR #4878).
    assert env["npm_config_registry"] == "https://registry.npmjs.org/"
    pin = json.loads((app_dir / "taos-npm-pin.json").read_text())
    assert pin["version"] == "1.2.3"
    assert pin["integrity"] == _INTEGRITY
    assert pin["sandbox"] == "prefix"
    assert result["mcp_config"]["cmd"][0] == "/usr/bin/npm"
    assert "--offline" in result["mcp_config"]["cmd"]
    assert "--ignore-scripts" in result["mcp_config"]["cmd"]
    assert result["mcp_config"]["package"] == _PACKAGE
    assert result["mcp_config"]["source"] == "store"


@pytest.mark.asyncio
async def test_npm_bwrap_binds_only_the_app_dir(tmp_path):
    installer = _installer(tmp_path)
    runner = AsyncMock(return_value=(0, ""))

    async def download(url, dest):
        dest.write_bytes(_TARBALL)
        return _TARBALL

    with (
        patch("tinyagentos.installers.npm_installer.fetch_packument", AsyncMock(return_value=_packument())),
        patch("tinyagentos.installers.npm_installer.download_tarball", download),
        patch("tinyagentos.installers.npm_installer.run_cmd", runner),
        patch("tinyagentos.installers.npm_installer.resolve_npm", return_value="/usr/bin/npm"),
        patch("tinyagentos.installers.npm_installer.resolve_bwrap", return_value="/usr/bin/bwrap"),
    ):
        result = await installer.install("cloudflare-mcp", {"package": _PACKAGE, "version": "1.2.3"})
    assert result["success"] is True
    assert result["sandbox"] == "bwrap"
    cmd = runner.await_args.args[0]
    assert cmd[0] == "/usr/bin/bwrap"
    assert "--unshare-net" not in cmd
    assert "--ignore-scripts" in cmd
    binds = []
    for index, arg in enumerate(cmd):
        if arg == "--bind":
            binds.append((cmd[index + 1], cmd[index + 2]))
    # The bwrap bind is confined to apps/ (it is the per-attempt staging dir,
    # renamed into app_dir on success).
    apps = tmp_path / "apps"
    assert len(binds) == 1
    bind_src, bind_dst = binds[0]
    assert bind_src == bind_dst
    assert Path(bind_src).is_relative_to(apps)


@pytest.mark.asyncio
async def test_npm_integrity_mismatch_does_not_run_npm(tmp_path):
    installer = _installer(tmp_path)
    runner = AsyncMock(return_value=(0, ""))

    async def download(url, dest):
        dest.write_bytes(b"not-the-pinned-bytes")
        return b"not-the-pinned-bytes"

    with (
        patch("tinyagentos.installers.npm_installer.fetch_packument", AsyncMock(return_value=_packument())),
        patch("tinyagentos.installers.npm_installer.download_tarball", download),
        patch("tinyagentos.installers.npm_installer.run_cmd", runner),
        patch("tinyagentos.installers.npm_installer.resolve_npm", return_value="/usr/bin/npm"),
        patch("tinyagentos.installers.npm_installer.resolve_bwrap", return_value=None),
    ):
        result = await installer.install("cloudflare-mcp", {"package": _PACKAGE})
    assert result["success"] is False
    assert result["status_code"] == 400
    runner.assert_not_awaited()
    assert not (tmp_path / "apps" / "cloudflare-mcp").exists()


@pytest.mark.asyncio
async def test_npm_manifest_integrity_must_match_the_registry(tmp_path):
    installer = _installer(tmp_path)
    download = AsyncMock()
    with (
        patch("tinyagentos.installers.npm_installer.fetch_packument", AsyncMock(return_value=_packument())),
        patch("tinyagentos.installers.npm_installer.download_tarball", download),
    ):
        result = await installer.install(
            "cloudflare-mcp",
            {"package": _PACKAGE, "integrity": "sha512-" + base64.b64encode(b"\x00" * 64).decode("ascii")},
        )
    assert result["success"] is False
    download.assert_not_awaited()


@pytest.mark.asyncio
async def test_npm_rejects_a_non_registry_tarball(tmp_path):
    installer = _installer(tmp_path)
    bad = _packument(tarball="https://evil.example/pkg.tgz")
    download = AsyncMock()
    with (
        patch("tinyagentos.installers.npm_installer.fetch_packument", AsyncMock(return_value=bad)),
        patch("tinyagentos.installers.npm_installer.download_tarball", download),
    ):
        result = await installer.install("cloudflare-mcp", {"package": _PACKAGE})
    assert result["success"] is False
    download.assert_not_awaited()


@pytest.mark.asyncio
async def test_npm_uninstall_removes_only_the_app_dir(tmp_path):
    apps = tmp_path / "apps"
    app_dir = apps / "cloudflare-mcp"
    app_dir.mkdir(parents=True)
    (app_dir / "marker").write_text("x")
    outside = tmp_path / "outside"
    outside.write_text("keep")
    installer = NpmInstaller(apps_dir=apps)
    removed = await installer.uninstall("cloudflare-mcp")
    refused = await installer.uninstall("../outside")
    assert removed["success"] is True
    assert not app_dir.exists()
    assert outside.read_text() == "keep"
    assert refused["success"] is False


@pytest.mark.asyncio
async def test_remote_registers_without_download_or_run(tmp_path):
    runner = AsyncMock()
    installer = RemoteInstaller(apps_dir=tmp_path / "apps")
    with patch("tinyagentos.installers.base.run_cmd", runner):
        result = await installer.install(
            "hosted-mcp",
            {
                "url": "https://mcp.example.com/mcp",
                "transport": "streamable-http",
            },
        )
    assert result["success"] is True
    assert result["transport"] == "streamable-http"
    assert result["mcp_config"] == {
        "source": "store",
        "url": "https://mcp.example.com/mcp",
        "transport": "streamable-http",
    }
    runner.assert_not_awaited()
    assert not (tmp_path / "apps").exists()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "url",
    [
        "http://mcp.example.com/mcp",
        "https://user:pass@mcp.example.com/mcp",
        "https://127.0.0.1/mcp",
        "https://10.1.2.3/mcp",
        "https://169.254.169.254/latest",
        "https://[::1]/mcp",
        "https://[::ffff:127.0.0.1]/mcp",
        "file:///etc/passwd",
        "javascript:alert(1)",
        "",
    ],
)
async def test_remote_rejects_unsafe_urls(url):
    result = await RemoteInstaller().install("hosted-mcp", {"url": url})
    assert result["success"] is False
    assert result["status_code"] == 400


@pytest.mark.asyncio
async def test_npm_failed_attempt_does_not_remove_a_successful_install(tmp_path):
    """CodeRabbit PR #4878 npm_installer.py:223.

    Two requests for the same app can pass the installed check before either
    finishes. If request A succeeds and request B's download then fails, B's
    cleanup must not delete A's completed installation. The installer works in a
    per-attempt staging directory and only renames it into place on success, so
    a failed attempt cleans up its own staging dir and leaves the app dir alone.
    """
    apps = tmp_path / "apps"
    apps.mkdir()
    app_dir = apps / "cloudflare-mcp"
    # A successful install already in place (request A).
    app_dir.mkdir()
    (app_dir / "marker").write_text("A succeeded")

    installer = _installer(tmp_path)

    # Request B: the registry resolves, but the tarball download fails.
    async def failing_download(url, dest):
        raise OSError("download exploded")

    with (
        patch("tinyagentos.installers.npm_installer.fetch_packument", AsyncMock(return_value=_packument())),
        patch("tinyagentos.installers.npm_installer.download_tarball", failing_download),
    ):
        result = await installer.install("cloudflare-mcp", {"package": _PACKAGE})

    assert result["success"] is False
    # A's completed installation survives B's failed attempt.
    assert (app_dir / "marker").read_text() == "A succeeded"


@pytest.mark.asyncio
async def test_npm_success_renames_staging_into_place(tmp_path):
    """The successful install lands in the app dir, not left in a staging dir."""
    installer = _installer(tmp_path)
    app_dir = tmp_path / "apps" / "cloudflare-mcp"

    async def download(url, dest):
        dest.write_bytes(_TARBALL)
        return _TARBALL

    with (
        patch("tinyagentos.installers.npm_installer.fetch_packument", AsyncMock(return_value=_packument())),
        patch("tinyagentos.installers.npm_installer.download_tarball", download),
        patch("tinyagentos.installers.npm_installer.run_cmd", AsyncMock(return_value=(0, ""))),
        patch("tinyagentos.installers.npm_installer.resolve_npm", return_value="/usr/bin/npm"),
        patch("tinyagentos.installers.npm_installer.resolve_bwrap", return_value=None),
    ):
        result = await installer.install("cloudflare-mcp", {"package": _PACKAGE})

    assert result["success"] is True
    assert app_dir.is_dir()
    assert (app_dir / "taos-npm-pin.json").exists()
    # No leftover staging directory under apps/.
    leftovers = [p for p in (tmp_path / "apps").iterdir() if p.name != "cloudflare-mcp"]
    assert leftovers == []


@pytest.mark.asyncio
async def test_npm_first_install_does_not_delete_a_dot_old_app(tmp_path):
    """CodeRabbit PR #4878 npm_installer.py ~302-304 (lead 13080), data loss.

    ``foo.old`` is a VALID app id (_APP_ID allows dots). A FIRST install of
    ``foo`` must not touch it: pre-fix the unconditional
    ``if old.exists(): shutil.rmtree(old)`` deleted the other app. The backup
    must live at a unique path OUTSIDE the app-id namespace, and only the path
    THIS attempt created may be removed.
    """
    apps = tmp_path / "apps"
    apps.mkdir()
    other = apps / "foo.old"
    other.mkdir()
    (other / "marker").write_text("another app")

    installer = _installer(tmp_path)

    async def download(url, dest):
        dest.write_bytes(_TARBALL)
        return _TARBALL

    with (
        patch("tinyagentos.installers.npm_installer.fetch_packument", AsyncMock(return_value=_packument())),
        patch("tinyagentos.installers.npm_installer.download_tarball", download),
        patch("tinyagentos.installers.npm_installer.run_cmd", AsyncMock(return_value=(0, ""))),
        patch("tinyagentos.installers.npm_installer.resolve_npm", return_value="/usr/bin/npm"),
        patch("tinyagentos.installers.npm_installer.resolve_bwrap", return_value=None),
    ):
        result = await installer.install("foo", {"package": _PACKAGE})

    assert result["success"] is True
    assert (apps / "foo" / "taos-npm-pin.json").exists(), "the new app installed"
    assert (other / "marker").read_text() == "another app", "the pre-existing foo.old app must be untouched"
    # The only entries under apps/ are the new app and the untouched other app:
    # no leftover backup directory inside the app-id namespace.
    names = sorted(p.name for p in apps.iterdir())
    assert names == ["foo", "foo.old"], names


@pytest.mark.asyncio
async def test_npm_leftover_backup_does_not_break_the_next_install(tmp_path):
    """Lead 13080 item 2: a leftover backup dir from an earlier crash.

    A stale ``foo.old`` (from a crash between the two renames, or any leftover
    backup path) must not make the next install of ``foo`` fail, and must not
    be deleted: the new attempt uses its OWN unique backup path.
    """
    apps = tmp_path / "apps"
    apps.mkdir()
    stale = apps / "foo.old"
    stale.mkdir()
    (stale / "leftover").write_text("stale backup from a crash")

    installer = _installer(tmp_path)

    async def download(url, dest):
        dest.write_bytes(_TARBALL)
        return _TARBALL

    with (
        patch("tinyagentos.installers.npm_installer.fetch_packument", AsyncMock(return_value=_packument())),
        patch("tinyagentos.installers.npm_installer.download_tarball", download),
        patch("tinyagentos.installers.npm_installer.run_cmd", AsyncMock(return_value=(0, ""))),
        patch("tinyagentos.installers.npm_installer.resolve_npm", return_value="/usr/bin/npm"),
        patch("tinyagentos.installers.npm_installer.resolve_bwrap", return_value=None),
    ):
        result = await installer.install("foo", {"package": _PACKAGE})

    assert result["success"] is True, f"install must succeed with a stale backup present: {result}"
    assert (apps / "foo" / "taos-npm-pin.json").exists()
    # The stale dir is left alone (it is not ours to remove) and no new backup
    # path leaks into apps/.
    assert (stale / "leftover").read_text() == "stale backup from a crash"
    names = sorted(p.name for p in apps.iterdir())
    assert names == ["foo", "foo.old"], names


@pytest.mark.asyncio
async def test_npm_reinstall_replaces_the_app_and_cleans_its_own_backup(tmp_path):
    """A SECOND install of an existing app still replaces it and cleans up.

    The round-1 behaviour (take the previous installation aside, discard it
    once the rename succeeds) must keep working, now through a unique backup
    path outside the app-id namespace: after a successful reinstall the old
    installation is gone and only the new app remains.
    """
    apps = tmp_path / "apps"
    apps.mkdir()
    app_dir = apps / "cloudflare-mcp"
    app_dir.mkdir()
    (app_dir / "old-install").write_text("previous")

    installer = _installer(tmp_path)

    async def download(url, dest):
        dest.write_bytes(_TARBALL)
        return _TARBALL

    with (
        patch("tinyagentos.installers.npm_installer.fetch_packument", AsyncMock(return_value=_packument())),
        patch("tinyagentos.installers.npm_installer.download_tarball", download),
        patch("tinyagentos.installers.npm_installer.run_cmd", AsyncMock(return_value=(0, ""))),
        patch("tinyagentos.installers.npm_installer.resolve_npm", return_value="/usr/bin/npm"),
        patch("tinyagentos.installers.npm_installer.resolve_bwrap", return_value=None),
    ):
        result = await installer.install("cloudflare-mcp", {"package": _PACKAGE})

    assert result["success"] is True
    assert (app_dir / "taos-npm-pin.json").exists(), "the new install is in place"
    assert not (app_dir / "old-install").exists(), "the previous installation was replaced"
    names = sorted(p.name for p in apps.iterdir())
    assert names == ["cloudflare-mcp"], f"the attempt's own backup must be cleaned up: {names}"
