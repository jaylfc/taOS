"""Schema, constants and validation for the per-person agent view (tsk-ply434).

Kept separate from the store so the SQL and the value rules can be read and
tested on their own. The store imports these; the route imports the cleaners
and maps AgentViewError to 400.
"""

from __future__ import annotations

import re
import unicodedata

COLOURS = frozenset("red orange yellow green teal blue purple pink brown grey".split())

MAX_LABELS_PER_PERSON = 50
MAX_LABELS_PER_AGENT = 5
MAX_SHOWN_NAME = 40
MAX_GROUP_NAME = 24
MAX_LABEL_TEXT = 16

# Control characters, bidi/formatting overrides, and lone surrogates. The view
# REFUSES these (400) rather than stripping them, unlike the bio field.
_CONTROL_OR_BIDI_RE = re.compile(
    "[\x00-\x1f\x7f-\x9f\u061c\u200b-\u200f\u202a-\u202e\u2060-\u2064\u2066-\u206f\ud800-\udfff]"
)


class AgentViewError(ValueError):
    """A value is invalid. The route maps this to 400."""


class StaleRevision(Exception):
    """The layout revision is not the current one. The route answers 409."""


class ViewNotFound(Exception):
    """A group or label is missing, or it belongs to someone else. The route answers 404."""


def clean_text(value: str, max_len: int, field: str) -> str:
    """Trim, validate, and normalise a user-supplied text field.

    Returns the trimmed string. Raises AgentViewError when the trimmed value is
    empty (callers use the empty result to clear the field) or when it violates
    the length or control/bidi rules.
    """
    if value is None:
        return ""
    text = unicodedata.normalize("NFC", str(value))
    if _CONTROL_OR_BIDI_RE.search(text):
        raise AgentViewError(f"{field} must not contain control or bidirectional formatting characters")
    stripped = text.strip()
    if len(stripped) > max_len:
        raise AgentViewError(f"{field} is at most {max_len} characters")
    return stripped


def clean_colour(value: str | None) -> str:
    """Validate a colour name against the fixed list (or empty)."""
    if value is None:
        return ""
    colour = str(value).strip().lower()
    if colour == "":
        return ""
    if colour not in COLOURS:
        raise AgentViewError("colour must be one of: " + ", ".join(sorted(COLOURS)))
    return colour


SCHEMA = """
CREATE TABLE IF NOT EXISTS agent_view (
    user_id TEXT NOT NULL,
    agent_id TEXT NOT NULL,
    shown_name TEXT,
    colour TEXT DEFAULT '',
    group_id INTEGER,
    position INTEGER,  -- NULL: never arranged, shown after the arranged ones
    hidden INTEGER NOT NULL DEFAULT 0,
    updated_at INTEGER NOT NULL,
    PRIMARY KEY (user_id, agent_id)
);
CREATE TABLE IF NOT EXISTS agent_view_group (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id TEXT NOT NULL,
    name TEXT NOT NULL,
    colour TEXT DEFAULT '',
    position INTEGER NOT NULL DEFAULT 0,
    collapsed INTEGER NOT NULL DEFAULT 0,
    updated_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS agent_view_label (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id TEXT NOT NULL,
    text TEXT NOT NULL,
    colour TEXT DEFAULT '',
    position INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS agent_view_agent_label (
    user_id TEXT NOT NULL,
    agent_id TEXT NOT NULL,
    label_id INTEGER NOT NULL,
    PRIMARY KEY (user_id, agent_id, label_id),
    FOREIGN KEY (label_id) REFERENCES agent_view_label(id) ON DELETE CASCADE
);
CREATE TABLE IF NOT EXISTS agent_view_meta (
    user_id TEXT PRIMARY KEY,
    revision INTEGER NOT NULL DEFAULT 0
);
"""
