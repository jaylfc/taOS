"""Who may see which Library items, and what a non-admin is shown of them.

An item belongs to the person who added it (``library_items.user_id``). Items
from before that column existed have an empty owner: only an admin sees them.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

from fastapi import HTTPException, Request

from tinyagentos.auth_context import current_user, is_human_admin, require_owner_or_admin


_CAP_SIZES = re.compile(r": \d+ of \d+ bytes used")


def require_library_admin(request: Request) -> None:
    """403 unless the caller is an admin, the host token or the owner of a
    single-password install. Never an agent token."""
    if not is_human_admin(request):
        raise HTTPException(status_code=403, detail="forbidden")


def owner_scope(request: Request) -> str | None:
    """``None`` for an admin (no filter), else the owner id to filter by."""
    if is_human_admin(request):
        return None
    return current_user(request).user_id


async def get_visible_item(request: Request, store, item_id: str) -> dict | None:
    """The item, or ``None`` when it does not exist or belongs to someone else."""
    item = await store.get_item(item_id)
    if item is None or is_human_admin(request):
        return item
    try:
        require_owner_or_admin(current_user(request), item["user_id"])
    except HTTPException as exc:
        if exc.status_code != 403:
            raise
        return None
    return item


async def cap_status_for(request: Request, store) -> dict:
    """The storage cap as the caller may see it.

    The cap and whether it is reached apply to the whole library; a member's
    ``total_bytes`` counts only their own items.
    """
    status = await store.storage_cap_status()
    scope = owner_scope(request)
    if scope is None:
        return status
    own = await store.get_storage_summary(user_id=scope)
    return {**status, "total_bytes": own["total_bytes"]}


def _without_locations(value, roots: tuple[str, ...]):
    """*value* with every path under one of *roots* replaced, at any depth."""
    if isinstance(value, dict):
        return {k: _without_locations(v, roots) for k, v in value.items()}
    if isinstance(value, list):
        return [_without_locations(v, roots) for v in value]
    if isinstance(value, str):
        for root in roots:
            value = re.sub(re.escape(root) + r"/[^\s'\"]*", "[file]", value)
    return value


def _roots(library_dir: Path) -> tuple[str, ...]:
    data_dir = library_dir.parent
    return tuple({str(data_dir), str(data_dir.resolve())})


def _meta_without_locations(raw: str, roots: tuple[str, ...]) -> str:
    try:
        meta = json.loads(raw or "{}")
    except ValueError:
        return "{}"
    return json.dumps(_without_locations(meta, roots))


def present_item(request: Request, item: dict, library_dir: Path) -> dict:
    """An item as the caller may see it: no storage locations unless admin."""
    if is_human_admin(request):
        return item
    roots = _roots(library_dir)
    return {
        **item,
        "storage_path": "",
        "download_path": "",
        "meta_json": _meta_without_locations(item.get("meta_json", "{}"), roots),
    }


def present_artifacts(request: Request, artifacts: list[dict], library_dir: Path) -> list[dict]:
    """Artifacts as the caller may see them; a web address in ``path`` is kept."""
    if is_human_admin(request):
        return artifacts
    roots = _roots(library_dir)
    return [
        {
            **art,
            "path": art["path"] if art["path"].startswith(("http://", "https://")) else "",
            "meta_json": _meta_without_locations(art.get("meta_json", "{}"), roots),
        }
        for art in artifacts
    ]


def present_jobs(request: Request, jobs: list[dict], library_dir: Path) -> list[dict]:
    """Jobs as the caller may see them: error text without storage locations
    or library-wide sizes (older pause messages quoted the whole total)."""
    if is_human_admin(request):
        return jobs
    roots = _roots(library_dir)
    return [
        {**job, "error": _CAP_SIZES.sub("", _without_locations(job.get("error", ""), roots))}
        for job in jobs
    ]
