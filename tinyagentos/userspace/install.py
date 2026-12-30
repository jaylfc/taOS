"""Putting a checked app package in place: files and registration as one step."""

from __future__ import annotations

import asyncio
from pathlib import Path

from fastapi.responses import JSONResponse

from tinyagentos.keyed_lock import KeyedLock
from tinyagentos.safe_archive import off_loop, prepare_replacement, swapped_in
from tinyagentos.userspace.package import APP_FILES_DIR, PackageError, check_new_app_id

# Installing, updating and removing one app take turns.
app_lock = KeyedLock().hold


async def first_party_refusal(store, app_id: str) -> JSONResponse | None:
    """A public install must never replace an app installed as first-party: that
    would let an attacker overwrite a trusted studio's bundle. Asked before
    anything is written, and without regard to case: on a case-insensitive
    filesystem both spellings are the same folder."""
    for row in await store.list_installed():
        if row["app_id"].casefold() == app_id.casefold() and row.get("trust") == "first-party":
            return JSONResponse(
                {"error": "an app with this id is installed as first-party "
                          "and cannot be replaced by a public install"},
                status_code=409,
            )
    return None


async def put_app(store, staged: Path, apps_root: Path, manifest: dict, provenance: str):
    """Files and registration together, one install or removal of an app at a time."""
    app_id = manifest["id"]
    async with app_lock(app_id.casefold()):
        # Asked again: the answer may have changed while this one waited.
        if (refusal := await first_party_refusal(store, app_id)) is not None:
            return refusal
        existing = await store.get(app_id)
        if not existing:
            try:
                check_new_app_id(app_id)
            except PackageError as exc:
                return JSONResponse({"error": str(exc)}, status_code=400)
        new_perms = [
            p for p in manifest["permissions"]
            if existing and p not in existing["permissions_granted"]
        ]
        target = apps_root / app_id
        # Copying and writing to the disk can take a while on a small machine.
        await asyncio.to_thread(prepare_replacement, staged, target, keep=APP_FILES_DIR)
        async with off_loop(swapped_in(staged, target)):
            await store.install(
                app_id=app_id, name=manifest["name"], version=manifest["version"],
                app_type=manifest["app_type"], entry=manifest["entry"], icon=manifest["icon"],
                permissions_requested=manifest["permissions"],
                trust="community",
                provenance=provenance,
            )
    return {
        "app_id": app_id,
        "permissions_requested": manifest["permissions"],
        "needs_consent": bool(existing and new_perms),
        "new_permissions": new_perms,
    }
