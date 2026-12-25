"""Resolve who a notification about ONE person's agent should go to.

``NotificationStore.add()`` / ``emit_event()`` treat a row without ``user_id``
as a notice for everyone, so it lands in every account's bell. Some callers
describe ONE person's agent or permission and only forgot the recipient. This
module answers the recipient for the cases where only an agent NAME is known.

It mirrors ``tinyagentos.auth_context.resolve_agent_owner`` (the lookup the
routes already use to attribute an agent), but takes the pieces it needs
directly (config / registry / auth) so it also works for the scheduler,
disk-quota and knowledge callers, which have no ``Request``.

Order:

1. the owner stamped on the config agent entry, if any;
2. otherwise the owner of the registry row the entry points at (by
   ``registry_canonical_id``), or, for a name that is not a configured agent,
   the row matching the name by handle / unique slug;
3. otherwise the first admin -- the same fallback
   ``tinyagentos/routes/notifications.py`` uses for an agent's own post;
4. ``None`` only when there are no accounts to send to (an old single-password
   install), so that install still sees its notices as a broadcast.

It never answers "everyone" for a row that describes one person's agent.
"""
from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:  # pragma: no cover - typing only
    from tinyagentos.agent_registry_store import AgentRegistryStore
    from tinyagentos.auth import AuthManager
    from tinyagentos.config import AppConfig


async def owner_for_agent(
    agent_name: str | None,
    *,
    config: "AppConfig | None" = None,
    registry: "AgentRegistryStore | None" = None,
    auth: "AuthManager | None" = None,
) -> str | None:
    """Return the ``user_id`` a notice about *agent_name* should go to.

    ``None`` only when there are no accounts to send to (a legacy single-password
    install), so the row still broadcasts there. Never returns a broadcast
    sentinel for a row about one person.
    """
    name = (agent_name or "").strip()

    # 1. A configured agent entry: a stamped owner, else its canonical id.
    canonical_id = ""
    configured = False
    if config is not None:
        for agent in getattr(config, "agents", None) or []:
            if not isinstance(agent, dict) or agent.get("name") != name:
                continue
            configured = True
            stamped = agent.get("user_id")
            if stamped:
                return str(stamped)
            canonical_id = agent.get("registry_canonical_id") or ""
            break

    # 2. The registry row. A configured agent is attributed ONLY through its
    #    canonical id (its name is a slug another user could also mint); a name
    #    that is not a configured agent resolves by handle, then unique slug.
    if registry is not None and name:
        try:
            record = None
            if configured:
                if canonical_id:
                    record = await registry.get(canonical_id)
            else:
                record = await registry.get_by_handle(name)
                if record is None and await registry.count_by_slug(name) == 1:
                    record = await registry.get_by_slug(name)
            if record is not None and record.get("user_id"):
                return str(record["user_id"])
        except RuntimeError:
            pass  # registry not initialised; fall through to the admin fallback

    # 3. No owner known: the first admin, never "everyone".
    if auth is not None:
        try:
            admins = [u for u in auth.list_users() if u.get("is_admin")]
        except Exception:  # noqa: BLE001 - a broken store must not raise here
            admins = []
        if admins:
            return str(admins[0]["id"])

    # 4. No accounts at all (legacy single-password install): let it broadcast.
    return None