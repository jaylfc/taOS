"""Clearing an item's old chunks from the memory service before a re-embed."""
from __future__ import annotations

import logging

logger = logging.getLogger(__name__)


async def clear_old_chunks(http_client, qmd_base_url: str, item_id: str) -> int:
    """Delete the chunks of a previous run, so re-embedding (after an update or
    an algorithm change) leaves no orphans behind.

    Returns 1 when they could not be cleared and a later try can help, else 0.
    Never raises: the caller goes on to embed the new chunks either way.
    """
    try:
        resp = await http_client.post(
            f"{qmd_base_url}/delete-chunk",
            json={
                "collection": "knowledge",
                "path": f"knowledge/{item_id}",
            },
            timeout=30,
        )
        if 200 <= resp.status_code < 300:
            return 0
        logger.warning("QMD delete-chunk failed for item %s: %s", item_id, resp.status_code)
        # 404: a qmd without the endpoint. 400: an older qmd that clears by hash
        # only. A retry fixes neither, so neither may fail the run for good.
        return int(resp.status_code not in (400, 404))
    except Exception as exc:
        logger.warning("QMD delete-chunk failed for item %s: %s", item_id, exc)
        return 1
