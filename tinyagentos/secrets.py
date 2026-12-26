from __future__ import annotations

import asyncio
import base64
import hashlib
import json
import logging
import os
import stat
import time
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from cryptography.fernet import Fernet

from tinyagentos.atomic_io import atomic_create_bytes
from tinyagentos.base_store import BaseStore

logger = logging.getLogger(__name__)

SECRETS_SCHEMA = """
CREATE TABLE IF NOT EXISTS secrets (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE,
    category TEXT NOT NULL DEFAULT 'general',
    value TEXT NOT NULL,
    description TEXT DEFAULT '',
    write_once INTEGER NOT NULL DEFAULT 0,
    created_at INTEGER NOT NULL,
    updated_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS secret_access (
    secret_id INTEGER NOT NULL,
    agent_name TEXT NOT NULL,
    PRIMARY KEY (secret_id, agent_name),
    FOREIGN KEY (secret_id) REFERENCES secrets(id) ON DELETE CASCADE
);
CREATE TABLE IF NOT EXISTS secret_read_audit (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    secret_id INTEGER NOT NULL,
    agent_name TEXT,
    read_at INTEGER NOT NULL,
    source TEXT NOT NULL DEFAULT '',
    FOREIGN KEY (secret_id) REFERENCES secrets(id) ON DELETE CASCADE
);
CREATE TABLE IF NOT EXISTS secret_categories (
    name TEXT PRIMARY KEY,
    description TEXT DEFAULT ''
);
"""

DEFAULT_CATEGORIES = ["api-keys", "tokens", "credentials", "webhooks", "general", "ssh-keys", "github-installation"]

# Prefix written into every Fernet-encrypted value so decrypt can distinguish
# new (Fernet) from old (XOR) ciphertext and migrate transparently.
_FERNET_PREFIX = "fernet:"


def _xor_key() -> bytes:
    """Derive the legacy XOR key from /etc/machine-id (or a fixed fallback)."""
    machine_id_path = Path("/etc/machine-id")
    machine_id = (
        machine_id_path.read_text().strip()
        if machine_id_path.exists()
        else "tinyagentos-default"
    )
    return hashlib.sha256(machine_id.encode()).digest()


def _xor_decrypt(encrypted: str) -> str:
    """Decrypt an XOR-obfuscated ciphertext (legacy format)."""
    key = _xor_key()
    data = base64.b64decode(encrypted)
    return bytes(b ^ key[i % len(key)] for i, b in enumerate(data)).decode()


# Per-process Fernet key cache keyed by key_dir path string.
_fernet_key_cache: dict[str, bytes] = {}


def _current_uid() -> int | None:
    """Return the real uid of the running process, or None where unsupported."""
    getuid = getattr(os, "getuid", None)
    return getuid() if callable(getuid) else None


def _enforce_key_file_permissions(key_path: Path, *, dedicated_dir: bool) -> None:
    """Tighten and validate an existing key file before it is read.

    Called on every load (start-up and any decrypt) so a key file copied,
    restored, or created by an older version under a loose umask cannot stay
    group- or world-readable.  A key owned by a different user is refused
    outright: reading it would mean trusting key material another account
    controls.  The key bytes themselves are never logged.

    *dedicated_dir* narrows the containing directory to at most 0700 as well;
    the shared data dir is left alone because it also holds the databases.
    """
    st = key_path.stat()

    uid = _current_uid()
    if uid is not None and st.st_uid != uid:
        raise PermissionError(
            f"Secrets key file {key_path} is owned by uid {st.st_uid}, but the "
            f"running service user is uid {uid}. Refusing to use a key owned by "
            "another user. Change its ownership (chown) or remove it to generate "
            "a fresh key, then restart."
        )

    tightened: list[str] = []
    file_mode = stat.S_IMODE(st.st_mode)
    if file_mode & 0o077:
        os.chmod(key_path, 0o600)
        tightened.append(f"file {file_mode:04o} -> 0600")

    if dedicated_dir:
        dir_mode = stat.S_IMODE(key_path.parent.stat().st_mode)
        if dir_mode & 0o077:
            new_dir_mode = dir_mode & 0o700
            os.chmod(key_path.parent, new_dir_mode)
            tightened.append(f"directory {dir_mode:04o} -> {new_dir_mode:04o}")

    if tightened:
        logger.warning(
            "Secrets key file %s was group- or world-accessible; tightened %s",
            key_path,
            ", ".join(tightened),
        )


