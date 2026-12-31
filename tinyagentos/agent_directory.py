"""Unified read-only agent directory (One Agent List 2/8, tsk-4tkejj).

Merges the agent registry and ``config.agents`` strictly by
``registry_canonical_id`` (never by name), enforces the shared ownership
boundary with ``saver_cards.owner_agent_moods()``, and attaches per-person
view overrides for signed-in human callers only.
"""
from __future__ import annotations

from collections import Counter
import hashlib
import logging
import time
from typing import Any

from fastapi import HTTPException, Request

from tinyagentos.a2a_bus_access import _bus_read_headers, _controller_service_token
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


def _assign_colours(ordered_ids: list[str], explicit: dict[str, str]) -> dict[str, str]:
    """Assign deterministic colours in caller-supplied order so joining never shifts older agents.

    *ordered_ids* must already be ordered by join date (``created_ts``, then
    canonical id) with active agents first so that adding a newer agent or
    toggling ``?include=`` never changes an existing agent's colour.
    User-chosen colours in *explicit* are always preserved; remaining agents
    claim their preferred palette slot (hashed from their id) or the nearest
    slot with the lowest usage count, wrapping only once every colour is used.
    """
    palette = DEFAULT_COLOUR_PALETTE
    n = len(palette)
    assigned: dict[str, str] = {}
    counts: dict[str, int] = {c: 0 for c in palette}

    for cid in ordered_ids:
        chosen = str(explicit.get(cid) or "").strip().lower()
        if chosen:
            assigned[cid] = chosen
            if chosen in counts:
                counts[chosen] += 1

    for cid in ordered_ids:
        if cid in assigned:
            continue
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


def _actions_for(deployed: bool, *, is_human: bool, status: str = "active") -> list[str]:
    if not is_human:
        return ["view"]
    if status in ("revoked", "suspended"):
        if deployed:
            return ["view", "permissions", "stop"]
        return ["view", "permissions"]
    base = ["view", "message", "permissions"]
    if deployed:
        return [*base, "start", "stop", "restart"]
    return base


async def _read_registry_all(app_state: Any):
    """Read ALL registry rows (every status) so joins resolve owners before status filtering."""
    store = getattr(app_state, "agent_registry", None)
    if store is None:
        return None, {}
    all_rows = await store.list_all(status=None)
    sponsorships: dict[str, list[str]] = {}
    for rec in all_rows:
        cid = rec["canonical_id"]
        sponsorships[cid] = sorted(
            {
                row["project_id"]
                for row in await store.list_sponsorships_for_identity(cid)
                if row.get("project_id")
            }
        )
    return all_rows, sponsorships


def _read_config(app_state: Any, include: set[str]):
    cfg = getattr(app_state, "config", None)
    if cfg is None:
        return None, None
    agents = list(getattr(cfg, "agents", None) or [])
    archived = list(getattr(cfg, "archived_agents", None) or []) if "archived" in include else []
    return agents, archived


