"""Which agent a project member row stands for (tsk-gs5qe4).

``project_members.member_id`` holds more than one spelling of an agent:

- the registry canonical id: consent and assign flows, and the add route for
  an agent that is only in the registry;
- the hex id or the name of a configured agent: tasks, routines and the a2a
  channel of a project are keyed by it (see ``AgentRef.assignee_value``), so
  the add route keeps it;
- a registry handle: rows written before the add route stored the canonical id.

Everything that compares members with an agent's identity goes through here, so
a project with older rows works without a migration.
"""

from __future__ import annotations

from datetime import datetime, timezone


def _configured_agent(app_state, spelled: str) -> dict | None:
    """The configured agent with that hex id, else with that name."""
    agents = getattr(getattr(app_state, "config", None), "agents", None) or []
    for key in ("id", "name"):
        for agent in agents:
            if agent.get(key) == spelled:
                return agent
    return None


def _registered_by(record: dict, when: float) -> bool:
    """True when the identity existed at *when*; an unreadable date does not."""
    try:
        created = datetime.fromisoformat(str(record.get("created_ts")))
    except ValueError:
        return False
    if created.tzinfo is None:
        created = created.replace(tzinfo=timezone.utc)
    return created.timestamp() <= when


async def canonical_agent_id(
    app_state, spelled: str, *, added_at: float | None = None
) -> str | None:
    """The canonical id of the agent spelled *spelled*, or ``None``.

    A canonical id stands for itself. A configured hex id or name comes before
    a handle, because names and handles may collide and the a2a channel reads
    them in that order. A handle is free again once its agent is revoked:
    with *added_at* (when the row was written) an identity registered later
    does not count, so it does not inherit the membership.
    """
    registry = getattr(app_state, "agent_registry", None)
    if registry is None or not spelled:
        return None
    try:
        if await registry.get(spelled) is not None:
            return spelled
        agent = _configured_agent(app_state, spelled)
        if agent is not None:
            return agent.get("registry_canonical_id") or None
        record = await registry.get_by_handle(spelled)
    except RuntimeError:  # store not initialised
        return None
    if record is None or (added_at is not None and not _registered_by(record, added_at)):
        return None
    return record["canonical_id"]


async def _agent_rows(app_state, pstore, project_id: str) -> list[tuple[str, str | None]]:
    """``(member_id, canonical id or None)`` of every native member.

    A human member is a contact, and the id of a clone is made up from its
    source and the project; neither names an agent of its own.
    """
    return [
        (m["member_id"], await canonical_agent_id(
            app_state, m["member_id"], added_at=m["added_at"]
        ))
        for m in await pstore.list_members(project_id)
        if m["member_kind"] == "native"
    ]


async def project_agent_ids(app_state, pstore, project_id: str) -> set[str]:
    """The canonical ids of the agents that are in the project now."""
    return {cid for _mid, cid in await _agent_rows(app_state, pstore, project_id) if cid}


async def stored_member_id(app_state, pstore, project_id: str, spelled: str) -> str:
    """The ``member_id`` under which the agent spelled *spelled* is, or is to be, stored.

    The row the agent already has, whatever its spelling, so an agent is never
    in a project twice. Without one: the canonical id for a registry agent; a
    configured agent and an unknown id stay as given.
    """
    canonical = await canonical_agent_id(app_state, spelled)
    if canonical is None:
        return spelled
    for member_id, cid in await _agent_rows(app_state, pstore, project_id):
        if cid == canonical:
            return member_id
    return spelled if _configured_agent(app_state, spelled) else canonical
