"""@mention parser for multi-agent chat routing.

Produces a MentionSet describing which agents a message directly addresses.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

_MENTION_RE = re.compile(r"(?<![A-Za-z0-9_])@([A-Za-z0-9_-]+)(?![A-Za-z0-9_])")
_SPECIAL_ALL = "all"
_SPECIAL_HUMANS = "humans"


@dataclass(frozen=True)
class MentionSet:
    explicit: tuple[str, ...]
    all: bool
    humans: bool


def parse_mentions(
    text: str, members: list[str], aliases: dict[str, str] | None = None
) -> MentionSet:
    """*aliases* maps other names (lower case) to the member they address."""
    if not text:
        return MentionSet(explicit=(), all=False, humans=False)
    canonical_members = {m.lower() for m in members}
    raw = [m.group(1).lower() for m in _MENTION_RE.finditer(text)]
    has_all = _SPECIAL_ALL in raw
    has_humans = _SPECIAL_HUMANS in raw
    explicit = set()
    for name in raw:
        if name in (_SPECIAL_ALL, _SPECIAL_HUMANS):
            continue
        if name in canonical_members:
            explicit.add(name)
        elif aliases and name in aliases:
            explicit.add(aliases[name].lower())
    return MentionSet(
        explicit=tuple(sorted(explicit)),
        all=has_all,
        humans=has_humans,
    )
