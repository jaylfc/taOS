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
3. otherwise, and when that owner's account is gone, the first admin -- the same
   fallback ``tinyagentos/routes/notifications.py`` uses for an agent's own post;
4. ``None`` only when there are no accounts to send to (an old single-password
   install), so that install still sees its notices as a broadcast.

It never answers "everyone" for a row that describes one person's agent.
"""
from __future__ import annotations

import logging
from typing import TYPE_CHECKING

if TYPE_CHECKING:  # pragma: no cover - typing only
    from tinyagentos.agent_registry_store import AgentRegistryStore
    from tinyagentos.auth import AuthManager
    from tinyagentos.config import AppConfig


logger = logging.getLogger(__name__)


def existing_person_or_admin(user_id: str | None, auth: "AuthManager | None") -> str | None:
    """*user_id* while that account exists, otherwise the first admin.

    A row for an account that is gone is seen by nobody. ``None`` only without
    accounts, or when nobody is known and the account list cannot be read.
    """
    if auth is None:
        return user_id or None
    try:
        users = auth.list_users()
    except Exception:  # noqa: BLE001 - a broken store must not raise here
        logger.warning("notification recipient: account list unreadable", exc_info=True)
        return user_id or None
    if not users:
        return None
    if user_id and any(u.get("id") == user_id for u in users):
        return user_id
    return str(next((u for u in users if u.get("is_admin")), users[0])["id"])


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
                return existing_person_or_admin(str(stamped), auth)
            canonical_id = agent.get("registry_canonical_id") or ""
            break

    # 2. The registry row. A configured agent is attributed ONLY through its
    #    canonical id (its name is a slug another user could also mint); a name
    #    that is not a configured agent resolves by handle, then unique slug.
    owner = None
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
                owner = str(record["user_id"])
        except Exception:  # noqa: BLE001 - e.g. a shutdown must go on without the owner
            logger.warning("notification recipient: owner lookup failed for %s", name, exc_info=True)

    # 3 and 4. No owner, or one whose account is gone: the first admin.
    return existing_person_or_admin(owner, auth)
