"""The older "update all workers" answer, told from the one plan."""
from __future__ import annotations

from tinyagentos.cluster_update.store import (
    DONE, DONE_PLAN, FAILED, LEFT_OUT, OFF, PAUSED, PERSON, RUNNING, WAITING_PLAN)


def job_of(plan: dict) -> dict:
    workers = [s for s in plan["steps"] if s["kind"] == "worker"]
    skipped = list(plan["detail"].get("skipped", []))
    skipped += [s["name"] for s in workers if s["state"] in (OFF, LEFT_OUT) and s["name"] not in skipped]
    status = {RUNNING: "running", DONE_PLAN: "completed", WAITING_PLAN: "completed"}.get(plan["status"], "failed")
    failed = [{"name": s["name"], "error": s["reason"] or "unknown"} for s in workers
              if s["state"] in (FAILED, PERSON)]
    if plan["status"] == PAUSED and not failed:   # the controller itself, in a plan for everything
        failed = [{"name": s["name"], "error": s["reason"] or "unknown"} for s in plan["steps"] if s["state"] == FAILED]
    ended = plan["finished_at"] or max((s["since"] for s in plan["steps"]), default=plan["created_at"])
    return {
        "job_id": plan["id"], "status": status,
        "updated": [s["name"] for s in workers if s["state"] == DONE],
        "failed": failed, "skipped": skipped,
        "total_targets": sum(1 for s in workers if s["name"] not in skipped),
        "created_at": plan["created_at"], "completed_at": None if status == "running" else ended,
    }
