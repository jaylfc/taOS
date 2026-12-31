"""Unified read-only agent directory (One Agent List 2/8, tsk-4tkejj).

Merges the agent registry and ``config.agents`` strictly by
``registry_canonical_id`` (never by name), enforces the shared ownership
boundary with ``saver_cards.owner_agent_moods()``, and attaches per-person
view overrides for signed-in human callers only.
"""
from __future__ import annotations

import hashlib
import logging
import time
from typing import Any

from fastapi import HTTPException, Request

from tinyagentos.device_agents import _IDLE_S, _ONLINE_S, _key, _last_seen

logger = logging.getLogger(__name__)

# Ordered palette of all valid agent_view_schema.COLOURS, starting with the
# 8 avatar colours used by the native shell (Look.qml).
DEFAULT_COLOUR_PALETTE: tuple[str, ...] = (
    "purple",
    "blue",
    "teal",
    "orange",
    "pink",
    "green",
    "red",
    "brown",
    "yellow",
    "grey",
)


def _assign_colours(agent_ids: list[str], explicit: dict[str, str]) -> dict[str, str]:
    """Assign deterministic colours so no two agents share one while free colours remain.

    User-chosen colours in *explicit* are always preserved; remaining agents
    claim their preferred palette slot (hashed from their id) or the nearest
    free slot, wrapping only once every palette colour is in use.
    """
    palette = DEFAULT_COLOUR_PALETTE
    n = len(palette)
    assigned: dict[str, str] = {}
    counts: dict[str, int] = {c: 0 for c in palette}

    for cid in agent_ids:
        chosen = str(explicit.get(cid) or "").strip().lower()
        if chosen:
            assigned[cid] = chosen
            if chosen in counts:
                counts[chosen] += 1

    for cid in sorted(cid for cid in agent_ids if cid not in assigned):
        pref = int.from_bytes(hashlib.sha256(cid.encode("utf-8")).digest()[:4], "big") % n
        min_count = min(counts.values())
        picked = palette[pref]
        for offset in range(n):
            cand = palette[(pref + offset) % n]
            if counts[cand] == min_count:
                picked = cand
                break
        assigned[cid] = picked
        counts[picked] += 1
    return assigned


def is_my_agent(
    agent_owner: str | None,
    caller_user_id: str,
    *,
    is_admin: bool = False,
) -> bool:
    """Shared ownership boundary for 'My agents' (Jay 2026-12-31 amendment).

    - Admin: agents they own + unclaimed agents (no owner).
    - Member: only agents they own.
    - Another person's agents are never included, not even for an admin.
    """
    owner = str(agent_owner or "").strip()
    if not owner:
        return bool(is_admin)
    return owner == caller_user_id


def _state_from_seen(last_seen: float | None, now: float) -> str:
    if last_seen is None:
        return "offline"
    age = now - last_seen
    if age <= _ONLINE_S:
        return "online"
    if age <= _IDLE_S:
        return "idle"
    return "offline"


def _lookup_last_seen(seen_map: dict[str, float], *keys: str) -> float | None:
    best: float | None = None
    for raw in keys:
        k = _key(raw)
        if not k:
            continue
        ts = seen_map.get(k)
        if isinstance(ts, (int, float)):
            best = ts if best is None else max(best, float(ts))
    return best


def _actions_for(deployed: bool, *, is_human: bool) -> list[str]:
    if not is_human:
        return ["view"]
    base = ["view", "message", "permissions"]
    if deployed:
        return [*base, "start", "stop", "restart"]
    return base


async def _read_registry(app_state: Any, include: set[str]):
    store = getattr(app_state, "agent_registry", None)
    if store is None:
        return None, {}
    allowed_statuses = {"active"}
    if "revoked" in include:
        allowed_statuses.add("revoked")
    if "archived" in include:
        allowed_statuses.add("archived")
    all_rows = await store.list_all(status=None)
    records = [r for r in all_rows if r.get("status") in allowed_statuses]
    sponsorships: dict[str, list[str]] = {}
    for rec in records:
        cid = rec["canonical_id"]
        sponsorships[cid] = sorted(
            {
                row["project_id"]
                for row in await store.list_sponsorships_for_identity(cid)
                if row.get("project_id")
            }
        )
    return records, sponsorships


def _read_config(app_state: Any, include: set[str]):
    cfg = getattr(app_state, "config", None)
    if cfg is None:
        return None, None
    agents = list(getattr(cfg, "agents", None) or [])
    archived = list(getattr(cfg, "archived_agents", None) or []) if "archived" in include else []
    return agents, archived


