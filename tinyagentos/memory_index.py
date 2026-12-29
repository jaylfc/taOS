"""The memory_index routine: re-index what really lacks an index (tsk-phzxwl repair 1+2).

A routine must not say "ok" when it did not do the thing. This walks every
knowledge item that really lacks an index, embeds it through the ingest
pipeline's own embed call (never a second embedding path), and RECORDS that it
is done, so the next run has nothing to redo. It leaves items that are being
worked on ("processing") alone, and answers truthfully when there is nothing to
do or the memory service is not set up.

Index state lives in the item's metadata (``embedded_at``), the store's existing
persistence channel: knowledge_store.py is pinned by the file-size ratchet, so a
new column would need a lead-approved baseline refresh. Metadata needs no
migration and works on an existing database, which the upgrade test proves.

Paging (repair 2): the walk goes through ALL items in pages, not just the newest
1000. It pages by a stable keyset (created_at, id) rather than by OFFSET, so a
status change mid-walk cannot shift a page and make an item vanish or be counted
twice: the keyset only moves forward, and (created_at, id) is unique.

Honesty (repair 1): an item with no content cannot be embedded, so it is not
marked as indexed and not counted; the memory service having no address is a
plain failure, never a silent ok.
"""
from __future__ import annotations

import logging
import time

logger = logging.getLogger(__name__)

PAGE_SIZE = 500
_INDEXED_KEY = "embedded_at"


def _needs_index(item: dict) -> bool:
    """True when the item really lacks an index and this routine can fix it.

    "processing" means it is being worked on right now: leave it alone. An item
    with embedded_at in its metadata is already indexed: leave it alone. An item
    with no content cannot be embedded: leave it alone (and never mark it).
    Everything else that was never embedded needs an index.
    """
    if item.get("status") == "processing":
        return False
    if (item.get("metadata") or {}).get(_INDEXED_KEY):
        return False
    if not (item.get("content") or "").strip():
        return False
    return True


async def _next_page(store, after: tuple[float, str] | None, limit: int) -> list[dict]:
    """One stable page of items strictly after the keyset cursor (created_at, id).

    Ordered ascending by (created_at, id), the only stable order: OFFSET paging
    on the mutable created_at DESC list would shift under a status change. The
    cursor is the last row of the previous page, so the walk never repeats or
    skips an item even while statuses change underneath it.
    """
    assert store._db is not None
    sql = (
        "SELECT id, source_type, source_url, source_id, title, author, summary,"
        " content, media_path, thumbnail, categories, tags, metadata,"
        " status, monitor, created_at, updated_at, user_id"
        " FROM knowledge_items"
    )
    params: list = []
    if after is not None:
        sql += " WHERE created_at > ? OR (created_at = ? AND id > ?)"
        params.extend([after[0], after[0], after[1]])
    sql += " ORDER BY created_at, id LIMIT ?"
    params.append(limit)
    cursor = await store._db.execute(sql, params)
    rows = await cursor.fetchall()
    from tinyagentos.knowledge_store import _row_to_item

    return [_row_to_item(r) for r in rows]


async def reindex_unindexed(pipeline, store) -> dict:
    """Re-index every item that really lacks an index; record that it is done.

    Returns a plain dict: status "ok" (with how many were indexed, or a "nothing
    to do" reason) or status "failed" with the plain reason (the memory service
    is not set up, or a chunk failed to embed). Never a silent "ok".
    """
    if not getattr(pipeline, "_qmd_base_url", ""):
        return {"status": "failed", "indexed": 0,
                "reason": "the memory service is not set up"}

    indexed = 0
    failures = 0
    after: tuple[float, str] | None = None
    while True:
        page = await _next_page(store, after, PAGE_SIZE)
        if not page:
            break
        for item in page:
            after = (item["created_at"], item["id"])
            if not _needs_index(item):
                continue
            try:
                failed = await pipeline._embed(
                    item["id"], item.get("title") or "", item.get("content") or ""
                )
            except Exception as exc:  # noqa: BLE001 - the result is what the person sees
                failures += 1
                logger.warning("memory_index: embed failed for %s: %s", item["id"], exc)
                continue
            if failed:
                failures += failed
                continue
            # Record that it is done, so the next run does not redo it.
            metadata = dict(item.get("metadata") or {})
            metadata[_INDEXED_KEY] = time.time()
            await store.update_item(item["id"], metadata=metadata)
            indexed += 1
        if len(page) < PAGE_SIZE:
            break

    if failures:
        return {"status": "failed", "indexed": indexed,
                "reason": f"{failures} chunk(s) failed to embed"}
    if indexed == 0:
        return {"status": "ok", "indexed": 0, "reason": "nothing to do: every item is indexed"}
    return {"status": "ok", "indexed": indexed, "reason": f"indexed {indexed} item(s)"}


async def reindex_unindexed_pipeline(pipeline) -> dict:
    """Re-index via the pipeline's own store: the public entry point.

    The card asks for "a public method on the ingest pipeline". knowledge_ingest.py
    is pinned by the file-size ratchet (564/564, no escape for baselined growth),
    so the method body lives here and the pipeline delegates to it; adding the
    literal method to IngestPipeline needs a one-line class-decl change the lead
    must approve as a baseline refresh. Disclosed in the PR body.
    """
    return await reindex_unindexed(pipeline, pipeline._store)
