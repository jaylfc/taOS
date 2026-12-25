from __future__ import annotations

"""Agent Registry store - canonical agent-identity persistence.

Each registered agent gets a unique canonical_id minted once (immutable) and
a signed JWT-style token issued at registration time.  The signing key is an
Ed25519 keypair persisted to disk on first use (mirroring the VAPID keypair
approach in routes/desktop_browser/vapid.py).

The public key is exposed via GET /api/agents/registry/pubkey so the A2A bus
(taOSmd) can verify tokens independently without needing the private key.
"""

import asyncio
import hashlib
import json
import logging
import re
import time
import unicodedata
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

import aiosqlite

from tinyagentos.base_store import BaseStore
from tinyagentos.config import slugify_agent_name

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Schema
# ---------------------------------------------------------------------------

SCHEMA = """
CREATE TABLE IF NOT EXISTS agent_registry (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    canonical_id        TEXT    NOT NULL UNIQUE,
    display_name        TEXT    NOT NULL DEFAULT '',
    framework           TEXT    NOT NULL DEFAULT '',
    user_id             TEXT    NOT NULL DEFAULT '',
    origin              TEXT    NOT NULL DEFAULT 'taos-deployed',
    handle              TEXT    NOT NULL DEFAULT '',
    role                TEXT,
    capabilities        TEXT    NOT NULL DEFAULT '[]',
    created_ts          TEXT    NOT NULL,
    revoked_at          TEXT,
    status              TEXT    NOT NULL DEFAULT 'active',
    sponsor_contact_id  TEXT
);

-- Per-(identity, project) sponsorship association (D1 rework, #2048).
-- A single agent identity can be reused BY HANDLE across projects, and each
-- project's delegating contact sponsors the identity independently.  One row
-- per (canonical_id, project_id) describes exactly one sponsorship, so each
-- contact's cascade finds exactly what they sponsored in their own project.
CREATE TABLE IF NOT EXISTS agent_sponsorship (
    canonical_id        TEXT    NOT NULL,
    project_id          TEXT    NOT NULL,
    sponsor_contact_id  TEXT    NOT NULL,
    created_at          REAL    NOT NULL,
    PRIMARY KEY (canonical_id, project_id)
);
"""

# Partial unique index: at most ONE active agent may own any given non-empty
# handle. SQLite enforces this atomically, so two concurrent consent approvals
# of the same identity_claim cannot both flip to 'active' with the same handle.
# Pending / suspended / revoked rows and empty handles are excluded from the
# index, so (a) a handle can be reused once its owner leaves 'active', and (b)
# pre-existing empty-handle active agents never block the index's creation.
#
# This index references the ``status`` column, which is added by
# _migration_v1_add_status on the migration path.  Per BaseStore's contract it
# therefore CANNOT live in SCHEMA (the executescript runs before migrations and
# would crash on a pre-status table); it is created in _post_init after the
# migration guarantees the column exists.
ACTIVE_HANDLE_INDEX = """
CREATE UNIQUE INDEX IF NOT EXISTS ux_agent_active_handle
    ON agent_registry(handle)
    WHERE status = 'active' AND handle != '';
"""

# ---------------------------------------------------------------------------
# Lifecycle state machine
# ---------------------------------------------------------------------------

VALID_STATUSES = frozenset({"pending", "active", "suspended", "revoked", "rejected"})

# Bios (#2119): a short, agent-maintained "who is who" line on the registry
# record. The cap keeps the directory skimmable; control characters are
# stripped on write because a bio is agent-authored free text that OTHER
# agents read -- it is untrusted data, and embedded newlines/NULs would let one
# agent forge structure (fake line breaks, truncated strings) in whatever
# surface renders it. The same reasoning extends past C0/C1 controls to the
# invisible Unicode troublemakers: format characters (Cf -- bidi overrides,
# zero-width spaces, isolates), line/paragraph separators (Zl/Zp) and lone
# surrogates (Cs) are dropped, and the text is NFKC-normalised so lookalike
# compatibility characters fold to their plain forms before storage.
BIO_MAX_CHARS = 200

_BIO_CONTROL_CHARS = re.compile(r"[\x00-\x1f\x7f-\x9f]")

_BIO_DROP_CATEGORIES = frozenset({"Cf", "Zl", "Zp", "Cs"})


def sanitize_bio(text: str) -> str:
    """Normalise *text* and strip everything a stored bio must not contain.

    NFKC-normalise, drop Unicode categories Cf/Zl/Zp/Cs and the C0/C1
    control range, then NFKC-normalise AGAIN: dropping a format character
    can join a base letter and a combining mark that only the second pass
    composes, so a single pass would store text that is not in normal
    form and over-count it against the cap. The control range comes out
    BEFORE that final pass for the same reason: a newline wedged between
    a base letter and a combining mark blocks composition just as a
    zero-width space does. Length is NOT enforced here
    -- callers check the sanitised length against BIO_MAX_CHARS so a bio
    that only exceeds the cap via stripped characters is not rejected for
    content that would never be stored (and one that only exceeds it
    AFTER normalisation is).
    """
    normalised = unicodedata.normalize("NFKC", text or "")
    kept = "".join(
        ch
        for ch in normalised
        if unicodedata.category(ch) not in _BIO_DROP_CATEGORIES
    )
    without_controls = _BIO_CONTROL_CHARS.sub("", kept)
    return unicodedata.normalize("NFKC", without_controls).strip()


# Maps (from_status, to_status) → True for allowed transitions.
_VALID_TRANSITIONS: frozenset[tuple[str, str]] = frozenset({
    ("pending",   "active"),      # approve
    ("pending",   "rejected"),    # reject
    ("active",    "suspended"),   # suspend
    ("suspended", "active"),      # reactivate
    ("active",    "revoked"),     # revoke (terminal)
    ("suspended", "revoked"),     # revoke (terminal)
    ("pending",   "revoked"),     # revoke (terminal)
    ("rejected",  "revoked"),     # revoke (terminal) - any non-terminal → revoked
    ("rejected",  "pending"),     # undo denial → re-open
    ("rejected",  "active"),      # undo denial → directly approve
})


def _assert_valid_transition(before: str, after: str) -> None:
    """Raise ValueError if the transition is not allowed."""
    if after not in VALID_STATUSES:
        raise ValueError(f"unknown status {after!r}; valid: {sorted(VALID_STATUSES)}")
    if (before, after) not in _VALID_TRANSITIONS:
        raise ValueError(
            f"invalid lifecycle transition: {before!r} → {after!r}"
        )


# ---------------------------------------------------------------------------
# Migration: add status column + backfill
# ---------------------------------------------------------------------------

async def _migration_v1_add_status(conn) -> None:
    """Add status column (idempotent) and backfill existing rows."""
    # Check if the column already exists (SQLite has no IF NOT EXISTS for ADD COLUMN
    # prior to 3.37 - use PRAGMA instead for broad compatibility).
    existing_cols = {
        row[1]
        for row in await (
            await conn.execute("PRAGMA table_info(agent_registry)")
        ).fetchall()
    }
    if "status" not in existing_cols:
        await conn.execute(
            "ALTER TABLE agent_registry ADD COLUMN status TEXT NOT NULL DEFAULT 'active'"
        )
    # Backfill: rows with revoked_at set → 'revoked'; others → 'active'.
    await conn.execute(
        "UPDATE agent_registry SET status = 'revoked' WHERE revoked_at IS NOT NULL AND status = 'active'"
    )
    await conn.commit()


async def _migration_v2_strip_at_display_name(conn) -> None:
    """Strip a leading '@' from display_name for all rows (idempotent).

    The '@' sigil is bus-addressing syntax only; it must never be stored
    in display_name.  Safe to run every startup - rows without a leading
    '@' are untouched by the WHERE clause.
    """
    # '@_%' requires at least one character after '@', so bare '@'-only rows
    # are intentionally left unchanged and cannot be produced as empty strings.
    await conn.execute(
        "UPDATE agent_registry SET display_name = substr(display_name, 2) "
        "WHERE display_name LIKE '@_%'"
    )
    await conn.commit()


async def _migration_v3_add_org_fields(conn) -> None:
    """Add title + reports_to columns (idempotent) for the org model (#161).

    ``reports_to`` references another row's canonical_id (the agent's
    manager); NULL means the agent has no manager (an org-tree root).
    """
    existing_cols = {
        row[1]
        for row in await (
            await conn.execute("PRAGMA table_info(agent_registry)")
        ).fetchall()
    }
    if "title" not in existing_cols:
        await conn.execute("ALTER TABLE agent_registry ADD COLUMN title TEXT")
    if "reports_to" not in existing_cols:
        await conn.execute("ALTER TABLE agent_registry ADD COLUMN reports_to TEXT")
    await conn.commit()


