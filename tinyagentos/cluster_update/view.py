"""How a plan is shown: names, states and versions, never an address."""
from __future__ import annotations

from tinyagentos.cluster_update.store import DONE, LEFT_OUT

_SHOWN = ("name", "kind", "state", "reason", "running", "attempt", "started_at", "done_at")


def _device(step: dict) -> dict:
    back = step["went_back"]
    return {"device": step["device_id"], **{k: step[k] for k in _SHOWN},
            "went_back": None if back is None else bool(back)}


def shown(plan: dict | None) -> dict | None:
    if plan is None:
        return None
    devices, by_id = [], {}
    for step in plan["steps"]:
        whole = by_id.get(step["part_of"])
        if whole is None:
            whole = _device(step)
            by_id[step["device_id"]] = whole
            devices.append(whole)
        elif whole["state"] == DONE and step["state"] != LEFT_OUT:
            # One computer, two parts: finished only when the second one is too.
            whole.update({k: v for k, v in _device(step).items() if k not in ("device", "name", "kind", "started_at")})
    return {
        "id": plan["id"], "scope": plan["scope"], "status": plan["status"], "reason": plan["reason"],
        "stopping": bool(plan["stopping"]), "started_by": plan["started_by"],
        "created_at": plan["created_at"], "finished_at": plan["finished_at"],
        "target": {"commit": plan["target"], "branch": plan["branch"], "taosmd_commit": plan["taosmd_target"]},
        "devices": devices, "not_paired": plan["detail"].get("not_paired", []),
    }
