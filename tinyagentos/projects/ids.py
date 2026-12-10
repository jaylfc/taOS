from __future__ import annotations

import re
import secrets
import time

ID_PREFIXES = ("prj", "tsk", "cmt", "rel", "cve", "dec", "doc", "ent", "lst", "rev", "cs", "rtn", "elm", "note", "str", "crq", "cki", "evt")
_ALPHABET = "abcdefghijklmnopqrstuvwxyz234567"


def new_id(prefix: str) -> str:
    if prefix not in ID_PREFIXES:
        raise ValueError(f"unknown id prefix: {prefix}")
    suffix = "".join(secrets.choice(_ALPHABET) for _ in range(6))
    return f"{prefix}-{suffix}"


def _project_stem(slug: str) -> str:
    stem = slug.lower()
    stem = re.sub(r"[^a-z0-9-]", "", stem)
    stem = stem.strip("-")
    return stem[:20]


def friendly_project_id(slug: str, now: float | None = None) -> str:
    """Generate a human-readable project ID from a slug and creation date.

    Returns prj-{stem}-{ddmmyy} where:
    - stem is the slug lower-cased, keeping only [a-z0-9-], trimmed of
      leading/trailing hyphens, cut to 20 chars.
    - ddmmyy is the creation DAY in UTC as DDMMYY (e.g. 081226 for
      2026-12-08; tsk-2r3uiy replaced the older yymm form so the id carries
      the full creation date, per the owner ask of 2026-12-08).

    If the stem is empty, falls back to a random ID. Existing ids are never
    rewritten: only new projects get this format (ids are immutable).
    """
    if now is None:
        now = time.time()
    stem = _project_stem(slug)
    if not stem:
        return new_id("prj")
    ddmmyy = time.strftime("%d%m%y", time.gmtime(now))
    return f"prj-{stem}-{ddmmyy}"


def project_id_collision_sequence(slug: str, now: float | None = None) -> list[str]:
    """Candidate ids for a same-day id clash, in order (tsk-2r3uiy).

    Yields prj-{stem}-{ddmmyy}-2, -3, ... up to -99, then random
    prj-xxxxxx fallbacks. The store feeds this to _insert_with_retry's
    new_id_fn so a clash keeps the readable form instead of dropping to a
    random id. An empty stem has no readable sequence, so it is random only.
    """
    if now is None:
        now = time.time()
    stem = _project_stem(slug)
    if not stem:
        return [new_id("prj") for _ in range(5)]
    ddmmyy = time.strftime("%d%m%y", time.gmtime(now))
    seq = [f"prj-{stem}-{ddmmyy}-{n}" for n in range(2, 100)]
    seq.extend(new_id("prj") for _ in range(5))
    return seq


def project_id_retry_fn(slug: str, now: float | None = None):
    """new_id_fn for ProjectStore's insert-with-retry that keeps the readable date form.

    Walks prj-{stem}-{ddmmyy}-2, -3, ... first, then random prj-xxxxxx fallbacks.
    The insert retry calls it once per UNIQUE clash, so the sequence is consumed in order.
    """
    seq = iter(project_id_collision_sequence(slug, now))
    return lambda: next(seq)