def _build_candidates(
    records: list[dict] | None,
    sponsorships: dict[str, list[str]],
    cfg_agents: list[dict] | None,
    cfg_archived: list[dict] | None,
) -> list[dict]:
    """Read-only union of registry rows and config.agents joined by canonical id."""
    cfg_by_cid: dict[str, dict] = {}
    for a in cfg_agents or []:
        if isinstance(a, dict) and a.get("registry_canonical_id"):
            cfg_by_cid[str(a["registry_canonical_id"])] = a

    candidates: list[dict] = []
    seen_cids: set[str] = set()

    for rec in records or []:
        cid = str(rec["canonical_id"])
        seen_cids.add(cid)
        cfg = cfg_by_cid.get(cid)
        owner = str(
            rec.get("user_id")
            or (cfg.get("owner_user_id") or cfg.get("user_id") if cfg else "")
            or ""
        ).strip()
        candidates.append({
            "id": cid,
            "canonical_id": cid,
            "owner": owner,
            "rec": rec,
            "cfg": cfg,
            "deployed": cfg is not None,
            "status": rec.get("status") or "active",
            "projects": sponsorships.get(cid, []),
        })

    for a in cfg_agents or []:
        if not isinstance(a, dict):
            continue
        linked = str(a.get("registry_canonical_id") or "").strip()
        if linked and linked in seen_cids:
            continue
        cfg_id = str(a.get("id") or a.get("name") or "").strip()
        if not cfg_id:
            continue
        cid = f"config:{cfg_id}"
        if cid in seen_cids:
            continue
        seen_cids.add(cid)
        owner = str(a.get("owner_user_id") or a.get("user_id") or "").strip()
        candidates.append({
            "id": cid,
            "canonical_id": cid,
            "owner": owner,
            "rec": {},
            "cfg": a,
            "deployed": True,
            "status": "active",
            "projects": [],
        })

    for arch in cfg_archived or []:
        if not isinstance(arch, dict):
            continue
        orig = arch.get("original") if isinstance(arch.get("original"), dict) else {}
        orig_cid = str(orig.get("registry_canonical_id") or "").strip()
        if orig_cid and orig_cid in seen_cids:
            continue
        arch_id = str(arch.get("id") or arch.get("archived_slug") or orig.get("id") or orig.get("name") or "").strip()
        if not arch_id:
            continue
        cid = f"config:{arch_id}"
        if cid in seen_cids:
            continue
        seen_cids.add(cid)
        owner = str(orig.get("owner_user_id") or orig.get("user_id") or "").strip()
        candidates.append({
            "id": cid,
            "canonical_id": cid,
            "owner": owner,
            "rec": {},
            "cfg": {**orig, "name": orig.get("name") or arch.get("archived_slug") or arch_id},
            "deployed": False,
            "status": "archived",
            "projects": [],
        })
    return candidates


