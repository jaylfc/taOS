#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Deterministic, synthetic board data shaped like the team board on the home controller
(measured 2026-12-03: 2,822 cards; 2,518 closed, 257 open, 42 quarantined, 5 claimed).
No real card text: titles are built from word lists. `python3 board_gen.py out.json` writes the
fixture; the fake controller imports `big_board()` directly."""
import json
import random
import sys

import time
BASE = time.time()   # "now" at start; the rows are deterministic relative to it
AGENTS = ["taos-dev", "strata-dev", "hognek", "kestrel", "pelican", "lyra-build"]
LABELS = ["ui", "engine", "controller", "docs", "tests", "design", "security", "phone", "claimable", "release"]
VERBS = ["Port", "Wire", "Fix", "Add", "Measure", "Review", "Split", "Tidy", "Document", "Trace", "Harden", "Retire"]
THINGS = ["the sidebar", "list paging", "the event stream", "dark theme contrast", "keyboard focus", "the move menu",
          "cache expiry", "the unreachable state", "card tiles", "label chips", "the inspector", "drag and drop",
          "the phone pager", "sign-out cleanup", "the counts route", "reopen rules", "search over the cache",
          "avatar fallback", "the empty board", "a stale banner"]
TAILS = ["", "", "", " for the first cut", " on the phone", " before the release", " (follow up)", " with a test first"]
BODIES = [
    "",
    "Short note on what to do and why it matters.",
    "## Goal\n\nMake it work against the fake controller first.\n\n- read the spec\n- write the failing test\n- make it pass\n\nSee `docs/plan.md` for the wider picture.",
    "Context: this came out of the last review. **Do not** widen the scope; keep the change small and covered by a test.",
]


def card(i, project, status, rnd):
    age = rnd.randint(60, 60 * 86400)
    created = BASE - age - rnd.randint(0, 86400)
    t = dict(
        id="tsk-%06x" % (0x100000 + i), project_id=project, parent_task_id=None,
        title="%s %s%s" % (rnd.choice(VERBS), rnd.choice(THINGS), rnd.choice(TAILS)),
        body=rnd.choice(BODIES), status=status, priority=rnd.choice([0] * 12 + [1, 1, 1, 2, 2, 3]),
        labels=sorted(set(rnd.sample(LABELS, rnd.choice([0, 1, 1, 2, 3])))), assignee_id=None,
        claimed_by=None, claimed_at=None, closed_at=None, closed_by=None, element_id=None,
        created_by="usr_1", created_at=created, updated_at=created + rnd.randint(0, age // 2 + 1),
        strike_count=0, latest_strike=None)
    if status == "closed":
        t["closed_at"] = t["updated_at"]
        t["closed_by"] = rnd.choice(AGENTS)
        t["assignee_id"] = t["closed_by"]
    elif status == "claimed":
        t["claimed_by"] = t["assignee_id"] = rnd.choice(AGENTS)
        t["claimed_at"] = BASE - rnd.randint(300, 7200)
        t["updated_at"] = t["claimed_at"]
    elif status == "quarantined":
        t["strike_count"] = 3
        t["latest_strike"] = dict(id="st-%d" % i, task_id=t["id"], step="dispatch_failed",
                                  log_tail="agent exited before it reported", actor=rnd.choice(AGENTS),
                                  created_at=BASE - rnd.randint(600, 86400))
    elif status == "open" and rnd.random() < 0.3:
        t["assignee_id"] = rnd.choice(AGENTS)
    return t


def big_board(project="prj-taos"):
    rnd = random.Random(20261206)
    plan = [("closed", 2518), ("open", 257), ("quarantined", 42), ("claimed", 5)]
    out, i = [], 0
    for status, n in plan:
        for _ in range(n):
            out.append(card(i, project, status, rnd))
            i += 1
    # a few parent links so children and lanes by parent have something to show
    open_ids = [t["id"] for t in out if t["status"] == "open"]
    for t in out:
        if t["status"] in ("open", "claimed") and rnd.random() < 0.12:
            t["parent_task_id"] = rnd.choice(open_ids)
            if t["parent_task_id"] == t["id"]:
                t["parent_task_id"] = None
    return out


def small_board(project="prj-site"):
    rnd = random.Random(7)
    plan = [("open", 6), ("claimed", 2), ("closed", 8), ("parked", 1)]
    out, i = [], 5000
    for status, n in plan:
        for _ in range(n):
            out.append(card(i, project, status, rnd))
            i += 1
    return out


if __name__ == "__main__":
    json.dump(big_board(), open(sys.argv[1], "w"), separators=(",", ":"))
