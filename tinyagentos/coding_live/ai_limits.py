"""How much of each AI plan is left, as the tools' own status lines say it.

Readings are kept per collector, tool, bucket and window kind, and put together
into plans when they are read. Nothing here names an account: two machines of
one person show one plan when their weekly resets are at most five minutes
apart. A window whose reset has passed is unknown and is never shown.
"""
from __future__ import annotations

import math
from typing import Any

TOOLS = ("claude", "codex", "antigravity")  # the order they are shown in
BUCKETS = ("main", "gemini", "other")
KINDS = ("5h", "week")
MOST_ENTRIES = 16
MOST_KEPT = 16
SAME_RESET_S = 300
MOST_AHEAD_S = 8 * 86400
KEPT_AFTER_S = 8 * 86400
_TOOL_NAMES = {"claude": "Claude", "codex": "Codex", "antigravity": "Antigravity"}
_BUCKET_NAMES = {"main": "", "gemini": " Gemini", "other": " other models"}

SCHEMA = """
CREATE TABLE IF NOT EXISTS coding_live_limits (
    collector_id TEXT NOT NULL,
    user_id TEXT NOT NULL,
    tool TEXT NOT NULL,
    bucket TEXT NOT NULL,
    plan REAL,
    kind TEXT NOT NULL,
    used REAL NOT NULL,
    resets_at REAL NOT NULL,
    seen_at REAL NOT NULL,
    PRIMARY KEY (collector_id, tool, bucket, kind, resets_at)
);
CREATE INDEX IF NOT EXISTS idx_cll_user ON coding_live_limits(user_id);
CREATE TABLE IF NOT EXISTS coding_live_limits_on (
    user_id TEXT PRIMARY KEY,
    changed_at REAL NOT NULL
);
"""


# -- reading the field ----------------------------------------------------

def _number(v: Any) -> float | None:
    if type(v) not in (int, float):  # a bool is not a number
        return None
    try:
        v = float(v)
    except OverflowError:
        return None
    return v if math.isfinite(v) else None


def _word(v: Any, known: tuple[str, ...]) -> str | None:
    return v if isinstance(v, str) and v in known else None


def read_limits(value: Any) -> list[tuple[str, str, dict[str, tuple[float, float]]]] | None:
    """The sync message's ``limits`` as ``(tool, bucket, {kind: (used,
    resets_at)})``. None when it was not sent or is no list. What is wrong is
    left out on its own: a message is never refused because of it."""
    if not isinstance(value, list):
        return None
    out = []
    for one in value[:MOST_ENTRIES]:
        if not isinstance(one, dict):
            continue
        tool, bucket = _word(one.get("tool"), TOOLS), _word(one.get("bucket"), BUCKETS)
        windows = one.get("windows")
        if tool is None or bucket is None or not isinstance(windows, list):
            continue
        found: dict[str, tuple[float, float]] = {}
        for window in windows[:MOST_ENTRIES]:
            if not isinstance(window, dict):
                continue
            kind = _word(window.get("kind"), KINDS)
            used, reset = _number(window.get("used")), _number(window.get("resets_at"))
            if kind is None or kind in found or used is None or reset is None or reset <= 0:
                continue
            found[kind] = (min(max(used, 0.0), 100.0), reset)
        if found:
            out.append((tool, bucket, found))
    return out


# -- which reading counts -------------------------------------------------

def _newest_window(readings: list, now: float) -> tuple:
    """Several ``(used, resets_at, seen_at)`` for one window kind -> the window
    they describe: the highest use and the newest reset. Expired ones only count
    when nothing is still running. The newest reset anchors the window, so the
    answer never depends on the order (comparing them in pairs can go in a
    circle)."""
    readings = [r for r in readings if r[1] > now] or readings
    newest = max(r[1] for r in readings)
    current = [r for r in readings if newest - r[1] <= SAME_RESET_S]
    top = max(r[0] for r in current)
    # The same use: it gets no younger.
    return top, newest, min(r[2] for r in current if r[0] == top)


