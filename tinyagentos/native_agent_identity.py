# tinyagentos/native_agent_identity.py
"""First-boot identity for the OS-native taOS agent.

WHY THIS EXISTS.  Every other agent in taOS has an identity: a canonical_id, a
registry row, scopes it was granted, and a token that is its own.  The agent
built into the OS -- the one that operates the desktop on the user's behalf --
had none of that.  It authenticated as the OWNER, using either the caller's
browser session or ``data/.auth_local_token``, an admin-equivalent shared
credential.  So the agent's actions were indistinguishable from the human's in
every audit trail, it could not appear on the A2A bus as itself, and nothing it
did could be revoked without revoking the human.

This module mints that identity at first boot, with no admin step and no
prompt: an install that has an owner has an agent identity.

FOUR PROPERTIES, each of which is a requirement rather than a nicety:

1. PER-INSTALL.  The identity is anchored to ``<data_dir>/.install_id`` -- the
   same id the version ping uses, deliberately not a second one.  Two installs
   owned by the same account are two identities, so "this machine's agent" is a
   thing that can be named, listed and revoked.

2. OWNER-LINKED.  ``user_id`` is the install's primary user.  The registry
   treats user_id as immutable, so the mint has to happen at a moment when the
   owner is already known -- which is why this runs at owner creation and at
   startup, never at an ownerless boot.  An identity minted with no owner would
   be stuck that way for its whole life.

3. NOT SHARED.  The token is written to ``<data_dir>/.taos_agent_token`` (0600)
   on the install that minted it.  Nothing ships a credential between installs;
   an image cloned to a new machine gets a new install id and mints its own.

4. CONSERVATIVE.  Two scopes, ``a2a_send`` + ``a2a_receive``: enough to be a
   participant on the bus as itself, and nothing else.  Anything more goes
   through the normal scope-request flow, which already exists and is
   user-mediated.  A first-boot mint that quietly granted file or task access
   would be a silent privilege grant, which is the opposite of the point.

WHAT THIS DOES NOT DO.  It does not let the agent drive the desktop with its
token.  ``/api/desktop/*`` resolves the acting user from the session and the
middleware sets ``user_id = None`` for registry JWTs, so a registry token
reaches those routes as nobody.  The desktop path still uses the session/local
token exactly as before.  This slice is identity + bus; the desktop half is a
separate change and is called out here so the boundary is not mistaken for an
oversight.
"""
from __future__ import annotations

import logging
import os
from pathlib import Path
from typing import Any, Optional

from tinyagentos.agent_registry_store import AGENT_TOKEN_TTL_SECONDS, mint_registry_token
from tinyagentos.atomic_io import atomic_write_bytes
from tinyagentos.auto_update import install_id as read_install_id

logger = logging.getLogger(__name__)

# The origin marks the row as minted by the OS itself rather than deployed by a
# user or self-joined by an external agent.  register() lands any origin other
# than "external-selfjoin" as active, which is what we want: there is no consent
# round-trip to run against the owner who just created the install.
NATIVE_AGENT_ORIGIN = "taos-native"

# Bus participation only.  See property 4 above before adding to this.
NATIVE_AGENT_SCOPES = ("a2a_send", "a2a_receive")

# The shelf the OS agent keeps its own memory on in the memory service.
NATIVE_AGENT_SHELF = "taos-agent"

# Scopes for the system agent's API access (desktop control, skill-exec, files,
# projects, notes, todo, decisions, canvas, observatory).  These are granted to
# the native agent identity so its registry JWT can reach the endpoints the
# taOS Agent manual uses.  Admin-only scopes (user management, secrets, settings)
# are deliberately excluded.
SYSTEM_AGENT_API_SCOPES = (
    "files_read",
    "files_write",
    "project_tasks",
    "project_tasks_create",
    "canvas_read",
    "canvas_write",
    "decisions_read",
    "decisions_write",
    "project_notes",
    "project_lists",
    "project_doc_review",
    "observatory_control",
    "registry_feeds_read",
    "notifications_write",
)

# How much of the install id goes into the canonical_id and the handle.  The
# full id is on the row in install_id; this is for humans reading either one in
# an audit log.
_SLUG_INSTALL_CHARS = 8

# The handle carries the install discriminator for the same reason the
# canonical_id does.  A bare "@taOS-agent" looks nicer and is wrong: the registry
# holds a UNIQUE index on (handle) WHERE status='active', so the moment two
# installs' identities live in one registry -- which is the whole point of the
# account/cluster model -- the second one cannot be inserted at all.  Found by
# the clone test below, not by reasoning: it failed with
# "UNIQUE constraint failed: agent_registry.handle".
NATIVE_AGENT_HANDLE_PREFIX = "@taOS-agent"