def _get_fernet_key(key_dir: Path, *, dedicated_dir: bool = False) -> bytes:
    """Return the 32-byte encryption key for *key_dir*, generating on first use.

    Stored at ``<key_dir>/.secrets_key`` with mode 0600.  The file holds raw
    bytes (not base64) so a stripped text editor cannot accidentally corrupt it.

    An existing key file is re-checked on every load: group/world access is
    tightened to 0600 (and *dedicated_dir*, when set, to at most 0700) with a
    single warning, and a file owned by another user is refused.
    """
    cache_key = str(key_dir)
    if cache_key in _fernet_key_cache:
        return _fernet_key_cache[cache_key]

    key_path = Path(key_dir) / ".secrets_key"

    def _validated(raw: bytes) -> bytes:
        if len(raw) != 32:
            raise ValueError(
                f"Corrupt Fernet key file at {key_path}: expected 32 bytes, got "
                f"{len(raw)}. Remove the file only if you have no secrets to recover, "
                "then restart to generate a fresh key."
            )
        _fernet_key_cache[cache_key] = raw
        return raw

    if key_path.exists():
        _enforce_key_file_permissions(key_path, dedicated_dir=dedicated_dir)
        return _validated(key_path.read_bytes())

    # Generate a fresh random 32-byte key only when the file does not exist.
    raw = os.urandom(32)
    # The key that decrypts every stored secret: if a power cut leaves it the
    # right length and full of NULs, the load path above rejects it as corrupt
    # and every secret on the box becomes unreadable. atomic_io fsyncs the temp
    # file and the parent directory, and applies 0600 before the rename so the
    # key is never briefly world-readable.
    #
    # *create*, not *write*: a second process sharing this data dir can observe
    # the same absent file and generate its own key. A replace would let the
    # last writer win, leaving the loser encrypting under a key that is not on
    # disk -- every secret it wrote unreadable after a restart. atomic_create_bytes
    # hands back whatever is actually persisted, so both processes converge on
    # one key.
    return _validated(atomic_create_bytes(key_path, raw, mode=0o600))


def _fernet_token(key_dir: Path) -> "Fernet":
    """Return a :class:`cryptography.fernet.Fernet` instance for *key_dir*."""
    from cryptography.fernet import Fernet
    raw = _get_fernet_key(key_dir)
    # Fernet requires a 32-byte URL-safe base64-encoded key.
    return Fernet(base64.urlsafe_b64encode(raw))


def _encrypt(value: str, key_dir: Path | None = None) -> str:
    """Encrypt *value* with Fernet when *key_dir* is provided.

    Falls back to the legacy XOR obfuscation when *key_dir* is None so the
    module stays importable in test contexts that don't supply a data dir.
    The returned string is prefixed with ``_FERNET_PREFIX`` when using Fernet
    so :func:`_decrypt` can detect the format.
    """
    if key_dir is None:
        # Legacy path — only reached in tests / callers that don't provide a dir.
        key = _xor_key()
        data = value.encode()
        encrypted = bytes(b ^ key[i % len(key)] for i, b in enumerate(data))
        return base64.b64encode(encrypted).decode()
    token = _fernet_token(key_dir).encrypt(value.encode()).decode()
    return _FERNET_PREFIX + token


def _decrypt(encrypted: str, key_dir: Path | None = None) -> str:
    """Decrypt *encrypted* transparently handling both Fernet and XOR formats.

    Migration path: if *encrypted* does NOT start with ``_FERNET_PREFIX`` it is
    an old XOR ciphertext.  We decrypt with XOR and, when *key_dir* is provided,
    immediately re-encrypt with Fernet and return the plaintext — the caller
    (``SecretsStore``) is responsible for persisting the upgraded ciphertext.
    """
    if encrypted.startswith(_FERNET_PREFIX):
        if key_dir is None:
            raise ValueError("Fernet-encrypted secret requires key_dir to decrypt")
        token = encrypted[len(_FERNET_PREFIX):]
        return _fernet_token(key_dir).decrypt(token.encode()).decode()
    # Legacy XOR ciphertext.
    return _xor_decrypt(encrypted)