async def _migration_v4_dedupe_active_handles(conn) -> None:
    """Blank duplicate active handles so ux_agent_active_handle can be created.

    Handle uniqueness among active agents is a NEW invariant (the consent flow
    added it).  Databases created before it can legally hold two active rows
    with the same non-empty handle.  Creating the partial unique index over
    such a DB raises IntegrityError, and since this runs in lifespan the whole
    controller would fail to boot on every restart until manual DB surgery --
    unacceptable for a no-terminal appliance.

    Heal it non-destructively: keep the handle on the OLDEST active row (lowest
    id, the most likely original owner) and blank it on the rest.  The rows
    survive as active agents; empty handles are excluded from the index, so a
    freed handle can be reclaimed later.  Every change is logged so an operator
    can reconcile.  Idempotent: a clean DB has no duplicates and is untouched.
    """
    rows = await (
        await conn.execute(
            "SELECT id, canonical_id, handle FROM agent_registry "
            "WHERE status = 'active' AND handle != '' ORDER BY handle, id"
        )
    ).fetchall()

    seen_handles: set[str] = set()
    demoted: list[tuple[str, str]] = []  # (canonical_id, handle)
    for row in rows:
        handle = row[2]
        if handle in seen_handles:
            demoted.append((row[1], handle))
        else:
            seen_handles.add(handle)

    for canonical_id, handle in demoted:
        await conn.execute(
            "UPDATE agent_registry SET handle = '' WHERE canonical_id = ?",
            (canonical_id,),
        )
        logger.warning(
            "registry heal: blanked duplicate active handle %r on agent %s so the "
            "active-handle unique index can be created; reassign a handle if needed",
            handle,
            canonical_id,
        )
    if demoted:
        await conn.commit()


async def _migration_v5_add_token_min_iat(conn) -> None:
    """Add token_min_iat column (idempotent) for per-identity token rotation.

    Default value 0 means every existing row's tokens remain valid so the
    migration cannot lock the fleet out.  Future bumps store a Unix timestamp;
    any token whose ``iat`` claim is strictly less than this value is rejected
    during auth, allowing per-identity credential rotation without revoking the
    entire identity.
    """
    existing_cols = {
        row[1]
        for row in await (
            await conn.execute("PRAGMA table_info(agent_registry)")
        ).fetchall()
    }
    if "token_min_iat" not in existing_cols:
        await conn.execute(
            "ALTER TABLE agent_registry ADD COLUMN token_min_iat INTEGER NOT NULL DEFAULT 0"
        )
        await conn.commit()


async def _migration_v6_add_install_id(conn) -> None:
    """Add install_id column (idempotent), anchoring an identity to ONE install.

    Empty for every pre-existing row, which is correct rather than merely
    convenient: those identities were minted before installs were distinguished,
    so claiming to know which install they belong to would be an invention.  A
    blank install_id therefore means "unknown", never "this install".

    This is what makes per-install identities listable and revocable AS A GROUP
    (``list_for_install``): the account/cluster model has one owner holding
    identities across several installs, so "revoke that machine" has to be
    answerable without string-matching canonical_ids.
    """
    existing_cols = {
        row[1]
        for row in await (
            await conn.execute("PRAGMA table_info(agent_registry)")
        ).fetchall()
    }
    if "install_id" not in existing_cols:
        await conn.execute(
            "ALTER TABLE agent_registry ADD COLUMN install_id TEXT NOT NULL DEFAULT ''"
        )
        await conn.commit()


async def _migration_v7_add_sponsor_contact_id(conn) -> None:
    """Add sponsor_contact_id column (idempotent) for Cross-User Collab D1.

    Delegated agents (those minted via a contact's delegation-request flow)
    carry ``sponsor_contact_id`` linking back to the sponsoring contact.
    Existing rows (non-delegated) get NULL.
    """
    await _add_column(conn, "sponsor_contact_id", "TEXT")


# Sentinel project_id used when backfilling the association from the legacy
# sponsor_contact_id column.  Pre-association rows carry a sponsor but no
# project binding (the old column could not record one), so the backfilled
# association is keyed to this empty project_id.  It is deliberately distinct
# from any real project_id, which is always a non-empty string validated by
# the delegation flow.
_LEGACY_SPONSORSHIP_PROJECT = ""


async def _migration_v8_backfill_sponsorship(conn) -> None:
    """Backfill agent_sponsorship from the legacy sponsor_contact_id column.

    Databases created before the per-(identity, project) association carried
    sponsorship on ``agent_registry.sponsor_contact_id``.  This migration
    copies each stamped identity into an association row (idempotent via
    INSERT OR IGNORE) so a pre-existing single-sponsor identity reproduces the
    old cascade result exactly: ``list_by_sponsor`` finds it, and revoking the
    one association leaves no rows, so the identity is revoked.

    The legacy column is retained READ-ONLY for one release; new sponsorships
    are written to ``agent_sponsorship`` only.  The column is dropped in a
    later release.
    """
    rows = await (
        await conn.execute(
            "SELECT canonical_id, sponsor_contact_id FROM agent_registry "
            "WHERE sponsor_contact_id IS NOT NULL AND sponsor_contact_id != ''"
        )
    ).fetchall()
    if not rows:
        return
    now = time.time()
    for canonical_id, sponsor_contact_id in rows:
        await conn.execute(
            "INSERT OR IGNORE INTO agent_sponsorship "
            "(canonical_id, project_id, sponsor_contact_id, created_at) "
            "VALUES (?, ?, ?, ?)",
            (canonical_id, _LEGACY_SPONSORSHIP_PROJECT, sponsor_contact_id, now),
        )
    await conn.commit()


async def _migration_v9_add_bio(conn) -> None:
    """Add bio column (idempotent) for the agent directory (#2119).

    The bio lives on the registry record itself -- the registry is the
    identity source of truth, so a second store would split identity across
    two places and reintroduce exactly the divergence #2114 was about.
    Existing rows get the empty default: no bio is a truthful bio for an
    agent that has not written one yet.
    """
    await _add_column(conn, "bio", "TEXT NOT NULL DEFAULT ''")


async def _migration_v10_add_activity_shown(conn) -> None:
    """1: its owner lets devices show with whom it talks. NULL: nobody said so."""
    await _add_column(conn, "activity_shown", "INTEGER")