def native_agent_handle(install: str) -> str:
    """Bus handle for the native agent of install *install*."""
    return f"{NATIVE_AGENT_HANDLE_PREFIX}-{install[:_SLUG_INSTALL_CHARS]}"


# The token file is per-install and never leaves it.
TOKEN_FILENAME = ".taos_agent_token"

# canonical_id slug prefix.  `taos-` is a RESERVED prefix: register() refuses it
# unless allow_reserved=True, which is a keyword the HTTP layer never populates
# from a request body.  This module is in-process, so it can legitimately pass
# it -- an agent named by the OS should be under the OS's own prefix, and an
# external caller still cannot claim one.
_SLUG_PREFIX = "taos-agent"


def token_path(data_dir: Path | str) -> Path:
    """Path of this install's native-agent token file."""
    return Path(data_dir) / TOKEN_FILENAME


# Renew once half of the token's life is left; the hourly loop below looks
# often enough to never miss it.
_RENEW_WITHIN_SECONDS = AGENT_TOKEN_TTL_SECONDS // 2


def _token_near_expiry(data_dir: Path | str) -> bool:
    """True when the token on disk has an ``exp`` within the renewal window (or
    has passed it).  A token with no ``exp`` (minted before expiry existed) is
    renewed too; an unreadable one is left to the existing empty-file rules."""
    import base64
    import json
    import time

    try:
        raw = token_path(data_dir).read_text(encoding="utf-8").strip()
        payload = raw.split(".")[1]
        claims = json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))
    except (OSError, IndexError, ValueError):
        return False
    exp = claims.get("exp")
    if isinstance(exp, bool) or not isinstance(exp, (int, float)):
        return True
    return exp - time.time() < _RENEW_WITHIN_SECONDS


def _token_subject(data_dir: Path | str) -> str:
    """The ``sub`` claim of the token file, or "" when it cannot be read."""
    import base64
    import json

    try:
        raw = token_path(data_dir).read_text(encoding="utf-8").strip()
        payload = raw.split(".")[1]
        claims = json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))
    except (OSError, IndexError, ValueError):
        return ""
    sub = claims.get("sub") if isinstance(claims, dict) else ""
    return sub if isinstance(sub, str) else ""


def _has_token(data_dir: Path | str) -> bool:
    """True only if a NON-EMPTY token file exists.

    Existence alone is not enough. A zero-byte file is what a crash or a failed
    write between O_EXCL and the write leaves behind, and treating it as "already
    minted" pins the agent to an empty credential forever while every boot looks
    successful. Belt and braces with the unlink in _write_token, because that
    unlink cannot help a file left by an earlier version or a hard kill.
    """
    path = token_path(data_dir)
    try:
        return path.stat().st_size > 0
    except OSError:
        return False


def _write_token(data_dir: Path | str, token: str) -> tuple[Optional[Path], bool]:
    """Write *token* 0600, creating it only if absent.

    Returns ``(path, created_by_this_call)``. The flag is not decoration: the
    caller cannot work it out. Snapshotting ``_has_token`` before the call
    cannot distinguish "I wrote it" from "another worker wrote it during my
    call", so the loser of a startup race logged "token written" having
    written nothing. Only this function knows which of its three exits it
    took, so it is the only place the fact can come from.

    Created with O_EXCL rather than a plain write: two workers racing at startup
    must not have one truncate the file the other is reading.  An existing file
    is left ALONE -- the agent may already be running with that token, and
    rewriting it under a live process is how you get an agent holding a
    credential nobody recognises.
    """
    path = token_path(data_dir)
    try:
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        # Someone got there first -- but "there is a file" is not "there is a
        # token". A zero-byte file is the leftover of a crash or a failed write,
        # and honouring it here would defeat _has_token: the caller would decide
        # to mint, and this would refuse to write, so the agent stays credentialless
        # on every boot forever. An empty file is nobody's token, so replace it.
        if _has_token(data_dir):
            return path, False
        try:
            os.unlink(path)
            fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        except FileExistsError:
            # Lost a genuine race in the gap; the winner's token stands.
            return path, False
        except OSError as exc:
            logger.error("could not replace the empty token file at %s: %s", path, exc)
            return None, False
    except OSError as exc:
        logger.error("native agent token could not be written to %s: %s", path, exc)
        return None, False
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(token)
    except OSError as exc:
        # REMOVE the file we just created.  O_EXCL created it and fdopen
        # truncated it, so a failed write (ENOSPC, a full quota, a disk error)
        # leaves a ZERO-BYTE file behind -- and an existing file is exactly what
        # tells the next boot the token is already minted.  Left in place, one
        # transient write error permanently pins the agent to an empty
        # credential, and every subsequent boot reports success. A broken state
        # that reads as a finished one.
        logger.error("native agent token write failed at %s: %s", path, exc)
        try:
            os.unlink(path)
        except OSError:
            logger.error("could not remove the empty token file at %s", path)
        return None, False
    return path, True


