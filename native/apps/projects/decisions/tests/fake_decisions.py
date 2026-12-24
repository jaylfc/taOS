# SPDX-License-Identifier: AGPL-3.0-or-later
"""Fake /api/decisions for the Projects Decisions tab.

Only answers GET /api/decisions when project_id is present and status is NOT.
Returns False for everything else so the shared fake can route to other plugins.
"""

import json
from threading import RLock

try:
    from native.apps.projects.files.tests.fake_files import S, lk
    _HAS_SHARED = True
except ImportError:
    _HAS_SHARED = False
    lk = RLock()
    S = {}


state = {"seeded": 0, "items": [], "reqs": []}


def _items():
    return [
        {
            "id": "dec-pending",
            "from_agent": "@taOS-dev",
            "question": "Should we ship the export button?",
            "status": "pending",
            "options": [
                {"label": "Ship it", "value": "ship"},
                {"label": "Hold it", "value": "hold"},
            ],
            "answer": None,
            "notes": [],
            "created_at": 1766480000,
            "project_id": "prj-taos",
            "metadata": {},
        },
        {
            "id": "dec-answered-single",
            "from_agent": "taos-agent",
            "question": "Which option?",
            "status": "answered",
            "options": [
                {"label": "Option A", "value": "a"},
                {"label": "Option B", "value": "b"},
            ],
            "answer": {"value": "a", "answered_by": "alex", "answered_at": 1766480100, "source": "in_app", "other_value": None, "note": None},
            "notes": [],
            "created_at": 1766479000,
            "project_id": "prj-taos",
            "metadata": {},
        },
        {
            "id": "dec-answered-multi",
            "from_agent": "@builder",
            "question": "Which ones?",
            "status": "answered",
            "options": [
                {"label": "Option A", "value": "a"},
                {"label": "Option B", "value": "b"},
                {"label": "Option C", "value": "c"},
            ],
            "answer": {"value": ["a", "b"], "answered_by": "alex", "answered_at": 1766480200, "source": "in_app", "other_value": None, "note": None},
            "notes": [],
            "created_at": 1766478000,
            "project_id": "prj-taos",
            "metadata": {},
        },
        {
            "id": "dec-answered-text",
            "from_agent": "@planner",
            "question": "When should we ship?",
            "status": "answered",
            "options": [],
            "answer": {"value": "Ship it Friday", "answered_by": "alex", "answered_at": 1766480300, "source": "in_app", "other_value": None, "note": "Checked with ops"},
            "notes": [{"id": "n1", "author": "alex", "text": "Checked with ops", "created_at": 1766480300}],
            "created_at": 1766477000,
            "project_id": "prj-taos",
            "metadata": {},
        },
        {
            "id": "dec-expired",
            "from_agent": "@planner",
            "question": "Old question?",
            "status": "expired",
            "options": [],
            "answer": None,
            "notes": [],
            "created_at": 1766470000,
            "project_id": "prj-taos",
            "metadata": {},
        },
        {
            "id": "dec-superseded",
            "from_agent": "@planner",
            "question": "Superseded question?",
            "status": "superseded",
            "options": [{"label": "Yes", "value": "yes"}],
            "answer": {"value": "yes", "answered_by": "alex", "answered_at": 1766471000, "source": "in_app", "other_value": None, "note": None},
            "notes": [],
            "created_at": 1766469000,
            "project_id": "prj-taos",
            "metadata": {},
        },
        {
            "id": "dec-withdrawn",
            "from_agent": "@planner",
            "question": "Withdrawn question?",
            "status": "withdrawn",
            "options": [],
            "answer": None,
            "notes": [],
            "created_at": 1766468000,
            "withdraw_reason": "No longer needed",
            "withdrawn_by": "@planner",
            "withdrawn_at": 1766468500,
            "project_id": "prj-taos",
            "metadata": {},
        },
    ]


def seed():
    state["seeded"] += 1
    state["items"] = _items()
    state["reqs"] = []
    if _HAS_SHARED:
        with lk:
            S["reqs"] = []


def handle(handler, verb, path, query, body):
    # Only own GET /api/decisions when project_id is present AND status is absent.
    # Overview owns the status=pending case.
    if path != "/api/decisions":
        return False
    if verb != "GET":
        return False
    project_id = (query or {}).get("project_id")
    status = (query or {}).get("status")
    if not project_id or status:
        return False
    # Record the request in the fake's own state (not in a second copied server).
    state["reqs"].append({"method": verb, "path": path, "query": query or {}, "body": body})
    # Also record to the shared S dict so existing tests can see the requests.
    if _HAS_SHARED:
        with lk:
            S["reqs"].append({"method": verb, "path": path, "query": query or {}, "body": body})
    items = [d for d in state["items"] if d.get("project_id") == project_id]
    try:
        limit = int((query or {}).get("limit") or 0)
    except (TypeError, ValueError):
        limit = 0
    if limit > 0:
        items = items[:limit]
    handler.send_json(items)
    return True


def control(body):
    if body.get("seed"):
        seed()
    if body.get("act") == "decision_event":
        # Publish on the shared OS events stream (what sharedOsEvents() listens to).
        try:
            import fake_controller as fc
            ev = {"kind": "decision.answered", "decision_id": "dec-pending"}
            with fc.lock:
                qs = list(fc.state.get("sse_queues", []))
            for q in qs:
                q.put(("data", ev))
        except Exception:
            pass


def stats():
    return {"decisions_seeded": state["seeded"], "decisions_reqs": state["reqs"]}