class WriteOnceError(Exception):
    """A write-once secret's pinned value cannot be changed or deleted.

    Raised by ``SecretsStore.update`` (value change) and ``SecretsStore.delete``
    (without ``force``) so the route layer can map it to a 409 with a clear
    body.  Metadata edits (description, category, grants) are unaffected: only
    the encrypted VALUE is pinned, because rotating it would orphan every
    span encrypted under the old key id.
    """


# Sources whose reads hand plaintext to a person or an agent: the audit
# row is part of the read, so a failed audit write fails the read (no row,
# no value).  Every other source is a system read (gateway, runtimes,
# broker, backup, logs, internal callers): a failed audit write must not
# fail or stall the read -- a write-locked database once took the
# model gateway down for the full SQLite busy timeout and the model
# call went out without a key.
_STRICT_AUDIT_SOURCES = frozenset({"admin", "self"})

# How long a system read's audit write waits on a locked database before
# giving up and continuing without a row.  Deliberately far below the
# connection's normal 5 s busy timeout: the gateway resolves a key on the
# model-call path and must not stall it.  A skipped row is retried by the
# next read (a once-per-process marker is only set after a row lands).
_SYSTEM_AUDIT_BUSY_TIMEOUT_MS = 250

# The connection's normal busy timeout, restored after a system read's
# bounded audit attempt (aiosqlite's connect default is 5 s).
_DEFAULT_BUSY_TIMEOUT_MS = 5000


