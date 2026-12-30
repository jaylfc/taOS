"""Persistent session store for the controller auth (extracted from auth.py).

Moved verbatim out of ``tinyagentos/auth.py`` to clear the file-size ratchet
(tsk-ykecy4 round 3). ``auth.py`` re-exports :class:`_PersistentSessions` so
existing importers and tests keep working unchanged.
"""

from __future__ import annotations

import asyncio
import json
import logging
import threading
import time
from collections.abc import Iterator
from pathlib import Path

from tinyagentos.atomic_io import atomic_write_text

logger = logging.getLogger(__name__)


class _PersistentSessions:
    """Dict-like wrapper that reads/writes sessions from a JSON file on every access.

    Session entries are dicts: {user_id, expires_at, long_lived}.
    Old float entries (single-user legacy) are tolerated and treated as the
    first user's session.

    Thread-safe: all mutating operations (set, delete, pop) are protected by a
    lock to prevent lost updates from concurrent read-modify-write cycles.

    Cache: parsed sessions dict is keyed by (st_mtime_ns, st_size, st_ino) and
    invalidated on local writes, logout, and session revocation.  Reloads
    automatically if the file changes externally.
    """

    def __init__(self, path: Path):
        self._path = path
        self._lock = threading.Lock()
        self._cache_key: tuple | None = None
        self._cached_data: dict | None = None

    def _stat_file(self) -> tuple[int, int, int]:
        st = self._path.stat()
        return (st.st_mtime_ns, st.st_size, st.st_ino)

    def _load(self) -> dict:
        # No ``exists()`` guard (round 3, tsk-ykecy4 defect 4): an exists()-then-stat
        # pair is a TOCTOU race -- the file can vanish (or its stat fail) between the
        # two and ``stat()`` raises ``FileNotFoundError``, 500ing the request. Call
        # ``stat()`` directly and fail closed on any ``OSError`` (which covers the
        # missing-file ``FileNotFoundError``), caching nothing so a later lookup
        # retries once the file is back.
        try:
            key = self._stat_file()
        except OSError:
            self._cache_key = None
            self._cached_data = {}
            return {}
        if self._cache_key != key or self._cached_data is None:
            try:
                data = json.loads(self._path.read_text())
            except (json.JSONDecodeError, OSError):
                # Do NOT cache the fallback: a transient read/parse failure must not
                # pin an empty session set until the file's stat key changes (defect 3).
                logger.warning("sessions file unreadable at %s; serving empty set", self._path)
                return {}
            # Expiry is pruned on every (re)load, so an entry that expires while the file
            # sits untouched is dropped on the next read, not just the first.
            self._prune_expired(data)
            self._cache_key = key
            self._cached_data = data
        # Cache hit: return a FILTERED SNAPSHOT (round 2, tsk-ykecy4). Never mutate
        # ``_cached_data`` here: pruning the shared dict without the lock races with
        # writers and concurrent readers (the lock is non-reentrant and held by
        # mutators). Expiry is still enforced on EVERY lookup: expired entries are
        # filtered out of the returned snapshot and stay in the cache until the next
        # reload or a write invalidates it. Each entry dict is COPIED (round 3,
        # defect a) so an in-place caller mutation cannot write through to the shared
        # cache; legacy bare-float entries pass through unchanged (dict() would raise).
        now = time.time()
        cached = self._cached_data or {}
        return {
            token: (dict(entry) if isinstance(entry, dict) else entry)
            for token, entry in cached.items()
            if not self._is_expired(entry, now)
        }

    @staticmethod
    def _is_expired(entry, now: float) -> bool:
        """True when *entry* carries an ``expires_at`` that *now* has passed.

        Legacy float entries (single-user sessions) carry no expiry and are
        never expired here; they are treated as live by every caller.
        """
        if not isinstance(entry, dict):
            return False
        expires = entry.get("expires_at")
        return expires is not None and now >= expires

    def _save(self, data: dict) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        self._save_pruned(data)

    def _save_pruned(self, data: dict) -> None:
        self._prune_expired(data)
        atomic_write_text(self._path, json.dumps(data), mode=0o600)

    def _prune_expired(self, data: dict) -> None:
        now = time.time()
        expired_keys = [
            token for token, entry in data.items() if self._is_expired(entry, now)
        ]
        for token in expired_keys:
            del data[token]

    def __getitem__(self, key: str):
        return self._load()[key]

    def __setitem__(self, key: str, value) -> None:
        with self._lock:
            data = self._load()
            data[key] = value
            self._save(data)
            self._cache_key = None  # invalidate cache after write

    def __delitem__(self, key: str) -> None:
        with self._lock:
            data = self._load()
            del data[key]
            self._save(data)
            self._cache_key = None  # invalidate cache after write

    def __contains__(self, key: object) -> bool:
        return key in self._load()

    def __iter__(self) -> Iterator[str]:
        return iter(self._load())

    def get(self, key: str, default=None):
        return self._load().get(key, default)

    def pop(self, key: str, *args):
        with self._lock:
            data = self._load()
            result = data.pop(key, *args)
            self._save(data)
            self._cache_key = None  # invalidate cache after write
            return result

    def items(self):
        return list(self._load().items())

    def set_capped(self, key: str, value: dict, limit: int) -> None:
        """Store *value* under *key*, then evict the same user's oldest
        sessions so that user keeps at most *limit* live ones.

        One load/modify/save under the lock, so concurrent mints cannot race
        each other past the cap. "Oldest" is dict insertion order, which is
        mint order: tokens are never re-inserted and JSON round-trips keep
        the order. Legacy float entries carry no user_id and are not counted.
        """
        user_id = value.get("user_id", "")
        with self._lock:
            data = self._load()
            data[key] = value
            if limit > 0:
                owned = [
                    token for token, entry in data.items()
                    if isinstance(entry, dict) and entry.get("user_id", "") == user_id
                ]
                for token in owned[: max(0, len(owned) - limit)]:
                    del data[token]
            self._save(data)
            self._cache_key = None  # invalidate cache after write


async def end_sessions(auth, tokens) -> None:
    """End these sessions. Each one is a durable write, so off the event loop."""
    for token in tokens:
        await asyncio.to_thread(auth.revoke_session, token)
