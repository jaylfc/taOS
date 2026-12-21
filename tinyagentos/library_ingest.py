"""Background ingest of one Library item, and the helpers the ingest route uses."""

from __future__ import annotations

import logging
from pathlib import Path

from tinyagentos.library_collections import handoff_to_collections
from tinyagentos.library_pipeline import run_pipeline

logger = logging.getLogger(__name__)


async def _ingest_task(app, item_id: str, store, storage_dir: Path) -> None:
    """Background task: run pipeline + collections handoff for an item.

    Never raises — always leaves the item in a terminal status.
    """
    try:
        await run_pipeline(store, item_id, storage_dir)
    except Exception:
        logger.exception("Library ingest pipeline crashed for item %s", item_id)
        await store.update_item_status(item_id, "error")
        return

    # Auto-download: check matching rules with auto_download=True
    try:
        item = await store.get_item(item_id)
        if item and item.get("source_url"):
            rules = await store.match_rules(item["source_url"])
            for rule in rules:
                if rule.get("auto_download"):
                    from tinyagentos.library_pipeline import run_heavy_pipeline

                    quality = rule.get("quality", "") or "720"
                    logger.info(
                        "Auto-download triggered for item %s by rule %s (quality=%s)",
                        item_id, rule["id"], quality,
                    )
                    await run_heavy_pipeline(
                        store, item_id, storage_dir, quality=quality,
                    )
                    break  # First matching auto-download rule wins
    except Exception:
        logger.exception("Auto-download check failed for item %s", item_id)

    # Collections handoff after successful pipeline
    try:
        collections_dir = storage_dir.parent / "collections"
        config = getattr(app.state, "config", None)
        taosmd_url = getattr(config, "memory_url", None) if config else None
        taosmd_admin_token = None
        secrets = getattr(app.state, "secrets", None)
        if secrets:
            secret = await secrets.get("taosmd-admin-token")
            if secret:
                taosmd_admin_token = secret["value"]
        indexed = await handoff_to_collections(
            store, item_id, collections_dir,
            taosmd_url=taosmd_url,
            taosmd_admin_token=taosmd_admin_token,
        )
        if indexed > 0:
            logger.info(
                "Collections handoff indexed %d file(s) for item %s",
                indexed, item_id,
            )
        else:
            logger.debug(
                "Collections handoff indexed 0 files for item %s "
                "(no text artifacts or taosmd unavailable)",
                item_id,
            )
    except Exception:
        logger.exception("Collections handoff failed for item %s", item_id)


def _sanitise_filename(name: str) -> str:
    """Strip path separators and null bytes from a filename."""
    name = name.replace("/", "_").replace("\\", "_").replace("\x00", "")
    # Also prevent double-dots for path traversal
    name = name.replace("..", "_")
    return name or "unnamed"


def _detect_kind_from_filename(filename: str, content_type: str | None = None) -> str:
    """Detect kind from filename and optional MIME type."""
    from tinyagentos.library_pipeline import detect_kind
    return detect_kind(file_path=filename, content_type=content_type or "")


def _detect_kind_from_url(url: str) -> str:
    """Detect kind from URL pattern."""
    from tinyagentos.library_pipeline import detect_kind
    return detect_kind(source_url=url)
