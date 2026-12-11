"""Per-source storage cap enforcement + resume on cap raise (taOS #2057).

The Library P3 remainder. The global ``storage_cap_bytes`` cap is kept exactly
as it was (``storage_cap_status`` + the pause in ``run_heavy_pipeline`` /
``trigger_download``); this module adds a PER-SOURCE cap on top of it:

- a per-source byte cap (``source_cap_bytes`` global default + a
  ``source_cap_overrides`` map of source key -> bytes) can pause heavy
  downloads for ONE source without touching the others;
- raising that cap (or clearing it) AUTOMATICALLY resumes the downloads it
  paused for that source (``resume_paused_for_source``), so a cap raise is not
  a manual-only recovery.

The per-source key is the same one ``LibraryStore._source_key`` uses for the
usage breakdown: the URL host for URL items, the item kind otherwise.

This lives in its own module because every file it would otherwise touch
(``library_store.py``, ``library_pipeline.py``, ``routes/library.py``,
``tests/test_library.py``) is over the file-size ratchet baseline and cannot
grow; the ratchet is the reason the accounting, enforcement and resume logic
are consolidated here rather than spread across the store and pipeline.
"""
from __future__ import annotations

import json
import logging
from typing import Any
from urllib.parse import urlparse

logger = logging.getLogger(__name__)

# Settings keys persisted in the library_settings table.
SOURCE_CAP_DEFAULT_KEY = "source_cap_bytes"
SOURCE_CAP_OVERRIDES_KEY = "source_cap_overrides"


# ---------------------------------------------------------------------------
# Source key (mirrors LibraryStore._source_key so the two never diverge)
# ---------------------------------------------------------------------------


def source_key(kind: str, source_url: str) -> str:
    """Accounting key for an item's source: the URL host for URL items, the
    item kind otherwise (uploads, pasted text). Same rule as the store's
    usage breakdown, so per-source cap and per-source usage agree."""
    if source_url:
        host = urlparse(source_url).netloc.lower()
        if host:
            return host
    return kind


# ---------------------------------------------------------------------------
# Per-source byte accounting
# ---------------------------------------------------------------------------


async def source_bytes(store: Any, key: str) -> int:
    """Total library bytes accounted to one source key."""
    rows = await store._db.execute_fetchall(
        "SELECT kind, source_url, bytes FROM library_items"
    )
    total = 0
    for kind, source_url, nbytes in rows:
        if source_key(kind, source_url or "") == key:
            total += int(nbytes or 0)
    return total


# ---------------------------------------------------------------------------
# Cap settings (default + per-source overrides)
# ---------------------------------------------------------------------------


def _parse_overrides(raw: str | None) -> dict[str, int]:
    if not raw:
        return {}
    try:
        data = json.loads(raw)
    except (TypeError, ValueError):
        logger.warning("source_cap_overrides is not valid JSON; ignoring")
        return {}
    if not isinstance(data, dict):
        return {}
    out: dict[str, int] = {}
    for k, v in data.items():
        try:
            iv = int(v)
        except (TypeError, ValueError):
            continue
        if iv >= 0:
            out[str(k)] = iv
    return out


async def _get_default_cap(store: Any) -> int | None:
    raw = await store._get_setting_raw(SOURCE_CAP_DEFAULT_KEY)
    if raw is None:
        return None
    try:
        cap = int(raw)
    except (TypeError, ValueError):
        return None
    return cap if cap > 0 else None


async def _get_overrides(store: Any) -> dict[str, int]:
    raw = await store._get_setting_raw(SOURCE_CAP_OVERRIDES_KEY)
    return _parse_overrides(raw)


async def get_source_cap_settings(store: Any) -> dict:
    """Return the per-source cap configuration: the global default cap and the
    per-source override map."""
    return {
        "default_cap_bytes": await _get_default_cap(store),
        "overrides": await _get_overrides(store),
    }


async def set_source_cap(
    store: Any,
    key: str | None,
    cap_bytes: int,
    storage_dir: Any = None,
) -> dict:
    """Set the per-source cap. ``key=None`` sets the global default; a non-empty
    ``key`` sets (or, with ``cap_bytes <= 0``, clears) that source's override.

    When ``storage_dir`` is given and the cap is raised or cleared for a source,
    the downloads that source had paused are resumed automatically (the card's
    "resume on cap raise" requirement). Returns the updated settings dict.
    """
    if isinstance(cap_bytes, bool) or not isinstance(cap_bytes, int):
        raise ValueError("cap_bytes must be an integer")
    if cap_bytes < 0:
        raise ValueError("cap_bytes must be >= 0 (0 disables the cap)")

    affected: str | None = None
    if key is None:
        await store._set_setting_raw(SOURCE_CAP_DEFAULT_KEY, str(cap_bytes))
        affected = ""  # default changed: every source may be affected
    else:
        overrides = await _get_overrides(store)
        if cap_bytes <= 0:
            overrides.pop(key, None)
        else:
            overrides[key] = cap_bytes
        await store._set_setting_raw(
            SOURCE_CAP_OVERRIDES_KEY, json.dumps(overrides, sort_keys=True)
        )
        affected = key
    await store._db.commit()

    if storage_dir is not None and affected is not None:
        await resume_paused_for_source(store, storage_dir, changed_key=affected)
    return await get_source_cap_settings(store)


