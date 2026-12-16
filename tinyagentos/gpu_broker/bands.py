"""Priority bands and the order of the waiting line (router-queue design, section 8).

Order key: ``(tier, effective band, priority, per-person turn, arrival)``, lowest first.

- Band 0 is a person waiting live on their own task; nothing else may enter it.
- Aging: a waiting job moves up one band per ``aging_after_s`` (band 4 uses
  ``aging_after_maintenance_s`` for its first step), never into band 0.
- Past ``max_wait_s`` a job sorts ahead of every band but band 0 (the tier).
- Priority is lower-first and may be negative (bump to front sends ``min - 1``).
- People take turns: within one band and priority, each person's n-th waiting
  job ranks after every other person's (n-1)-th.
"""
from __future__ import annotations

from dataclasses import dataclass

BANDS = (0, 1, 2, 3, 4)
LIVE, WATCHED, APP, AGENT, MAINTENANCE = BANDS
WAITING = ("queued", "blocked")


def default_band(*, live_person: bool, agent: str | None, chat_ref: str | None) -> int:
    """A job's band when the caller names none: watched work is band 1, background band 3."""
    if agent:
        return WATCHED if chat_ref else AGENT
    return WATCHED if live_person else AGENT


def stored_band(job: dict) -> int:
    """The job's own band; rows written before bands existed get their default."""
    if job.get("band") is not None:
        return int(job["band"])
    return default_band(live_person=False, agent=job.get("agent"), chat_ref=job.get("chat_ref"))


def is_live_person(*, user_id: str | None, via: str | None, agent_name: str | None, owner: str | None) -> bool:
    """Only the job's own person, signed in to a live session (not an agent or a host token)."""
    return bool(user_id) and via == "session" and not agent_name and user_id == owner


def aged_band(band: int, waited_s: float, aging_after_s: float, aging_after_maintenance_s: float) -> int:
    """The band after aging. Band 0 and band 1 never move; nothing ages into band 0."""
    eff, left = band, max(0.0, waited_s)
    while eff > WATCHED:
        step = aging_after_maintenance_s if eff >= MAINTENANCE else aging_after_s
        if step <= 0 or left < step:
            break
        left -= step
        eff -= 1
    return eff


@dataclass(frozen=True)
class Placed:
    """Where a waiting job stands: its band after aging and its place in its card's line."""
    band: int
    aged: bool
    overdue: bool
    position: int
    lane: str  # the card it waits for ("" while unknown)


def order(jobs: list[dict], now: float, cfg, lanes: dict[str, str] | None = None) -> list[tuple[dict, Placed]]:
    """Sort waiting jobs into run order and number them per card lane."""
    lanes = lanes or {}
    rows = []
    for j in jobs:
        band = stored_band(j)
        waited = now - float(j["created_at"])
        eff = aged_band(band, waited, cfg.aging_after_s, cfg.aging_after_maintenance_s)
        overdue = band != LIVE and cfg.max_wait_s > 0 and waited >= cfg.max_wait_s
        tier = 0 if band == LIVE else (1 if overdue else 2)
        rows.append([j, band, eff, overdue, (tier, eff, int(j.get("priority") or 0))])
    rows.sort(key=lambda r: (r[4], r[0]["created_at"], r[0]["id"]))
    turns: dict[tuple, int] = {}
    keyed = []
    for r in rows:
        who = r[0].get("user_id") or r[0].get("agent") or ""
        n = turns.get((r[4], who), 0)
        turns[(r[4], who)] = n + 1
        keyed.append((r[4] + (n, r[0]["created_at"], r[0]["id"]), r))
    keyed.sort(key=lambda k: k[0])
    out, seen = [], {}
    for _key, (j, band, eff, overdue, _k) in keyed:
        lane = lanes.get(j["id"], "")
        seen[lane] = seen.get(lane, 0) + 1
        out.append((j, Placed(band=eff, aged=eff < band, overdue=overdue, position=seen[lane], lane=lane)))
    return out
