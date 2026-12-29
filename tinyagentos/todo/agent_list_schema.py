"""Schema, constants and small helpers for the agent list store (tsk-gs5qe4).

Kept separate from :mod:`tinyagentos.todo.agent_list_store` so both files stay
under the project's 300-line file rule. The store is the only master for the
agent lists; these tables live in the SAME database file as TodoStore (todo.db).
"""

from __future__ import annotations

import secrets

_ALPHABET = "abcdefghijklmnopqrstuvwxyz234567"

# The five states an item can be in.
STATES = ("open", "working", "asks", "done", "dropped")

# Bounds from the card: proof and reason are 1..4000, asked up to 20000.
PROOF_MAX = 4000
REASON_MAX = 4000
ASKED_MAX = 20000


def new_id(prefix: str) -> str:
    suffix = "".join(secrets.choice(_ALPHABET) for _ in range(8))
    return f"{prefix}-{suffix}"


def row(cursor_desc, raw) -> dict:
    return dict(zip([c[0] for c in cursor_desc], raw))


class ConflictError(Exception):
    """A change was based on a stale version. Carries the present item."""

    def __init__(self, item: dict):
        super().__init__("version conflict")
        self.item = item


AGENT_LIST_SCHEMA = """
CREATE TABLE IF NOT EXISTS agent_list_items (
    id          TEXT PRIMARY KEY,
    agent_id    TEXT NOT NULL,
    text        TEXT NOT NULL DEFAULT '',
    asked       TEXT NOT NULL DEFAULT '',
    state       TEXT NOT NULL DEFAULT 'open',
    proof       TEXT,
    reason      TEXT,
    project_id  TEXT,
    position    INTEGER NOT NULL DEFAULT 0,
    added_by    TEXT NOT NULL DEFAULT '',
    card_id     TEXT,
    question_id TEXT,
    version     INTEGER NOT NULL DEFAULT 1,
    created_at  REAL NOT NULL,
    updated_at  REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_agent_list_items_agent
    ON agent_list_items(agent_id, position);
CREATE INDEX IF NOT EXISTS idx_agent_list_items_project
    ON agent_list_items(project_id);

CREATE TABLE IF NOT EXISTS agent_list_history (
    id          TEXT PRIMARY KEY,
    item_id     TEXT NOT NULL,
    version     INTEGER NOT NULL,
    who         TEXT NOT NULL DEFAULT '',
    changed_at  REAL NOT NULL,
    what        TEXT NOT NULL DEFAULT '{}',
    UNIQUE(item_id, version)
);
CREATE INDEX IF NOT EXISTS idx_agent_list_history_item
    ON agent_list_history(item_id, version);
"""
