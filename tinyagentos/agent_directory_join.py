"""Read-only union helpers for the unified agent directory (tsk-4tkejj).

Kept separate from ``agent_directory.py`` so store reading and strict
``registry_canonical_id`` joining stay small and easy to audit.
"""
from __future__ import annotations

import logging
from typing import Any

logger = logging.getLogger(__name__)

# Warn at most once per dangling id per process so frequent directory polls
# never flood the logs.
_LOGGED_DANGLING: set[str] = set()


def _warn_dangling_once(cid: str, kind: str) -> None:
    if cid in _LOGGED_DANGLING:
        return
    _LOGGED_DANGLING.add(cid)
    logger.warning("agent directory: dangling %s registry_canonical_id %s omitted", kind, cid)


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
                _warn_dangling_once(linked, "active")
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
            rec = all_rec_by_cid.get(orig_cid)
            if rec is None:
                if all_records is not None:
                    unresolved_count += 1
                    _warn_dangling_once(orig_cid, "archived")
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
