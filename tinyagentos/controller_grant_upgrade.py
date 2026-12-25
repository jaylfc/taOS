"""Deliver the controller's grant set once per identity (tsk-oxo3uu).

The controller's own identity started with one grant, ``records:write``. It
now also holds ``a2a_receive``, so that the bus lets it read for the owner. An
install made before this change gets the new grant at its next start, once, and
a grant the owner revokes stays revoked.

Revoking deletes the row, so the grants store cannot tell "revoked" from
"never given". A marker file in the data directory says the set was delivered.
It holds the canonical_id it was delivered to: a marker left over from an
identity that no longer exists counts for nothing.

* Delivered to this identity: nothing is added, whatever else is missing.
* A fresh identity, or one that never got a first token (it may have stopped
  between its registration and its grants): the full set.
* An identity from before this change: only the scopes added since then. A
  ``records:write`` the owner revoked is not brought back.

If the marker cannot be written, the added scopes are taken back and the next
pass tries again. Keeping them would let every hourly pass bring a revoked
grant back.
"""
from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

from tinyagentos.atomic_io import atomic_write_bytes

logger = logging.getLogger(__name__)

# What an identity made before the marker existed was given.
CONTROLLER_GRANTS_V1 = ("records:write",)

GRANT_SET_MARKER = ".controller_grants_v2"


def marker_path(data_dir: Path | str) -> Path:
    """Path of this install's delivery marker."""
    return Path(data_dir) / GRANT_SET_MARKER


def _marker_names(path: Path, cid: str) -> bool:
    """Whether the marker says the set was delivered to *cid*. Raises when it
    is there and cannot be read."""
    try:
        return path.read_text(encoding="utf-8").strip() == cid
    except FileNotFoundError:
        return False


async def upgrade_grant_set_once(
    grants: Any,
    record: dict,
    data_dir: Path | str,
    *,
    created: bool,
    token_missing: bool,
    current_grants: tuple[str, ...],
) -> bool:
    """Give the identity in *record* the scopes in *current_grants* it was
    never given. See the module docstring for the cases.

    False when the set is not (known to be) delivered. The caller goes on: an
    identity that has a token must have it renewed whatever happens here. Only
    a failure while a first token is still owed is raised, because that missing
    token is what tells the next pass to deliver the full set.
    """
    unfinished = created or token_missing
    try:
        return await _deliver(
            grants, record["canonical_id"], marker_path(data_dir),
            created=created,
            scopes=current_grants if unfinished else _added(current_grants),
            added=_added(current_grants),
        )
    except Exception as exc:
        if unfinished:
            raise
        logger.error(
            "controller grant set not delivered (%s); the next pass tries again",
            type(exc).__name__,
        )
        return False


def _added(current_grants: tuple[str, ...]) -> tuple[str, ...]:
    """The scopes that came after the first grant set."""
    return tuple(s for s in current_grants if s not in CONTROLLER_GRANTS_V1)


async def _deliver(
    grants: Any,
    cid: str,
    path: Path,
    *,
    created: bool,
    scopes: tuple[str, ...],
    added: tuple[str, ...],
) -> bool:
    # A marker cannot be about an identity made a moment ago: do not look.
    if not created:
        try:
            if _marker_names(path, cid):
                return True
        except (OSError, UnicodeDecodeError) as exc:
            # It may say "delivered": adding now could bring a revoked grant back.
            logger.error(
                "controller grant marker %s cannot be read (%s); no grant added",
                path, type(exc).__name__,
            )
            return False

    for scope in scopes:
        await grants.add_grant(cid, scope)
    try:
        atomic_write_bytes(path, f"{cid}\n".encode(), mode=0o600)
        return True
    except OSError as exc:
        # The write can fail after the file is in place (the folder's fsync).
        # The next pass will believe that marker, so the grants must stay.
        try:
            if _marker_names(path, cid):
                return True
        except (OSError, UnicodeDecodeError):
            pass
        for scope in added:
            await grants.revoke_grant(cid, scope)
        logger.error(
            "controller grant marker %s cannot be written (%s); %s not granted, "
            "the next pass tries again",
            path, type(exc).__name__, ", ".join(added),
        )
        return False
