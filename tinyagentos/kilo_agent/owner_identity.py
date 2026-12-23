"""Who commits in a Kilo / Grok Build agent's container: the taOS person who
owns the agent.

The owner is the registry record's ``user_id``. An agent nobody owns, and an
account with nothing usable in it, get a neutral identity so a deploy still
works. No real person is ever a fallback.
"""
from __future__ import annotations

import json
import logging
import re
import sqlite3
import unicodedata
from dataclasses import dataclass
from pathlib import Path

logger = logging.getLogger(__name__)

NEUTRAL_NAME = "taOS user"
# .invalid is reserved (RFC 2606): these addresses can never be anyone's.
NEUTRAL_DOMAIN = "taos.invalid"
NEUTRAL_EMAIL = f"owner@{NEUTRAL_DOMAIN}"

# Git drops these from both ends of a name or address when it builds a commit
# identity (which of them varies by version). Dropping them here keeps the
# string the hooks compare equal to the one git writes.
_GIT_STRIPS = " .,:;\"'\\"
# Control characters, surrogates, line and paragraph separators.
_REFUSED_CATEGORIES = {"Cc", "Cs", "Zl", "Zp"}


@dataclass(frozen=True)
class GitOwner:
    name: str = NEUTRAL_NAME
    email: str = NEUTRAL_EMAIL


def _dropped_at_ends(char: str) -> bool:
    return char.isspace() or char in _GIT_STRIPS


def clean_ident(value: object) -> str | None:
    """*value* trimmed as git would write it, or None when it cannot be used."""
    if not isinstance(value, str):  # a stored profile field can be any JSON value
        return None
    text = value.strip()
    if any(c in "<>" or unicodedata.category(c) in _REFUSED_CATEGORIES for c in text):
        return None
    # Together, not one after the other: dropping a full stop can bare a no-break
    # space, and cleaning a clean value must change nothing.
    start, end = 0, len(text)
    while start < end and _dropped_at_ends(text[start]):
        start += 1
    while end > start and _dropped_at_ends(text[end - 1]):
        end -= 1
    return text[start:end] or None


def git_owner(full_name: str = "", username: str = "", email: str = "",
              account_id: str = "") -> GitOwner:
    """The git identity for an account: full name, else username; the account's
    address, else a no-reply one made from the account id."""
    name = clean_ident(full_name) or clean_ident(username) or NEUTRAL_NAME
    address = clean_ident(email)
    if not address or "@" not in address or any(c.isspace() for c in address):
        uid = re.sub(r"[^A-Za-z0-9_-]", "", account_id or "")
        address = f"user-{uid}@{NEUTRAL_DOMAIN}" if uid else NEUTRAL_EMAIL
    return GitOwner(name, address)


def _from_record(record: dict | None) -> GitOwner:
    record = record or {}
    return git_owner(record.get("full_name", ""), record.get("username", ""),
                     record.get("email", ""), record.get("id", ""))


def owner_for_user(auth, user_id: str | None) -> GitOwner:
    """The identity of account *user_id*; neutral when there is no such account."""
    return _from_record(auth.get_user_by_id(user_id) if auth and user_id else None)


async def owner_of_agent(app_state, canonical_id: str | None) -> GitOwner:
    """The identity of the person the registry says owns *canonical_id*."""
    registry = getattr(app_state, "agent_registry", None)
    record = None
    if registry is not None and canonical_id:
        try:
            record = await registry.get(canonical_id)
        except Exception as exc:  # noqa: BLE001 - a failed lookup must not fail the deploy
            logger.warning("owner of %s unknown (%s): neutral git identity",
                           canonical_id, type(exc).__name__)
    # A suspended or revoked identity is nobody's, as in resolve_agent_owner.
    active = record is not None and record.get("status") == "active"
    return owner_for_user(getattr(app_state, "auth", None),
                          record.get("user_id") if active else None)


def owner_from_data_dir(data_dir: Path | None, canonical_id: str | None) -> GitOwner:
    """``owner_of_agent`` for a command-line tool: reads the controller's stores
    without opening them for writing."""
    if not canonical_id or not data_dir:
        return GitOwner()
    try:
        database = (Path(data_dir) / "agent_registry.db").resolve().as_uri()
        db = sqlite3.connect(f"{database}?mode=ro", uri=True)
        try:
            row = db.execute("SELECT user_id FROM agent_registry"
                             " WHERE canonical_id = ? AND status = 'active'",
                             (canonical_id,)).fetchone()
        finally:
            db.close()
        users = json.loads((Path(data_dir) / ".auth_user.json").read_text())["users"]
    except (OSError, ValueError, KeyError, sqlite3.Error) as exc:
        logger.warning("owner of %s unknown (%s): neutral git identity",
                       canonical_id, type(exc).__name__)
        return GitOwner()
    user_id = row[0] if row else None
    return _from_record(next((u for u in users if user_id and u.get("id") == user_id), None))
