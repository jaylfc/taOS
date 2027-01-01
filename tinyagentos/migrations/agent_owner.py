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

After ``config.yaml`` is saved, ``rekey_config_agent_views`` moves any
``agent_view`` and label rows still stored under ``config:<id or name>`` (or a
replaced dangling canonical id) to the agent's saved ``registry_canonical_id``.
Running it on every start makes view migration self-healing if a previous run
failed to rekey, and running it only after the config save succeeds ensures a
failed save never leaves views pointing at an unsaved id.
"""

from __future__ import annotations

import logging

logger = logging.getLogger(__name__)


async def assign_ownerless_agents(
    config, registry, auth_mgr, *, rekey_map: dict[str, str] | None = None,
) -> list[str]:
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
        if cid and rekey_map is not None:
            rekey_map[str(cid)] = new_cid
        agent["registry_canonical_id"] = new_cid
        assigned.append(name)
        logger.warning(
            "agent_owner migration: agent %r had no registry owner; assigned to the install owner (%s)",
            name, new_cid,
        )
    return assigned


async def rekey_config_agent_views(
    config, view_store, extra_rekeys: dict[str, str] | None = None,
) -> int:
    """Move any legacy ``config:<id>`` (or replaced) view rows to each agent's canonical id.

    Cheap on every startup: ``rekey_agent`` does a single read and returns 0
    without writing when no legacy rows exist.
    """
    if view_store is None or getattr(view_store, "_db", None) is None:
        return 0
    pairs: list[tuple[str, str]] = []
    if extra_rekeys:
        pairs.extend(extra_rekeys.items())
    for agent in config.agents:
        if not isinstance(agent, dict):
            continue
        cid = str(agent.get("registry_canonical_id") or "").strip()
        if not cid:
            continue
        for key in (agent.get("id"), agent.get("name")):
            val = str(key or "").strip()
            if val:
                pairs.append((f"config:{val}", cid))
    total = 0
    for old_key, new_cid in dict.fromkeys(pairs):
        try:
            moved = await view_store.rekey_agent(old_key, new_cid)
            if moved:
                total += moved
                logger.info(
                    "agent_owner migration: rekeyed agent_view %r -> %r for %d user(s)",
                    old_key, new_cid, moved,
                )
        except Exception:  # noqa: BLE001 - next start will retry
            logger.exception(
                "agent_owner migration: could not rekey agent_view %r -> %r",
                old_key, new_cid,
            )
    return total


async def run_agent_owner_startup(config, registry, auth_mgr, view_store, save_fn) -> list[str]:
    """Run ownership assignment, persist config, and only then rekey agent views."""
    rekey_map: dict[str, str] = {}
    assigned = await assign_ownerless_agents(config, registry, auth_mgr, rekey_map=rekey_map)
    if assigned and config.config_path and config.config_path.exists():
        await save_fn(config, config.config_path)
    await rekey_config_agent_views(config, view_store, extra_rekeys=rekey_map)
    return assigned