def _build_candidates(
    all_records: list[dict] | None,
    sponsorships: dict[str, list[str]],
    cfg_agents: list[dict] | None,
    cfg_archived: list[dict] | None,
    allowed_statuses: set[str],
    *,
    is_human: bool,
) -> tuple[list[dict], int]:
    """Read-only union of ALL registry rows and config.agents joined strictly by canonical id.

    Joins against every registry row (including revoked/archived/suspended)
    BEFORE filtering by status so a config agent whose registry identity is
    revoked or archived keeps its real owner and canonical id instead of
    falling through as an unclaimed ``config:<id>``.

    For human callers, deployed config agents are ALWAYS included under their
    canonical id with their real status so an owner never loses sight of a
    running container (``include=`` governs non-deployed rows only). Agent
    callers always see active rows only.

    A config entry carrying ``registry_canonical_id`` when the registry is
    unreadable or has no matching row has an UNKNOWN owner (not unclaimed) and
    is omitted fail-closed, never rewritten to ``config:<id>``. Dangling ids
    when the registry IS readable are counted in ``unresolved_count`` (reported
    to admins only) rather than poisoning ``incomplete``.
    """
    cfg_by_cid: dict[str, dict] = {}
    for a in cfg_agents or []:
        if isinstance(a, dict) and a.get("registry_canonical_id"):
            cfg_by_cid[str(a["registry_canonical_id"])] = a

    all_rec_by_cid: dict[str, dict] = {
        str(rec["canonical_id"]): rec for rec in (all_records or [])
    }

    candidates: list[dict] = []
    seen_cids: set[str] = set()
    unresolved_count = 0

    for rec in all_records or []:
        cid = str(rec["canonical_id"])
        seen_cids.add(cid)
        cfg = cfg_by_cid.get(cid)
        deployed = cfg is not None
        status = str(rec.get("status") or "active")
        if not (is_human and deployed) and status not in allowed_statuses:
            continue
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
            "deployed": deployed,
            "status": status,
            "projects": sponsorships.get(cid, []),
            "created_ts": str(rec.get("created_ts") or ""),
        })

    for a in cfg_agents or []:
        if not isinstance(a, dict):
            continue
        linked = str(a.get("registry_canonical_id") or "").strip()
        if linked:
            # Linked config agents NEVER become "config:<id>". If the registry
            # row existed (any status), it was already handled above; if the
            # registry was unreadable, "registry" is already in incomplete; if
            # the registry was readable but the row does not exist, fail closed
            # and count it in unresolved_count without blocking layout saves.
            if all_records is not None and linked not in seen_cids:
                unresolved_count += 1
                logger.warning("agent directory: dangling registry_canonical_id %s omitted", linked)
            continue
        cfg_id = str(a.get("id") or a.get("name") or "").strip()
        if not cfg_id:
            continue
        cid = f"config:{cfg_id}"
        if cid in seen_cids:
            continue
        seen_cids.add(cid)
        if not is_human and "active" not in allowed_statuses:
            continue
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
            "created_ts": str(a.get("created_at") or ""),
        })

    for arch in cfg_archived or []:
        if not isinstance(arch, dict):
            continue
        orig = arch.get("original") if isinstance(arch.get("original"), dict) else {}
        orig_cid = str(orig.get("registry_canonical_id") or "").strip()
        if orig_cid:
            # Linked archived entry: resolve owner from its registry row; never
            # drop down to an unclaimed config:<id> if the registry is down or
            # the row is missing.
            rec = all_rec_by_cid.get(orig_cid)
            if rec is None:
                if all_records is not None:
                    unresolved_count += 1
                    logger.warning(
                        "agent directory: dangling archived registry_canonical_id %s omitted",
                        orig_cid,
                    )
                continue
            if orig_cid in seen_cids:
                if any(c["canonical_id"] == orig_cid for c in candidates):
                    continue
                if "archived" not in allowed_statuses:
                    continue
                owner = str(
                    rec.get("user_id")
                    or orig.get("owner_user_id")
                    or orig.get("user_id")
                    or ""
                ).strip()
                candidates.append({
                    "id": orig_cid,
                    "canonical_id": orig_cid,
                    "owner": owner,
                    "rec": rec,
                    "cfg": {**orig, "name": orig.get("name") or arch.get("archived_slug") or orig_cid},
                    "deployed": False,
                    "status": "archived",
                    "projects": sponsorships.get(orig_cid, []),
                    "created_ts": str(rec.get("created_ts") or ""),
                })
            continue
        arch_id = str(
            arch.get("id") or arch.get("archived_slug") or orig.get("id") or orig.get("name") or ""
        ).strip()
        if not arch_id:
            continue
        cid = f"config:{arch_id}"
        if cid in seen_cids:
            continue
        seen_cids.add(cid)
        if "archived" not in allowed_statuses:
            continue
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
            "created_ts": str(arch.get("archived_at") or ""),
        })
    return candidates, unresolved_count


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
    # Agent callers always receive active agents only (?include= is ignored).
    # Human callers see active and suspended agents by default (so a suspended
    # agent can be found and reactivated); pending/rejected stay out unless
    # deployed; revoked/archived are added via ?include=.
    is_human = caller_agent_id is None
    effective_include = set(include) if is_human else set()
    allowed_statuses = {"active", "suspended"} if is_human else {"active"}
    if "revoked" in effective_include:
        allowed_statuses.add("revoked")
    if "archived" in effective_include:
        allowed_statuses.add("archived")

    incomplete: list[str] = []
    try:
        all_records, sponsorships = await _read_registry_all(request.app.state)
        if all_records is None:
            incomplete.append("registry")
    except Exception as exc:
        logger.warning("agent directory: registry unreadable: %s", exc)
        all_records, sponsorships = None, {}
        incomplete.append("registry")

    try:
        cfg_agents, cfg_archived = _read_config(request.app.state, effective_include)
        if cfg_agents is None:
            incomplete.append("config")
    except Exception as exc:
        logger.warning("agent directory: config unreadable: %s", exc)
        cfg_agents, cfg_archived = None, None
        incomplete.append("config")

    if "registry" in incomplete and "config" in incomplete:
        raise HTTPException(status_code=503, detail="agent stores unavailable")

    candidates, unresolved_count = _build_candidates(
        all_records,
        sponsorships,
        cfg_agents,
        cfg_archived,
        allowed_statuses,
        is_human=is_human,
    )

    visible: list[dict] = []
    other_owners_count = 0
    agent_owner = ""
    if caller_agent_id is not None:
        if all_records is not None:
            me = next(
                (
                    r for r in all_records
                    if r["canonical_id"] == caller_agent_id and r.get("status") == "active"
                ),
                None,
            )
            if me is None:
                # The identity check proved an active agent; a missing row here
                # means it was revoked between the check and this read.
                raise HTTPException(status_code=401, detail="authentication required")
            agent_owner = str(me.get("user_id") or "")
            agent_projects = set(sponsorships.get(caller_agent_id, []))
        else:
            agent_owner = ""
            agent_projects = set()
        # The own-row clause is by canonical id, and the owner clause
        # requires a NON-EMPTY owner: two ownerless agents (user_id "")
        # are not each other's owner's agents and must not see each other
        # without a shared project.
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
        headers = _bus_read_headers(_controller_service_token(request))
        seen_map = await _last_seen(request.app.state, headers)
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

    # Stable colours: order by join date (created_ts, then id) with active and
    # suspended agents in the first group so adding a newer agent, suspending /
    # reactivating, or toggling ?include= never moves an existing agent's colour.
    assigned_colours: dict[str, str] = {}
    if is_human:
        ordered_primary = sorted(
            (c for c in visible if c["status"] in ("active", "suspended")),
            key=lambda c: (c.get("created_ts") or "", c["canonical_id"]),
        )
        ordered_other = sorted(
            (c for c in visible if c["status"] not in ("active", "suspended")),
            key=lambda c: (c.get("created_ts") or "", c["canonical_id"]),
        )
        colour_order = [c["canonical_id"] for c in (*ordered_primary, *ordered_other)]
        assigned_colours = _assign_colours(
            colour_order,
            {cid: str(vr.get("colour") or "") for cid, vr in view_rows.items()},
        )

    # Count normalised names across all candidates so display_name is only used
    # for last_seen lookup when no other row shares that key (as display_name,
    # handle, or config name).
    name_key_counts: Counter[str] = Counter()
    for c in candidates:
        rec = c["rec"]
        cfg = c["cfg"] or {}
        row_keys = {
            _key(rec.get("handle") or ""),
            _key(rec.get("display_name") or ""),
            _key(cfg.get("name") or "") if cfg else "",
        } - {""}
        for k in row_keys:
            name_key_counts[k] += 1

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

        lookup_keys = [cid, handle]
        dn_key = _key(display_name)
        if dn_key and name_key_counts[dn_key] == 1:
            lookup_keys.append(display_name)
        last_seen = _lookup_last_seen(seen_map, *lookup_keys)
        if c["deployed"]:
            state = str(cfg.get("status") or "offline")
        else:
            state = _state_from_seen(last_seen, now)

        same_owner_or_self = is_human or (
            cid == caller_agent_id or (bool(agent_owner) and c["owner"] == agent_owner)
        )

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
            "picture": str(cfg.get("avatar_hash") or rec.get("picture") or ""),
            "actions": _actions_for(c["deployed"], is_human=is_human, status=c["status"]),
        }
        if same_owner_or_self:
            row["state"] = state
            row["last_seen"] = last_seen
            row["machine"] = str(cfg.get("remote") or rec.get("machine") or "")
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
            "unresolved_count": unresolved_count if caller_is_admin else 0,
            "incomplete": incomplete,
        }
    return {"agents": agents, "incomplete": incomplete}
