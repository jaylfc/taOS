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
"""

from __future__ import annotations

import logging

from fastapi.responses import JSONResponse

logger = logging.getLogger(__name__)


async def register_config_agent_for_request(
    request, display_name: str, framework: str = "none",
) -> tuple[str | None, JSONResponse | None]:
    """Register a newly created or imported config agent in ``agent_registry``.

    Returns ``(canonical_id, None)`` on success (or ``(None, None)`` when no
    initialized registry is attached to ``request.app.state``), or
    ``(None, error_response)`` when registration fails.
    """
    ar = getattr(request.app.state, "agent_registry", None)
    if ar is None or getattr(ar, "_db", None) is None:
        return None, None
    user_id = getattr(request.state, "user_id", None) or ""
    if not user_id:
        auth_mgr = getattr(request.app.state, "auth", None)
        owner = auth_mgr.get_primary_user() if auth_mgr is not None else None
        user_id = (owner or {}).get("id") or ""
    try:
        rec = await ar.register(
            framework=framework or "none",
            display_name=display_name,
            user_id=user_id,
        )
    except ValueError as e:
        return None, JSONResponse({"error": str(e)}, status_code=400)
    except Exception as e:
        logger.exception("agent_registry.register(%s) failed", display_name)
        return None, JSONResponse(
            {"error": f"Could not register agent in registry: {e}"}, status_code=500,
        )
    return rec.get("canonical_id"), None


async def assign_ownerless_agents(config, registry, auth_mgr, view_store=None) -> list[str]:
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
        old_keys: list[str] = []
        if cid:
            old_keys.append(str(cid))
        cfg_id = str(agent.get("id") or agent.get("name") or "").strip()
        if cfg_id:
            old_keys.append(f"config:{cfg_id}")
        agent["registry_canonical_id"] = new_cid
        if view_store is not None and getattr(view_store, "_db", None) is not None:
            for old_key in dict.fromkeys(old_keys):
                try:
                    moved = await view_store.rekey_agent(old_key, new_cid)
                    if moved:
                        logger.info(
                            "agent_owner migration: rekeyed agent_view %r -> %r for %d user(s)",
                            old_key, new_cid, moved,
                        )
                except Exception:  # noqa: BLE001 - view rekey must not block ownership assignment
                    logger.exception(
                        "agent_owner migration: could not rekey agent_view %r -> %r",
                        old_key, new_cid,
                    )
        assigned.append(name)
        logger.warning(
            "agent_owner migration: agent %r had no registry owner; assigned to the install owner (%s)",
            name, new_cid,
        )
    return assigned