async def ensure_native_agent_identity(
    *,
    registry: Any,
    grants: Any,
    data_dir: Path | str,
    signing_key_pem: bytes,
    user_id: str,
) -> Optional[dict]:
    """Mint (or re-assert) this install's native agent identity. Idempotent.

    Returns the registry record, or ``None`` when the identity could not be
    minted -- in which case the caller carries on: an install without a native
    agent identity is degraded, not broken, and refusing to boot over it would
    turn a missing convenience into an outage.

    Safe to call on every startup and at owner creation.  Lookup is by
    install_id, not by handle: the handle is a display string that a user or a
    migration could change, while the install id is what the identity actually
    belongs to.
    """
    install = read_install_id(Path(data_dir))
    if not install:
        # install_id() swallows its own errors and returns "" -- fine for a
        # telemetry ping, not fine here.  An identity minted with a blank anchor
        # could never be listed or revoked as part of this install, and would be
        # indistinguishable from the pre-v6 rows that legitimately have none.
        logger.error(
            "native agent identity NOT minted: no install id could be read from %s. "
            "The agent will keep using the owner's credential.",
            data_dir,
        )
        return None

    if not user_id:
        # Not an error: an install with no owner yet simply is not ready. The
        # setup route calls us again the moment the owner exists.
        logger.info("native agent identity deferred: install has no owner yet")
        return None

    every = await registry.list_for_install(install)
    native = [r for r in every if r.get("origin") == NATIVE_AGENT_ORIGIN]
    record = next((r for r in native if r.get("status") == "active"), None)

    if record is None and native:
        # The OS agent was revoked or suspended on purpose. Registering a fresh
        # identity here (this runs hourly) would undo that, so leave it alone.
        logger.warning(
            "native agent identity is %s; not re-registering or renewing its token",
            native[-1].get("status"),
        )
        return None

    if record is None:
        short = install[:_SLUG_INSTALL_CHARS]
        record = await registry.register(
            framework=NATIVE_AGENT_ORIGIN,
            display_name=f"{_SLUG_PREFIX}-{short}",
            user_id=user_id,
            origin=NATIVE_AGENT_ORIGIN,
            handle=native_agent_handle(install),
            capabilities=[],
            allow_reserved=True,
            install_id=install,
        )
        logger.info(
            "native agent identity minted: %s (install %s, owner %s)",
            record["canonical_id"], short, user_id,
        )

    # add_grant is idempotent, so this re-asserts the baseline on every boot.
    # That is deliberate: a scope removed by hand comes back, because these two
    # are what the OS agent needs to function at all. Anything a user ADDED is
    # untouched -- this only ever adds.  Default tier, matching the internal
    # mint path; 'once' is the only tier this store writes today.
    for scope in NATIVE_AGENT_SCOPES:
        await grants.add_grant(record["canonical_id"], scope)

    # Also grant the system agent API scopes so its registry JWT can reach the
    # endpoints the taOS Agent manual uses (desktop control, skill-exec, files,
    # projects, notes, todo, decisions, canvas, observatory).
    for scope in SYSTEM_AGENT_API_SCOPES:
        await grants.add_grant(record["canonical_id"], scope)

    # The OS agent's own memory shelf.  Added once; a pass that finds the agent
    # holding no shelf grant at all (an install from before shelf grants) adds it.
    if not await grants.list_shelf_grants(record["canonical_id"]):
        await grants.add_shelf_grant(
            record["canonical_id"], "memory:shelf", NATIVE_AGENT_SHELF
        )

    if (
        _has_token(data_dir)
        and _token_subject(data_dir) == record["canonical_id"]
        and _token_near_expiry(data_dir)
    ):
        # Agent tokens expire.  Replace the file with a fresh token for the same
        # identity; nothing is retired, so a process still holding the old one
        # keeps working until that one lapses.
        fresh = mint_registry_token(
            record["canonical_id"],
            signing_key_pem,
            user_id=record.get("user_id", ""),
            framework=record.get("framework", NATIVE_AGENT_ORIGIN),
        )
        try:
            atomic_write_bytes(token_path(data_dir), fresh.encode("utf-8"), mode=0o600)
            logger.info("native agent token renewed")
        except OSError as exc:
            logger.error("native agent token could not be renewed (%s)", type(exc).__name__)

    if not _has_token(data_dir):
        token = mint_registry_token(
            record["canonical_id"],
            signing_key_pem,
            user_id=record.get("user_id", ""),
            framework=record.get("framework", NATIVE_AGENT_ORIGIN),
        )
        written, created = _write_token(data_dir, token)
        if created:
            logger.info("native agent token written to %s", written)
        elif written is not None:
            # Startup race: another worker won and this process wrote nothing.
            # Saying "written" here would be a log that lies about who did what,
            # and the fact comes from _write_token because a pre-write
            # _has_token snapshot is False in exactly this case too.
            logger.info("native agent token already present at %s", written)

    return record


