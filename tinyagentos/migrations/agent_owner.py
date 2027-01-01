"""agent_owner -- give every ownerless config agent a registry owner.

A per-agent local token acts for the agent's registry owner. A config or
imported agent with no registry row (no ``registry_canonical_id``, or one whose
row is gone) has no owner, so its token has no user and user-scoped routes such
as ``POST /api/chat/messages`` refuse it. This step assigns each such agent to
the install owner (the primary user), creating its registry row and writing
``registry_canonical_id`` into the config entry.

Idempotent: an agent whose registry row exists with an owner (whatever its
status) is never touched, so a second run changes nothing. A row with an empty
owner, as deploys wrote before they recorded the deployer, is given the
install owner.

When a dangling ``registry_canonical_id`` is replaced, the old id is recorded
on the config entry itself under ``view_rekey_from`` before ``config.yaml`` is
saved. After the config save succeeds, ``rekey_config_agent_views`` moves any
``agent_view`` and label rows still stored under ``view_rekey_from``,
``config:<id>``, or ``config:<name>`` (when that name is nobody's config id) to
the agent's saved ``registry_canonical_id``, clearing ``view_rekey_from`` only
after rekey succeeds.
"""

from __future__ import annotations

import logging

logger = logging.getLogger(__name__)


async def assign_ownerless_agents(config, registry, auth_mgr) -> list[str]:
    """Return the names of the agents assigned to the install owner."""
    owner = auth_mgr.get_primary_user() if auth_mgr is not None else None
    if not owner or not owner.get("id"):
        logger.info("agent_owner migration: no install owner yet; nothing assigned")
        return []
    assigned: list[str] = []
    for agent in config.agents:
        name = agent.get("name")
        if not isinstance(agent, dict) or not name:
            continue
        cid = agent.get("registry_canonical_id")
        existing = await registry.get(cid) if cid else None
        if existing is not None:
            # A deploy used to leave the registry owner empty; adopt such a row
            # for the install owner. A row with an owner is never touched.
            if not existing.get("user_id") and await registry.adopt_ownerless(cid, owner["id"]):
                assigned.append(name)
                logger.warning(
                    "agent_owner migration: agent %r had an empty registry owner; assigned to the install owner (%s)",
                    name, cid,
                )
            continue
        try:
            row = await registry.register(
                framework=agent.get("framework") or "none",
                display_name=agent.get("display_name") or name,
                user_id=owner["id"],
            )
        except Exception:  # noqa: BLE001 - one bad agent must not stop the rest
            logger.exception("agent_owner migration: could not register %r", name)
            continue
        new_cid = row["canonical_id"]
        if cid:
            pending = [str(x) for x in (agent.get("view_rekey_from") or []) if x]
            if str(cid) not in pending:
                pending.append(str(cid))
            agent["view_rekey_from"] = pending
        agent["registry_canonical_id"] = new_cid
        assigned.append(name)
        logger.warning(
            "agent_owner migration: agent %r had no registry owner; assigned to the install owner (%s)",
            name, new_cid,
        )
    return assigned


async def rekey_config_agent_views(config, view_store) -> bool:
    """Move legacy view rows to each agent's canonical id.

    Order:
    1. Persisted ``view_rekey_from`` ids on each linked agent (removed only
       once ``rekey_agent`` succeeds so failures retry on the next start).
    2. ``config:<id>`` for every linked agent.
    3. ``config:<name>`` for every linked agent whose ``name`` is not any
       agent's config ``id`` and not the id an archived agent is listed under.

    Returns True when any ``view_rekey_from`` list changed and config should
    be saved again.
    """
    if view_store is None or getattr(view_store, "_db", None) is None:
        return False

    linked: list[tuple[dict, str]] = []
    all_config_ids: set[str] = set()
    for agent in config.agents:
        if not isinstance(agent, dict):
            continue
        aid = str(agent.get("id") or "").strip()
        if aid:
            all_config_ids.add(aid)
        cid = str(agent.get("registry_canonical_id") or "").strip()
        if cid:
            linked.append((agent, cid))

    # An archived agent without a registry id is listed as ``config:<id>`` (see
    # agent_directory_join): its saved view must not go to a namesake of that id.
    archived_ids: set[str] = set()
    for arch in getattr(config, "archived_agents", None) or []:
        if not isinstance(arch, dict):
            continue
        orig = arch.get("original") if isinstance(arch.get("original"), dict) else {}
        if str(orig.get("registry_canonical_id") or "").strip():
            continue
        archived_ids.add(str(
            arch.get("id") or arch.get("archived_slug") or orig.get("id") or orig.get("name") or ""
        ).strip())

    dirty = False
    for agent, cid in linked:
        pending = [str(x) for x in (agent.get("view_rekey_from") or []) if x]
        if not pending:
            continue
        remaining: list[str] = []
        for old_id in dict.fromkeys(pending):
            try:
                moved = await view_store.rekey_agent(old_id, cid)
                if moved:
                    logger.info(
                        "agent_owner migration: rekeyed agent_view %r -> %r for %d user(s)",
                        old_id, cid, moved,
                    )
            except Exception:  # noqa: BLE001 - keep in view_rekey_from for next start
                logger.exception(
                    "agent_owner migration: could not rekey agent_view %r -> %r",
                    old_id, cid,
                )
                remaining.append(old_id)
        if remaining != pending:
            dirty = True
            if remaining:
                agent["view_rekey_from"] = remaining
            else:
                agent.pop("view_rekey_from", None)

    # Second pass: all config:<id> pairs before any config:<name> pair.
    pairs: list[tuple[str, str]] = []
    for agent, cid in linked:
        aid = str(agent.get("id") or "").strip()
        if aid:
            pairs.append((f"config:{aid}", cid))
    for agent, cid in linked:
        name = str(agent.get("name") or "").strip()
        if name and name not in all_config_ids and name not in archived_ids:
            pairs.append((f"config:{name}", cid))

    for old_key, new_cid in dict.fromkeys(pairs):
        try:
            moved = await view_store.rekey_agent(old_key, new_cid)
            if moved:
                logger.info(
                    "agent_owner migration: rekeyed agent_view %r -> %r for %d user(s)",
                    old_key, new_cid, moved,
                )
        except Exception:  # noqa: BLE001 - next start will retry
            logger.exception(
                "agent_owner migration: could not rekey agent_view %r -> %r",
                old_key, new_cid,
            )
    return dirty


async def run_agent_owner_startup(config, registry, auth_mgr, view_store, save_fn) -> list[str]:
    """Run ownership assignment, persist config, and only then rekey agent views."""
    assigned = await assign_ownerless_agents(config, registry, auth_mgr)
    if assigned and config.config_path and config.config_path.exists():
        await save_fn(config, config.config_path)
    dirty = await rekey_config_agent_views(config, view_store)
    if dirty and config.config_path and config.config_path.exists():
        await save_fn(config, config.config_path)
    return assigned
