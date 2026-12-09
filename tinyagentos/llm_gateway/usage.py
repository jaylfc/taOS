"""Per-app token usage accounting for the in-process gateway.

An append-only account of the tokens each installing app's gateway keys
consume, keyed by app id (the key's ``bound_to``) plus the model. Not a
billing system: it only records what an app used so operators can reconcile
per-app consumption. Best-effort: a store failure never fails the request
that triggered it, and the plaintext key is never recorded.
"""
from __future__ import annotations

import logging
import sqlite3
import time
from pathlib import Path

logger = logging.getLogger(__name__)

_SCHEMA = """
CREATE TABLE IF NOT EXISTS app_usage (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    app_id TEXT NOT NULL,
    model TEXT NOT NULL,
    prompt_tokens INTEGER NOT NULL DEFAULT 0,
    completion_tokens INTEGER NOT NULL DEFAULT 0,
    total_tokens INTEGER NOT NULL DEFAULT 0,
    recorded_at REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_app_usage_app ON app_usage(app_id, recorded_at);
"""


def _connect(data_dir: str | Path) -> sqlite3.Connection:
    path = Path(data_dir) / ".llm_gateway_usage.db"
    conn = sqlite3.connect(str(path))
    conn.executescript(_SCHEMA)
    conn.commit()
    return conn


def record_app_usage(
    app_id: str,
    model: str,
    prompt_tokens: int,
    completion_tokens: int,
    *,
    data_dir: str | Path | None = None,
) -> None:
    """Record one completed call's token usage for app ``app_id``.

    Silent on any store error: accounting must never break a request.
    """
    if data_dir is None or not app_id or not model:
        return
    try:
        conn = _connect(data_dir)
    except (OSError, sqlite3.Error):
        logger.warning("llm_gateway: usage store unavailable; not recording app %s", app_id)
        return
    try:
        total = max(0, int(prompt_tokens or 0)) + max(0, int(completion_tokens or 0))
        conn.execute(
            "INSERT INTO app_usage (app_id, model, prompt_tokens, completion_tokens, "
            "total_tokens, recorded_at) VALUES (?, ?, ?, ?, ?, ?)",
            (app_id, model, max(0, int(prompt_tokens or 0)),
             max(0, int(completion_tokens or 0)), total, time.time()),
        )
        conn.commit()
    except (OSError, sqlite3.Error):
        logger.warning("llm_gateway: usage record failed for app %s", app_id, exc_info=True)
    finally:
        conn.close()
