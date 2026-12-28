"""Install an npm MCP plugin into its own app directory.

The package is pinned to an exact registry version. The tarball is checked
against the registry sha512 before npm unpacks it. Package scripts never run.
When bubblewrap is on PATH the npm process can write only that app directory.
"""

from __future__ import annotations

import asyncio
import base64
import hashlib
import hmac
import json
import os
import re
import shutil
import uuid
from pathlib import Path
from urllib.parse import quote, urlparse

import httpx

from tinyagentos.installers.base import AppInstaller, run_cmd

_REGISTRY_HOST = "registry.npmjs.org"
_REGISTRY = f"https://{_REGISTRY_HOST}"
_ACCEPT = "application/vnd.npm.install-v1+json"
# The catalog manifest version is the taOS plugin version, not the npm version.
_EXACT_VERSION = re.compile(
    r"^(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)"
    r"(?:-[0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*)?$"
)
_PACKAGE_NAME = re.compile(r"^(?:@[a-z0-9][a-z0-9._-]{0,63}/)?[a-z0-9][a-z0-9._-]{0,80}$")
_APP_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
_RO_BINDS = (
    "/usr",
    "/bin",
    "/lib",
    "/lib64",
    "/etc/ssl",
    "/etc/ca-certificates",
    "/etc/passwd",
    "/etc/group",
    "/etc/resolv.conf",
    "/etc/hosts",
)


def resolve_npm() -> str | None:
    return shutil.which("npm")


def resolve_bwrap() -> str | None:
    return shutil.which("bwrap")


def registry_packument_url(name: str) -> str:
    """Registry URL for a package. A scope slash is encoded, the leading @ is not."""
    return f"{_REGISTRY}/{quote(name, safe='@')}"


def _registry_https(url: str) -> bool:
    try:
        parsed = urlparse(url)
    except ValueError:
        return False
    return (
        parsed.scheme == "https" and parsed.hostname == _REGISTRY_HOST and not parsed.username and not parsed.password
    )


def _sha512_bytes(value: str) -> bytes | None:
    if not isinstance(value, str) or not value.startswith("sha512-"):
        return None
    try:
        raw = base64.b64decode(value[len("sha512-") :], validate=True)
    except ValueError:
        return None
    if len(raw) != hashlib.sha512().digest_size:
        return None
    return raw


def _same_integrity(left: str, right: str) -> bool:
    a = _sha512_bytes(left)
    b = _sha512_bytes(right)
    if a is None or b is None or len(a) != len(b):
        return False
    return hmac.compare_digest(a, b)


def _integrity_of(data: bytes) -> str:
    digest = hashlib.sha512(data).digest()
    return "sha512-" + base64.b64encode(digest).decode("ascii")


def _split_package(spec: str) -> tuple[str, str | None]:
    if spec.startswith("@"):
        slash = spec.find("/")
        if slash < 0:
            raise ValueError("scoped npm package is missing a name")
        at = spec.find("@", slash + 1)
    else:
        at = spec.find("@")
    if at < 0:
        return spec, None
    return spec[:at], spec[at + 1 :]


def _exact_version(version: str) -> str | None:
    if not isinstance(version, str):
        return "npm version must be an exact semver"
    text = version.strip()
    if not text or not _EXACT_VERSION.fullmatch(text):
        return "npm version must be an exact semver, not a range or tag"
    return None


_APP_LOCKS: dict[str, asyncio.Lock] = {}


def _app_lock(app_dir: Path) -> asyncio.Lock:
    """One install transaction at a time per app dir. Module-level so it is
    shared even when the store builds a fresh installer per request."""
    key = str(app_dir)
    lock = _APP_LOCKS.get(key)
    if lock is None:
        lock = _APP_LOCKS[key] = asyncio.Lock()
    return lock