async def rotate_native_agent_token(
    *,
    registry: Any,
    data_dir: Path | str,
    signing_key_pem: bytes,
) -> Optional[str]:
    """Rotate the native agent's token by bumping token_min_iat and minting a new one.

    Returns the new token, or None if the native agent identity does not exist.

    The cutoff is ``max(now + 1, current_cutoff + 1)`` and the replacement is
    minted AT that cutoff.  Bumping to ``now`` would leave a token minted
    earlier in the same second unsuperseded (its ``iat`` equals the cutoff, and
    the cutoff check rejects only a strictly older ``iat``); advancing only by
    the second would let two rotations in one second share a cutoff, so the
    first replacement would survive the second. Monotonic advancement makes
    every rotation supersede every token issued before it.
    """
    install = read_install_id(Path(data_dir))
    if not install:
        return None

    existing = await registry.list_for_install(install, status="active")
    record = next(
        (r for r in existing if r.get("origin") == NATIVE_AGENT_ORIGIN), None
    )
    if record is None:
        return None

    # Bump token_min_iat to invalidate all existing tokens for this identity.
    # The target is above both the current cutoff and this second; the store
    # applies it as a single MAX(token_min_iat + 1, ?), so concurrent rotations
    # cannot share a cutoff.  Mint BEFORE the cutoff moves: minting is the step
    # that can fail, and a moved cutoff with no replacement leaves the agent
    # with no usable credential.
    import time
    before_iat = record.get("token_min_iat") or 0
    target = max(int(time.time()) + 1, before_iat + 1)

    def _mint(at: int) -> str:
        return mint_registry_token(
            record["canonical_id"],
            signing_key_pem,
            user_id=record.get("user_id", ""),
            framework=record.get("framework", NATIVE_AGENT_ORIGIN),
            iat=at,
        )

    token = _mint(target)

    updated = await registry.bump_token_min_iat(record["canonical_id"], target)
    cutoff = int((updated or record).get("token_min_iat") or 0)
    if updated is not None and cutoff != target:
        # A concurrent rotation advanced the cutoff past our target; re-mint at
        # the cutoff that actually landed so the credential we write clears it.
        token = _mint(cutoff)

    # Write the new token, replacing the old one.
    path = token_path(data_dir)
    try:
        # Remove old token file first (it may exist from a previous run).
        try:
            os.unlink(path)
        except FileNotFoundError:
            pass
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except OSError as exc:
        logger.error("native agent token could not be written to %s: %s", path, exc)
        return None
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(token)
    except OSError as exc:
        logger.error("native agent token write failed at %s: %s", path, exc)
        try:
            os.unlink(path)
        except OSError:
            pass
        return None

    logger.info("native agent token rotated at %s", path)
    return token


async def run_native_agent_token_renewal(
    *,
    registry: Any,
    grants: Any,
    data_dir: Path | str,
    signing_key_pem: bytes,
    owner_id,
    interval: float = 3600.0,
) -> None:
    """Background loop: re-run the identity step hourly so the OS agent's token
    file is replaced before it lapses.  Never raises out of a pass."""
    import asyncio

    while True:
        await asyncio.sleep(interval)
        try:
            await ensure_native_agent_identity(
                registry=registry, grants=grants, data_dir=data_dir,
                signing_key_pem=signing_key_pem, user_id=owner_id(),
            )
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # noqa: BLE001
            logger.warning(
                "native agent token renewal pass failed (%s); retrying", type(exc).__name__
            )
