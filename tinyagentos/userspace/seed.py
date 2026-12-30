"""Boot-seeding for first-party bundled .taosapp packages.

Call seed_bundled_apps once during the lifespan, after the userspace store and
apps_root directory are ready. It is idempotent: it only (re)seeds an app when
the entry is missing or the stored version differs from the bundled version.
"""
from __future__ import annotations

import asyncio
import io
import logging
import zipfile
from pathlib import Path

from tinyagentos.keyed_lock import finish_first
from tinyagentos.safe_archive import off_loop, sweep_work_dirs
from tinyagentos.themes.package import is_registered_theme
from tinyagentos.userspace.package import APP_FILES_DIR, PackageError, package_in_place, parse_manifest

logger = logging.getLogger(__name__)

# Location of the bundled seed apps, relative to this file.
_DEFAULT_SEED_DIR = Path(__file__).resolve().parent / "seed"


def _build_zip_from_dir(source_dir: Path) -> bytes:
    """Build an in-memory .taosapp zip from all files in source_dir."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for path in sorted(source_dir.rglob("*")):
            if path.is_file():
                zf.write(path, path.relative_to(source_dir))
    return buf.getvalue()


def _is_registered(rows: list[dict], name: str, folder: Path) -> bool:
    """True when *folder* holds the version of the app that *rows* records."""
    row = next((r for r in rows if r["app_id"] == name), None)
    try:
        manifest = parse_manifest((folder / "manifest.yaml").read_text("utf-8"))
    except (OSError, ValueError, PackageError):
        return False
    return row is not None and row["permissions_requested"] == manifest["permissions"] and all(
        row[key] == str(manifest[key]) for key in ("name", "version", "app_type", "entry", "icon")
    )


async def _put_bundled(store, app_dir: Path, apps_root: Path, manifest: dict, *, keep_files: bool) -> None:
    """The new files replace the old ones. The folder from before stays until
    the app is registered and comes back if it is not."""
    zip_bytes = await asyncio.to_thread(_build_zip_from_dir, app_dir)
    async with off_loop(package_in_place(zip_bytes, apps_root, keep=APP_FILES_DIR if keep_files else None)):
        await store.install(
            app_id=manifest["id"],
            name=manifest["name"],
            version=manifest["version"],
            app_type=manifest["app_type"],
            entry=manifest["entry"],
            icon=manifest["icon"],
            permissions_requested=manifest["permissions"],
            trust="first-party",
            provenance="first-party",
        )


async def seed_bundled_apps(store, apps_root: Path, seed_dir: Path | None = None) -> None:
    """Seed every subdirectory under seed_dir that contains a manifest.yaml.

    For each such directory:
    1. Parse the manifest to get id + version.
    2. Skip if the app is already installed at the same version, on record and
       in its folder.
    3. Otherwise build a .taosapp zip in memory, extract it, then call
       store.install(..., trust="first-party", provenance="first-party").

    All errors for a single app are caught and logged; they do not abort seeding
    of subsequent apps or crash startup.
    """
    rows = await store.list_installed()
    await asyncio.to_thread(
        sweep_work_dirs, Path(apps_root), lambda name, folder: _is_registered(rows, name, folder),
    )
    if seed_dir is None:
        seed_dir = _DEFAULT_SEED_DIR
    seed_dir = Path(seed_dir)
    if not seed_dir.is_dir():
        logger.debug("seed_dir %s does not exist, skipping", seed_dir)
        return

    for app_dir in sorted(seed_dir.iterdir()):
        manifest_path = app_dir / "manifest.yaml"
        if not app_dir.is_dir() or not manifest_path.exists():
            continue
        try:
            manifest = parse_manifest(manifest_path.read_text("utf-8"))
            app_id = manifest["id"]
            version = manifest["version"]

            existing = await store.get(app_id)
            if (existing is not None
                    and existing.get("version") == version
                    and existing.get("trust") == "first-party"
                    and await asyncio.to_thread(
                        _is_registered, [existing], app_id, Path(apps_root) / app_id)):
                logger.debug("bundled app %s v%s already installed first-party, skipping", app_id, version)
                continue

            # Re-seed (new app, version bump, a folder that is not the version on
            # record, or a non-first-party row claiming this id). What the app
            # saved is kept; what another app with this id saved goes.
            ours = existing is not None and existing.get("trust") == "first-party"
            # To its end, also when the start is cancelled: the record and the
            # folder change together or not at all.
            await finish_first(_put_bundled(store, app_dir, apps_root, manifest, keep_files=ours))
            logger.info("seeded bundled app %s v%s", app_id, version)
        except Exception:
            logger.warning("failed to seed bundled app in %s", app_dir, exc_info=True)


async def seed_at_boot(store, apps_root: Path, themes=None) -> None:
    """Seed the bundled apps; a failure is logged and never stops the start."""
    try:
        # what an interrupted theme install left behind, beside the apps folder
        rows = await themes.list_installed() if themes is not None else []
        await asyncio.to_thread(
            sweep_work_dirs, apps_root.parent / "themes",
            lambda name, folder: is_registered_theme(rows, name, folder),
        )
        await seed_bundled_apps(store, apps_root)
    except Exception:
        logger.warning("bundled app seeding failed", exc_info=True)
