"""Who a shared folder's members are: people, agents, and who is asking.

Members are kept by fixed id: a person's account id or an agent's registry id.
Names are only used to look an id up.
"""
from __future__ import annotations

from dataclasses import dataclass

from fastapi import HTTPException, Request

from tinyagentos.agent_registry_store import CONTROLLER_ORIGIN
from tinyagentos.agent_token_auth import check_agent_identity
from tinyagentos.auth_context import agent_bound_name, is_legacy_owner

#: The person at this computer while it has no accounts of its own.
MACHINE_OWNER = "@machine-owner"


@dataclass(frozen=True)
class Member:
    kind: str  # "person" or "agent"
    id: str


class SharedFolderDirectory:
    """Reads accounts, the agent registry and the configured agents, live."""

    def __init__(self, state):
        self._state = state

    # -- people ----------------------------------------------------------
    def owner_id(self) -> str | None:
        primary = self._state.auth.get_primary_user()
        return primary["id"] if primary else None

    def person(self, user_id: str) -> dict | None:
        return self._state.auth.get_user_by_id(user_id) if user_id else None

    def person_id_for(self, ref: str) -> str | None:
        """The account id for an id or a current user name."""
        if self.person(ref):
            return ref
        record = self._state.auth.find_user(ref)
        return record.get("id") if record else None

    def person_is_live(self, user_id: str) -> bool:
        if user_id == MACHINE_OWNER:
            return self.owner_id() is None
        return self.person(user_id) is not None

    def is_admin(self, member: Member) -> bool:
        if member.kind != "person":
            return False
        if member.id == MACHINE_OWNER:
            return self.owner_id() is None
        record = self.person(member.id)
        return bool(record and record.get("is_admin"))

    # -- agents ------------------------------------------------------------
    def _configured_ids(self) -> set[str]:
        return {a.get("registry_canonical_id") for a in self._state.config.agents} - {None, ""}

    def is_configured(self, canonical_id: str) -> bool:
        return canonical_id in self._configured_ids()

    def _archived(self) -> list[dict]:
        return list(getattr(self._state.config, "archived_agents", None) or [])

    async def agent_is_live(self, canonical_id: str) -> bool:
        try:
            record = await self._state.agent_registry.get(canonical_id)
        except RuntimeError:  # registry not started
            return False
        if (record is None or record.get("status") != "active"
                or record.get("origin") == CONTROLLER_ORIGIN):
            return False
        if self.is_configured(canonical_id):
            return True
        return not any((e.get("original") or {}).get("registry_canonical_id") == canonical_id
                       for e in self._archived())

    async def person_of(self, canonical_id: str) -> str | None:
        """The account an agent belongs to, when that account is still there."""
        try:
            record = await self._state.agent_registry.get(canonical_id)
        except RuntimeError:  # registry not started
            return None
        user_id = (record or {}).get("user_id") or None
        if user_id is None or self.person_is_live(user_id):
            return user_id
        return MACHINE_OWNER if self.owner_id() is None else None

    async def is_live(self, member: Member) -> bool:
        if member.kind == "person":
            return self.person_is_live(member.id)
        if member.kind == "agent":
            return await self.agent_is_live(member.id)
        return False

    async def agents_named(self, name: str) -> set[str]:
        """Every agent, past or present, that *name* can mean.

        An agent without a registry id is listed under a placeholder, so that it
        still counts towards a name meaning more than one. Raises RuntimeError
        while the registry is not started.
        """
        found: set[str] = set()
        for agent in self._state.config.agents:
            if agent.get("name") == name:
                found.add(agent.get("registry_canonical_id") or "?configured")
        for entry in self._archived():
            original = entry.get("original") or {}
            if name in (original.get("name"), entry.get("archived_slug")):
                found.add(original.get("registry_canonical_id") or f"?{entry.get('id')}")
        for record in await self._state.agent_registry.list_all():
            if record.get("origin") == CONTROLLER_ORIGIN:
                continue
            if name in (record.get("canonical_id"), record.get("handle")):
                found.add(record["canonical_id"])
        return found

    async def match_old_name(self, name: str) -> tuple[str, bool] | None:
        """The one registered agent *name* can mean, and whether taOS deployed it.

        Raises RuntimeError while the registry is not started.
        """
        found = await self.agents_named(name)
        if len(found) != 1:
            return None
        record = await self._state.agent_registry.get(next(iter(found)))
        if not record:
            return None
        return record["canonical_id"], record.get("origin") == "taos-deployed"

    async def is_waiting_for_id(self, name: str) -> bool:
        """Whether *name* means one agent configured here that has no registry id yet."""
        return await self.agents_named(name) == {"?configured"}

    def configured_agent_id(self, name: str) -> str | None:
        """The registry id of the agent configured here as *name*, never read as an id or a handle."""
        ids = {a.get("registry_canonical_id") for a in self._state.config.agents if a.get("name") == name}
        return next(iter(ids)) if len(ids) == 1 else None

    async def agent_id_for(self, ref: str) -> str | None:
        """A present agent's registry id for its id, configured name or handle."""
        if await self.agent_is_live(ref):
            return ref
        configured = [a for a in self._state.config.agents if a.get("name") == ref]
        if configured:
            candidates = {a.get("registry_canonical_id") or "" for a in configured}
        else:
            candidates = await self.agents_named(ref)
        live = [c for c in candidates if c and await self.agent_is_live(c)]
        return live[0] if len(live) == 1 else None

    async def label(self, kind: str, member_id: str) -> str:
        if kind == "person":
            record = self.person(member_id)
            return record.get("username", "") if record else ""
        if kind == "agent":
            for agent in self._state.config.agents:
                if agent.get("registry_canonical_id") == member_id:
                    return agent.get("name", "")
            record = await self._state.agent_registry.get(member_id)
            return (record or {}).get("display_name", "")
        return member_id


async def caller(request: Request) -> Member | None:
    """Who is asking. None is an agent or credential that can hold no membership.

    An agent's credential is always the agent, never the person who owns it.
    """
    state = request.state
    via = str(getattr(state, "via", None) or "")
    bound = agent_bound_name(request)
    if bound:
        for agent in request.app.state.config.agents:
            if agent.get("name") == bound and agent.get("registry_canonical_id"):
                return Member("agent", agent["registry_canonical_id"])
        return None
    if via.startswith("registry_jwt"):
        try:
            canonical_id = await check_agent_identity(request)
        except HTTPException as exc:
            if exc.status_code == 403:  # a genuine token, an agent not active
                return None
            raise
        return Member("agent", canonical_id) if canonical_id else None
    user_id = getattr(state, "user_id", None)
    if via in ("session", "local_token") and user_id:
        return Member("person", user_id)
    if via == "local_token" or is_legacy_owner(request):
        return Member("person", MACHINE_OWNER)
    return None
