"""In-house per-agent LiteLLM key store.

The alternative to LiteLLM's Postgres/prisma virtual-key table. The
controller mints a random per-agent token here with its allowed model
list; the LiteLLM ``custom_auth`` hook (``tinyagentos.litellm_auth``)
reads the same store to authorize incoming requests. Both processes open
the same SQLite file, so this works with NO ``DATABASE_URL`` and no prisma
(the whole point: virtual keys on ARM / no-Postgres installs).

Scope intentionally tiny: mint, lookup, re-scope, delete. Spend/budget
tracking stays in taOS's existing trace/observability layer, not here.

The same file also holds the in-process LLM gateway's scoped keys
(``gateway_keys``, see ``tinyagentos.llm_gateway.auth``). Those are stored as
a SHA-256 hash only -- the plaintext is returned once at mint and never
written -- and carry a principal (agent id or ``node:<id>``), an optional
expiry and a revoked timestamp. The legacy ``agent_keys`` rows keep their
plaintext token (the LiteLLM hook still needs it) and gain a ``token_hash``
column so the gateway can find them by hash and compare in constant time.
"""
from __future__ import annotations

import hashlib
import json
import secrets
import sqlite3
import time
from pathlib import Path

from tinyagentos.data_permissions import create_private
from tinyagentos.db_migrations import apply_wal_pragmas

_SCHEMA = """
CREATE TABLE IF NOT EXISTS agent_keys (
    token           TEXT PRIMARY KEY,
    agent           TEXT NOT NULL,
    allowed_models  TEXT NOT NULL,
    created_ts      REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_agent_keys_agent ON agent_keys(agent);
CREATE TABLE IF NOT EXISTS gateway_keys (
    key_id          TEXT PRIMARY KEY,
    key_hash        TEXT NOT NULL UNIQUE,
    bound_to        TEXT NOT NULL,
    kind            TEXT NOT NULL,
    allowed_models  TEXT NOT NULL,
    created_ts      REAL NOT NULL,
    expires_ts      REAL,
    revoked_ts      REAL
);
CREATE INDEX IF NOT EXISTS idx_gateway_keys_bound ON gateway_keys(bound_to);
"""


def token_hash(token: str) -> str:
    """SHA-256 hex of a bearer token: what is stored and looked up.

    A fast hash is correct here (no KDF): every token is 256 bits of
    ``secrets`` randomness, so there is nothing to brute-force.
    """
    return hashlib.sha256(token.encode("utf-8")).hexdigest()

# taos-prefixed so the key is recognisable in logs and never collides with
# LiteLLM's own sk- keys.
_TOKEN_PREFIX = "sk-taos-"

# key_id prefix of a gateway key minted FROM an agent_keys row (the LiteLLM
# cutover): same key_hash, so the agent's existing key authenticates on the
# gateway with no redeploy. Kept in step with its agent_keys row below.
MIRROR_KEY_PREFIX = "gk_lit_"
_IS_MIRROR = f"substr(key_id, 1, {len(MIRROR_KEY_PREFIX)}) = '{MIRROR_KEY_PREFIX}'"


# PRAGMA user_version once the one-shot embedding-alias grant has run.
_EMBED_ALIAS_VERSION = 1


def mirror_key_id(key_hash: str) -> str:
    return MIRROR_KEY_PREFIX + key_hash[:16]


