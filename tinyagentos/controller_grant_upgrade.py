"""Deliver the controller's grant set once per identity (tsk-oxo3uu).

The controller's own identity started with one grant, ``records:write``. It
now also holds ``a2a_receive``, so that the bus lets it read for the owner. An
install made before this change gets the new grant at its next start, once, and
a grant the owner revokes stays revoked.

Revoking deletes the row, so the grants alone cannot tell "revoked" from
"never given". The grants database therefore also records that the set was
delivered to an identity, in the same transaction as the grants themselves:
after a crash or an error either both are there or neither is.

* Delivered to this identity: nothing is added, whatever else is missing.
* A fresh identity, or one that never got a first token (it may have stopped
  between its registration and its grants): the full set.
* An identity from before this change: only the scopes added since then. A
  ``records:write`` the owner revoked is not brought back.
"""
from __future__ import annotations

import logging
from typing import Any

logger = logging.getLogger(__name__)

# What an identity made before deliveries were recorded was given.
CONTROLLER_GRANTS_V1 = ("records:write",)

GRANT_SET = "controller_v2"


async def upgrade_grant_set_once(
    grants: Any,
    record: dict,
    *,
    unfinished: bool,
    current_grants: tuple[str, ...],
) -> bool:
    """Give the identity in *record* the scopes in *current_grants* it was
    never given. *unfinished*: it was made just now, or has no first token yet.

    False when the set could not be delivered. The caller goes on: an identity
    that has a token must have it renewed whatever happens here. While the
    first token is still owed the error is raised instead, because that missing
    token is what tells the next pass to deliver the full set.
    """
    scopes = current_grants if unfinished else tuple(
        s for s in current_grants if s not in CONTROLLER_GRANTS_V1
    )
    try:
        await grants.deliver_set_once(record["canonical_id"], GRANT_SET, scopes)
        return True
    except Exception as exc:
        if unfinished:
            raise
        logger.error(
            "controller grant set not delivered (%s); the next pass tries again",
            type(exc).__name__,
        )
        return False
