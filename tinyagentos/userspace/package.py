from __future__ import annotations

import io
import re
import zipfile
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

import yaml

from tinyagentos.safe_archive import (
    ArchiveError,
    check_zip_limits,
    put_in_place,
    staging_dir,
    unpack_members,
)
from tinyagentos.userspace.capabilities import (
    KNOWN_CAPS,
    NET_ORIGIN_RE,
    NET_PREFIX,
    is_known_capability,
)

# A `network:<origin>` permission lets a granted app's bundle connect to that
# external origin (it is added to the sandbox CSP connect-src). The origin is
# strictly validated by NET_ORIGIN_RE (the canonical pattern in
# capabilities.py) so it can never inject extra CSP directives.

_ALLOWED_TYPES = {"web", "container", "tui"}
_REQUIRED = ("id", "name", "version", "app_type")

# The id names the app's folder and is the key every trust check looks up, so
# it is one plain name: no separators, no leading dot.
_APP_ID_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}")

# Subfolder of an installed app where the broker keeps what the app saved
# (app.files.*). Survives an update.
APP_FILES_DIR = "files"

# Zip-bomb defenses live in tinyagentos/safe_archive.py, shared with the theme
# package and backup-restore extractors.


class PackageError(Exception):
    """Raised when a .taosapp package is invalid or unsafe."""


# A NEW public install takes lower case only, so two ids never share a folder on
# a case-blind filesystem. Apps installed earlier keep their id.
_NEW_APP_ID_RE = re.compile(r"[a-z0-9][a-z0-9._-]{0,63}")


def check_new_app_id(app_id: str) -> None:
    """Raise PackageError for an id a new public install may not use."""
    if ".." in app_id or not _NEW_APP_ID_RE.fullmatch(app_id):
        raise PackageError(
            f"invalid app id {app_id!r}: use up to 64 of a-z, 0-9, '.', '_' and '-', "
            "starting with a letter or digit"
        )


def parse_manifest(text: str) -> dict:
    try:
        data = yaml.safe_load(text) or {}
    except yaml.YAMLError as exc:
        raise PackageError(f"invalid manifest YAML: {exc}") from exc
    if not isinstance(data, dict):
        raise PackageError(
            f"manifest.yaml must be a YAML mapping, got {type(data).__name__}"
        )
    for key in _REQUIRED:
        if not data.get(key):
            raise PackageError(f"manifest missing required field: {key}")
    # Text, as the registry stores it: YAML also reads `name: true`, `version: 1.0`.
    for key in ("name", "version"):
        data[key] = str(data[key])
    if not isinstance(data["id"], str) or not _APP_ID_RE.fullmatch(data["id"]):
        raise PackageError(
            f"unsafe path in package: id {data['id']!r} must be 1 to 64 letters, "
            "digits, dots, dashes or underscores and start with a letter or digit"
        )
    if data["app_type"] not in _ALLOWED_TYPES:
        raise PackageError(
            f"app_type {data['app_type']!r} not allowed for userspace apps "
            f"(native is reserved for first-party core); use one of {_ALLOWED_TYPES}"
        )
    if data["app_type"] == "container":
        container = data.get("container")
        if not isinstance(container, dict):
            raise PackageError("container app requires a 'container' block")
        if not container.get("image") or not isinstance(container.get("image"), str):
            raise PackageError("container app requires container.image")
        ports = container.get("ports")
        if (
            not isinstance(ports, list)
            or len(ports) == 0
            or not all(isinstance(p, int) and not isinstance(p, bool) for p in ports)
        ):
            raise PackageError("container app requires container.ports as a non-empty list of ints")
    if data["app_type"] == "tui":
        command = data.get("command")
        if not command or not isinstance(command, str) or not command.strip():
            raise PackageError("tui app requires a non-empty 'command' field")
        data["command"] = command.strip()
        args = data.get("args", [])
        if not isinstance(args, list) or not all(isinstance(a, str) for a in args):
            raise PackageError("tui app 'args' must be a list of strings")
        data["args"] = args
        data.setdefault("needs_project_dir", True)
        if not isinstance(data["needs_project_dir"], bool):
            raise PackageError("tui app 'needs_project_dir' must be a boolean")
        env = data.get("env", {})
        if not isinstance(env, dict) or not all(
            isinstance(k, str) and isinstance(v, str) for k, v in env.items()
        ):
            raise PackageError("tui app 'env' must be a map of string to string")
        data["env"] = env
    for key, default in (("entry", "index.html"), ("icon", "")):
        value = data.get(key)  # `icon:` with nothing behind it is the same as no line
        if isinstance(value, (dict, list)):
            raise PackageError(f"manifest '{key}' must be text")
        data[key] = default if value is None else str(value)
    data.setdefault("permissions", [])
    if not isinstance(data["permissions"], list):
        raise PackageError("manifest 'permissions' must be a list")
    for perm in data["permissions"]:
        if not isinstance(perm, str):
            raise PackageError(
                f"manifest permission must be a string, got {type(perm).__name__}"
            )
        if perm.startswith(NET_PREFIX):
            origin = perm[len(NET_PREFIX):]
            if not NET_ORIGIN_RE.match(origin):
                raise PackageError(
                    f"invalid network permission origin {origin!r}: must be "
                    "wss://host or https://host with an optional *. subdomain "
                    "wildcard and an optional :port, nothing else"
                )
        elif not is_known_capability(perm):
            raise PackageError(
                f"unknown capability {perm!r}: allowed capabilities are "
                f"{sorted(KNOWN_CAPS)} or a network:<origin> grant"
            )
    return data