async def build_agent_directory(
    request: Request,
    *,
    session_user_id: str | None,
    caller_agent_id: str | None,
    caller_is_admin: bool,
    include: set[str],
    pa_id: str | None,
    pa_person: str | None,
    reachable_projects: set[str] | None,
) -> dict:
    """Build the unified GET /api/agents/directory payload without mutating any store."""
    incomplete: list[str] = []
    try:
        records, sponsorships = await _read_registry(request.app.state, include)
        if records is None:
            incomplete.append("registry")
    except Exception as exc:
        logger.warning("agent directory: registry unreadable: %s", exc)
        records, sponsorships = None, {}
        incomplete.append("registry")

    try:
        cfg_agents, cfg_archived = _read_config(request.app.state, include)
        if cfg_agents is None:
            incomplete.append("config")
    except Exception as exc:
        logger.warning("agent directory: config unreadable: %s", exc)
        cfg_agents, cfg_archived = None, None
        incomplete.append("config")

    if "registry" in incomplete and "config" in incomplete:
        raise HTTPException(status_code=503, detail="agent stores unavailable")

    candidates = _build_candidates(records, sponsorships, cfg_agents, cfg_archived)

    visible: list[dict] = []
    other_owners_count = 0
    if caller_agent_id is not None:
        if records is not None:
            me = next((r for r in records if r["canonical_id"] == caller_agent_id), None)
            if me is None:
                raise HTTPException(status_code=401, detail="authentication required")
            agent_owner = str(me.get("user_id") or "")
            agent_projects = set(sponsorships.get(caller_agent_id, []))
        else:
            agent_owner = ""
            agent_projects = set()
        for c in candidates:
            if (
                c["canonical_id"] == caller_agent_id
                or (agent_owner and c["owner"] == agent_owner)
                or agent_projects.intersection(c["projects"])
            ):
                visible.append(c)
        reachable = agent_projects
    else:
        uid = str(session_user_id or "")
        for c in candidates:
            if is_my_agent(c["owner"], uid, is_admin=caller_is_admin):
                visible.append(c)
            elif c["owner"] and caller_is_admin:
                other_owners_count += 1
        reachable = reachable_projects

    try:
        seen_map = await _last_seen(request.app.state)
    except Exception:
        seen_map = {}
    now = time.time()

    view_rows: dict[str, dict] = {}
    view_agent_labels: dict[str, list[int]] = {}
    view_groups: list[dict] = []
    view_labels: list[dict] = []
    view_revision = 0
    is_human = caller_agent_id is None
    if is_human and session_user_id:
        vstore = getattr(request.app.state, "agent_view", None)
        if vstore is not None and getattr(vstore, "_db", None) is not None:
            try:
                snap = await vstore.snapshot(session_user_id, [c["id"] for c in visible])
                view_rows = {r["agent_id"]: r for r in snap.get("rows", [])}
                view_agent_labels = snap.get("agent_labels", {})
                view_groups = snap.get("groups", [])
                view_labels = snap.get("labels", [])
                view_revision = int(snap.get("revision", 0))
            except Exception as exc:
                logger.warning("agent directory: agent_view unreadable: %s", exc)
                incomplete.append("view")

    assigned_colours: dict[str, str] = {}
    if is_human:
        assigned_colours = _assign_colours(
            [c["canonical_id"] for c in visible],
            {cid: str(vr.get("colour") or "") for cid, vr in view_rows.items()},
        )

    agents: list[dict] = []
    hidden_count = 0
    for c in visible:
        rec = c["rec"]
        cfg = c["cfg"] or {}
        cid = c["canonical_id"]
        name = str(cfg.get("name") or "") if cfg else ""
        handle = str(rec.get("handle") or "")
        display_name = str(rec.get("display_name") or "")
        projects = list(c["projects"])
        if reachable is not None:
            projects = [pid for pid in projects if pid in reachable]
        last_seen = _lookup_last_seen(seen_map, cid, handle, name, display_name)
        if c["deployed"]:
            state = str(cfg.get("status") or "offline")
        else:
            state = _state_from_seen(last_seen, now)

        row: dict[str, Any] = {
            "id": cid,
            "canonical_id": cid,
            "handle": handle,
            "display_name": display_name,
            "name": name,
            "bio": str(rec.get("bio") or ""),
            "bio_untrusted": True,
            "role": rec.get("role"),
            "title": rec.get("title"),
            "projects": projects,
            "is_pa": bool(pa_id) and cid == pa_id and bool(pa_person) and c["owner"] == pa_person,
            "status": c["status"],
            "framework": str(cfg.get("framework") or rec.get("framework") or ""),
            "origin": str(rec.get("origin") or ("taos-deployed" if c["deployed"] else "")),
            "deployed": c["deployed"],
            "state": state,
            "last_seen": last_seen,
            "machine": str(cfg.get("remote") or rec.get("machine") or ""),
            "picture": str(cfg.get("avatar_hash") or rec.get("picture") or ""),
            "actions": _actions_for(c["deployed"], is_human=is_human),
        }
        if is_human:
            vr = view_rows.get(cid, {})
            shown = str(vr.get("shown_name") or "").strip() or display_name or handle or name or cid
            hidden = bool(vr.get("hidden", False))
            if hidden:
                hidden_count += 1
            row["shown_name"] = shown
            row["colour"] = assigned_colours.get(cid, "")
            row["labels"] = list(view_agent_labels.get(cid, []))
            row["group_id"] = vr.get("group_id")
            row["position"] = vr.get("position")
            row["hidden"] = hidden
        agents.append(row)

    if is_human:
        return {
            "agents": agents,
            "groups": view_groups,
            "labels": view_labels,
            "revision": view_revision,
            "hidden_count": hidden_count,
            "other_owners_count": other_owners_count if caller_is_admin else 0,
            "incomplete": incomplete,
        }
    return {"agents": agents, "incomplete": incomplete}
