"""Apply a person's AgentViewStore settings to the paired-device agent list."""
from __future__ import annotations

import logging
import sqlite3

logger = logging.getLogger(__name__)


async def load_owner_view(state, owner_id: str | None) -> dict | None:
    """Return the owner's view data, or None when absent/empty/unavailable."""
    if not owner_id:
        return None
    store = getattr(state, "agent_view", None)
    if store is None or getattr(store, "_db", None) is None:
        return None
    try:
        rows = await store.all_rows(owner_id)
        groups = await store.list_groups(owner_id)
        labels = await store.list_labels(owner_id)
        agent_labels = await store.all_agent_labels(owner_id)
        if not rows and not groups and not labels and not agent_labels:
            return None
    except (sqlite3.Error, RuntimeError, AttributeError):
        logger.warning("device agents: agent_view cannot be read", exc_info=True)
        return None
    rows_by_id = {r["agent_id"]: r for r in rows}
    groups_by_id = {g["id"]: g for g in groups}
    group_order = {
        g["id"]: (g.get("position") if g.get("position") is not None else 0, g["id"])
        for g in groups
    }
    labels_by_id = {l["id"]: l for l in labels}
    return {
        "rows_by_id": rows_by_id,
        "groups_by_id": groups_by_id,
        "group_order": group_order,
        "labels_by_id": labels_by_id,
        "agent_labels": agent_labels,
    }


def view_preserved_ids(view_data: dict | None) -> set[str]:
    """Agent ids that survive the 7-day filter because the owner named, grouped or ordered them."""
    if not view_data:
        return set()
    groups_by_id = view_data["groups_by_id"]
    kept: set[str] = set()
    for agent_id, row in view_data["rows_by_id"].items():
        if row.get("hidden"):
            continue
        has_name = bool(str(row.get("shown_name") or "").strip())
        has_group = row.get("group_id") in groups_by_id
        has_pos = row.get("position") is not None
        if has_name or has_group or has_pos:
            kept.add(agent_id)
    return kept


def _candidate_ids(agent: dict, config_id_map: dict[str, str] | None) -> list[str]:
    cids: list[str] = []
    for raw in agent.get("ids") or []:
        cid = str(raw or "").strip()
        if cid and cid not in cids:
            cids.append(cid)
    if not agent.get("outside"):
        name = str(agent.get("name") or "").strip()
        if config_id_map:
            mapped = config_id_map.get(name)
            if mapped and mapped not in cids:
                cids.append(mapped)
        if name:
            fallback = f"config:{name}"
            if fallback not in cids:
                cids.append(fallback)
    return cids


def _match_row(cids: list[str], rows_by_id: dict) -> tuple[str | None, dict | None]:
    for cid in cids:
        if cid in rows_by_id:
            return cid, rows_by_id[cid]
    return None, None


def _group_payload(group_id, groups_by_id: dict) -> dict | None:
    if group_id is None or group_id not in groups_by_id:
        return None
    g = groups_by_id[group_id]
    return {
        "id": g["id"],
        "name": str(g.get("name") or ""),
        "colour": str(g.get("colour") or ""),
        "position": g.get("position"),
    }


def _labels_payload(cids: list[str], labels_by_id: dict, agent_labels: dict) -> list[dict]:
    seen_ids: set[int] = set()
    items: list[dict] = []
    for cid in cids:
        for lid in agent_labels.get(cid) or []:
            if lid in seen_ids or lid not in labels_by_id:
                continue
            seen_ids.add(lid)
            lbl = labels_by_id[lid]
            items.append({
                "text": str(lbl.get("text") or ""),
                "colour": str(lbl.get("colour") or ""),
            })
    return items


def apply_owner_view(
    agents: list[dict],
    view_data: dict,
    max_agents: int,
    config_id_map: dict[str, str] | None = None,
) -> list[dict]:
    """Filter hidden agents, attach view fields, sort, and enforce *max_agents* arranged-first."""
    rows_by_id = view_data["rows_by_id"]
    groups_by_id = view_data["groups_by_id"]
    group_order = view_data["group_order"]
    labels_by_id = view_data["labels_by_id"]
    agent_labels = view_data["agent_labels"]

    enriched: list[tuple[dict, str]] = []
    for agent in agents:
        cids = _candidate_ids(agent, config_id_map)
        matched_id, row = _match_row(cids, rows_by_id)
        if row and row.get("hidden"):
            continue
        raw_shown = str(row.get("shown_name") or "").strip() if row else ""
        colour = str(row.get("colour") or "") if row else ""
        group = _group_payload(row.get("group_id"), groups_by_id) if row else None
        position = row.get("position") if row else None
        labels = _labels_payload(cids, labels_by_id, agent_labels)
        updated = dict(agent)
        updated["shown_name"] = raw_shown or str(agent.get("name") or "")
        updated["colour"] = colour
        updated["labels"] = labels
        updated["group"] = group
        updated["position"] = position
        enriched.append((updated, matched_id or (cids[0] if cids else "")))

    has_order = any(a["group"] is not None or a["position"] is not None for a, _ in enriched)
    if has_order:
        def _order_key(item: tuple[dict, str]) -> tuple:
            a, aid = item
            grp = a["group"]
            pos = a["position"]
            sname = str(a["shown_name"]).casefold()
            if grp is not None:
                return (0, group_order[grp["id"]], pos is None, pos or 0, sname, aid)
            return (1, (0, 0), pos is None, pos or 0, sname, aid)

        enriched.sort(key=_order_key)
    else:
        enriched.sort(key=lambda item: (
            not item[0].get("attention"),
            str(item[0].get("status") or "").lower() != "running",
            str(item[0].get("name") or "").lower(),
        ))

    ordered = [a for a, _ in enriched]
    if len(ordered) <= max_agents:
        return ordered

    # Keep arranged agents before unarranged; among unarranged, deployed before outside.
    priority = sorted(
        range(len(ordered)),
        key=lambda i: (
            not (ordered[i]["group"] is not None or ordered[i]["position"] is not None),
            bool(ordered[i].get("outside")),
            i,
        ),
    )
    keep_indices = set(priority[:max_agents])
    return [a for i, a in enumerate(ordered) if i in keep_indices]