async def _migration_v11_add_activity_model_switches(conn) -> None:
    """Per-owner model switches for the screensavers, plus a use log.

    ``activity_model_shown`` stores the owner's switch per model; a model
    without a row counts as shown, so an owner who never touches it sees
    exactly what they saw before. ``activity_model_use`` notes that one of
    the owner's agents asked a model, at most once per minute per pair.
    Both tables live in this database and stay on this machine: they are not
    part of a registry export (like ``activity_shown``).
    """
    await conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS activity_model_shown (
            user_id    TEXT    NOT NULL,
            model      TEXT    NOT NULL,
            shown      INTEGER NOT NULL,
            PRIMARY KEY (user_id, model)
        );
        CREATE TABLE IF NOT EXISTS activity_model_use (
            user_id       TEXT    NOT NULL,
            model         TEXT    NOT NULL,
            canonical_id  TEXT    NOT NULL,
            last_at       REAL    NOT NULL,
            PRIMARY KEY (user_id, model, canonical_id)
        );
        """
    )
    await conn.commit()


async def _add_column(conn, name: str, kind: str) -> None:
    cur = await conn.execute("PRAGMA table_info(agent_registry)")
    if name not in {row[1] for row in await cur.fetchall()}:
        await conn.execute(f"ALTER TABLE agent_registry ADD COLUMN {name} {kind}")
        await conn.commit()


# ---------------------------------------------------------------------------
# Signing-key helpers (Ed25519, persisted to disk)
# ---------------------------------------------------------------------------

_REGISTRY_KEY_FILENAME = "agent_registry_signing.pem"


def load_or_create_signing_keypair(data_dir: Path) -> tuple[bytes, bytes]:
    """Return (private_key_pem_bytes, public_key_pem_bytes).

    Generates an Ed25519 keypair on first call and persists the private key
    PEM to ``<data_dir>/agent_registry_signing.pem`` with mode 0600.
    Subsequent calls load and return the same keypair.  Uses filelock to
    serialize the generate-or-load and atomic_write (tmp + rename) for the
    write so concurrent processes never see an empty or partial key.
    """
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    from cryptography.hazmat.primitives.serialization import (
        Encoding,
        NoEncryption,
        PrivateFormat,
        PublicFormat,
        load_pem_private_key,
    )
    from filelock import FileLock

    from tinyagentos.atomic_io import atomic_write_bytes

    data_dir.mkdir(parents=True, exist_ok=True)
    pem_path = data_dir / _REGISTRY_KEY_FILENAME
    lock_path = data_dir / (_REGISTRY_KEY_FILENAME + ".lock")

    with FileLock(str(lock_path)):
        if pem_path.exists():
            private_key = load_pem_private_key(pem_path.read_bytes(), password=None)
        else:
            private_key = Ed25519PrivateKey.generate()
            pem_bytes = private_key.private_bytes(
                Encoding.PEM, PrivateFormat.PKCS8, NoEncryption()
            )
            atomic_write_bytes(pem_path, pem_bytes, mode=0o600)

    private_pem = private_key.private_bytes(
        Encoding.PEM, PrivateFormat.PKCS8, NoEncryption()
    )
    public_pem = private_key.public_key().public_bytes(
        Encoding.PEM, PublicFormat.SubjectPublicKeyInfo
    )
    return private_pem, public_pem


# ---------------------------------------------------------------------------
# Token minting (compact JWT-style - header.payload.signature, base64url)
# ---------------------------------------------------------------------------

def _b64url_encode(data: bytes) -> str:
    import base64
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64url_decode(s: str) -> bytes:
    import base64
    padding = 4 - len(s) % 4
    if padding != 4:
        s += "=" * padding
    return base64.urlsafe_b64decode(s)


# The one place the "how do I keep this credential" rule is written down.  It
# is returned WITH every minted token (``storage_guidance`` in the mint
# responses) because the seconds right after the handover are the only chance
# the holder gets: the token is shown once and stored nowhere retrievable.  The
# rule itself is old (it lived only in docs and convention, never in the
# product); inlining it at mint is what makes it actionable.
TOKEN_STORAGE_GUIDANCE = (
    "Store this token in TWO locations that survive a machine migration "
    "(a rebuilt or replaced host takes a single copy with it). Both copies must "
    "be mode 0600 (owner read/write only) and outside any git working tree. The "
    "token is shown once and is stored nowhere retrievable; if it is lost, "
    "rotate this identity to get a replacement token rather than minting a new "
    "agent."
)


# Registry origin of the controller's own service identity.  A row with this
# origin is a service row: only a token of kind "service" speaks for it, and
# no agent-facing path accepts a token naming it (see agent_token_auth).
CONTROLLER_ORIGIN = "taos-controller"

# Agent tokens expire.  An agent holds its token in its environment, so the
# lifetime is long (30 days) and a token that has just lapsed can still be
# presented to the refresh route for 14 days to get a new one: a running agent
# is never stranded by expiry alone, while one that has been gone longer than
# that has to be re-issued by its owner.  Human tokens are short-lived session
# assertions (see human_assertion.py).
AGENT_TOKEN_TTL_SECONDS = 30 * 24 * 3600
AGENT_TOKEN_REFRESH_GRACE_SECONDS = 14 * 24 * 3600


def mint_registry_token(
    canonical_id: str,
    private_key_pem: bytes,
    *,
    user_id: str = "",
    framework: str = "",
    project_id: Optional[str] = None,
    principal_type: str = "agent",
    iat: Optional[int] = None,
    exp: Optional[int] = None,
    aud: Optional[str] = None,
) -> str:
    """Return a signed compact EdDSA JWT: <header>.<payload>.<signature> (base64url).

    The JWT header is exactly ``{"alg":"EdDSA","typ":"JWT"}`` so any standard
    Ed25519 JWT verifier (e.g. PyJWT, jose, or the cryptography lib directly)
    can verify it without importing tinyagentos code.

    Claims:
      sub           - canonical_id for agents, user_id for humans (the principal
                      identifier)
      iss           - "taos-registry"
      iat           - unix timestamp of issuance
      jti           - unique token id
      principal_type- "agent" (default), "human" or "service" — the principal
                      kinds verified through the same Ed25519 chain
      user_id       - owning user_id at registration time (agent tokens only)
      framework     - agent framework at registration time (agent tokens only)
      project_id    - project binding, present only when non-empty; absent means
                      the token is global (not bound to any project)
      kind          - "service", present only on service tokens.  The memory
                      service reads ``kind``; taOS's own verifiers read
                      ``principal_type``.  Both are emitted and both say
                      "service".  Authority is never in the token: scopes are
                      grants in the registry grants feed.
      exp           - unix expiry, present only when *exp* is given (service
                      tokens); ``verify_registry_token`` rejects a token past it.
                      Agent tokens also carry one (``iat`` +
                       ``AGENT_TOKEN_TTL_SECONDS`` unless *exp* is given); human
                       assertions carry a short one (see human_assertion.py).
      aud           - audience, present only when *aud* is given (human
                      assertions: the configured bus id).

    ``iat`` overrides the issuance timestamp (Unix seconds).  Rotation passes
    the identity's new ``token_min_iat`` cutoff here so the replacement token is
    born AT the cutoff and therefore clears it, even when the credential it
    supersedes was minted in the same second -- see
    ``rotate_tokens`` in routes/agent_registry.py for why that matters.

    Signed with Ed25519 over the UTF-8 bytes of ``<header_b64url>.<payload_b64url>``.
    """
    from cryptography.hazmat.primitives.serialization import load_pem_private_key

    private_key = load_pem_private_key(private_key_pem, password=None)

    header = _b64url_encode(
        json.dumps({"alg": "EdDSA", "typ": "JWT"}, separators=(",", ":")).encode()
    )
    claims: dict = {
        "sub": canonical_id,
        "iss": "taos-registry",
        "iat": int(time.time()) if iat is None else int(iat),
        "jti": uuid.uuid4().hex,
        "principal_type": principal_type,
    }
    if principal_type == "agent":
        claims["user_id"] = user_id
        claims["framework"] = framework
    if project_id:
        claims["project_id"] = project_id
    if principal_type == "service":
        claims["kind"] = "service"
    if exp is None and principal_type == "agent":
        exp = claims["iat"] + AGENT_TOKEN_TTL_SECONDS
    if exp is not None:
        claims["exp"] = int(exp)
    if aud:
        claims["aud"] = aud
    payload = _b64url_encode(
        json.dumps(claims, separators=(",", ":")).encode()
    )
    signing_input = f"{header}.{payload}".encode()
    signature = _b64url_encode(private_key.sign(signing_input))
    return f"{header}.{payload}.{signature}"


def verify_registry_token(
    token: str, public_key_pem: bytes, *, check_exp: bool = True
) -> dict:
    """Verify *token* against *public_key_pem*.

    Returns the decoded payload dict on success.
    Raises ``ValueError`` on invalid format, bad signature, or (when the token
    carries an ``exp`` claim and *check_exp* is true) an expired token.  Tokens
    without ``exp`` (issued before agent tokens expired, and human assertions)
    are unaffected.
    """
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives.serialization import load_pem_public_key

    parts = token.split(".")
    if len(parts) != 3:
        raise ValueError("token must have three dot-separated parts")

    header_b64, payload_b64, sig_b64 = parts
    signing_input = f"{header_b64}.{payload_b64}".encode()
    sig_bytes = _b64url_decode(sig_b64)

    public_key = load_pem_public_key(public_key_pem)
    try:
        public_key.verify(sig_bytes, signing_input)
    except InvalidSignature:
        raise ValueError("token signature verification failed") from None

    payload = json.loads(_b64url_decode(payload_b64))
    if not isinstance(payload, dict):
        raise ValueError(
            f"payload must be a JSON object, got {type(payload).__name__}"
        )
    exp = payload.get("exp")
    if check_exp and exp is not None:
        if isinstance(exp, bool) or not isinstance(exp, (int, float)) or exp <= time.time():
            raise ValueError("token expired")
    return payload


# ---------------------------------------------------------------------------
# Canonical-ID minting
# ---------------------------------------------------------------------------

def _slugify(text: str) -> str:
    """Slug for a registry handle or display name.

    Delegates to :func:`tinyagentos.config.slugify_agent_name` so the OS has
    one slug implementation rather than two that drift. Returns "" when
    nothing survives; callers that must have a slug use
    :func:`agent_slug_or_fallback`.
    """
    return slugify_agent_name(text)


def agent_slug_or_fallback(name: str) -> str:
    """Return ``_slugify(name)``, or a deterministic ``agent-<digest>`` when the
    name (pure emoji, pure punctuation) leaves nothing behind.

    The digest is taken over the raw name, so two unslugifiable names never
    share a slug. The constant ``"agent"`` this replaces did the opposite: it
    gave every such name the same slug, so agents registered in the same second
    landed on neighbouring canonical ids under one shared identity prefix — a
    collision in the table that exists to keep identities apart.
    """
    slug = _slugify(name)
    if slug:
        return slug
    # 8 bytes (16 hex chars): a 4-byte digest is only a 32-bit collision space,
    # and get_by_slug() resolves a slug to "the oldest matching record" -- two
    # different unslugifiable names colliding into the same fallback would
    # silently resolve a lookup (e.g. a DM channel member) to the wrong agent.
    digest = hashlib.blake2s(name.encode("utf-8"), digest_size=8).hexdigest()
    return f"agent-{digest}"


def mint_canonical_id(slug: str, ts: datetime) -> str:
    """Return ``{slug}-{YYYYMMDD}-{HHMMSS}`` from *ts* (UTC)."""
    date_part = ts.strftime("%Y%m%d")
    time_part = ts.strftime("%H%M%S")
    return f"{slug}-{date_part}-{time_part}"


def _slug_globs(slug: str) -> tuple[str, str]:
    """GLOB patterns for the canonical ids minted from *slug*.

    mint_canonical_id yields ``{slug}-{YYYYMMDD}-{HHMMSS}`` and, on a
    same-second slug collision, a ``-{2hex}`` suffix. Both shapes are matched
    exactly (no trailing wildcard), so slug ``alpha`` does not match the id of
    an agent whose own slug is ``alpha-20260101-120000-x``.
    """
    base = (
        f"{slug}-"
        "[0-9][0-9][0-9][0-9][0-9][0-9][0-9][0-9]"
        "-"
        "[0-9][0-9][0-9][0-9][0-9][0-9]"
    )
    return base, base + "-[0-9a-f][0-9a-f]"


_RESERVED_PREFIXES = ("user-", "human-", "admin-", "taos-")

# Handles the OS keeps for itself.  The controller's service identity registers
# "service:controller"; anyone else holding it first would stop that identity
# from ever being minted.  Reserved: the whole "service:" namespace and any
# spelling that slugs to the controller's handle.
RESERVED_HANDLE_PREFIX = "service:"
CONTROLLER_HANDLE = "service:controller"


def is_reserved_handle(handle: str) -> bool:
    raw = (handle or "").strip().lstrip("@").lower()
    return raw.startswith(RESERVED_HANDLE_PREFIX) or _slugify(raw) == "service-controller"


def _check_reserved_handle(handle: str) -> None:
    if is_reserved_handle(handle):
        raise ValueError(
            f"handle {handle!r} is reserved for the OS; choose a different handle"
        )


def _check_reserved_prefix(
    slug: str,
    raw_name: str = "",
    *,
    allow_taos_team_prefix: bool = False,
) -> None:
    """Raise ValueError if *slug* (or the raw display name) would collide with a
    reserved canonical-id prefix.

    The check catches:
    - slug equals a bare reserved word (e.g. ``user`` -> ``user-YYYYMMDD-HHMMSS``)
    - slug starts with a reserved prefix (e.g. ``user-agent``)
    - raw display names that obfuscate a reserved word with spacing or
      punctuation (e.g. ``U s e r``, ``user!``)

    When ``allow_taos_team_prefix`` is True (admin-verified team member approval),
    explicit ``taos-*`` team member names (e.g. ``taos-quickfix``) are permitted
    while bare ``taos`` and all other reserved prefixes (``user-``, ``human-``,
    ``admin-``) remain strictly blocked.
    """
    for prefix in _RESERVED_PREFIXES:
        bare = prefix.rstrip("-")
        if allow_taos_team_prefix and prefix == "taos-" and slug.startswith("taos-") and slug != "taos":
            continue
        if slug == bare or slug.startswith(prefix):
            raise ValueError(
                f"cannot register agent: name {raw_name!r} resolves to reserved "
                f"prefix {prefix!r}; choose a different name"
            )
    if raw_name:
        normalized = re.sub(r"[^a-z0-9]", "", raw_name.lower())
        for prefix in _RESERVED_PREFIXES:
            bare = prefix.rstrip("-")
            if normalized == bare:
                raise ValueError(
                    f"cannot register agent: name {raw_name!r} resolves to reserved "
                    f"prefix {prefix!r}; choose a different name"
                )


# ---------------------------------------------------------------------------
# Store
# ---------------------------------------------------------------------------

def _row_to_dict(row: aiosqlite.Row) -> dict:
    d = {k: row[k] for k in row.keys()}
    # Deserialise capabilities JSON list
    try:
        d["capabilities"] = json.loads(d.get("capabilities") or "[]")
    except (ValueError, TypeError):
        d["capabilities"] = []
    return d


class AgentRegistryStore(BaseStore):
    """Persistent store for the canonical agent registry.

    Keeps track of registered agents (canonical_id, signing token, metadata).
    The signing keypair lives on disk; this store only holds the data.
    """

    SCHEMA = SCHEMA

    def __init__(self, db_path: Path):
        super().__init__(db_path)
        # Serializes set_reporting's cycle-check-then-write so two concurrent
        # org edits (A->B and B->A) can't both pass the cycle guard and then
        # both write a persisted cycle. The shared aiosqlite connection yields
        # on every await inside the check, so the read chain and the write must
        # be held together. Created at construction (not in init()) so it always
        # exists before any caller, independent of init ordering.
        self._reporting_lock = asyncio.Lock()
        # Serialises every write-through-self._db sequence so a concurrent
        # rollback from one coroutine cannot discard another coroutine's
        # uncommitted writes.  The shared aiosqlite connection yields on every
        # await, so two writers can interleave inside the same open transaction.
        self._write_lock = asyncio.Lock()

    async def init(self) -> None:
        await super().init()
        if self._db is not None:
            self._db.row_factory = aiosqlite.Row

    async def _post_init(self) -> None:
        """Idempotently ensure the status column exists and is backfilled."""
        await _migration_v1_add_status(self._db)
        await _migration_v2_strip_at_display_name(self._db)
        await _migration_v3_add_org_fields(self._db)
        # Dedupe BEFORE the index so a pre-invariant DB with duplicate active
        # handles cannot make the CREATE UNIQUE INDEX (hence boot) fail.
        await _migration_v4_dedupe_active_handles(self._db)
        await _migration_v5_add_token_min_iat(self._db)
        await _migration_v6_add_install_id(self._db)
        await _migration_v7_add_sponsor_contact_id(self._db)
        await _migration_v8_backfill_sponsorship(self._db)
        await _migration_v9_add_bio(self._db)
        await _migration_v10_add_activity_shown(self._db)
        await _migration_v11_add_activity_model_switches(self._db)
        from tinyagentos.a2a_names import ensure_registry_meta

        await ensure_registry_meta(self._db)
        # Created after the status migration so the partial index's WHERE clause
        # can reference the status column on the pre-status migration path.
        # Guard the index creation too: if some path we did not anticipate still
        # leaves a duplicate, warn and continue rather than bricking boot -- the
        # uniqueness is also enforced at write time (register/activation).
        try:
            await self._db.executescript(ACTIVE_HANDLE_INDEX)
        except aiosqlite.IntegrityError:
            logger.error(
                "registry: could not create ux_agent_active_handle (duplicate "
                "active handles remain); continuing without it -- write-time "
                "uniqueness still applies. Reconcile duplicate handles manually."
            )

    # ------------------------------------------------------------------
    # Registration
    # ------------------------------------------------------------------

    async def register(
        self,
        *,
        framework: str,
        display_name: str = "",
        user_id: str = "",
        origin: str = "taos-deployed",
        handle: str = "",
        role: Optional[str] = None,
        title: Optional[str] = None,
        reports_to: Optional[str] = None,
        capabilities: Optional[list[str]] = None,
        allow_reserved: bool = False,
        allow_taos_team_prefix: bool = False,
        install_id: str = "",
        allow_service_handle: bool = False,
    ) -> dict:
        """Mint a canonical_id, persist the record, and return it.

        ``allow_service_handle`` lets the controller's own service identity
        take its reserved handle; no HTTP layer passes it.

        ``reports_to`` is stored as-is with no validation here (the row does
        not exist yet, so it cannot be part of an existing cycle) - use
        ``set_reporting`` after registration to validate a manager change.

        ``allow_reserved`` bypasses the reserved-prefix guard. It exists for
        the internal mint/seed path, which legitimately names agents under
        the reserved ``taos-`` prefix; it is deliberately a keyword the HTTP
        layer never populates from a request body, so external callers
        cannot reach it.

        Sponsorship is NOT stamped here.  Delegated agents (cross-user collab
        D1) are recorded via ``set_sponsorship`` on the per-(identity, project)
        association table after registration, so a single identity can be
        sponsored independently in several projects.

        Raises ``RuntimeError`` if the store is not initialised, and
        ``ValueError`` if the name resolves to a reserved prefix.
        """
        if self._db is None:
            raise RuntimeError("AgentRegistryStore not initialised - call init() first")

        if not allow_service_handle:
            _check_reserved_handle(handle)
        async with self._write_lock:
            capabilities = capabilities or []
            now_utc = datetime.now(timezone.utc)
            source_name = display_name if display_name else framework
            slug = agent_slug_or_fallback(source_name)
            if not allow_reserved:
                _check_reserved_prefix(
                    slug,
                    source_name,
                    allow_taos_team_prefix=allow_taos_team_prefix,
                )
            base_id = mint_canonical_id(slug, now_utc)
            canonical_id = base_id
            created_ts = now_utc.isoformat()

            # Collision guard: if the same slug+second already exists, append a
            # 2-char hex suffix to break the tie.
            suffix_n = 0
            while True:
                existing = await (
                    await self._db.execute(
                        "SELECT id FROM agent_registry WHERE canonical_id = ?",
                        (canonical_id,),
                    )
                ).fetchone()
                if existing is None:
                    break
                suffix_n += 1
                canonical_id = f"{base_id}-{suffix_n:02x}"

            caps_json = json.dumps(capabilities)
            initial_status = "pending" if origin == "external-selfjoin" else "active"

            last_integrity_error = None
            for _attempt in range(16):
                try:
                    await self._db.execute(
                        """
                        INSERT INTO agent_registry
                            (canonical_id, display_name, framework, user_id, origin,
                             handle, role, title, reports_to, capabilities, created_ts, status,
                             install_id)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (canonical_id, display_name, framework, user_id, origin,
                         handle, role, title, reports_to, caps_json, created_ts, initial_status,
                         install_id),
                    )
                    await self._db.commit()
                    break
                except aiosqlite.IntegrityError as exc:
                    await self._db.rollback()
                    last_integrity_error = exc
                    existing = await (
                        await self._db.execute(
                            "SELECT id FROM agent_registry WHERE canonical_id = ?",
                            (canonical_id,),
                        )
                    ).fetchone()
                    if existing is not None:
                        suffix_n += 1
                        canonical_id = f"{base_id}-{suffix_n:02x}"
                        continue
                    raise
            else:
                if last_integrity_error is not None:
                    raise last_integrity_error

            row = await (
                await self._db.execute(
                    "SELECT * FROM agent_registry WHERE canonical_id = ?",
                    (canonical_id,),
                )
            ).fetchone()
            return _row_to_dict(row)

    async def adopt(
        self,
        *,
        canonical_id: str,
        framework: str,
        created_ts: str,
        display_name: str = "",
        user_id: str = "",
        origin: str = "taos-deployed",
        handle: str = "",
        role: Optional[str] = None,
        title: Optional[str] = None,
        reports_to: Optional[str] = None,
        capabilities: Optional[list[str]] = None,
        status: str = "active",
        revoked_at: Optional[float] = None,
        allow_reserved: bool = False,
    ) -> dict:
        """Adopt an existing canonical_id byte-for-byte on this device.

        Account-device-sync S1: a canonical_id is minted ONCE by the first
        device and ADOPTED byte-for-byte by every device that joins the
        account, with no migration of the id format. This path persists the
        given id verbatim -- it never mints, never appends a collision
        suffix, and never rewrites ``created_ts``.

        Idempotent re-adopt: if a row with this canonical_id already exists
        and its ``framework`` and ``handle`` match the arguments, that row is
        returned unchanged and NO write occurs. If the id already belongs to
        a different agent (different framework or handle) this raises
        ``ValueError`` -- the existing row is never updated.

        ``allow_reserved`` bypasses the reserved-prefix guard. It exists for
        the internal taOS Agent adopt path, which legitimately names agents
        under the reserved ``taos-`` prefix; it is deliberately a keyword the
        HTTP layer never populates from a request body, so external callers
        cannot reach it.

        Raises ``RuntimeError`` if the store is not initialised, ``ValueError``
        on a malformed id, a reserved prefix, an unknown status, a collision
        with a different agent, or a handle already held by another active
        agent.
        """
        if self._db is None:
            raise RuntimeError("AgentRegistryStore not initialised - call init() first")

        if not re.fullmatch(
            r"[a-z0-9][a-z0-9-]*-[0-9]{8}-[0-9]{6}(-[0-9a-f]{2,})?",
            canonical_id,
        ):
            raise ValueError(f"adopt: malformed canonical_id {canonical_id!r}")

        if not allow_reserved:
            slug = re.sub(
                r"-[0-9]{8}-[0-9]{6}(-[0-9a-f]{2,})?$", "", canonical_id
            )
            _check_reserved_prefix(slug, display_name)

        if status not in VALID_STATUSES:
            raise ValueError(
                f"unknown status {status!r}; valid: {sorted(VALID_STATUSES)}"
            )

        if reports_to is not None and reports_to == canonical_id:
            raise ValueError("an agent cannot report to itself")

        if status != "revoked" and revoked_at is not None:
            raise ValueError(
                "adopt: revoked_at may only be set when status is 'revoked'"
            )

        _check_reserved_handle(handle)
        async with self._write_lock:
            capabilities = capabilities or []
            caps_json = json.dumps(capabilities)

            existing = await (
                await self._db.execute(
                    "SELECT * FROM agent_registry WHERE canonical_id = ?",
                    (canonical_id,),
                )
            ).fetchone()
            if existing is not None:
                rec = _row_to_dict(existing)
                if (
                    rec.get("framework") == framework
                    and rec.get("handle") == handle
                ):
                    return rec
                raise ValueError(
                    f"adopt: canonical_id {canonical_id!r} already belongs to a "
                    f"different agent"
                )

            if handle:
                want = _slugify(handle)
                holder = None
                if want:
                    cursor = await self._db.execute(
                        "SELECT * FROM agent_registry WHERE handle != '' "
                        "AND status = ? ORDER BY id",
                        ("active",),
                    )
                    rows = await cursor.fetchall()
                    for row in rows:
                        rec = _row_to_dict(row)
                        if _slugify(rec.get("handle") or "") == want:
                            holder = rec
                            break
                if holder is not None and holder.get("canonical_id") != canonical_id:
                    raise ValueError(
                        f"adopt: handle {handle!r} is already owned by another "
                        f"active agent ({holder.get('canonical_id')})"
                    )

            try:
                revoked_value = None
                if status == "revoked":
                    revoked_value = (
                        revoked_at if revoked_at is not None else time.time()
                    )
                await self._db.execute(
                    """
                    INSERT INTO agent_registry
                        (canonical_id, display_name, framework, user_id, origin,
                         handle, role, title, reports_to, capabilities, created_ts, status,
                         revoked_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        canonical_id, display_name, framework, user_id, origin,
                        handle, role, title, reports_to, caps_json, created_ts, status,
                        revoked_value,
                    ),
                )
                await self._db.commit()
            except aiosqlite.IntegrityError as exc:
                await self._db.rollback()
                raise ValueError(
                    f"adopt: could not persist canonical_id {canonical_id!r}"
                ) from exc

            row = await (
                await self._db.execute(
                    "SELECT * FROM agent_registry WHERE canonical_id = ?",
                    (canonical_id,),
                )
            ).fetchone()
            return _row_to_dict(row)

    # ------------------------------------------------------------------
    # Read
    # ------------------------------------------------------------------

    async def rollback(self) -> None:
        """Roll back the current transaction, clearing any failed write so the
        connection can accept new statements.  No-op if the store is closed or
        no transaction is open.
        """
        if self._db is not None:
            async with self._write_lock:
                await self._db.rollback()

    async def delete(self, canonical_id: str) -> None:
        """Permanently remove *canonical_id* (used to clean up a half-registered
        row when a concurrent approve wins the active-handle race).  Returns
        silently if *canonical_id* does not exist.
        """
        if self._db is None:
            raise RuntimeError("AgentRegistryStore not initialised")
        async with self._write_lock:
            await self._db.execute(
                "DELETE FROM agent_registry WHERE canonical_id = ?", (canonical_id,)
            )
            await self._db.commit()

    async def get(self, canonical_id: str) -> Optional[dict]:
        """Return the record for *canonical_id*, or ``None``."""
        if self._db is None:
            raise RuntimeError("AgentRegistryStore not initialised")
        row = await (
            await self._db.execute(
                "SELECT * FROM agent_registry WHERE canonical_id = ?",
                (canonical_id,),
            )
        ).fetchone()
        return _row_to_dict(row) if row else None

    async def get_by_slug(self, slug: str, *, status: str = "active") -> Optional[dict]:
        """Return the oldest entry whose canonical_id decodes to *slug*, or ``None``.

        DM channels created by the deploy route store the agent slug (not the
        canonical_id) as the channel member, so callers that need to resolve a
        channel member back to an agent record look up by slug. Pass
        ``status=None`` to match any status.

        The match is bounded to a real canonical_id tail
        ``-{YYYYMMDD}-{HHMMSS}`` (optionally followed by a 2-hex collision
        suffix) so that slug ``alpha`` does NOT match a sibling agent slotted
        ``alpha-beta-YYYYMMDD-HHMMSS`` -- a plain ``LIKE 'slug-%'`` would, since
        it prefix-matches any canonical_id beginning ``alpha-``. The same
        tail shape is enforced by tinyagentos/chat/orphan_reconcile._CANONICAL_AGENT_ID_RE.
        """
        if self._db is None:
            raise RuntimeError("AgentRegistryStore not initialised")
        # Slugs are strictly [a-z0-9-] (see _slugify). Reject anything else
        # before building the GLOB pattern: bracket/star/question metachars in
        # a caller-supplied string must not reach the matcher.
        if not re.fullmatch(r"[a-z0-9][a-z0-9-]*", slug or ""):
            return None
        pattern, suffixed = _slug_globs(slug)
        if status is None:
            cursor = await self._db.execute(
                "SELECT * FROM agent_registry WHERE (canonical_id GLOB ? OR canonical_id GLOB ?)"
                " ORDER BY id LIMIT 1",
                (pattern, suffixed),
            )
        else:
            cursor = await self._db.execute(
                "SELECT * FROM agent_registry WHERE (canonical_id GLOB ? OR canonical_id GLOB ?)"
                " AND status = ? ORDER BY id LIMIT 1",
                (pattern, suffixed, status),
            )
        row = await cursor.fetchone()
        return _row_to_dict(row) if row else None

    async def count_by_slug(self, slug: str, *, status: str = "active") -> int:
        """How many entries with *status* decode to *slug* (same match as get_by_slug).

        A slug is not unique: two users can each register ``alpha`` and get
        distinct canonical ids. Owner checks that accept a bare slug use this
        to refuse the ambiguous case instead of silently taking the oldest row.
        """
        if self._db is None:
            raise RuntimeError("AgentRegistryStore not initialised")
        if not re.fullmatch(r"[a-z0-9][a-z0-9-]*", slug or ""):
            return 0
        pattern, suffixed = _slug_globs(slug)
        row = await (
            await self._db.execute(
                "SELECT COUNT(*) FROM agent_registry"
                " WHERE (canonical_id GLOB ? OR canonical_id GLOB ?) AND status = ?",
                (pattern, suffixed, status),
            )
        ).fetchone()
        return int(row[0]) if row else 0

    async def get_by_handle(self, handle: str, *, status: str = "active") -> Optional[dict]:
        """Return the oldest entry with *handle* and *status*, or ``None``.

        Used to make internal-identity minting idempotent by handle: when an
        active agent already owns the handle its canonical_id is reused instead
        of registering a duplicate row.  Pass ``status=None`` to match any
        status.
        """
        if self._db is None:
            raise RuntimeError("AgentRegistryStore not initialised")
        if status is None:
            cursor = await self._db.execute(
                "SELECT * FROM agent_registry WHERE handle = ? ORDER BY id LIMIT 1",
                (handle,),
            )
        else:
            cursor = await self._db.execute(
                "SELECT * FROM agent_registry WHERE handle = ? AND status = ? ORDER BY id LIMIT 1",
                (handle, status),
            )
        row = await cursor.fetchone()
        return _row_to_dict(row) if row else None

    async def get_by_handle_normalised(
        self, handle: str, *, status: str = "active"
    ) -> Optional[dict]:
        """Return the oldest entry whose handle SLUGIFIES to *handle*'s slug.

        ``get_by_handle`` is an exact SQL match, which is why one identity can
        exist under two spellings at once: the consent approve path registers
        ``_slugify(identity_claim)`` (``taosmd-dev``) while ``_INTERNAL_AGENTS``
        names the display spelling (``@taOSmd-dev``).  Looking up only the
        spelling we happen to hold misses the other row and mints a duplicate.

        Matching on the slug is direction-free: every spelling of one handle
        maps to the same key, so it does not matter which the caller has.  The
        reverse is impossible to do by string surgery -- ``taosmd-dev`` cannot
        be turned back into ``@taOSmd-dev`` because slugifying discards case.

        The scan is deliberate: the registry holds a handful of rows, there is
        no index on a normalised handle, and correctness here is worth more than
        an index.  Pass ``status=None`` to match any status.
        """
        if self._db is None:
            raise RuntimeError("AgentRegistryStore not initialised")
        want = _slugify(handle)
        if not want:
            return None
        if status is None:
            cursor = await self._db.execute(
                "SELECT * FROM agent_registry WHERE handle != '' ORDER BY id"
            )
        else:
            cursor = await self._db.execute(
                "SELECT * FROM agent_registry WHERE handle != '' AND status = ? ORDER BY id",
                (status,),
            )
        rows = await cursor.fetchall()
        for row in rows:
            rec = _row_to_dict(row)
            if _slugify(rec.get("handle") or "") == want:
                return rec
        return None

    async def list_all(self, *, status: Optional[str] = None) -> list[dict]:
        """Return all registry records, optionally filtered by *status*."""
        if self._db is None:
            raise RuntimeError("AgentRegistryStore not initialised")
        if status is not None:
            cursor = await self._db.execute(
                "SELECT * FROM agent_registry WHERE status = ? ORDER BY id",
                (status,),
            )
        else:
            cursor = await self._db.execute("SELECT * FROM agent_registry ORDER BY id")
        rows = await cursor.fetchall()
        return [_row_to_dict(r) for r in rows]

    async def list_for_user(self, user_id: str, *, status: Optional[str] = None) -> list[dict]:
        """Return all registry records owned by *user_id*, optionally filtered by *status*."""
        if self._db is None:
            raise RuntimeError("AgentRegistryStore not initialised")
        if status is not None:
            cursor = await self._db.execute(
                "SELECT * FROM agent_registry WHERE user_id = ? AND status = ? ORDER BY id",
                (user_id, status),
            )
        else:
            cursor = await self._db.execute(
                "SELECT * FROM agent_registry WHERE user_id = ? ORDER BY id",
                (user_id,),
            )
        rows = await cursor.fetchall()
        return [_row_to_dict(r) for r in rows]

    async def list_for_install(
        self, install_id: str, *, status: Optional[str] = None
    ) -> list[dict]:
        """Return every record minted by ONE install, optionally by status.

        An empty *install_id* returns nothing rather than every legacy row.
        Blank means "unknown install" (see the v6 migration), so matching on it
        would quietly scoop up identities from before installs were tracked --
        and this is the query a group revocation would be built on, where
        over-matching costs an agent its credentials.
        """
        if self._db is None:
            raise RuntimeError("AgentRegistryStore not initialised")
        if not install_id:
            return []
        if status is not None:
            cursor = await self._db.execute(
                "SELECT * FROM agent_registry WHERE install_id = ? AND status = ? ORDER BY id",
                (install_id, status),
            )
        else:
            cursor = await self._db.execute(
                "SELECT * FROM agent_registry WHERE install_id = ? ORDER BY id",
                (install_id,),
            )
        rows = await cursor.fetchall()
        return [_row_to_dict(r) for r in rows]

    async def list_revoked(self) -> list[dict]:
        """Return [{canonical_id, revoked_at}] for all revoked agent identities.

        This feed is deliberately scoped to agent identities only, as decided on
        2026-08-13. Human credential withdrawal is handled through the
        session/auth layer and does not appear here. Do not extend this feed to
        include human principals or subject_type fields without a new design
        decision.
        """
        if self._db is None:
            raise RuntimeError("AgentRegistryStore not initialised")
        cursor = await self._db.execute(
            "SELECT canonical_id, revoked_at FROM agent_registry "
            "WHERE revoked_at IS NOT NULL ORDER BY revoked_at",
        )
        rows = await cursor.fetchall()
        return [{"canonical_id": r["canonical_id"], "revoked_at": r["revoked_at"]} for r in rows]

    async def list_inactive(self) -> list[dict]:
        """Return [{canonical_id, status}] for all non-active entries."""
        if self._db is None:
            raise RuntimeError("AgentRegistryStore not initialised")
        cursor = await self._db.execute(
            "SELECT canonical_id, status FROM agent_registry "
            "WHERE status != 'active' ORDER BY id",
        )
        rows = await cursor.fetchall()
        return [{"canonical_id": r["canonical_id"], "status": r["status"]} for r in rows]

    async def find_reserved_prefix_identities(self) -> list[dict]:
        """Return all registry records whose canonical_id begins with a reserved prefix.

        Used to audit existing data for namespace collisions after a prefix
        reservation is introduced.  Does not rename or delete rows; surfaces
        them for a manual decision.
        """
        if self._db is None:
            raise RuntimeError("AgentRegistryStore not initialised")
        rows = []
        for prefix in _RESERVED_PREFIXES:
            cursor = await self._db.execute(
                "SELECT * FROM agent_registry WHERE canonical_id LIKE ? ORDER BY id",
                (f"{prefix}%",),
            )
            rows.extend(await cursor.fetchall())
        return [_row_to_dict(r) for r in rows]

    async def list_by_sponsor(
        self, sponsor_contact_id: str, *, status: Optional[str] = None
    ) -> list[dict]:
        """Return every identity *sponsor_contact_id* sponsors, via the association.

        Sponsorship is now per-(identity, project): the same identity may be
        sponsored by several contacts across several projects, so the victim
        set for a contact's cascade is resolved through ``agent_sponsorship``
        rather than a single column on the identity.  Each contact therefore
        finds exactly what they sponsored in their own project(s).

        Optionally filtered by *status* (on the identity row).
        """
        if self._db is None:
            raise RuntimeError("AgentRegistryStore not initialised")
        if status is not None:
            cursor = await self._db.execute(
                "SELECT DISTINCT ar.* FROM agent_registry ar "
                "JOIN agent_sponsorship sp ON sp.canonical_id = ar.canonical_id "
                "WHERE sp.sponsor_contact_id = ? AND ar.status = ? ORDER BY ar.id",
                (sponsor_contact_id, status),
            )
        else:
            cursor = await self._db.execute(
                "SELECT DISTINCT ar.* FROM agent_registry ar "
                "JOIN agent_sponsorship sp ON sp.canonical_id = ar.canonical_id "
                "WHERE sp.sponsor_contact_id = ? ORDER BY ar.id",
                (sponsor_contact_id,),
            )
        rows = await cursor.fetchall()
        return [_row_to_dict(r) for r in rows]

    async def set_sponsorship(
        self, canonical_id: str, project_id: str, sponsor_contact_id: str
    ) -> bool:
        """Record that *sponsor_contact_id* sponsors *canonical_id* in *project_id*.

        The association's PRIMARY KEY (canonical_id, project_id) makes this
        atomic and deterministic: the FIRST writer for a given
        (identity, project) wins, and any later write is a no-op (the INSERT
        is ignored on the unique-key conflict).  This is the atomic
        first-writer-wins discipline the old ``sponsor_contact_id`` column
        guard defended — moved to the table it actually belongs on.

        Returns True if a new sponsorship row was written, False if
        (canonical_id, project_id) was already sponsored (ignored).
        """
        if self._db is None:
            raise RuntimeError("AgentRegistryStore not initialised")
        cur = await self._db.execute(
            "INSERT OR IGNORE INTO agent_sponsorship "
            "(canonical_id, project_id, sponsor_contact_id, created_at) "
            "VALUES (?, ?, ?, ?)",
            (canonical_id, project_id, sponsor_contact_id, time.time()),
        )
        await self._db.commit()
        return cur.rowcount == 1

    async def remove_sponsorship(self, canonical_id: str, project_id: str) -> None:
        """Delete the sponsorship association for (canonical_id, project_id).

        Used by cascade revocation: revoking the association removes the
        contact's claim over the identity in that project WITHOUT necessarily
        revoking the identity itself (which only dies when no associations
        remain).
        """
        if self._db is None:
            raise RuntimeError("AgentRegistryStore not initialised")
        await self._db.execute(
            "DELETE FROM agent_sponsorship WHERE canonical_id = ? AND project_id = ?",
            (canonical_id, project_id),
        )
        await self._db.commit()

    async def list_sponsorships_for_identity(
        self, canonical_id: str
    ) -> list[dict]:
        """Return every sponsorship association row for *canonical_id*.

        A sponsored identity survives a contact's cascade while ANY row
        remains; it is revoked only once the last row is removed.
        """
        if self._db is None:
            raise RuntimeError("AgentRegistryStore not initialised")
        cursor = await self._db.execute(
            "SELECT canonical_id, project_id, sponsor_contact_id, created_at "
            "FROM agent_sponsorship WHERE canonical_id = ? ORDER BY created_at",
            (canonical_id,),
        )
        return [
            {
                "canonical_id": r["canonical_id"],
                "project_id": r["project_id"],
                "sponsor_contact_id": r["sponsor_contact_id"],
                "created_at": r["created_at"],
            }
            for r in await cursor.fetchall()
        ]

    async def list_sponsorships_by_contact(
        self, sponsor_contact_id: str, *, project_id: Optional[str] = None
    ) -> list[dict]:
        """Return the sponsorship association rows for *sponsor_contact_id*.

        Optionally scoped to a single *project_id* (membership-revoke).  This
        is the association-level query the cascade iterates: each row names
        the (identity, project) pair the contact actually sponsored.
        """
        if self._db is None:
            raise RuntimeError("AgentRegistryStore not initialised")
        if project_id is not None:
            cursor = await self._db.execute(
                "SELECT canonical_id, project_id, sponsor_contact_id, created_at "
                "FROM agent_sponsorship "
                "WHERE sponsor_contact_id = ? AND project_id = ? ORDER BY created_at",
                (sponsor_contact_id, project_id),
            )
        else:
            cursor = await self._db.execute(
                "SELECT canonical_id, project_id, sponsor_contact_id, created_at "
                "FROM agent_sponsorship "
                "WHERE sponsor_contact_id = ? ORDER BY created_at",
                (sponsor_contact_id,),
            )
        return [
            {
                "canonical_id": r["canonical_id"],
                "project_id": r["project_id"],
                "sponsor_contact_id": r["sponsor_contact_id"],
                "created_at": r["created_at"],
            }
            for r in await cursor.fetchall()
        ]
    # ------------------------------------------------------------------
    # Lifecycle state machine
    # ------------------------------------------------------------------

    async def set_status(
        self,
        canonical_id: str,
        new_status: str,
        *,
        actor: str = "",
    ) -> dict:
        """Transition *canonical_id* to *new_status*, enforcing valid transitions.

        Returns the updated record.
        Raises ``ValueError`` on invalid/disallowed transition.
        Raises ``KeyError`` if *canonical_id* does not exist.
        """
        if self._db is None:
            raise RuntimeError("AgentRegistryStore not initialised")

        async with self._write_lock:
            record = await self.get(canonical_id)
            if record is None:
                raise KeyError(canonical_id)

            before_status = record.get("status") or "active"
            _assert_valid_transition(before_status, new_status)

            # Atomic: the UPDATE is conditional on the status still being
            # ``before_status``, so two concurrent transitions cannot both win a
            # read/validate/write race - the loser's WHERE matches 0 rows. This
            # also guarantees the returned/audited before_status is accurate.
            now = datetime.now(timezone.utc).isoformat()
            if new_status == "revoked":
                cur = await self._db.execute(
                    "UPDATE agent_registry SET status = ?, revoked_at = COALESCE(revoked_at, ?) "
                    "WHERE canonical_id = ? AND status = ?",
                    (new_status, now, canonical_id, before_status),
                )
            else:
                cur = await self._db.execute(
                    "UPDATE agent_registry SET status = ? "
                    "WHERE canonical_id = ? AND status = ?",
                    (new_status, canonical_id, before_status),
                )
            await self._db.commit()
            if cur.rowcount == 0:
                # Status changed under us between the read and the write.
                raise ValueError(
                    f"lifecycle transition conflict: {canonical_id!r} is no longer "
                    f"in state {before_status!r}"
                )
            return await self.get(canonical_id)  # type: ignore[return-value]

    async def revert_activation(self, canonical_id: str) -> bool:
        """Put an identity a consent approve just activated back to ``pending``.

        Only for the approve that lost its decision race: nothing should
        ordinarily walk active -> pending, so this is not in
        ``_VALID_TRANSITIONS``. Returns False when the row is no longer active.
        """
        if self._db is None:
            raise RuntimeError("AgentRegistryStore not initialised")
        async with self._write_lock:
            cur = await self._db.execute(
                "UPDATE agent_registry SET status = 'pending' "
                "WHERE canonical_id = ? AND status = 'active'",
                (canonical_id,),
            )
            await self._db.commit()
            return cur.rowcount > 0

    # ------------------------------------------------------------------
    # Revoke
    # ------------------------------------------------------------------

    async def update(
        self,
        canonical_id: str,
        *,
        display_name: Optional[str] = None,
        handle: Optional[str] = None,
        role: Optional[str] = None,
        title: Optional[str] = None,
        capabilities: Optional[list[str]] = None,
    ) -> Optional[dict]:
        """Update mutable metadata fields on *canonical_id*.

        Only the provided (non-None) fields are changed.
        Status, user_id, framework, canonical_id, and timestamps are immutable.
        ``reports_to`` is deliberately NOT settable here: all reporting-line
        changes must go through ``set_reporting`` so the self-report, cycle,
        and manager-exists checks can never be bypassed.
        Returns the updated record, or None if *canonical_id* does not exist.
        """
        if self._db is None:
            raise RuntimeError("AgentRegistryStore not initialised")
        if handle is not None:
            _check_reserved_handle(handle)
        async with self._write_lock:
            record = await self.get(canonical_id)
            if record is None:
                return None

            cols: list[str] = []
            vals: list = []
            if display_name is not None:
                cols.append("display_name = ?")
                vals.append(display_name)
            if handle is not None:
                cols.append("handle = ?")
                vals.append(handle)
            if role is not None:
                cols.append("role = ?")
                vals.append(role)
            if title is not None:
                cols.append("title = ?")
                vals.append(title)
            if capabilities is not None:
                cols.append("capabilities = ?")
                vals.append(json.dumps(capabilities))
            if not cols:
                return record
            vals.append(canonical_id)
            try:
                await self._db.execute(
                    f"UPDATE agent_registry SET {', '.join(cols)} WHERE canonical_id = ?",
                    vals,
                )
            except aiosqlite.IntegrityError as exc:
                if handle is not None:
                    raise ValueError(
                        f"handle {handle!r} is already owned by another active agent"
                    ) from exc
                raise
            await self._db.commit()
            return await self.get(canonical_id)

    async def set_bio(self, canonical_id: str, bio: str) -> Optional[dict]:
        """Set the self-maintained directory bio on *canonical_id* (#2119).

        The bio is sanitised (control characters stripped) and capped at
        BIO_MAX_CHARS -- the cap is checked AFTER sanitising, against what
        will actually be stored. Raises ValueError when the sanitised bio
        exceeds the cap. Returns the updated record, or None if
        *canonical_id* does not exist.

        This is the ONLY write path for the column: project membership in
        the directory is derived from agent_sponsorship rows, never stored
        here, so a bio write can never manufacture a membership.
        """
        if self._db is None:
            raise RuntimeError("AgentRegistryStore not initialised")
        cleaned = sanitize_bio(bio)
        if len(cleaned) > BIO_MAX_CHARS:
            raise ValueError(
                f"bio is {len(cleaned)} chars; the cap is {BIO_MAX_CHARS}"
            )
        async with self._write_lock:
            record = await self.get(canonical_id)
            if record is None:
                return None
            await self._db.execute(
                "UPDATE agent_registry SET bio = ? WHERE canonical_id = ?",
                (cleaned, canonical_id),
            )
            await self._db.commit()
            return await self.get(canonical_id)

    async def adopt_ownerless(self, canonical_id: str, user_id: str) -> bool:
        """Give *canonical_id* an owner when it has none; never change an owner.

        Rows written by a deploy before it recorded the deployer carry an empty
        ``user_id``. The owner is otherwise immutable, so this only fills an
        empty one. Returns True when the row was adopted.
        """
        if self._db is None:
            raise RuntimeError("AgentRegistryStore not initialised")
        if not user_id:
            return False
        cur = await self._db.execute(
            "UPDATE agent_registry SET user_id = ? WHERE canonical_id = ? AND (user_id IS NULL OR user_id = '')",
            (user_id, canonical_id),
        )
        await self._db.commit()
        return bool(cur.rowcount)

    async def revoke(self, canonical_id: str) -> Optional[dict]:
        """Transition *canonical_id* to 'revoked' via the state-transition guard.

        Returns the updated record.
        Raises ``KeyError`` if *canonical_id* does not exist.
        Raises ``ValueError`` if the transition is not allowed.
        """
        if self._db is None:
            raise RuntimeError("AgentRegistryStore not initialised")
        return await self.set_status(canonical_id, "revoked")

    async def bump_token_min_iat(self, canonical_id: str, ts: int) -> Optional[dict]:
        """Advance *canonical_id*'s ``token_min_iat`` to at least *ts*, and
        STRICTLY past whatever it was, invalidating every token minted before
        the new cutoff.

        The advance happens in ONE statement -- ``MAX(token_min_iat + 1, ?)`` --
        so a caller cannot compute a cutoff from a stale read and land on a
        value a concurrent rotation already used.  Two rotations must never
        share a cutoff: the second would mint a token whose ``iat`` equals the
        cutoff and the first rotation's replacement would survive it, silently
        leaving a superseded credential live.

        The caller is responsible for authorisation (admin/session-owner checks).
        Returns the updated record, or ``None`` if *canonical_id* does not exist.
        """
        if self._db is None:
            raise RuntimeError("AgentRegistryStore not initialised")
        async with self._write_lock:
            record = await self.get(canonical_id)
            if record is None:
                return None
            await self._db.execute(
                "UPDATE agent_registry SET token_min_iat = MAX(token_min_iat + 1, ?) "
                "WHERE canonical_id = ?",
                (ts, canonical_id),
            )
            await self._db.commit()
            return await self.get(canonical_id)

    # ------------------------------------------------------------------
    # Org model (#161): reporting lines, roles/titles, org tree
    # ------------------------------------------------------------------

    # Cap on the reports_to chain walk used by both the cycle guard in
    # set_reporting and the tree-building recursion in get_org_tree - bounds
    # the cost of a corrupt or pathological chain instead of looping forever.
    _MAX_REPORTS_TO_WALK = 50

    async def set_role_title(
        self,
        canonical_id: str,
        *,
        role: Optional[str] = None,
        title: Optional[str] = None,
    ) -> Optional[dict]:
        """Set *role* and/or *title* on *canonical_id* (free-form strings).

        Only the provided (non-None) fields are changed. A provided empty
        string clears the field (stores NULL), matching the ""-clears
        convention used for reports_to. Returns the updated record, or None if
        *canonical_id* does not exist.
        """
        if self._db is None:
            raise RuntimeError("AgentRegistryStore not initialised")
        async with self._write_lock:
            record = await self.get(canonical_id)
            if record is None:
                return None

            cols: list[str] = []
            vals: list = []
            if role is not None:
                cols.append("role = ?")
                vals.append(role or None)
            if title is not None:
                cols.append("title = ?")
                vals.append(title or None)
            if not cols:
                return record
            vals.append(canonical_id)
            await self._db.execute(
                f"UPDATE agent_registry SET {', '.join(cols)} WHERE canonical_id = ?",
                vals,
            )
            await self._db.commit()
            return await self.get(canonical_id)

    async def set_reporting(
        self, canonical_id: str, reports_to: Optional[str]
    ) -> dict:
        """Set (or, with ``None``, clear) *canonical_id*'s manager.

        Validates:
          - *canonical_id* exists (``KeyError`` otherwise)
          - *reports_to* (when not ``None``) refers to an existing agent
            (``ValueError`` otherwise)
          - *reports_to* is not *canonical_id* itself (no self-report)
          - assigning *reports_to* does not create a reporting cycle - walked
            by following the candidate manager's own reports_to chain and
            checking whether it ever reaches back to *canonical_id*

        Returns the updated record.
        """
        if self._db is None:
            raise RuntimeError("AgentRegistryStore not initialised")

        # Hold the lock across the whole cycle-check-then-write. Every await in
        # the check yields the shared aiosqlite connection, so without this two
        # concurrent edits (A->B and B->A) could both pass the guard and then
        # both write, persisting a cycle.
        async with self._reporting_lock:
            record = await self.get(canonical_id)
            if record is None:
                raise KeyError(canonical_id)

            if reports_to is not None:
                if reports_to == canonical_id:
                    raise ValueError("an agent cannot report to itself")
                manager = await self.get(reports_to)
                if manager is None:
                    raise ValueError(f"reports_to manager not found: {reports_to!r}")

                # Cycle guard: walk the candidate manager's existing reports_to
                # chain; if it ever reaches canonical_id, this edge would close a
                # loop. `seen` guards against looping forever on an already-
                # corrupt chain independent of the depth cap.
                seen: set[str] = set()
                current: Optional[str] = reports_to
                depth = 0
                while current is not None and depth < self._MAX_REPORTS_TO_WALK:
                    if current == canonical_id:
                        raise ValueError(
                            f"assigning reports_to={reports_to!r} would create "
                            f"a reporting cycle"
                        )
                    if current in seen:
                        break
                    seen.add(current)
                    current_record = await self.get(current)
                    current = current_record.get("reports_to") if current_record else None
                    depth += 1

            async with self._write_lock:
                await self._db.execute(
                    "UPDATE agent_registry SET reports_to = ? WHERE canonical_id = ?",
                    (reports_to, canonical_id),
                )
                await self._db.commit()
                return await self.get(canonical_id)  # type: ignore[return-value]

    async def direct_reports(self, canonical_id: str) -> list[dict]:
        """Return the agents whose reports_to is *canonical_id*, oldest first."""
        if self._db is None:
            raise RuntimeError("AgentRegistryStore not initialised")
        cursor = await self._db.execute(
            "SELECT * FROM agent_registry WHERE reports_to = ? ORDER BY id",
            (canonical_id,),
        )
        rows = await cursor.fetchall()
        return [_row_to_dict(r) for r in rows]

    async def get_org_tree(self) -> list[dict]:
        """Return the reporting forest: agents with no manager (or whose
        manager row does not exist) are roots; each node nests its direct
        reports recursively.

        Each node: {canonical_id, display_name, role, title, reports_to,
        reports: [...]}.  Depth-capped and cycle-guarded so a corrupt chain
        (written outside ``set_reporting``) cannot recurse forever.
        """
        if self._db is None:
            raise RuntimeError("AgentRegistryStore not initialised")
        all_rows = await self.list_all()
        by_id = {r["canonical_id"]: r for r in all_rows}
        children: dict[str, list[dict]] = {}
        roots: list[dict] = []
        for row in all_rows:
            reports_to = row.get("reports_to")
            if reports_to and reports_to in by_id:
                children.setdefault(reports_to, []).append(row)
            else:
                roots.append(row)

        def _node(row: dict, depth: int, seen: frozenset) -> dict:
            cid = row["canonical_id"]
            seen = seen | {cid}
            kids: list[dict] = []
            if depth < self._MAX_REPORTS_TO_WALK:
                for child in children.get(cid, []):
                    if child["canonical_id"] not in seen:
                        kids.append(_node(child, depth + 1, seen))
            return {
                "canonical_id": cid,
                "display_name": row.get("display_name"),
                "role": row.get("role"),
                "title": row.get("title"),
                "reports_to": row.get("reports_to"),
                "reports": kids,
            }

        return [_node(r, 0, frozenset()) for r in roots]

    # ------------------------------------------------------------------
    # Model switches for the screensavers (#model-shown)
    # ------------------------------------------------------------------

    async def set_model_shown(self, user_id: str, model: str, shown: bool) -> None:
        """Store the owner's switch for *model* (1 shown, 0 hidden)."""
        if self._db is None:
            raise RuntimeError("AgentRegistryStore not initialised")
        async with self._write_lock:
            await self._db.execute(
                "INSERT INTO activity_model_shown (user_id, model, shown) VALUES (?, ?, ?) "
                "ON CONFLICT(user_id, model) DO UPDATE SET shown = excluded.shown",
                (user_id, model, 1 if shown else 0))
            await self._db.commit()

    async def get_model_shown(self, user_id: str, model: str) -> Optional[bool]:
        """Return the stored switch for (owner, model), or None when unset.

        None means the model counts as shown: nobody said otherwise.
        """
        if self._db is None:
            raise RuntimeError("AgentRegistryStore not initialised")
        row = await (
            await self._db.execute(
                "SELECT shown FROM activity_model_shown WHERE user_id = ? AND model = ?",
                (user_id, model),
            )
        ).fetchone()
        return None if row is None else (row[0] == 1)

    async def list_model_shown(self, user_id: str) -> list[dict]:
        """Return [{"model", "shown"}] for every switch the owner has set."""
        if self._db is None:
            raise RuntimeError("AgentRegistryStore not initialised")
        cursor = await self._db.execute(
            "SELECT model, shown FROM activity_model_shown WHERE user_id = ? ORDER BY model",
            (user_id,))
        rows = await cursor.fetchall()
        return [{"model": r[0], "shown": r[1] == 1} for r in rows]

    async def note_model_use(self, user_id: str, model: str, canonical_id: str, last_at: float) -> None:
        """Note that the owner's agent ``canonical_id`` asked ``model``.

        At most once per minute per (owner, model, agent): a write whose
        row is younger than a minute is skipped.  A failing write never
        raises.
        """
        if self._db is None or not user_id or not model or not canonical_id:
            return
        async with self._write_lock:
            row = await (
                await self._db.execute(
                    "SELECT last_at FROM activity_model_use "
                    "WHERE user_id = ? AND model = ? AND canonical_id = ?",
                    (user_id, model, canonical_id),
                )
            ).fetchone()
            if row is not None and last_at - row[0] < 60.0:
                return
            try:
                await self._db.execute(
                    "INSERT INTO activity_model_use (user_id, model, canonical_id, last_at) "
                    "VALUES (?, ?, ?, ?) "
                    "ON CONFLICT(user_id, model, canonical_id) DO UPDATE SET last_at = excluded.last_at",
                    (user_id, model, canonical_id, last_at),
                )
                await self._db.commit()
            except Exception:  # noqa: BLE001 - the use log never disturbs the request
                await self._db.rollback()

    async def models_used_recently(
        self, user_id: str, *, within_seconds: int = 30 * 86400
    ) -> list[tuple[str, str]]:
        """Return (model, canonical_id) pairs the owner used within a window."""
        if self._db is None:
            raise RuntimeError("AgentRegistryStore not initialised")
        now = time.time()
        cursor = await self._db.execute(
            "SELECT DISTINCT model, canonical_id FROM activity_model_use "
            "WHERE user_id = ? AND last_at >= ?",
            (user_id, now - within_seconds),
        )
        rows = await cursor.fetchall()
        return [(r[0], r[1]) for r in rows]