class SecretsStore(BaseStore):
    SCHEMA = SECRETS_SCHEMA

    def __init__(self, db_path: Path):
        super().__init__(db_path)
        # key_dir is the directory that holds .secrets_key (same as data_dir).
        self._key_dir: Path = Path(db_path).parent
        # (secret_id, source) pairs already audit-logged under a
        # once-per-process source for this instance's lifetime -- the
        # app holds one store per process, so instance lifetime is
        # process lifetime.  Keeps a hot read path (the gateway) from
        # growing the audit table by one row per request.
        self._once_per_process_seen: set[tuple[int, str]] = set()
        # Serialises the once-per-process check/record/mark sequence so
        # two concurrent first reads of the same key cannot both pass
        # the membership check and write two rows.
        self._once_per_process_lock = asyncio.Lock()
        self._on_change = None

    def set_change_notifier(self, notifier) -> None:
        self._on_change = notifier

    async def _notify_change(self, secret_id: int | None) -> None:
        if self._on_change is None:
            return
        await self._on_change(kind="secrets.changed", payload={"id": secret_id}, include_admins=True)

    async def _post_init(self) -> None:
        await self._db.execute("PRAGMA foreign_keys = ON")
        # `write_once` was added after the initial secrets ship. Guarded ALTER so
        # existing databases gain it without a destructive migration (SQLite
        # lacks ADD COLUMN IF NOT EXISTS before 3.37). Default 0 keeps every
        # pre-existing secret behaving exactly as before: only secrets created
        # with the flag set are pinned.
        cols = {
            row[1]
            for row in await (
                await self._db.execute("PRAGMA table_info(secrets)")
            ).fetchall()
        }
        if "write_once" not in cols:
            await self._db.execute(
                "ALTER TABLE secrets ADD COLUMN write_once INTEGER NOT NULL DEFAULT 0"
            )
            await self._db.commit()
        # Seed default categories
        for cat in DEFAULT_CATEGORIES:
            await self._db.execute(
                "INSERT OR IGNORE INTO secret_categories (name) VALUES (?)", (cat,)
            )
        await self._db.commit()

    def _enc(self, value: str) -> str:
        return _encrypt(value, self._key_dir)

    async def _dec(self, ciphertext: str, *, name: str = "", secret_id: int | None = None) -> str:
        """Decrypt *ciphertext*, migrating XOR→Fernet transparently.

        When an old XOR ciphertext is detected we decrypt it with the legacy
        key, immediately re-encrypt with Fernet, and persist the upgraded value
        so the migration is a one-time write per secret.
        """
        if ciphertext.startswith(_FERNET_PREFIX):
            return _decrypt(ciphertext, self._key_dir)
        # Legacy XOR — decrypt and re-encrypt with Fernet.
        plaintext = _decrypt(ciphertext, None)
        upgraded = _encrypt(plaintext, self._key_dir)
        if secret_id is not None:
            now = int(time.time())
            await self._db.execute(
                "UPDATE secrets SET value = ?, updated_at = ? WHERE id = ?",
                (upgraded, now, secret_id),
            )
            await self._db.commit()
        return plaintext

    async def add(
        self,
        name: str,
        value: str,
        category: str = "general",
        description: str = "",
        agents: list[str] | None = None,
        write_once: bool = False,
    ) -> int:
        now = int(time.time())
        encrypted = self._enc(value)
        cursor = await self._db.execute(
            "INSERT INTO secrets (name, category, value, description, write_once, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (name, category, encrypted, description, int(bool(write_once)), now, now),
        )
        secret_id = cursor.lastrowid
        if agents:
            for agent in agents:
                await self._db.execute(
                    "INSERT INTO secret_access (secret_id, agent_name) VALUES (?, ?)",
                    (secret_id, agent),
                )
        await self._db.commit()
        await self._notify_change(secret_id)
        return secret_id

    async def get(
        self,
        name: str,
        *,
        source: str = "internal:unspecified",
        agent_name: str | None = None,
        once_per_process: bool = False,
    ) -> dict | None:
        """Return the named secret, decrypted, and audit the read.

        Audit-by-default (#121): EVERY successful read through here
        appends a ``secret_read_audit`` row -- there is no opt-out.
        Callers pass ``source`` naming their subsystem (``gateway``,
        ``claude-code``, ``backup-export``, ...); a caller that passes
        nothing is recorded as ``internal:unspecified`` rather than
        silently skipped.  Call sites that only use metadata
        (existence, grants, the write-once pin) still decrypt through
        here, so they use ``internal:<site>`` sources.
        ``once_per_process=True`` records only the first read of this
        secret under this source for this store instance's lifetime:
        the gateway resolves a provider key on every request and must
        not grow the table by one row per request.

        Audit-write failures split by source: ``admin``
        and ``self`` reads are strict -- a failed audit write fails the
        read.  System reads are not: the write is attempted with a
        short busy timeout and, on failure, the read still returns the
        secret (a warning is logged; never the name or the value).
        """
        async with self._db.execute(
            "SELECT id, name, category, value, description, write_once, created_at, updated_at FROM secrets WHERE name = ?",
            (name,),
        ) as cursor:
            row = await cursor.fetchone()
        if not row:
            return None
        agents = await self._get_agents(row[0])
        plaintext = await self._dec(row[3], name=row[1], secret_id=row[0])
        if once_per_process:
            marker = (row[0], source)
            if marker not in self._once_per_process_seen:
                async with self._once_per_process_lock:
                    if marker not in self._once_per_process_seen:
                        if await self._audit_read(row[0], agent_name, source):
                            self._once_per_process_seen.add(marker)
        else:
            await self._audit_read(row[0], agent_name, source)
        return {
            "id": row[0],
            "name": row[1],
            "category": row[2],
            "value": plaintext,
            "description": row[4],
            "write_once": bool(row[5]),
            "created_at": row[6],
            "updated_at": row[7],
            "agents": agents,
        }

    async def list(self, category: str | None = None) -> list[dict]:
        sql = "SELECT id, name, category, description, write_once, created_at, updated_at FROM secrets"
        params: list = []
        if category:
            sql += " WHERE category = ?"
            params.append(category)
        sql += " ORDER BY category, name"
        async with self._db.execute(sql, params) as cursor:
            rows = await cursor.fetchall()
        results = []
        for r in rows:
            agents = await self._get_agents(r[0])
            results.append(
                {
                    "id": r[0],
                    "name": r[1],
                    "category": r[2],
                    "description": r[3],
                    "write_once": bool(r[4]),
                    "created_at": r[5],
                    "updated_at": r[6],
                    "agents": agents,
                }
            )
        return results

    async def update(
        self,
        name: str,
        value: str | None = None,
        category: str | None = None,
        description: str | None = None,
        agents: list[str] | None = None,
    ) -> bool:
        secret = await self.get(name, source="internal:update")
        if not secret:
            return False
        # A write-once secret pins the VALUE: rotating it would orphan every
        # span encrypted under the old key id (the taosmd archive key lives
        # here).  Metadata edits still land; only the ciphertext is frozen.
        # Rotation is a NEW secret name, never an in-place value change.
        if value is not None and secret.get("write_once"):
            raise WriteOnceError(
                f"secret {name!r} is write_once; its value is pinned and cannot "
                "be changed. Rotate by creating a new secret under a new name."
            )
        now = int(time.time())
        if value is not None:
            await self._db.execute(
                "UPDATE secrets SET value = ?, updated_at = ? WHERE name = ?",
                (self._enc(value), now, name),
            )
        if category is not None:
            await self._db.execute(
                "UPDATE secrets SET category = ?, updated_at = ? WHERE name = ?",
                (category, now, name),
            )
        if description is not None:
            await self._db.execute(
                "UPDATE secrets SET description = ?, updated_at = ? WHERE name = ?",
                (description, now, name),
            )
        if agents is not None:
            await self._db.execute(
                "DELETE FROM secret_access WHERE secret_id = ?", (secret["id"],)
            )
            for agent in agents:
                await self._db.execute(
                    "INSERT INTO secret_access (secret_id, agent_name) VALUES (?, ?)",
                    (secret["id"], agent),
                )
        await self._db.commit()
        await self._notify_change(secret["id"])
        return True

    async def delete(self, name: str, *, force: bool = False) -> bool:
        async with self._db.execute(
            "SELECT id, write_once FROM secrets WHERE name = ?", (name,)
        ) as cursor:
            row = await cursor.fetchone()
        if row and row[1] and not force:
            raise WriteOnceError(
                f"secret {name!r} is write_once and cannot be deleted without "
                "an explicit force=true admin query."
            )
        cursor = await self._db.execute("DELETE FROM secrets WHERE name = ?", (name,))
        await self._db.commit()
        deleted = cursor.rowcount > 0
        if deleted:
            await self._notify_change(row[0] if row else None)
        return deleted

    async def get_agent_secrets(self, agent_name: str, source: str = "agent") -> list[dict]:
        """Get all secrets accessible to a specific agent."""
        async with self._db.execute(
            """
            SELECT s.id, s.name, s.category, s.value, s.description
            FROM secrets s
            JOIN secret_access sa ON sa.secret_id = s.id
            WHERE sa.agent_name = ?
            ORDER BY s.category, s.name
            """,
            (agent_name,),
        ) as cursor:
            rows = await cursor.fetchall()
        result = []
        for r in rows:
            result.append({
                "id": r[0],
                "name": r[1],
                "category": r[2],
                "value": await self._dec(r[3], name=r[1], secret_id=r[0]),
                "description": r[4],
            })
            await self._audit_read(r[0], agent_name, source)
        return result

    async def get_agent_github_installations(self, agent_name: str, source: str = "agent") -> list[dict]:
        """Get all GitHub App installations an agent has access to.

        Queries ``secret_access`` joined with ``secrets``, filtered to
        ``category='github-installation'``.  Each returned dict contains
        ``installation_id``, ``repo_full_name``, and ``permissions``
        extracted from the encrypted secret value (JSON blob).
        """
        async with self._db.execute(
            """
            SELECT s.id, s.name, s.value, s.description
            FROM secrets s
            JOIN secret_access sa ON sa.secret_id = s.id
            WHERE sa.agent_name = ? AND s.category = 'github-installation'
            ORDER BY s.name
            """,
            (agent_name,),
        ) as cursor:
            rows = await cursor.fetchall()

        result = []
        for r in rows:
            plaintext = await self._dec(r[2], name=r[1], secret_id=r[0])
            await self._audit_read(r[0], agent_name, source)
            try:
                meta = json.loads(plaintext)
            except (json.JSONDecodeError, TypeError):
                meta = {}
            if not isinstance(meta, dict):
                meta = {}
            result.append({
                "installation_id": meta.get("installation_id"),
                "repo_full_name": meta.get("repo_full_name", ""),
                "permissions": meta.get("permissions", []),
                "description": r[3],
            })
        return result

    async def _audit_read(
        self, secret_id: int, agent_name: str | None, source: str
    ) -> bool:
        """Record one read, applying the audit-failure split by source.

        Strict sources (``admin``, ``self``): the audit write is part of
        the read -- a failure raises and no value is returned.  System
        sources: the write is attempted under a short busy timeout and
        a failure only logs a warning (never the secret's name or value)
        and returns False, so the caller still returns the secret and a
        once-per-process marker stays unset for the next read to retry.
        Returns True when a row was written.
        """
        if source in _STRICT_AUDIT_SOURCES:
            await self._record_read(secret_id, agent_name, source)
            return True
        await self._db.execute(
            f"PRAGMA busy_timeout = {_SYSTEM_AUDIT_BUSY_TIMEOUT_MS}"
        )
        try:
            await self._record_read(secret_id, agent_name, source)
            return True
        except Exception:
            logger.warning(
                "secret-read audit write failed; continuing without an "
                "audit row for this system read"
            )
            return False
        finally:
            await self._db.execute(
                f"PRAGMA busy_timeout = {_DEFAULT_BUSY_TIMEOUT_MS}"
            )

    async def _record_read(
        self, secret_id: int, agent_name: str | None, source: str
    ) -> None:
        """Append one row to the secret-read audit log.

        Access events only: the secret id, who read it, when, and through
        which path (``source``).  Secret values are never written here.
        """
        # INSERT ... SELECT with an existence check: a secret deleted
        # between selection and this insert leaves no row instead of
        # FK-failing the whole read (the audit table cascades on delete,
        # so a row for a gone secret would be meaningless anyway).
        #
        # The INSERT opens a transaction before it asks for the write
        # lock; if the lock is busy the statement fails but the
        # transaction stays open, and the connection then reads a stale
        # snapshot and refuses writes until something ends it.  On
        # failure, roll back -- but only the transaction this write
        # opened: if a caller already had a transaction open on the
        # shared connection, it is theirs and must survive.
        was_in_transaction = self._db.in_transaction
        try:
            await self._db.execute(
                "INSERT INTO secret_read_audit (secret_id, agent_name, read_at, source) "
                "SELECT ?, ?, ?, ? WHERE EXISTS (SELECT 1 FROM secrets WHERE id = ?)",
                (secret_id, agent_name, int(time.time()), source, secret_id),
            )
            await self._db.commit()
        except Exception:
            if not was_in_transaction and self._db.in_transaction:
                await self._db.rollback()
            raise

    async def get_read_audit(self, secret_id: int) -> list[dict] | None:
        """Return the read-audit rows for *secret_id*, newest first.

        ``None`` when no secret with that id exists (the route layer maps
        that to 404); an empty list when the secret exists but has never
        been read.  Rows carry access events only -- never secret values.
        """
        async with self._db.execute(
            "SELECT id FROM secrets WHERE id = ?", (secret_id,)
        ) as cursor:
            if await cursor.fetchone() is None:
                return None
        async with self._db.execute(
            "SELECT id, secret_id, agent_name, read_at, source FROM secret_read_audit WHERE secret_id = ? ORDER BY read_at DESC, id DESC",
            (secret_id,),
        ) as cursor:
            rows = await cursor.fetchall()
        return [
            {
                "id": r[0],
                "secret_id": r[1],
                "agent_name": r[2],
                "read_at": r[3],
                "source": r[4],
            }
            for r in rows
        ]

    async def get_categories(self) -> list[dict]:
        async with self._db.execute(
            "SELECT name, description FROM secret_categories ORDER BY name"
        ) as cursor:
            return [{"name": r[0], "description": r[1]} for r in await cursor.fetchall()]

    async def _get_agents(self, secret_id: int) -> list[str]:
        async with self._db.execute(
            "SELECT agent_name FROM secret_access WHERE secret_id = ?", (secret_id,)
        ) as cursor:
            return [r[0] for r in await cursor.fetchall()]
