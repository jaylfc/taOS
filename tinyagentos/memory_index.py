"""The memory_index routine: re-index what really lacks an index (tsk-phzxwl).

A routine must not say "ok" when it did not do the thing. This walks every
knowledge item that really lacks an index, embeds it through the ingest
pipeline's own embed call (never a second embedding path), and RECORDS that it
is done, so the next run has nothing to redo. It leaves items that are being
worked on ("processing") alone, and answers truthfully when there is nothing to
do or the memory service is not set up.

Index state lives in the item's metadata (``embedded_at`` and ``embedded_hash``),
the store's existing persistence channel: knowledge_store.py is pinned by the
file-size ratchet, so a new column would need a lead-approved baseline refresh.
Metadata needs no migration and works on an existing database, which the
upgrade test proves.

Round 3 (lead msg 17389):

- Point 5: only this routine's own key is written, in ONE SQL statement
  (json_set), so a metadata change made meanwhile is not lost. updated_at is
  not touched: indexing is no change of the item.
- Point 6: ``embedded_at`` alone proved one embed ever happened, not that
  today's words are. A hash of exactly what was embedded (title + content) is
  recorded and compared, so an item whose words changed is indexed again, and
  an item that changed DURING an embed is taken again on the next run (the
  recorded hash is the old words'). An item with no recorded hash has no proof
  its words are indexed, so it is indexed again.
"""
from __future__ import annotations

import hashlib
import logging
import time

logger = logging.getLogger(__name__)

PAGE_SIZE = 500
_INDEXED_KEY = "embedded_at"
_HASH_KEY = "embedded_hash"


def _words_hash(title: str, content: str) -> str:
    """A hash of exactly the words that were embedded (title + content)."""
    return hashlib.sha256(f"{title}\n\n{content}".encode("utf-8")).hexdigest()


# Public alias: tests and tools use this to say which words an item holds.
content_hash = _words_hash


def _needs_index(item: dict) -> bool:
    """True when the item really lacks an index and this routine can fix it.

    "processing" means it is being worked on right now: leave it alone. An item
    whose recorded hash matches today's words is already indexed: leave it
    alone. An item with no recorded hash has no proof its words are indexed, so
    it needs one. An item with no content cannot be embedded: leave it alone
    (and never mark it). Everything else needs an index.
    """
    if item.get("status") == "processing":
        return False
    meta = item.get("metadata") or {}
    if meta.get(_HASH_KEY) == _words_hash(
        item.get("title") or "", item.get("content") or ""
    ):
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


async def _record_indexed(store, item_id: str, title: str, content: str) -> None:
    """Record that exactly these words are indexed, in ONE statement.

    Only this routine's own keys are written (json_set), so a metadata change
    made meanwhile survives, and updated_at is not touched: indexing is no
    change of the item (round 3, point 5).
    """
    assert store._db is not None
    now = time.time()
    await store._db.execute(
        "UPDATE knowledge_items SET metadata = json_set(metadata, ?, ?, ?, ?)"
        " WHERE id = ?",
        (f"$.{_INDEXED_KEY}", now, f"$.{_HASH_KEY}",
         _words_hash(title, content), item_id),
    )
    await store._db.commit()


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
            title = item.get("title") or ""
            content = item.get("content") or ""
            try:
                failed = await pipeline._embed(item["id"], title, content)
            except Exception as exc:  # noqa: BLE001 - the result is what the person sees
                failures += 1
                logger.warning("memory_index: embed failed for %s: %s", item["id"], exc)
                continue
            if failed:
                failures += failed
                continue
            # Record that exactly these words are indexed. If the item changed
            # during the embed, the recorded hash is the OLD words', so the next
            # run takes it again (round 3, point 6).
            await _record_indexed(store, item["id"], title, content)
            indexed += 1
        if len(page) < PAGE_SIZE:
            break

    if failures:
        return {"status": "failed", "indexed": indexed,
                "reason": f"{failures} chunk(s) failed to embed or clear"}
    if indexed == 0:
        return {"status": "ok", "indexed": 0, "reason": "nothing to do: every item is indexed"}
    return {"status": "ok", "indexed": indexed, "reason": f"indexed {indexed} item(s)"}


async def reindex_unindexed_pipeline(pipeline) -> dict:
    """Re-index via the pipeline's own store: the public entry point.

    The lead's ruling (msg 17389): the body stays here, no baseline change;
    knowledge_ingest.py is pinned by the file-size ratchet.
    """
    return await reindex_unindexed(pipeline, pipeline._store)