def build_package(manifest: dict, files: dict[str, str]) -> bytes:
    """Build a .taosapp zip (manifest.yaml + files) in memory, returning its bytes.

    The inverse of extract_package(). The manifest is validated with the same
    parse_manifest() rules extract_package() enforces on the way in, so a
    package built here is guaranteed importable by any other taOS instance's
    install endpoint. `files` maps a flat filename (no path separators) to its
    text content.
    """
    parse_manifest(yaml.safe_dump(manifest))
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("manifest.yaml", yaml.safe_dump(manifest, sort_keys=False))
        for name, content in files.items():
            zf.writestr(name, content)
    return buf.getvalue()


def open_package(data: bytes) -> tuple[zipfile.ZipFile, dict]:
    """Validate a .taosapp zip without writing anything. Returns (zip, manifest)."""
    try:
        zf = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile as exc:
        raise PackageError("not a valid .taosapp (zip) archive") from exc
    # Checked against the central directory before any zf.read(): read()
    # inflates the declared size straight into memory.
    try:
        check_zip_limits(zf, kind="package")
    except ArchiveError as exc:
        raise PackageError(str(exc)) from exc
    try:
        return zf, parse_manifest(zf.read("manifest.yaml").decode("utf-8"))
    except KeyError as exc:
        raise PackageError("manifest.yaml missing from package") from exc


def unpack_package(zf: zipfile.ZipFile, staged: Path) -> None:
    """Unpack an opened package into a staging folder."""
    try:
        unpack_members(zf, staged)
    except ArchiveError as exc:
        raise PackageError(str(exc)) from exc


@contextmanager
def package_in_place(data: bytes, apps_root: Path, *, keep: str | None = APP_FILES_DIR) -> Iterator[dict]:
    """Install the files of a .taosapp zip as apps_root/{id}/ and register the
    app in the body: when that fails, the folder from before comes back.

    Only for packages that are trusted already (the bundled apps). The public
    install endpoint runs its checks between unpacking and putting in place.
    """
    zf, manifest = open_package(data)
    apps_root = Path(apps_root).resolve()
    with staging_dir(apps_root) as staged:
        unpack_package(zf, staged)
        with put_in_place(staged, apps_root / manifest["id"], keep=keep):
            yield manifest


def extract_package(data: bytes, apps_root: Path) -> dict:
    """package_in_place without anything to register."""
    with package_in_place(data, apps_root) as manifest:
        return manifest
