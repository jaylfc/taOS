"""Who may link an agent to a machine, and what a device then sees of it."""
from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable

from tinyagentos.coding_live.containers import owner_of
from tinyagentos.coding_live.wire import folder_name


async def _active_agents(app_state, user_id: str) -> dict[str, dict]:
    registry = getattr(app_state, "agent_registry", None)
    if not user_id or getattr(registry, "_db", None) is None:
        return {}
    return {r["canonical_id"]: r for r in await registry.list_for_user(user_id, status="active")
            if r.get("user_id") == user_id and not r.get("revoked_at")}


async def link_agent(app_state, canonical_id: str, *, container_id: str = "", machine: str = "",
                     project: str = "", by_user: str = "", just_created: bool = False,
                     instead_of: Iterable[str] = ()) -> str:
    """The one way to set a link. "" when it is set, or why it is not.

    ``by_user``: the signed-in owner; without it taOS sets it, for a recorded
    container only. ``project``: only the sessions in that folder. ``just_created``: taOS made this container for this agent a
    moment ago; its record may still name nobody. ``instead_of``: this agent's
    other ids, which then have no link of their own."""
    agent = await app_state.agent_registry.get(canonical_id)
    if agent is None or agent.get("revoked_at") or agent.get("status") != "active" \
            or not agent.get("user_id") or (by_user and agent["user_id"] != by_user):
        return "no such agent"
    owner, store = agent["user_id"], app_state.coding_live_store
    if container_id and machine or (not by_user and not container_id):
        return "one container or one machine"
    if project:
        try:
            folder_name(project)
        except ValueError as exc:
            return str(exc)
        if not container_id and not machine:
            return "a project needs its machine"
    if container_id:
        record = await app_state.app_containers.get(container_id)
        holder = owner_of(app_state, record) if record is not None else None
        nobody_yet = just_created and record is not None and not record["owner_id"]
        if holder is None or (holder != owner and not nobody_yet):
            return "no such container"
    elif machine and not any(not c["container_id"] and c["machine"] == machine
                             for c in await store.list_collectors(owner)):
        return "no such machine"
    done = await store.set_agent_link(owner, canonical_id, container_id=container_id,
                                      machine=machine, project=project, by_owner=bool(by_user),
                                      instead_of=instead_of)
    return "" if done else "the owner has decided"


async def link_new_container(app_state, canonical_id: str, name: str) -> str:
    """After taOS made the container *name* on this controller for an agent."""
    records = getattr(app_state, "app_containers", None)
    if records is None or getattr(app_state, "coding_live_store", None) is None:
        return "nothing to link with"
    made = [r for r in await records.list(node="local", runtime="lxc") if r["backend_ref"] == name]
    if len(made) != 1:
        return "no such container"
    return await link_agent(app_state, canonical_id, container_id=made[0]["id"], just_created=True)


async def sessions_with_agents(app_state, user_id: str) -> list[dict]:
    """This person's sessions with ``agents``, those linked to the session's
    machine, and ``agent_id``, set only where one agent and one session are
    left: with several, nobody can say whose session it is. A session that went
    to an agent's folder later is listed for that agent and never given to it."""
    store = app_state.coding_live_store
    rows, linked = await store.sessions_and_links(user_id)
    active = await _active_agents(app_state, user_id) if linked else {}
    here = {r["id"] for r in rows}
    agents_of, sessions_of, sure = defaultdict(set), defaultdict(set), set()
    for session, agent, certain in linked:
        if session in here and agent in active:
            agents_of[session].add(agent)
            sessions_of[agent].add(session)
            if certain:
                sure.add((session, agent))
    for row in rows:
        agents = sorted(agents_of[row["id"]])
        row["agents"] = agents
        row["agent_id"] = (
            agents[0] if len(agents) == 1 and len(sessions_of[agents[0]]) == 1
            and (row["id"], agents[0]) in sure else None)
    return rows


async def agents_with_sessions(app_state, user_id: str) -> set[str]:
    return {a for row in await sessions_with_agents(app_state, user_id) for a in row["agents"]}
