from __future__ import annotations

import io
import json
import re
import zipfile
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path, PurePosixPath

import yaml

from tinyagentos.safe_archive import (
    ArchiveError,
    check_zip_limits,
    put_in_place,
    staging_dir,
    unpack_members,
)
from tinyagentos.themes.schema import ThemeError, validate_theme_config


class ThemePackageError(Exception):
    pass

_REQUIRED = ("id", "name", "version")

# The id names the theme's folder and appears in its URLs, so it is one plain
# slug: no separators, no dots.
_THEME_ID_RE = re.compile(r"[A-Za-z0-9_-]{1,64}")
_THEME_FOLDER_RE = re.compile(r"[A-Za-z0-9_-]+")

# Themes carry pictures and fonts. Nothing a browser would run as a page or
# script (html, svg, js, ...) is accepted or served.
THEME_ASSET_TYPES = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
    ".woff2": "font/woff2",
    ".ttf": "font/ttf",
}


def is_theme_id(value: object) -> bool:
    return isinstance(value, str) and bool(_THEME_ID_RE.fullmatch(value))


def is_theme_folder(value: str) -> bool:
    """A plain slug of any length: older versions accepted ids over 64
    characters, and such a theme must still be shown and removed."""
    return len(value) <= 255 and bool(_THEME_FOLDER_RE.fullmatch(value))


def is_theme_asset(path: str) -> bool:
    return PurePosixPath(path).suffix.lower() in THEME_ASSET_TYPES

def parse_theme_manifest(text: str) -> dict:
    try:
        data = yaml.safe_load(text) or {}
    except yaml.YAMLError as exc:
        raise ThemePackageError(f"invalid theme.yaml: {exc}") from exc
    for key in _REQUIRED:
        if not data.get(key):
            raise ThemePackageError(f"theme manifest missing required field: {key}")
    # Text, as the registry stores it: YAML also reads `name: true`, `version: 1.0`.
    for key in ("name", "version"):
        data[key] = str(data[key])
    if not is_theme_id(data["id"]):
        raise ThemePackageError(f"unsafe theme id: {data['id']!r}")
    try:
        validated = validate_theme_config(data)
    except ThemeError as exc:
        raise ThemePackageError(str(exc)) from exc
    data.update(validated)
    return data

def theme_config(manifest: dict) -> dict:
    """What the registry keeps of a checked manifest."""
    return {
        "tokens": manifest.get("tokens", {}), "structure": manifest.get("structure", {}),
        "effects": manifest.get("effects", []), "requires": manifest.get("requires", []),
        "wallpaper": manifest.get("wallpaper"),
    }


def is_registered_theme(rows: list[dict], name: str, folder: Path) -> bool:
    """True when *folder* holds the version of the theme that *rows* records."""
    row = next((r for r in rows if r["theme_id"] == name), None)
    try:
        manifest = parse_theme_manifest((folder / "theme.yaml").read_text("utf-8"))
    except (OSError, ValueError, ThemePackageError):
        return False
    return row is not None and (row["name"], row["version"], row["config"]) == (
        manifest["name"], manifest["version"],
        json.loads(json.dumps(theme_config(manifest))),
    )


def open_theme_package(data: bytes) -> tuple[zipfile.ZipFile, dict]:
    """Check a .taostheme without writing anything: (archive, manifest)."""
    try:
        zf = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile as exc:
        raise ThemePackageError("not a valid .taostheme (zip) archive") from exc
    # Bomb guard first: every zf.read() below inflates the declared size into
    # memory, so the caps have to be checked against the central directory
    # before the first read -- including the theme.yaml one.
    try:
        check_zip_limits(zf, kind="theme package")
    except ArchiveError as exc:
        raise ThemePackageError(str(exc)) from exc
    try:
        manifest = parse_theme_manifest(zf.read("theme.yaml").decode("utf-8"))
    except KeyError as exc:
        raise ThemePackageError("theme.yaml missing from package") from exc

    for member in zf.namelist():
        if not member.endswith("/") and member != "theme.yaml" and not (
            member.startswith("assets/") and is_theme_asset(member)
        ):
            raise ThemePackageError(
                f"{member!r} is not allowed: a theme holds theme.yaml and, in assets/, "
                f"files of type {', '.join(sorted(THEME_ASSET_TYPES))}"
            )

    return zf, manifest


@contextmanager
def theme_in_place(zf: zipfile.ZipFile, manifest: dict, themes_root: Path) -> Iterator[None]:
    """Unpack an opened theme and swap it in; undo it if the body raises."""
    themes_root = Path(themes_root).resolve()
    with staging_dir(themes_root) as staged:
        try:
            unpack_members(zf, staged)
        except ArchiveError as exc:
            raise ThemePackageError(str(exc)) from exc
        with put_in_place(staged, themes_root / manifest["id"]):
            yield


def extract_theme_package(data: bytes, themes_root: Path) -> dict:
    zf, manifest = open_theme_package(data)
    with theme_in_place(zf, manifest, themes_root):
        pass
    return manifest
