"""The screensaver's own key (tsk-ygd2aw).

A screensaver on a paired computer shows the live picture without being
paired itself and without the desktop's sign-in. It gets a key of its own that
opens exactly one address (``routes/saver_activity.py``), so this module is an
authentication boundary, built like ``cast_tokens``. The key is:

* a separate random secret (``tsaver_`` + 32 random bytes), no session, no
  device row and no agent token;
* stored only as a SHA-256 hash;
* short (one hour) and never renewed: the program asks again;
* bound to the person, the node and the kernel uid it was asked for, and at
  most four are live for one (node, uid).

It carries no rights by itself: the route checks at every request that the
node, the link, the opt-in, the person and the switch still stand. State is in
memory on purpose: a restart ends every key, which fails closed.
"""
from __future__ import annotations

import hashlib
import hmac
import secrets
import threading
import time
from collections import deque
from dataclasses import dataclass, field
from typing import Callable

SAVER_TOKEN_PREFIX = "tsaver_"
TTL_SECONDS = 3600
PER_ACCOUNT = 4
PER_SECOND = 2


def _hash(key: str) -> str:
    return hashlib.sha256(key.encode("utf-8", "replace")).hexdigest()


@dataclass
class SaverGrant:
    user_id: str
    node_did: str
    local_uid: int
    expires_at: float
    key_hash: str
    asked: deque = field(default_factory=lambda: deque(maxlen=PER_SECOND), repr=False, compare=False)


class SaverTokenStore:
    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self.clock = clock
        self._by_hash: dict[str, SaverGrant] = {}  # in the order they were made
        self._secret = secrets.token_bytes(32)  # for the ids behind a lock
        self._lock = threading.Lock()

    def mint(self, *, user_id: str, node_did: str, local_uid: int) -> tuple[str, SaverGrant]:
        """``(key, grant)``. The key is returned this once and never stored."""
        if not user_id or not node_did:
            raise ValueError("user_id and node_did are required")
        key = SAVER_TOKEN_PREFIX + secrets.token_urlsafe(32)
        grant = SaverGrant(user_id, node_did, int(local_uid), self.clock() + TTL_SECONDS, _hash(key))
        with self._lock:
            now = self.clock()
            for h in [h for h, g in self._by_hash.items() if now >= g.expires_at]:
                del self._by_hash[h]
            same = [h for h, g in self._by_hash.items()
                    if (g.node_did, g.local_uid) == (node_did, grant.local_uid)]
            for h in same[: max(0, len(same) - PER_ACCOUNT + 1)]:
                del self._by_hash[h]
            self._by_hash[grant.key_hash] = grant
        return key, grant

    def resolve(self, key: str | None) -> SaverGrant | None:
        if not key or not key.startswith(SAVER_TOKEN_PREFIX):
            return None
        with self._lock:
            grant = self._by_hash.get(_hash(key))
            if grant is None or self.clock() >= grant.expires_at:
                return None
            return grant

    def allow(self, grant: SaverGrant) -> bool:
        """False when this key already asked ``PER_SECOND`` times within a second."""
        with self._lock:
            now = self.clock()
            if len(grant.asked) == PER_SECOND and now - grant.asked[0] < 1.0:
                return False
            grant.asked.append(now)
            return True

    def revoke_for_user(self, user_id: str) -> int:
        with self._lock:
            doomed = [h for h, g in self._by_hash.items() if g.user_id == user_id]
            for h in doomed:
                del self._by_hash[h]
            return len(doomed)

    def hidden_id(self, salt: str, real_id: str) -> str:
        """An id that says nothing: the same within one ``salt``, new with the next."""
        text = f"{salt}\0{real_id}".encode("utf-8", "replace")
        return hmac.new(self._secret, text, hashlib.sha256).hexdigest()[:16]