# ---------------------------------------------------------------------------
# Per-source cap status + enforcement
# ---------------------------------------------------------------------------


async def per_source_cap_status(store: Any, item: dict) -> dict:
    """Return the per-source cap status for one item: the cap that applies to
    its source, the source's current bytes, and whether that source is paused
    at its cap."""
    key = source_key(item.get("kind", ""), item.get("source_url", "") or "")
    overrides = await _get_overrides(store)
    default = await _get_default_cap(store)
    cap = overrides.get(key, default)
    used = await source_bytes(store, key)
    paused = bool(cap is not None and cap > 0 and used >= cap)
    return {
        "source_key": key,
        "cap_bytes": cap,
        "source_bytes": used,
        "paused_at_cap": paused,
    }


def _pause_result(status: dict) -> dict:
    return {
        "status": "paused",
        "reason": "source_cap",
        "source_key": status["source_key"],
        "cap_bytes": status["cap_bytes"],
        "source_bytes": status["source_bytes"],
    }


async def enforce_source_cap(
    store: Any,
    item: dict,
    create_job: bool = True,
) -> dict | None:
    """Enforce the per-source cap for one item. Returns a pause result dict
    when the item's source is at its cap (and a paused job is recorded when
    ``create_job``), else None.

    The GLOBAL cap is enforced by the caller first (unchanged behaviour); this
    only adds the per-source layer on top.
    """
    status = await per_source_cap_status(store, item)
    if not status["paused_at_cap"]:
        return None
    if create_job:
        item_id = item.get("id", "")
        if item_id:
            job_id = await store.create_job(item_id, "heavy_download")
            await store.update_job(
                job_id,
                state="paused",
                error=(
                    f"Source cap reached for {status['source_key']}: "
                    f"{status['source_bytes']} of {status['cap_bytes']} bytes "
                    f"used; download paused."
                ),
            )
    logger.info(
        "Per-source cap pause: source=%s %s/%s bytes",
        status["source_key"], status["source_bytes"], status["cap_bytes"],
    )
    return _pause_result(status)


# ---------------------------------------------------------------------------
# Resume on cap raise
# ---------------------------------------------------------------------------


async def _paused_items_for_source(store: Any, key: str | None) -> list[dict]:
    """Items whose newest heavy_download job is paused and that belong to
    source ``key`` (or, when ``key`` is empty/None, every paused item, because
    the global default cap changed)."""
    rows = await store._db.execute_fetchall(
        """SELECT li.id, li.kind, li.source_url,
                  lj.state, lj.created_at
           FROM library_items li
           JOIN library_jobs lj ON lj.item_id = li.id
           WHERE lj.stage = 'heavy_download' AND lj.state = 'paused'"""
    )
    out: list[dict] = []
    seen: set[str] = set()
    for item_id, kind, source_url, state, created in sorted(
        rows, key=lambda r: r[4]
    ):
        if item_id in seen:
            continue
        if key:
            if source_key(kind, source_url or "") != key:
                continue
        seen.add(item_id)
        out.append({"id": item_id, "kind": kind, "source_url": source_url})
    return out


async def resume_paused_for_source(
    store: Any,
    storage_dir: Any,
    changed_key: str | None = None,
) -> list[dict]:
    """Resume heavy downloads paused at a per-source cap.

    Called automatically when a cap is raised or cleared (``set_source_cap``
    with a ``storage_dir``). ``changed_key`` is the source whose cap changed;
    an empty string means the global default changed (resume every paused
    item). Returns the list of resumed item dicts.

    Re-running the heavy pipeline is the resume: ``run_heavy_pipeline``
    re-checks the cap, so an item that is now under its cap downloads and its
    job moves out of ``paused``; one that is still over stays paused.
    """
    from tinyagentos.library_pipeline import run_heavy_pipeline

    items = await _paused_items_for_source(store, changed_key or None)
    resumed: list[dict] = []
    for item in items:
        try:
            result = await run_heavy_pipeline(
                store, item["id"], storage_dir, quality="",
            )
        except Exception:
            logger.exception("Resume failed for item %s", item["id"])
            continue
        if result is not None and result.get("status") != "paused":
            # The re-run created a fresh job and moved the download forward;
            # supersede the stale paused job so the item's history reads
            # paused -> resumed -> done instead of leaving 'paused' behind.
            await _supersede_paused_jobs(store, item["id"])
            resumed.append(item)
    if resumed:
        logger.info("Resumed %d paused download(s) after cap change", len(resumed))
    return resumed


async def _supersede_paused_jobs(store: Any, item_id: str) -> None:
    """Mark an item's paused heavy_download jobs as 'resumed' so a completed
    resume does not leave a stale 'paused' job in the item's history."""
    jobs = await store.get_item_jobs(item_id)
    for job in jobs:
        if job["stage"] == "heavy_download" and job["state"] == "paused":
            await store.update_job(job["id"], state="resumed")