class NpmInstaller(AppInstaller):
    def __init__(self, apps_dir: Path | None = None, **kwargs):
        self.apps_dir = Path(apps_dir) if apps_dir is not None else Path(__file__).parents[2] / "apps"

    def _app_dir(self, app_id: str) -> Path | None:
        if not isinstance(app_id, str) or not _APP_ID.fullmatch(app_id):
            return None
        root = self.apps_dir.resolve()
        app_dir = (self.apps_dir / app_id).resolve()
        try:
            app_dir.relative_to(root)
        except ValueError:
            return None
        if app_dir == root:
            return None
        return app_dir

    def _remove(self, app_id: str) -> None:
        app_dir = self._app_dir(app_id)
        if app_dir is not None and app_dir.exists():
            shutil.rmtree(app_dir)

    async def install(self, app_id: str, install_config: dict, **kwargs) -> dict:
        if not isinstance(install_config, dict):
            return {"success": False, "error": "npm install config must be a mapping", "status_code": 400}
        app_dir = self._app_dir(app_id)
        if app_dir is None:
            return {"success": False, "error": f"invalid app id {app_id!r}", "status_code": 400}
        spec = install_config.get("package")
        if not isinstance(spec, str) or not spec.strip():
            return {"success": False, "error": "npm install requires a package name", "status_code": 400}
        try:
            name, spec_version = _split_package(spec.strip())
        except ValueError as exc:
            return {"success": False, "error": str(exc), "status_code": 400}
        if not _PACKAGE_NAME.fullmatch(name):
            return {"success": False, "error": f"invalid npm package name {name!r}", "status_code": 400}
        pinned_version = install_config.get("version")
        if pinned_version is None:
            pinned_version = spec_version
        elif spec_version is not None and str(pinned_version).strip() != spec_version:
            return {
                "success": False,
                "error": "install.version does not match the version in package",
                "status_code": 400,
            }
        if pinned_version is not None:
            version_error = _exact_version(str(pinned_version))
            if version_error:
                return {"success": False, "error": version_error, "status_code": 400}
            pinned_version = str(pinned_version).strip()
        wanted_integrity = install_config.get("integrity")
        if wanted_integrity is not None and _sha512_bytes(str(wanted_integrity)) is None:
            return {
                "success": False,
                "error": "install.integrity must be a sha512 digest",
                "status_code": 400,
            }
        try:
            resolved, error = await self._resolve(name, pinned_version, wanted_integrity)
        except Exception as exc:
            return {"success": False, "error": f"npm registry lookup failed: {exc}"}
        if error:
            return {"success": False, "error": error, "status_code": 400}
        try:
            return await self._materialize(app_id, app_dir, name, resolved)
        except Exception as exc:
            self._remove(app_id)
            return {"success": False, "error": f"npm install failed: {exc}"}

    async def _resolve(self, name: str, version: str | None, wanted_integrity) -> tuple[dict | None, str | None]:
        packument = await fetch_packument(name)
        versions = packument.get("versions") if isinstance(packument, dict) else None
        if not isinstance(versions, dict):
            return None, "npm registry returned no versions"
        if version is None:
            tags = packument.get("dist-tags") if isinstance(packument, dict) else None
            latest = tags.get("latest") if isinstance(tags, dict) else None
            if not isinstance(latest, str):
                return None, "npm registry has no latest version"
            if _exact_version(latest):
                return None, "npm registry latest tag is not an exact version"
            version = latest.strip()
        meta = versions.get(version)
        if not isinstance(meta, dict):
            return None, f"npm version {version} is not published"
        dist = meta.get("dist")
        if not isinstance(dist, dict):
            return None, f"npm version {version} has no dist"
        integrity = dist.get("integrity")
        if _sha512_bytes(integrity) is None:
            return None, f"npm version {version} has no sha512 integrity"
        if wanted_integrity is not None and not _same_integrity(str(wanted_integrity), integrity):
            return None, "install.integrity does not match the registry"
        tarball = dist.get("tarball")
        if not isinstance(tarball, str) or not _registry_https(tarball):
            return None, "npm tarball URL is not on the official registry"
        return {"version": version, "integrity": integrity, "tarball": tarball}, None

    async def _materialize(self, app_id: str, app_dir: Path, name: str, resolved: dict) -> dict:
        # One transaction at a time per app dir, so a second install for the same
        # app cannot race the first one's files (CodeRabbit npm_installer.py:223).
        async with _app_lock(app_dir):
            return await self._materialize_locked(app_id, app_dir, name, resolved)

    async def _materialize_locked(self, app_id: str, app_dir: Path, name: str, resolved: dict) -> dict:
        # Work in a per-attempt staging directory and rename it into place only
        # on success. A failed attempt removes its OWN staging dir and never
        # touches an installation a concurrent or earlier request completed.
        staging = app_dir.parent / f".{app_dir.name}.staging-{os.getpid()}-{uuid.uuid4().hex}"
        staging.mkdir(parents=True, exist_ok=True)
        try:
            tarball_path = staging / "package.tgz"
            try:
                data = await download_tarball(resolved["tarball"], tarball_path)
            except Exception as exc:
                self._remove_dir(staging)
                return {"success": False, "error": f"npm tarball download failed: {exc}"}
            actual = _integrity_of(data)
            if not _same_integrity(actual, resolved["integrity"]):
                self._remove_dir(staging)
                return {
                    "success": False,
                    "error": "tarball integrity does not match the registry pin",
                    "status_code": 400,
                }
            npm_bin = resolve_npm()
            if not npm_bin:
                self._remove_dir(staging)
                return {"success": False, "error": "npm is not available on this controller"}
            bwrap = resolve_bwrap()
            npm_args = [
                "install",
                "--ignore-scripts",
                "--no-audit",
                "--no-fund",
                "--no-update-notifier",
                "--prefix",
                str(staging),
                str(tarball_path),
            ]
            cmd = _npm_command(bwrap, staging, npm_bin, npm_args)
            env = _npm_env(staging)
            code, output = await run_cmd(cmd, cwd=str(staging), env=env)
            if code != 0:
                self._remove_dir(staging)
                detail = (output or "").strip()[:500]
                return {"success": False, "error": f"npm install failed: {detail or 'npm exited non-zero'}"}
            sandbox = "bwrap" if bwrap else "prefix"
            pin = {
                "package": name,
                "version": resolved["version"],
                "integrity": resolved["integrity"],
                "sandbox": sandbox,
                "tarball": tarball_path.name,
            }
            (staging / "taos-npm-pin.json").write_text(json.dumps(pin, indent=2) + "\n")
            # Move into place. If an earlier install already occupies the app
            # dir, take it aside at a UNIQUE path outside the app-id namespace:
            # a leading dot can never be a valid app id (_APP_ID at the top of
            # this file refuses one), so the backup can neither collide with
            # nor delete another app such as 'foo.old' (CodeRabbit 6437823849,
            # lead 13080: a first install of 'foo' used to rmtree 'foo.old').
            # Only the path THIS attempt created is restored or removed, so a
            # leftover backup from an earlier crash is left alone.
            backup: Path | None = None
            if app_dir.exists():
                backup = app_dir.parent / f".{app_dir.name}.backup-{os.getpid()}-{uuid.uuid4().hex}"
                app_dir.rename(backup)
            try:
                staging.rename(app_dir)
            except OSError:
                # The move failed; put the previous installation back.
                if backup is not None:
                    backup.rename(app_dir)
                raise
            if backup is not None:
                self._remove_dir(backup)
            launch = [
                npm_bin,
                "exec",
                "--prefix",
                str(app_dir),
                "--offline",
                "--ignore-scripts",
                "--",
                name,
            ]
            return {
                "success": True,
                "path": str(app_dir),
                "version": resolved["version"],
                "integrity": resolved["integrity"],
                "transport": "stdio",
                "sandbox": sandbox,
                "mcp_config": {
                    "source": "store",
                    "cmd": launch,
                    "version": resolved["version"],
                    "integrity": resolved["integrity"],
                    "package": name,
                    "prefix": str(app_dir),
                    "cwd": str(app_dir),
                },
            }
        except Exception as exc:
            self._remove_dir(staging)
            return {"success": False, "error": f"npm install failed: {exc}"}

    @staticmethod
    def _remove_dir(path: Path) -> None:
        try:
            shutil.rmtree(path)
        except OSError:
            pass

    async def uninstall(self, app_id: str) -> dict:
        if self._app_dir(app_id) is None:
            return {"success": False, "error": f"invalid app id {app_id!r}"}
        self._remove(app_id)
        return {"success": True}


