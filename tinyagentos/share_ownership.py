"""Who may share a thing with another person, per kind of thing.

A share is only as good as the person who made it: it counts while that person
owns the thing, or is an administrator. The same rule is asked twice, when the
share is made (``routes/user_shares.py``) and each time it is used
(``UserSharesStore.user_can_access``), so a share stops working when the thing
changes hands or the sharer loses the role.
"""
from __future__ import annotations

import logging
from pathlib import Path
from types import SimpleNamespace

from tinyagentos.auth_context import resolve_agent_owner
from tinyagentos.user_shares_store import UserSharesStore

logger = logging.getLogger(__name__)


async def _agent_owner(app, agent_id: str) -> str | None:
    # resolve_agent_owner only reads request.app.state.
    return await resolve_agent_owner(SimpleNamespace(app=app), agent_id)


async def _project_owner(app, project_id: str) -> str | None:
    store = getattr(app.state, "project_store", None)
    project = await store.get_project(project_id) if store is not None else None
    return (project or {}).get("user_id") or None


#: Kind of thing -> how to find its owner. A kind that is not here cannot be
#: shared: nobody could say whose it is.
_OWNER_OF = {
    "agent": _agent_owner,
    "project": _project_owner,
}

SHAREABLE_KINDS = frozenset(_OWNER_OF)


async def may_share(app, resource_type: str, resource_id: str, user_id: str) -> bool:
    """True when *user_id* is a current account that owns the thing or is an admin.

    Fails closed: an unknown kind, an unknown account, a thing without an owner
    or a lookup error all answer False (an admin needs no owner lookup).
    """
    owner_of = _OWNER_OF.get(resource_type)
    if owner_of is None or not resource_id or not user_id:
        return False
    try:
        account = app.state.auth.get_user_by_id(user_id)
        if account is None:
            return False
        if account.get("is_admin"):
            return True
        return await owner_of(app, resource_id) == user_id
    except Exception:
        logger.warning("share owner lookup failed for a %s", resource_type, exc_info=True)
        return False


def checked_shares_store(db_path: Path, get_app) -> UserSharesStore:
    """The shares store, asking ``may_share`` about the sharer on every use.

    *get_app* returns the app; it is called on use, since the store is built
    before the app is.
    """
    async def sharer_check(resource_type: str, resource_id: str, sharer_id: str) -> bool:
        return await may_share(get_app(), resource_type, resource_id, sharer_id)

    return UserSharesStore(db_path, sharer_check)