def _plans(rows: list, now: float) -> list[dict]:
    """Rows ``(collector, tool, bucket, plan, kind, used, resets_at, seen_at)``
    -> the plans as they are shown."""
    units: dict[tuple, dict] = {}
    for collector, tool, bucket, week, kind, used, reset, seen in rows:
        unit = units.setdefault((tool, bucket, collector), {"week": week, "windows": {}})
        unit["windows"].setdefault(kind, []).append((used, reset, seen))
    groups: list[tuple[str, str, float | None, list[dict]]] = []
    for (tool, bucket, _), unit in sorted(
            units.items(), key=lambda u: (u[0][0], u[0][1], u[1]["week"] or 0, u[0][2])):
        week, last = unit["week"], groups[-1] if groups else None
        if week is not None and last is not None and last[:2] == (tool, bucket) \
                and last[2] is not None and week - last[2] <= SAME_RESET_S:
            last[3].append(unit)
        else:
            groups.append((tool, bucket, week, [unit]))
    out = []
    for tool, bucket, _, members in groups:
        readings: dict[str, list] = {}
        for unit in members:
            for kind, found in unit["windows"].items():
                readings.setdefault(kind, []).extend(found)
        merged = {kind: _newest_window(found, now) for kind, found in readings.items()}
        if "week" in merged and merged["week"][1] <= now:
            continue  # the next answer brings the new week
        valid = [(kind, *merged[kind]) for kind in KINDS
                 if kind in merged and merged[kind][1] > now]
        if not valid:
            continue
        tight = max(valid, key=lambda w: (w[1], w[2]))
        out.append({
            "tool": tool, "bucket": bucket, "name": _TOOL_NAMES[tool] + _BUCKET_NAMES[bucket],
            "left_percent": _left(tight[1]), "window": tight[0],
            "resets_at": int(tight[2]), "seen_at": int(tight[3]),
            "windows": [{"kind": kind, "left_percent": _left(used), "resets_at": int(reset)}
                        for kind, used, reset, _ in valid],
        })
    out.sort(key=lambda p: (TOOLS.index(p["tool"]), BUCKETS.index(p["bucket"])))
    return out


def _kept(readings: list) -> list:
    """The ``(used, resets_at, seen_at)`` of one window kind that can still
    change an answer, the latest reset first. These are what is stored: always
    readings, never the answer made from them. One goes when another has at
    least its use and at least as late a reset, or when it is more than five
    minutes behind the newest reset. Nothing goes for being expired."""
    newest = max(r[1] for r in readings)
    out: list = []
    for used, reset, seen in sorted(readings, key=lambda r: (-r[1], -r[0], r[2])):
        if reset < newest - SAME_RESET_S:
            continue
        if not out or used > out[-1][0]:
            out.append((used, reset, seen))
        elif used == out[-1][0]:  # the same use: it gets no younger
            out[-1] = (used, out[-1][1], min(out[-1][2], seen))
    while len(out) > MOST_KEPT:
        # The sender picks the reset times. The two closest become one with the
        # higher use and the later reset: never more left than was said.
        i = min(range(len(out) - 1), key=lambda n: out[n][1] - out[n + 1][1])
        out[i:i + 2] = [(out[i + 1][0], out[i][1], out[i + 1][2])]
    return out


def _by_plan(entries: list, now: float) -> dict[tuple[str, str], list[dict]]:
    """A message may name a plan several times, one per session."""
    found: dict[tuple[str, str], list[dict]] = {}
    for tool, bucket, windows in entries:
        windows = {k: w for k, w in windows.items()
                   if now - KEPT_AFTER_S <= w[1] <= now + MOST_AHEAD_S}
        if windows:
            found.setdefault((tool, bucket), []).append(windows)
    return found


def _current(sessions: list[dict], stored_week: float, now: float) -> dict[str, list]:
    """The sessions of one plan -> ``{kind: [(used, resets_at, seen_at)]}``. A
    session on a week older than the newest one, stored or sent, is left out
    whole."""
    newest = max([stored_week] + [w["week"][1] for w in sessions if "week" in w])
    current = [w for w in sessions
               if "week" not in w or w["week"][1] >= newest - SAME_RESET_S]
    return {
        kind: [(*w[kind], now) for w in current if kind in w]
        for kind in KINDS if any(kind in w for w in current)
    }


