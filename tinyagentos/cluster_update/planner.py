"""Which version a new plan aims at, and which devices are in it."""
from __future__ import annotations

from tinyagentos.auto_update import resolve_tracked_branch
from tinyagentos.build_info import build_date
from tinyagentos.cluster import identity
from tinyagentos.cluster_update import apply, git


async def target_of(updates, scope: str) -> dict:
    """The exact versions, fixed here once for the whole plan."""
    from tinyagentos.cluster_update.service import Refused

    state = updates.app.state
    if updates.running is None:
        raise Refused("version_unknown", "The version this computer runs cannot be read, so it cannot be updated here.")
    branch = await resolve_tracked_branch(state.desktop_settings, updates.project_dir)
    if scope == "workers":
        return {"target": updates.running, "branch": branch, "taosmd_target": None}
    try:
        return {"target": await git.newest(updates.project_dir, branch), "branch": branch,
                "taosmd_target": await apply.memory_target(state.config)}
    except git.GitError as exc:
        raise Refused("version_unreachable", str(exc)) from exc


async def rows_of(updates, scope: str, only: set[str] | None = None) -> tuple[list[dict], list[str]]:
    """The devices in the order they are updated, and the workers that cannot be
    named for certain (no pairing key), which are never guessed at."""
    rows, unpaired = [], []
    own = identity.controller_identity(updates.app.state)
    if scope == "cluster":
        rows.append({"device_id": own["device_id"], "kind": "controller", "name": own["device_name"],
                     "running": updates.running})
    workers = [w for w in updates.cluster.get_workers()
               if w.name != "local" and getattr(w, "kind", "worker") != "device" and (only is None or w.name in only)]
    for worker in sorted(workers, key=lambda w: (w.load, w.name)):
        device = await updates.worker_id(worker.name)
        if device is None:
            unpaired.append(worker.name)
            continue
        report = updates.reports.get(worker.name)
        here = report is not None and report.machine is not None and report.machine == updates.machine
        rows.append({"device_id": device, "kind": "worker", "name": worker.name,
                     "part_of": own["device_id"] if here and scope == "cluster" else None,
                     "running": report.commit if report else None})
    return rows, unpaired


async def make(updates, scope: str, *, accept_old_workers: bool, only: set[str] | None) -> tuple[dict, list[dict]]:
    from tinyagentos.cluster_update.service import Refused

    plan = await target_of(updates, scope)
    own = identity.controller_device_id(updates.data_dir)
    if own is None:
        raise Refused("no_identity", "This controller has no id of its own, so a plan cannot be tied to it.")
    if await updates.compare(updates.running, plan["target"], plan["branch"]) in (git.APART, git.UNKNOWN):
        raise Refused("own_changes", "This computer runs a version of its own that the newest one does not follow. "
                                     "Nothing was started.")
    rows, unpaired = await rows_of(updates, scope, only)
    if any(r["kind"] == "worker" for r in rows) and scope == "cluster" and not accept_old_workers:
        try:
            serves = await git.serves_previous_workers(updates.project_dir, plan["target"])
        except git.GitError as exc:
            raise Refused("version_unreachable", str(exc)) from exc
        if not serves:
            raise Refused("old_workers_not_served",
                          "While this update runs, workers that still have the earlier version cannot work. "
                          "Start it only if that is all right.")
    return {**plan, "scope": scope, "controller_id": own, "machine": updates.machine,
            "detail": {"not_paired": unpaired}}, rows


async def preview(updates) -> dict:
    """What a new plan would do. Looks only; changes nothing."""
    plan = await target_of(updates, "cluster")
    plan["date"] = await build_date(updates.project_dir, plan["target"])
    rows, unpaired = await rows_of(updates, "cluster")
    devices = []
    for row in rows:
        needed = None
        if row["running"]:
            needed = await updates.compare(row["running"], plan["target"], plan["branch"]) == git.OLDER
        if row["kind"] == "controller" and not needed:
            try:
                needed = await updates.memory_is_behind(plan["taosmd_target"])
            except Exception:  # noqa: BLE001 - only a look: not known is said as not known
                needed = None
        devices.append({"device": row["device_id"], "name": row["name"], "kind": row["kind"],
                        "running": row["running"],
                        "running_date": await build_date(updates.project_dir, row["running"]),
                        "needed": needed})
    return {"target": {"commit": plan["target"], "branch": plan["branch"],
                       "taosmd_commit": plan["taosmd_target"], "date": plan["date"]},
            "devices": devices, "not_paired": unpaired}