def _npm_env(app_dir: Path) -> dict[str, str]:
    env = {
        "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
        "HOME": str(app_dir),
        "npm_config_cache": str(app_dir / ".npm-cache"),
        "npm_config_ignore_scripts": "true",
        "npm_config_update_notifier": "false",
        "npm_config_fund": "false",
        "npm_config_audit": "false",
        "npm_config_prefix": str(app_dir),
        # Pin the registry so a hostile or misconfigured npmrc cannot redirect
        # dependency fetches (CodeRabbit PR #4878). The installer itself always
        # fetches from the official registry; this also covers transitive deps.
        "npm_config_registry": "https://registry.npmjs.org/",
        "LANG": os.environ.get("LANG", "C.UTF-8"),
    }
    for key in ("SSL_CERT_FILE", "SSL_CERT_DIR", "REQUESTS_CA_BUNDLE"):
        value = os.environ.get(key)
        if value:
            env[key] = value
    return env


def _npm_command(bwrap: str | None, app_dir: Path, npm_bin: str, npm_args: list[str]) -> list[str]:
    if not bwrap:
        return [npm_bin, *npm_args]
    cmd = [
        bwrap,
        "--unshare-user",
        "--unshare-pid",
        "--unshare-ipc",
        "--unshare-uts",
        "--die-with-parent",
        "--proc",
        "/proc",
        "--dev",
        "/dev",
        "--tmpfs",
        "/tmp",
    ]
    for path in _RO_BINDS:
        if Path(path).exists():
            cmd.extend(["--ro-bind", path, path])
    cmd.extend(["--bind", str(app_dir), str(app_dir), "--chdir", str(app_dir), "--", npm_bin, *npm_args])
    return cmd


async def fetch_packument(name: str) -> dict:
    url = registry_packument_url(name)
    if not _registry_https(url):
        raise ValueError(f"refusing registry url {url}")
    async with httpx.AsyncClient(follow_redirects=False, timeout=30.0) as client:
        resp = await client.get(url, headers={"Accept": _ACCEPT})
    if resp.is_redirect or resp.status_code != 200:
        raise ValueError(f"npm registry returned {resp.status_code} for {name}")
    data = resp.json()
    if not isinstance(data, dict):
        raise ValueError("npm registry returned a non-object packument")
    return data


async def download_tarball(url: str, dest: Path) -> bytes:
    if not _registry_https(url):
        raise ValueError(f"refusing tarball url {url}")
    async with httpx.AsyncClient(follow_redirects=False, timeout=60.0) as client:
        resp = await client.get(url)
    if resp.is_redirect or resp.status_code != 200:
        raise ValueError(f"tarball download returned {resp.status_code}")
    data = resp.content
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_bytes(data)
    return data