def _left(used: float) -> int:
    return math.floor(100 - used + 1e-9)  # (1 - 0.37) * 100 is not quite 63


class AiLimits:
    """Mixed into ``CodingLiveStore``."""

    async def limits_on(self, user_id: str) -> bool:
        return bool(await self._read(
            "SELECT 1 FROM coding_live_limits_on WHERE user_id = ?", (user_id,)))

    async def set_limits_on(self, user_id: str, on: bool) -> None:
        async def work():
            if on:
                await self._db.execute(
                    "INSERT OR IGNORE INTO coding_live_limits_on (user_id, changed_at) "
                    "VALUES (?, ?)", (user_id, self._now()))
            else:
                await self._db.execute(
                    "DELETE FROM coding_live_limits_on WHERE user_id = ?", (user_id,))
                await self._db.execute(
                    "DELETE FROM coding_live_limits WHERE user_id = ?", (user_id,))

        await self._write(work, what="AI limits switch")

    async def ai_limits(self, user_id: str) -> dict:
        async with self._tx_lock:
            on = bool(await self._all(
                "SELECT 1 FROM coding_live_limits_on WHERE user_id = ?", (user_id,)))
            rows = await self._all(
                "SELECT l.collector_id, l.tool, l.bucket, l.plan, l.kind, l.used, l.resets_at, "
                "l.seen_at FROM coding_live_limits l JOIN coding_live_collectors c "
                "ON c.collector_id = l.collector_id AND c.user_id = l.user_id "
                "WHERE l.user_id = ? AND c.revoked_at IS NULL", (user_id,)) if on else []
            return {"on": on, "plans": _plans(rows, self._now())}

    async def _forget_limits(self, column: str, value: str) -> None:
        """Inside an open write. *column* is this module's or the store's word."""
        await self._db.execute(f"DELETE FROM coding_live_limits WHERE {column} = ?", (value,))

    async def _forget_limits_of_user(self, user_id: str) -> None:
        await self._forget_limits("user_id", user_id)
        await self._db.execute("DELETE FROM coding_live_limits_on WHERE user_id = ?", (user_id,))

    async def _take_limits(self, who: dict, entries: list | None, now: float) -> None:
        """Inside the write of an accepted sync."""
        await self._db.execute(
            "DELETE FROM coding_live_limits WHERE resets_at < ?", (now - KEPT_AFTER_S,))
        if not entries or not await self._all(
                "SELECT 1 FROM coding_live_limits_on WHERE user_id = ?", (who["user_id"],)):
            return
        for (tool, bucket), sessions in _by_plan(entries, now).items():
            await self._take_entry(who, (who["collector_id"], tool, bucket), sessions, now)

    async def _take_entry(self, who: dict, key: tuple, sessions: list, now: float) -> None:
        where = "collector_id = ? AND tool = ? AND bucket = ?"
        held: dict[str, list] = {}
        for kind, used, reset, seen in await self._all(
                f"SELECT kind, used, resets_at, seen_at FROM coding_live_limits WHERE {where}", key):
            held.setdefault(kind, []).append((used, reset, seen))
        old_week = max((r[1] for r in held.get("week", [])), default=None)
        found = _current(sessions, old_week or 0, now)
        new_week = max((r[1] for r in found.get("week", [])), default=None)
        if old_week and new_week and new_week > old_week + SAME_RESET_S:
            await self._db.execute(f"DELETE FROM coding_live_limits WHERE {where}", key)
            held = {}
        for kind, readings in found.items():
            before = held.get(kind, [])
            held[kind] = _kept(before + readings)
            if set(held[kind]) == set(before):
                continue
            await self._db.execute(
                f"DELETE FROM coding_live_limits WHERE {where} AND kind = ?", (*key, kind))
            for used, reset, seen in held[kind]:
                await self._db.execute(
                    "INSERT INTO coding_live_limits (collector_id, user_id, tool, "
                    "bucket, kind, used, resets_at, seen_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                    (key[0], who["user_id"], key[1], key[2], kind, used, reset, seen))
        await self._db.execute(  # the week that names the plan
            f"UPDATE coding_live_limits SET plan = ? WHERE {where}",
            (max((r[1] for r in held.get("week", [])), default=None), *key))