class LiteLLMKeyStore:
    """SQLite-backed per-agent key store, safe for cross-process read/write.

    The controller writes (mint/rescope/delete); the LiteLLM subprocess's
    auth hook only reads. WAL mode keeps a concurrent reader from blocking
    on a writer.
    """

    def __init__(self, path: str | Path):
        self.path = str(path)
        self._init()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.path, timeout=5)
        conn.row_factory = sqlite3.Row
        apply_wal_pragmas(conn)
        return conn

    def _init(self) -> None:
        Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        create_private(self.path)
        with self._connect() as conn:
            conn.executescript(_SCHEMA)
            self._migrate_agent_key_hashes(conn)
            self._migrate_embedding_alias(conn)

    @staticmethod
    def _migrate_agent_key_hashes(conn: sqlite3.Connection) -> None:
        """Add and backfill ``agent_keys.token_hash`` (idempotent).

        Both the controller and the LiteLLM subprocess open this file, so the
        ALTER can race; a duplicate-column error just means the other process
        won.
        """
        cols = {r["name"] for r in conn.execute("PRAGMA table_info(agent_keys)")}
        if "token_hash" not in cols:
            try:
                conn.execute("ALTER TABLE agent_keys ADD COLUMN token_hash TEXT")
            except sqlite3.OperationalError as exc:
                if "duplicate column" not in str(exc).lower():
                    raise
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_agent_keys_hash ON agent_keys(token_hash)"
        )
        rows = conn.execute(
            "SELECT token FROM agent_keys WHERE token_hash IS NULL"
        ).fetchall()
        for row in rows:
            conn.execute(
                "UPDATE agent_keys SET token_hash = ? WHERE token = ?",
                (token_hash(row["token"]), row["token"]),
            )

    @staticmethod
    def _migrate_embedding_alias(conn: sqlite3.Connection) -> None:
        """Grant the embedding alias to agent keys minted before it was granted.

        Every mint path now scopes an agent key to its models PLUS
        ``taos-embedding-default`` (``llm_proxy.scoped_key_models``), and the
        deployer hands every agent ``TAOS_EMBEDDING_MODEL`` set to that alias.
        Keys minted earlier lack it, so those agents get 403 on
        ``/v1/embeddings``. This adds it once to live agent keys in both tables
        (a ``gk_lit_`` mirror is kept in step with its ``agent_keys`` row).

        Runs ONCE per file (``PRAGMA user_version`` 0 -> 1): re-adding the
        alias on every open would silently undo a later deliberate revocation.
        An empty allowlist is deny-all and stays that way.
        """
        if conn.execute("PRAGMA user_version").fetchone()[0] >= _EMBED_ALIAS_VERSION:
            return
        # Take the write lock BEFORE reading the allowlists, so a concurrent
        # set_models (the other process) cannot land between our read and our
        # write and be overwritten. Re-check the marker under the lock: another
        # opener may have finished the grant while we waited.
        if not conn.in_transaction:
            conn.execute("BEGIN IMMEDIATE")
        if conn.execute("PRAGMA user_version").fetchone()[0] >= _EMBED_ALIAS_VERSION:
            return
        from tinyagentos.litellm_config import EMBEDDING_ALIAS

        def _grant(raw: str) -> str | None:
            models = _models(raw)
            if not models or EMBEDDING_ALIAS in models:
                return None
            return json.dumps(models + [EMBEDDING_ALIAS])

        for row in conn.execute("SELECT token, allowed_models FROM agent_keys").fetchall():
            new = _grant(row["allowed_models"])
            if new is not None:
                conn.execute(
                    "UPDATE agent_keys SET allowed_models = ? WHERE token = ?",
                    (new, row["token"]),
                )
        for row in conn.execute(
            "SELECT key_id, allowed_models FROM gateway_keys "
            "WHERE kind = 'agent' AND revoked_ts IS NULL"
        ).fetchall():
            new = _grant(row["allowed_models"])
            if new is not None:
                conn.execute(
                    "UPDATE gateway_keys SET allowed_models = ? WHERE key_id = ?",
                    (new, row["key_id"]),
                )
        conn.execute(f"PRAGMA user_version = {_EMBED_ALIAS_VERSION}")

    def mint(self, agent: str, allowed_models: list[str] | None) -> str:
        """Create a fresh token for an agent scoped to allowed_models.

        An empty/None allowlist is stored as ``[]`` (deny-all rather than a
        bogus "default" alias) so the hook can enforce it explicitly.
        """
        token = _TOKEN_PREFIX + secrets.token_urlsafe(32)
        models_json = json.dumps(list(allowed_models or []))
        with self._connect() as conn:
            conn.execute(
                "INSERT INTO agent_keys "
                "(token, agent, allowed_models, created_ts, token_hash) "
                "VALUES (?, ?, ?, ?, ?)",
                (token, agent, models_json, time.time(), token_hash(token)),
            )
        return token

    def lookup(self, token: str) -> dict | None:
        """Return ``{agent, allowed_models}`` for a token, or None if unknown."""
        with self._connect() as conn:
            row = conn.execute(
                "SELECT agent, allowed_models FROM agent_keys WHERE token = ?",
                (token,),
            ).fetchone()
        if row is None:
            return None
        try:
            models = json.loads(row["allowed_models"])
        except (ValueError, TypeError):
            models = []
        return {"agent": row["agent"], "allowed_models": models}

    def set_models(self, token: str, allowed_models: list[str]) -> bool:
        """Re-scope a token's allowed models in place. Returns True if it existed."""
        models_json = json.dumps(list(allowed_models or []))
        with self._connect() as conn:
            cur = conn.execute(
                "UPDATE agent_keys SET allowed_models = ? WHERE token = ?",
                (models_json, token),
            )
            # The gateway key minted from this row follows the re-scope.
            conn.execute(
                f"UPDATE gateway_keys SET allowed_models = ? WHERE key_hash = ? AND {_IS_MIRROR}",
                (models_json, token_hash(token)),
            )
            return cur.rowcount > 0

    def delete(self, token: str) -> bool:
        """Remove a token (and revoke the gateway key minted from it).
        Returns True if it existed."""
        with self._connect() as conn:
            cur = conn.execute("DELETE FROM agent_keys WHERE token = ?", (token,))
            conn.execute(
                f"UPDATE gateway_keys SET revoked_ts = ? WHERE key_hash = ? "
                f"AND revoked_ts IS NULL AND {_IS_MIRROR}",
                (time.time(), token_hash(token)),
            )
            return cur.rowcount > 0

    def delete_agent(self, agent: str) -> int:
        """Remove all tokens for an agent (e.g. on undeploy), revoking the
        gateway keys minted from them. Returns the agent_keys count."""
        with self._connect() as conn:
            cur = conn.execute("DELETE FROM agent_keys WHERE agent = ?", (agent,))
            conn.execute(
                f"UPDATE gateway_keys SET revoked_ts = ? WHERE bound_to = ? "
                f"AND revoked_ts IS NULL AND {_IS_MIRROR}",
                (time.time(), agent),
            )
            return cur.rowcount

    def mint_mirror(self, agent: str, token: str) -> str | None:
        """Mint the gateway key for ``agent``'s LiteLLM key ``token``.

        The gateway row carries the SAME hash, so the agent keeps presenting
        the key it already has. Idempotent: returns the ``key_id`` when a live
        mirror bound to ``agent`` exists or was just written. Returns None,
        writing nothing, when the key is not an ``agent_keys`` row of this
        agent, or when a different or revoked gateway row already holds that
        hash: an unknown key is never guessed at, and nothing unscoped is
        ever minted here.
        """
        if not isinstance(token, str) or not token or not agent:
            return None
        h = token_hash(token)
        key_id = mirror_key_id(h)
        with self._connect() as conn:
            row = conn.execute(
                "SELECT agent, allowed_models FROM agent_keys WHERE token_hash = ?",
                (h,),
            ).fetchone()
            if row is None or row["agent"] != agent:
                return None
            existing = conn.execute(
                "SELECT key_id, bound_to, kind, revoked_ts FROM gateway_keys WHERE key_hash = ?",
                (h,),
            ).fetchone()
            if existing is not None:
                live = (
                    existing["key_id"] == key_id
                    and existing["bound_to"] == agent
                    and existing["kind"] == "agent"
                    and existing["revoked_ts"] is None
                )
                return key_id if live else None
            conn.execute(
                "INSERT INTO gateway_keys (key_id, key_hash, bound_to, kind, "
                "allowed_models, created_ts, expires_ts, revoked_ts) "
                "VALUES (?, ?, ?, 'agent', ?, ?, NULL, NULL)",
                (key_id, h, agent, json.dumps(_models(row["allowed_models"])), time.time()),
            )
        return key_id

    def live_mirror(self, agent: str, token: str) -> bool:
        """True iff a live gateway key minted from ``token`` is bound to ``agent``."""
        if not isinstance(token, str) or not token:
            return False
        rec = self.gateway_key_by_hash(token_hash(token))
        return bool(
            rec
            and rec["key_id"] == mirror_key_id(rec["key_hash"])
            and rec["bound_to"] == agent
            and rec["kind"] == "agent"
            and rec["revoked_ts"] is None
        )

    # -- hashed lookups + gateway keys (tinyagentos.llm_gateway.auth) -------

    def agent_key_by_hash(self, key_hash: str) -> dict | None:
        """Legacy per-agent key by ``token_hash``: ``{agent, allowed_models,
        token_hash}`` or None. The caller compares ``token_hash`` itself."""
        with self._connect() as conn:
            row = conn.execute(
                "SELECT agent, allowed_models, token_hash FROM agent_keys "
                "WHERE token_hash = ?",
                (key_hash,),
            ).fetchone()
        if row is None:
            return None
        return {
            "agent": row["agent"],
            "allowed_models": _models(row["allowed_models"]),
            "token_hash": row["token_hash"],
        }

    def insert_gateway_key(
        self,
        *,
        key_id: str,
        key_hash: str,
        bound_to: str,
        kind: str,
        allowed_models: list[str],
        expires_ts: float | None,
    ) -> None:
        with self._connect() as conn:
            conn.execute(
                "INSERT INTO gateway_keys (key_id, key_hash, bound_to, kind, "
                "allowed_models, created_ts, expires_ts, revoked_ts) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, NULL)",
                (key_id, key_hash, bound_to, kind, json.dumps(list(allowed_models)),
                 time.time(), expires_ts),
            )

    def gateway_key_by_hash(self, key_hash: str) -> dict | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT key_id, key_hash, bound_to, kind, allowed_models, "
                "expires_ts, revoked_ts FROM gateway_keys WHERE key_hash = ?",
                (key_hash,),
            ).fetchone()
        if row is None:
            return None
        rec = {k: row[k] for k in row.keys()}
        rec["allowed_models"] = _models(row["allowed_models"])
        return rec

    def revoke_bound(self, bound_to: str) -> int:
        """Kill every key bound to a principal: gateway keys are marked
        revoked (kept for audit), legacy agent_keys rows for the same name are
        deleted. Returns how many live keys died."""
        with self._connect() as conn:
            cur = conn.execute(
                "UPDATE gateway_keys SET revoked_ts = ? "
                "WHERE bound_to = ? AND revoked_ts IS NULL",
                (time.time(), bound_to),
            )
            n = cur.rowcount
            cur = conn.execute("DELETE FROM agent_keys WHERE agent = ?", (bound_to,))
            return n + cur.rowcount


def _models(raw) -> list[str]:
    try:
        models = json.loads(raw)
    except (ValueError, TypeError):
        return []
    if not isinstance(models, list):
        return []
    return [m for m in models if isinstance(m, str)]


def default_keystore_path(data_dir: str | Path) -> Path:
    """Canonical keystore path for a controller data dir."""
    return Path(data_dir) / ".litellm_keys.db"
