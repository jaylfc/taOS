from __future__ import annotations

import contextlib
import functools
import hashlib
import ipaddress
import json
import logging
import secrets
import threading
import time
from collections import OrderedDict
from collections.abc import Iterator, Mapping
from pathlib import Path
from typing import Any

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError
from fastapi import HTTPException, Request
from filelock import FileLock

from tinyagentos.atomic_io import atomic_write_text
from tinyagentos.shortcuts.capabilities import default_caps_for_admin, default_caps_for_new_user

_ph = PasswordHasher()

# Lock that makes the SHA-256→argon2 upgrade read-modify-write atomic across threads.
_hash_upgrade_lock = threading.Lock()

logger = logging.getLogger(__name__)

#: A session signed in at the device's own screen ends after this many idle
#: seconds (30 minutes), whatever else happens: the fallback when a screen-off
#: signal is lost.
CONSOLE_IDLE_S = 1800


def _serialized(method):
    """Hold the instance's account-store lock for the whole method.

    Every mutator reads the store, edits the parsed dict and writes it back.
    Atomic writes make each *write* all-or-nothing, but two concurrent
    read-modify-write cycles still lose one of the two edits -- invite a user
    while another request renames one and the rename can vanish. Serialising
    the cycle is the missing half. Re-entrant so a mutator may call another.
    """
    @functools.wraps(method)
    def wrapper(self, *args, **kwargs):
        with self._users_lock:
            return method(self, *args, **kwargs)
    return wrapper


class AuthStoreCorruptError(RuntimeError):
    """Raised when the account store exists but cannot be parsed.

    A *missing* store means a fresh install; a *corrupt* one means the
    accounts are still there and we simply cannot read them.  Conflating the
    two is what turned a truncated ``.auth_user.json`` into a first-run
    onboarding screen on 2026-08-21 — an unauthenticated caller was one form
    submission away from claiming the box and overwriting the real users.
    Callers must fail closed on this rather than treat it as "no users".
    """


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
        if not self._path.exists():
            self._cache_key = None
            self._cached_data = {}
            return {}
        key = self._stat_file()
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
        # reload or a write invalidates it.
        now = time.time()
        cached = self._cached_data or {}
        return {
            token: entry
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


def hash_password(password: str, salt: str = "") -> str:
    """Hash a password with argon2id.

    The ``salt`` parameter is accepted for backward-compatibility but ignored —
    argon2 manages its own salt internally.  Old callers that passed an explicit
    salt (e.g. legacy tests) will silently receive a fresh argon2 hash.
    """
    return _ph.hash(password)


def _hash_password_sha256(password: str, salt: str) -> str:
    """Internal: produce the old SHA-256 hash for migration verification only."""
    hashed = hashlib.sha256(f"{salt}:{password}".encode()).hexdigest()
    return f"{salt}:{hashed}"


def verify_password(password: str, stored: str) -> bool:
    """Verify *password* against *stored* hash.

    Supports both the legacy ``<salt>:<sha256hex>`` format and the new argon2
    format (identified by the ``$argon2`` prefix).  Callers that need to know
    whether the hash was upgraded should use ``verify_and_maybe_rehash``.
    """
    if stored.startswith("$argon2"):
        try:
            return _ph.verify(stored, password)
        except (VerifyMismatchError, VerificationError, InvalidHashError):
            return False
    # Legacy SHA-256 format: "<salt>:<hex>"
    parts = stored.split(":", 1)
    if len(parts) != 2:
        return False
    salt = parts[0]
    return _hash_password_sha256(password, salt) == stored


def verify_and_maybe_rehash(password: str, stored: str) -> tuple[bool, str | None]:
    """Verify *password* and return ``(ok, new_hash_or_None)``.

    If the stored hash is the legacy SHA-256 format and the password is correct,
    returns a fresh argon2 hash in the second element so the caller can
    transparently upgrade the stored value.  Returns ``(True, None)`` when the
    stored hash is already argon2.  Returns ``(False, None)`` on mismatch.
    """
    if stored.startswith("$argon2"):
        try:
            ok = _ph.verify(stored, password)
        except (VerifyMismatchError, VerificationError, InvalidHashError):
            return False, None
        # argon2-cffi can also signal that re-hash is needed (param changes)
        if ok and _ph.check_needs_rehash(stored):
            return True, _ph.hash(password)
        return ok, None
    # Legacy SHA-256
    if not verify_password(password, stored):
        return False, None
    return True, _ph.hash(password)


#: Minimum / maximum PIN length. A PIN is a low-entropy credential by design —
#: it is safe only because it is refused anywhere but the device's own screen
#: (see :func:`is_console_origin`). Four digits matches what users expect from
#: a phone or a Windows device; the upper bound just keeps the on-screen keypad
#: usable and the stored value sane.
PIN_MIN_LEN = 4
PIN_MAX_LEN = 12

#: Headers that mean "this request was relayed by something else". Their mere
#: PRESENCE disqualifies a request from counting as console-local, regardless of
#: value — see :func:`is_console_origin` for why we do not try to interpret them.
_FORWARDING_HEADERS = (
    "x-forwarded-for",
    "x-forwarded-host",
    "x-forwarded-proto",
    "x-real-ip",
    "forwarded",
    "via",
)


def validate_pin(pin: str) -> str:
    """Return *pin* if it is well-formed, else raise ``ValueError``.

    Digits only: the whole point of a PIN here is that it can be entered on a
    taOS-rendered numeric keypad by a device with no keyboard attached, so a
    PIN containing anything else would be unenterable on the hardware it exists
    to serve.
    """
    if not isinstance(pin, str) or not pin.isdigit():
        raise ValueError("PIN must contain digits only")
    if not (PIN_MIN_LEN <= len(pin) <= PIN_MAX_LEN):
        raise ValueError(f"PIN must be {PIN_MIN_LEN}-{PIN_MAX_LEN} digits")
    return pin


#: How the console lock screen opens. Stored per user as ``unlock_method``.
#:
#: ``swipe`` is NO credential at all: whoever holds the device opens taOS. It is
#: honoured only on the console of a single-user install (see
#: ``routes.auth.swipe_unlock``), and choosing it costs the account password.
UNLOCK_METHODS: tuple[str, ...] = ("swipe", "pin", "password")

#: Shown in Settings but not implemented. Refused by the API until they are, so
#: a stored value can never name a method no route knows how to honour.
UNLOCK_METHODS_PLANNED: tuple[str, ...] = ("pattern",)


def effective_unlock_method(record: Mapping[str, Any] | None) -> str:
    """The unlock method that actually applies to *record*, never a wish.

    An unset or unknown stored value falls back to the pre-existing behaviour:
    ``pin`` when the user has a PIN, otherwise ``password``. A stored ``pin``
    with no PIN behind it (the PIN was turned off afterwards) also degrades to
    ``password`` rather than rendering a keypad nothing can satisfy.

    Only ever degrades toward a STRONGER method: nothing here can turn a
    missing or malformed value into ``swipe``.
    """
    if not record:
        return "password"
    has_pin = bool(record.get("pin_hash"))
    method = record.get("unlock_method")
    if method not in UNLOCK_METHODS:
        method = "pin" if has_pin else "password"
    if method == "pin" and not has_pin:
        method = "password"
    return method


def _is_loopback(host: str) -> bool:
    """True when *host* is a loopback literal (127.0.0.0/8, ::1, mapped v4)."""
    if not host:
        return False
    candidate = host.strip()
    # Strip an IPv6 zone id ("fe80::1%eth0") and brackets ("[::1]").
    if candidate.startswith("[") and candidate.endswith("]"):
        candidate = candidate[1:-1]
    candidate = candidate.split("%", 1)[0]
    if candidate == "localhost":
        return True
    try:
        addr = ipaddress.ip_address(candidate)
    except ValueError:
        return False
    # ::ffff:127.0.0.1 is a v4-mapped loopback and is_loopback is False for it,
    # so unwrap the mapping before asking.
    mapped = getattr(addr, "ipv4_mapped", None)
    if mapped is not None:
        addr = mapped
    return addr.is_loopback


def is_console_origin(client_host: str | None, headers: Mapping[str, str] | None = None) -> bool:
    """True only when this request came from the device's OWN screen.

    This is the single control that makes PIN sign-in safe, so it is written to
    fail closed and is deliberately dumber than it could be.

    A PIN is 4-12 digits. That is fine against someone standing at the pi-top
    and hopeless against anything that can send requests over a network, which
    is why a PIN is accepted from the local console and nowhere else. The kiosk
    is a browser running ON the device talking to ``localhost:6969``, so
    "console" and "loopback" coincide today.

    **They stop coinciding the moment taOS sits behind a reverse proxy.** Every
    LAN request then arrives at the app from 127.0.0.1 with the real client
    buried in ``X-Forwarded-For``, and a loopback-only test would silently start
    accepting PINs from the entire network — turning a device-bound credential
    into a 4-digit password for every machine in the house, with no code change
    and nothing in the UI to show it happened.

    So the PRESENCE of any forwarding header disqualifies the request outright.
    We do not parse them and we do not consult a trusted-proxy list: a header we
    cannot authenticate is not evidence, and treating an unverified header as
    proof of locality is the whole failure mode. A proxied deployment simply
    does not offer PIN sign-in, which is the correct answer for it.

    Note this refuses in the safe direction only. Being wrong here costs a user
    the keypad and sends them to the password; the opposite error would hand a
    remote attacker a 10,000-guess credential.
    """
    if not _is_loopback(client_host or ""):
        return False
    if headers:
        for name in _FORWARDING_HEADERS:
            if headers.get(name):
                return False
    return True


class _PinAttemptLimiter:
    """Escalating, self-healing throttle for PIN attempts.

    The delay grows with consecutive failures and then simply expires. There is
    deliberately NO terminal "PIN disabled, go use your password" state: the
    device this protects is a keyboard-less touchscreen, so a lockout that can
    only be cleared from another machine would re-create the exact hard lockout
    PIN sign-in was added to fix. Brute force is defeated on the clock instead —
    at the top tier an attacker gets four guesses an hour against a space of at
    least ten thousand — while the legitimate user always gets back in from the
    screen in front of them by waiting.

    Keyed by user id rather than by client address on purpose: every console
    request shares the single loopback address, so an address key would be the
    same bucket for everyone and would also let PIN failures interfere with the
    password limiter.
    """

    #: Back-off: nothing below ``_FREE_FAILURES``; from there the delay starts
    #: at ``_BASE_DELAY`` seconds and doubles with every further failure, up to
    #: ``_MAX_DELAY``. The cap keeps the lockout self-healing (see above).
    _FREE_FAILURES = 5
    _BASE_DELAY = 30
    _MAX_DELAY = 3600
    #: One recorded failure is forgotten per this many quiet seconds, so an
    #: owner is never locked out for good by old failures (or a bad clock).
    _DECAY_S = 6 * 3600

    #: Upper bound on tracked keys. ``routes.auth`` falls back to the key
    #: ``f"unknown:{username}"`` when no user resolves, so a caller cycling
    #: usernames would otherwise grow this map for the life of the process.
    #: A kiosk runs for weeks, so "small and bounded" beats "usually small".
    _MAX_KEYS = 1024

    def __init__(self, path: Path | None = None) -> None:
        # Ordered so the bound can evict the least-recently-failed key.
        self._state: OrderedDict[str, tuple[int, float]] = OrderedDict()
        self._lock = threading.Lock()
        self._path: Path | None = None
        if path is not None:
            self.bind(path)

    @classmethod
    def _delay_for(cls, failures: int) -> int:
        if failures < cls._FREE_FAILURES:
            return 0
        exponent = min(failures - cls._FREE_FAILURES, 16)
        return min(cls._BASE_DELAY * (2 ** exponent), cls._MAX_DELAY)

    def bind(self, path: Path) -> None:
        """Persist to ``path`` and load what an earlier process recorded.

        Without this a restart set every count back to zero, so anyone able to
        restart the controller got a fresh set of free guesses each time.
        Idempotent per path; failures already in memory are kept (the larger
        count wins per key).
        """
        path = Path(path)
        with self._lock:
            if self._path == path:
                return
            self._path = path
            try:
                raw = json.loads(path.read_text(encoding="utf-8"))
            except FileNotFoundError:
                return
            except (OSError, ValueError):
                logger.error("PIN throttle state at %s is unreadable; starting empty", path)
                return
            if not isinstance(raw, dict):
                logger.error("PIN throttle state at %s is malformed; starting empty", path)
                return
            for key, entry in raw.items():
                try:
                    failures, last = int(entry[0]), float(entry[1])
                except (TypeError, ValueError, IndexError, KeyError):
                    continue
                if failures > self._state.get(key, (0, 0.0))[0]:
                    self._state[key] = (failures, last)

    def _persist(self) -> None:
        """Write the state to disk. Caller holds ``self._lock``."""
        if self._path is None:
            return
        try:
            atomic_write_text(
                self._path,
                json.dumps({k: [f, t] for k, (f, t) in self._state.items()}),
                mode=0o600,
            )
        except OSError:
            logger.error("could not persist PIN throttle state to %s", self._path, exc_info=True)

    @classmethod
    def _decayed(cls, failures: int, last_failure: float, now: float) -> int:
        quiet = max(0.0, now - last_failure)
        return max(0, failures - int(quiet // cls._DECAY_S))

    def retry_after(self, key: str, now: float | None = None) -> int:
        """Seconds the caller must wait before another attempt is accepted.

        Never more than the delay of the failure count itself: a stored
        timestamp in the future (a clock that was wrong at the time) cannot
        stretch the wait.
        """
        now = time.time() if now is None else now
        with self._lock:
            failures, last_failure = self._state.get(key, (0, 0.0))
        failures = self._decayed(failures, last_failure, now)
        delay = self._delay_for(failures)
        remaining = min(delay, delay - (now - last_failure))
        return int(remaining) + 1 if remaining > 0 else 0

    def record_failure(self, key: str, now: float | None = None) -> None:
        now = time.time() if now is None else now
        with self._lock:
            failures, last = self._state.get(key, (0, 0.0))
            failures = self._decayed(failures, last, now)
            self._state[key] = (failures + 1, now)
            self._state.move_to_end(key)
            # Bound memory, but evict the LEAST-PENALISED key -- fewest
            # failures, oldest first to break ties -- never simply the oldest.
            # Plain LRU looked right and was wrong: an attacker who floods
            # _MAX_KEYS distinct usernames pushes the genuinely-throttled key
            # out and RESETS it, which is exactly the escalation this class
            # exists to enforce. Keeping the most-penalised entries means a
            # flood evicts the attacker's own one-failure keys instead. A test
            # in tests/test_auth_pin.py holds this direction.
            #
            # We also do NOT drop entries whose delay has merely elapsed: the
            # failure COUNT is what escalates, so expiring it would hand out a
            # free reset (wait out the top tier, get five fast guesses again).
            # The delay expiring is the intended self-healing; the count is
            # deliberately sticky.
            while len(self._state) > self._MAX_KEYS:
                victim = min(
                    self._state,
                    key=lambda k: (self._state[k][0], self._state[k][1]),
                )
                del self._state[victim]
            self._persist()

    def reset(self, key: str) -> None:
        with self._lock:
            if self._state.pop(key, None) is not None:
                self._persist()


class AuthManager:
    """Multi-user auth manager.

    User records live in ``data/.auth_user.json``.  The envelope is::

        {
          "users": [...],
          "current_user_id": "<id>"
        }

    Each full user record::

        {
          "id", "username", "full_name", "email",
          "password_hash", "created_at", "last_login_at", "is_admin"
        }

    Pending (invited) users lack ``password_hash`` and carry
    ``pending_invite`` (8-digit numeric string) instead.

    The legacy ``.auth_password`` file is still honoured for installs
    that predate onboarding.
    """

    def __init__(self, data_dir: Path):
        self.data_dir = data_dir
        self._password_file = data_dir / ".auth_password"
        self._user_file = data_dir / ".auth_user.json"
        self._sessions_file = data_dir / ".auth_sessions"
        self._sessions = _PersistentSessions(self._sessions_file)
        # Serialises read-modify-write cycles on the account store; see
        # _serialized. Re-entrant so nested mutators do not self-deadlock.
        self._users_lock = threading.RLock()
        self.session_ttl = 86400 * 7  # 7 days, default
        self.long_session_ttl = 86400 * 30  # 30 days for "stay signed in"
        # Live sessions kept per user; minting past it evicts that user's
        # oldest. Bounds the store when a client logs in per invocation
        # instead of reusing its session (tsk-wmclfd: 37,521 for one user).
        self.max_sessions_per_user = 50
        self._prune_sessions_on_startup()

    def _drop_empty_id_sessions_once(self) -> None:
        """First start of a release that stopped honouring empty-id sessions:
        end every stored one, once (a marker file records it). Anyone on a
        legacy single-password install signs in again; sessions minted after
        this point are left alone."""
        marker = self.data_dir / ".sessions_emptyid_dropped"
        if marker.exists():
            return
        if self._sessions_file.exists():
            # Read the file directly: _load() answers {} for an unreadable
            # file, and writing the marker after that would skip the cleanup
            # for good. Leave the marker unwritten so the next start retries.
            try:
                data = json.loads(self._sessions_file.read_text())
            except (json.JSONDecodeError, OSError) as exc:
                logger.warning("Session store unreadable, empty-id cleanup postponed: %s", exc)
                return
            if not isinstance(data, dict):
                logger.warning("Session store is not a mapping, empty-id cleanup postponed")
                return
            keep = {
                t: e for t, e in data.items()
                if isinstance(e, dict) and e.get("user_id")
            }
            if len(keep) != len(data):
                try:
                    self._sessions._save(keep)
                except OSError as exc:
                    logger.warning("Could not rewrite the session store, empty-id cleanup postponed: %s", exc)
                    return
                logger.info("Ended %s legacy sessions with no user id", len(data) - len(keep))
        atomic_write_text(marker, "1\n", mode=0o600)

    def _prune_sessions_on_startup(self) -> None:
        """Prune expired sessions at startup AND persist the shrunk file.

        _load() prunes in memory on every read and _save() prunes on every
        write, so correctness never depends on this -- but without a write-back
        here, a grown sessions file only shrinks on the next session mint.
        Load (which prunes) then save once, so startup leaves the file small."""
        self._drop_empty_id_sessions_once()
        if not self._sessions_file.exists():
            return
        try:
            before = len(json.loads(self._sessions_file.read_text()))
        except (json.JSONDecodeError, OSError):
            return
        data = self._sessions._load()
        self._sessions._save(data)
        removed = before - len(data)
        if removed:
            logger.info(
                "Pruned %s expired auth sessions at startup (%s -> %s live)",
                removed, before, len(data),
            )
        if len(data) > 50000:
            logger.warning(
                "Auth sessions count %s after pruning is still excessive; "
                "sessions are being minted faster than they expire", len(data),
            )

    # ------------------------------------------------------------------ #
    #  Profile storage helpers                                             #
    # ------------------------------------------------------------------ #

    def _read_users(self) -> dict:
        """Return the account store, or raise if it is present but unreadable.

        Only a *missing* file yields the empty store — see
        :class:`AuthStoreCorruptError` for why an unparseable one must not.
        """
        if self._user_file.exists():
            try:
                raw = self._user_file.read_text()
            except OSError as exc:
                raise AuthStoreCorruptError(
                    f"cannot read account store {self._user_file}: {exc}"
                ) from exc
            try:
                data = json.loads(raw)
            except json.JSONDecodeError as exc:
                raise AuthStoreCorruptError(
                    f"account store {self._user_file} is not valid JSON "
                    f"({len(raw)} bytes): {exc}"
                ) from exc
            if not isinstance(data, dict):
                raise AuthStoreCorruptError(
                    f"account store {self._user_file} is a "
                    f"{type(data).__name__}, expected an object"
                )
            # Every store this code has ever written carries a list-valued
            # "users". Anything else -- {}, {"users": null} -- parses as JSON
            # but would read as "no accounts", which is the exact conclusion
            # this class exists to prevent.
            if not isinstance(data.get("users"), list):
                raise AuthStoreCorruptError(
                    f"account store {self._user_file} has no 'users' list "
                    f"(found {type(data.get('users')).__name__})"
                )
            return data
        return {"users": [], "current_user_id": None}

    def _write_users(self, data: dict) -> None:
        atomic_write_text(
            self._user_file, json.dumps(data, indent=2), mode=0o600,
        )

    # ------------------------------------------------------------------ #
    #  Predicates                                                          #
    # ------------------------------------------------------------------ #

    def is_configured(self) -> bool:
        """True when this install already has an account.

        This is the single gate every onboarding path consults, so a store we
        cannot parse must answer True: the accounts exist, we just cannot read
        them.  Answering False would offer the create-your-account form to
        whoever asked.
        """
        try:
            users = self._read_users().get("users")
        except AuthStoreCorruptError:
            logger.error(
                "Account store %s is unreadable; refusing to report this "
                "install as unconfigured. Recover it with "
                "'taos recover-password' or restore the file from a backup.",
                self._user_file,
            )
            return True
        return bool(users) or self._password_file.exists()

    def is_legacy_single_password(self) -> bool:
        """True only when this is positively a legacy single-password install.

        The account store must be readable and hold an empty ``users`` list, and
        the legacy password file must exist. An unreadable, corrupt or partial
        store, any account at all, or no password, all answer False.
        """
        try:
            users = self._read_users().get("users")
            return users == [] and self._password_file.exists()
        except Exception:
            return False

    def needs_onboarding(self) -> bool:
        return not self.is_configured()

    def is_multi_user(self) -> bool:
        """True when two or more fully-registered users exist.

        A display hint (which login form to render), so an unreadable store
        degrades to the single-user answer rather than raising — the gate
        that matters, :meth:`is_configured`, already failed closed.
        """
        try:
            users = self._read_users().get("users", [])
        except AuthStoreCorruptError:
            return False
        active = [u for u in users if "password_hash" in u]
        return len(active) >= 2

    # ------------------------------------------------------------------ #
    #  Public user projection                                              #
    # ------------------------------------------------------------------ #

    def _public_user(self, record: dict) -> dict:
        raw_caps = record.get("capabilities")
        if raw_caps is not None:
            caps: list[str] = list(raw_caps)
        else:
            # Legacy record predates capabilities — apply sensible defaults so
            # upgrades don't silently lock users out of every shortcut.
            users = self._read_users().get("users", [])
            is_primary = bool(users) and users[0].get("id") == record.get("id")
            if is_primary or record.get("is_admin"):
                caps = list(default_caps_for_admin())
            else:
                caps = list(default_caps_for_new_user())
        return {
            "id": record.get("id", ""),
            "username": record.get("username", ""),
            "full_name": record.get("full_name", ""),
            "email": record.get("email", ""),
            # ISO 3166-1 alpha-2, set by the person; "" when never set.
            "country": record.get("country", ""),
            "is_admin": bool(record.get("is_admin", False)),
            "pending": "pending_invite" in record,
            "last_login_at": record.get("last_login_at"),
            "created_at": record.get("created_at"),
            "capabilities": caps,
            # Whether a PIN exists, never the PIN or its hash. Settings needs
            # this to show which sign-in methods are active; this dict is a
            # whitelist, so `pin_hash` cannot escape through it by accident.
            "has_pin": bool(record.get("pin_hash")),
        }

    # ------------------------------------------------------------------ #
    #  User lookups                                                        #
    # ------------------------------------------------------------------ #

    def get_primary_user(self) -> dict | None:
        """Return the public profile of the primary/admin user (first in the list)."""
        users = self._read_users().get("users", [])
        if users:
            return self._public_user(users[0])
        return None

    def get_user_by_id(self, user_id: str) -> dict | None:
        """Return the public profile for *user_id*, or None if not found."""
        record = self._find_user_by_id(user_id)
        if record:
            return self._public_user(record)
        return None

    def find_user(self, username: str) -> dict | None:
        for u in self._read_users().get("users", []):
            if u.get("username") == username:
                return u
        return None

    def find_user_by_email(self, email: str) -> dict | None:
        """Return the user record whose email matches (case-insensitive), or None."""
        email_lower = email.lower()
        for u in self._read_users().get("users", []):
            stored = (u.get("email") or "").lower()
            if stored and stored == email_lower:
                return u
        return None

    def _find_user_by_id(self, user_id: str) -> dict | None:
        for u in self._read_users().get("users", []):
            if u.get("id") == user_id:
                return u
        return None

    def get_user(self, token: str | None = None, user_agent: str | None = None) -> dict | None:
        """Return public profile.

        When *token* is given, return the user who owns that session.
        Otherwise fall back to the first user (back-compat).
        """
        if token:
            user_id = self.validate_session(token, user_agent=user_agent)
            if user_id:
                record = self._find_user_by_id(user_id)
                if record:
                    return self._public_user(record)
        users = self._read_users().get("users", [])
        if users:
            return self._public_user(users[0])
        if self._password_file.exists():
            return {"username": "admin", "full_name": "", "email": "", "legacy": True}
        return None

    def list_users(self) -> list[dict]:
        """Return public profiles for all users (admin and pending)."""
        users = self._read_users().get("users", [])
        result = []
        for u in users:
            pub = self._public_user(u)
            if pub["pending"]:
                pub["invite_code"] = u.get("pending_invite", "")
            result.append(pub)
        return result

    # ------------------------------------------------------------------ #
    #  First-user setup (admin path)                                       #
    # ------------------------------------------------------------------ #

    @_serialized
    def setup_user(self, username: str, full_name: str, email: str, password: str) -> dict:
        users = self._read_users()
        if users.get("users"):
            raise ValueError("a user is already configured")
        if not username:
            raise ValueError("username and password are required")
        if not password or len(password) < 8:
            raise ValueError("password must be at least 8 characters")
        record = {
            "id": secrets.token_urlsafe(8),
            "username": username,
            "full_name": full_name,
            "email": email,
            "password_hash": hash_password(password),
            "created_at": int(time.time()),
            "is_admin": True,
            "capabilities": list(default_caps_for_admin()),
        }
        users["users"] = [record]
        users["current_user_id"] = record["id"]
        self._write_users(users)
        return self._public_user(record)

    # ------------------------------------------------------------------ #
    #  Invite lifecycle                                                    #
    # ------------------------------------------------------------------ #

    @_serialized
    def add_user_invite(self, username: str, invited_by_username: str) -> str:
        """Create a pending user and return a high-entropy invite code."""
        if not username:
            raise ValueError("username is required")
        data = self._read_users()
        for u in data.get("users", []):
            if u.get("username") == username:
                raise ValueError(f"username '{username}' is already taken")
        code = secrets.token_urlsafe(16)
        record = {
            "id": secrets.token_urlsafe(8),
            "username": username,
            "pending_invite": code,
            "invited_at": int(time.time()),
            "invited_by": invited_by_username,
            "is_admin": False,
        }
        data.setdefault("users", []).append(record)
        self._write_users(data)
        return code

    @_serialized
    def complete_invite(
        self,
        username: str,
        invite_code: str,
        full_name: str,
        email: str,
        password: str,
    ) -> dict:
        """Convert a pending invite into a full user record."""
        if not password or len(password) < 8:
            raise ValueError("password must be at least 8 characters")
        data = self._read_users()
        users = data.get("users", [])
        target_idx = None
        for i, u in enumerate(users):
            if u.get("username") == username and u.get("pending_invite") == invite_code:
                target_idx = i
                break
        if target_idx is None:
            raise ValueError("invalid invite code or username")
        record = users[target_idx]
        record.pop("pending_invite", None)
        record.pop("invited_at", None)
        record.pop("invited_by", None)
        record["full_name"] = full_name
        record["email"] = email
        record["password_hash"] = hash_password(password)
        record["created_at"] = int(time.time())
        record["capabilities"] = list(default_caps_for_new_user())
        users[target_idx] = record
        data["users"] = users
        self._write_users(data)
        return self._public_user(record)

    @_serialized
    def admin_reset_password(self, username: str, by_admin_username: str) -> str:
        """Re-issue an invite code, marking the user pending again."""
        caller = self.find_user(by_admin_username)
        if not caller or not caller.get("is_admin"):
            raise ValueError("caller is not an admin")
        if username == by_admin_username:
            raise ValueError("cannot reset your own password via admin reset")
        data = self._read_users()
        users = data.get("users", [])
        for i, u in enumerate(users):
            if u.get("username") == username:
                if "password_hash" not in u and "pending_invite" not in u:
                    raise ValueError("user record is malformed")
                code = secrets.token_urlsafe(16)
                u.pop("password_hash", None)
                u["pending_invite"] = code
                u["invited_at"] = int(time.time())
                u["invited_by"] = by_admin_username
                users[i] = u
                data["users"] = users
                self._write_users(data)
                # Revoke existing sessions
                self.revoke_user_sessions(u["id"])
                return code
        raise ValueError(f"user '{username}' not found")

    # ------------------------------------------------------------------ #
    #  Password ops                                                        #
    # ------------------------------------------------------------------ #

    def set_password(self, password: str) -> None:
        """Legacy code path — keeps existing tests + the simple-setup endpoint working."""
        atomic_write_text(
            self._password_file, hash_password(password), mode=0o600,
        )

    @_serialized
    def recover_password(self, new_password: str, username: str | None = None) -> str:
        """Offline recovery: force-set an account's password without the old one.

        For use by the ``recover-password`` CLI when the admin is locked out.
        Works across every store shape: sets the ``password_hash`` on the
        matching user record (found by ``username``, or the sole user in
        single-user mode), or writes the legacy ``.auth_password`` when there
        is no user record yet. All of that user's existing sessions are
        revoked so a leaked/forgotten-password session cannot survive the
        reset. Returns the username reset (or ``"(legacy)"``).
        """
        data = self._read_users()
        users = data.get("users", [])
        if users:
            if username:
                target_idx = next(
                    (i for i, u in enumerate(users) if u.get("username") == username),
                    None,
                )
                if target_idx is None:
                    known = ", ".join(u.get("username", "?") for u in users)
                    raise ValueError(
                        f"user '{username}' not found (known users: {known})"
                    )
            elif len(users) == 1:
                target_idx = 0
            else:
                names = ", ".join(u.get("username", "?") for u in users)
                raise ValueError(
                    f"multiple users exist; pass --username (one of: {names})"
                )
            user = users[target_idx]
            user["password_hash"] = hash_password(new_password)
            user.pop("pending_invite", None)  # a pending user becomes active
            users[target_idx] = user
            data["users"] = users
            self._write_users(data)
            if user.get("id"):
                self.revoke_user_sessions(user["id"])
            return user.get("username", "(unknown)")
        # No user records: legacy single-password store.
        self.set_password(new_password)
        return "(legacy)"

    # ------------------------------------------------------------------ #
    #  PIN ops (console-only credential — see is_console_origin)           #
    # ------------------------------------------------------------------ #

    def has_pin(self, username: str | None = None) -> bool:
        """True when the named user (or the sole user) has a PIN configured."""
        return self._pin_user(username) is not None

    def _pin_user(self, username: str | None) -> dict | None:
        """The user record a PIN attempt should be checked against, or None.

        Mirrors ``check_password``'s resolution so the two factors always agree
        on which account is being addressed, but only ever returns a record that
        actually carries a ``pin_hash``.
        """
        users = self._read_users().get("users", [])
        if username:
            users = [u for u in users if u.get("username") == username]
        elif len(users) != 1:
            # Multi-user install with no username supplied: refuse to guess.
            # Picking "the first user" here would let a PIN set on one account
            # unlock whichever record happened to be stored first.
            return None
        for u in users:
            if u.get("pin_hash"):
                return u
        return None

    @_serialized
    def set_pin(self, username: str, pin: str) -> None:
        """Set (or replace) *username*'s PIN.

        The caller is responsible for having already proven the user's identity
        with their existing credential — this method does not re-check it, in
        the same way ``recover_password`` does not.
        """
        validate_pin(pin)
        data = self._read_users()
        for i, u in enumerate(data.get("users", [])):
            if u.get("username") == username:
                data["users"][i]["pin_hash"] = hash_password(pin)
                data["users"][i]["pin_length"] = len(pin)
                self._write_users(data)
                return
        raise ValueError(f"user '{username}' not found")

    @_serialized
    def clear_pin(self, username: str) -> bool:
        """Remove *username*'s PIN. Returns True if one was actually removed."""
        data = self._read_users()
        for i, u in enumerate(data.get("users", [])):
            if u.get("username") == username:
                removed = data["users"][i].pop("pin_hash", None) is not None
                if removed:
                    data["users"][i].pop("pin_length", None)
                    self._write_users(data)
                return removed
        raise ValueError(f"user '{username}' not found")

    def check_pin(self, pin: str, username: str | None = None) -> tuple[bool, dict | None]:
        """Verify a PIN against the stored hash. Returns ``(ok, user_record)``.

        This performs NO origin check of its own. Callers MUST gate it behind
        :func:`is_console_origin` — the route layer owns that decision because
        only it can see the request. Keeping the two apart makes the origin rule
        testable on its own and keeps this method honest about what it proves,
        which is solely "this PIN matches this account".

        The stored hash is read under the account-store lock, but the argon2
        verify runs outside it so an account mutation (set_pin/clear_pin) is not
        blocked for the duration of verification. The read sees one consistent
        store state and the verify runs against that snapshot.
        """
        with self._users_lock:
            record = self._pin_user(username)
            if record is None:
                return (False, None)
            stored_hash = record.get("pin_hash", "")
            needs_learn = "pin_length" not in record or record.get("pin_length") is None
            record_snapshot = dict(record)
        if not verify_password(pin, stored_hash):
            return (False, None)
        if needs_learn:
            self._learn_pin_length(record_snapshot, pin)
            if record_snapshot.get("pin_length") is not None:
                with self._users_lock:
                    current = self._pin_user(username)
                    if current and current.get("id") == record_snapshot.get("id"):
                        record_snapshot = dict(current)
                    else:
                        # re-resolve by id in case username context shifted
                        for u in self._read_users().get("users", []):
                            if u.get("id") == record_snapshot.get("id"):
                                record_snapshot = dict(u)
                                break
        return (True, record_snapshot)

    @_serialized
    def _learn_pin_length(self, record: dict, pin: str) -> None:
        # Verify the PIN hash before saving a learned length: a length learned
        # from a wrong guess would let the keypad show the right number of dots
        # for an attempt that still failed. ``check_pin`` already verified this
        # on the happy path; the check stays here because this method is the
        # only writer of pin_length and should not trust its caller.
        if not verify_password(pin, record.get("pin_hash", "")):
            logger.warning(
                "refusing to learn PIN length for user %s: stored hash did not "
                "verify against the supplied PIN",
                record.get("username"),
            )
            return
        pin_len = len(pin)
        if not (PIN_MIN_LEN <= pin_len <= PIN_MAX_LEN):
            logger.warning(
                "refusing to learn PIN length %s for user %s: outside the "
                "%d..%d range",
                pin_len, record.get("username"), PIN_MIN_LEN, PIN_MAX_LEN,
            )
            return
        data = self._read_users()
        for i, u in enumerate(data.get("users", [])):
            if u.get("id") == record.get("id") or u.get("username") == record.get("username"):
                data["users"][i]["pin_length"] = pin_len
                self._write_users(data)
                record["pin_length"] = pin_len
                return
        logger.warning(
            "could not learn PIN length for user %s: record vanished during write",
            record.get("username"),
        )

    def pin_length(self, username: str | None = None) -> int | None:
        record = self._pin_user(username)
        if record is None:
            return None
        pl = record.get("pin_length")
        if pl is None:
            return None
        try:
            length = int(pl)
        except Exception:
            return None
        if not (PIN_MIN_LEN <= length <= PIN_MAX_LEN):
            # A stored value outside the range is not a usable length; treat it
            # as absent rather than leaking an out-of-bounds count to the UI.
            return None
        return length

    # ------------------------------------------------------------------ #
    #  Lock-screen unlock method (console-only; see effective_unlock_method) #
    # ------------------------------------------------------------------ #

    def lock_screen_user(self) -> dict | None:
        """The one account the console lock screen belongs to, or None.

        Exactly one record in the store, and it is a full account (has a
        password). Anything else -- no users, two users, a pending invite beside
        the owner -- is not single-user, and the lock screen must not guess
        whose device this is. Fails closed on an unreadable store.
        """
        try:
            users = self._read_users().get("users", [])
        except AuthStoreCorruptError:
            return None
        if len(users) != 1:
            return None
        record = users[0]
        if not isinstance(record, dict) or "password_hash" not in record:
            return None
        return record

    def unlock_method(self, username: str) -> str:
        """*username*'s effective unlock method."""
        return effective_unlock_method(self.find_user(username))

    @_serialized
    def set_unlock_method(self, username: str, method: str) -> None:
        """Store *username*'s unlock method.

        The caller must already have re-verified the account password; like
        ``set_pin`` this does not re-check it. Only implemented methods are
        accepted, and ``pin`` only once a PIN exists -- a stored ``pin`` with no
        PIN would silently mean ``password``, which is not what was asked for.
        """
        if method not in UNLOCK_METHODS:
            raise ValueError(f"unknown unlock method '{method}'")
        data = self._read_users()
        for i, u in enumerate(data.get("users", [])):
            if u.get("username") == username:
                if method == "pin" and not u.get("pin_hash"):
                    raise ValueError("set a PIN first")
                data["users"][i]["unlock_method"] = method
                self._write_users(data)
                return
        raise ValueError(f"user '{username}' not found")

    def check_password(self, password: str, username: str | None = None) -> tuple[bool, dict | None]:
        """Verify credentials.

        *username* may be a username or an email address — the lookup tries
        username first, then email (case-insensitive).  The error response
        is identical in both cases so callers cannot infer which field was
        unrecognised.

        Returns ``(ok, user_record)``. When a pending user's invite code is
        supplied as the password, returns the pending record so the route
        layer can set ``needs_onboarding=True``.

        Legacy bool return is no longer used but callers doing
        ``if auth_mgr.check_password(...)`` still work because
        ``(True, record)`` is truthy.
        """
        users = self._read_users().get("users", [])

        if users:
            candidates = users
            if username:
                # Try exact username match first, then fall back to email lookup.
                by_username = [u for u in users if u.get("username") == username]
                if by_username:
                    candidates = by_username
                else:
                    # Treat the supplied value as an email address (case-insensitive).
                    email_lower = username.lower()
                    by_email = [
                        u for u in users
                        if (u.get("email") or "").lower() == email_lower and email_lower
                    ]
                    candidates = by_email if by_email else []
            for u in candidates:
                # Full user — verify password (with transparent SHA-256→argon2 upgrade)
                if "password_hash" in u:
                    ok, new_hash = verify_and_maybe_rehash(password, u.get("password_hash", ""))
                    if ok:
                        if new_hash:
                            # Upgrade the stored hash in-place.
                            # Lock ensures the read-modify-write is atomic when
                            # concurrent logins race on the same legacy hash.
                            with _hash_upgrade_lock:
                                data = self._read_users()
                                for i, ru in enumerate(data.get("users", [])):
                                    if ru.get("id") == u.get("id"):
                                        data["users"][i]["password_hash"] = new_hash
                                        break
                                self._write_users(data)
                            u["password_hash"] = new_hash
                        return (True, u)
                # Pending user — accept invite code as "password"
                elif "pending_invite" in u:
                    if secrets.compare_digest(u["pending_invite"], password):
                        return (True, u)
            return (False, None)

        # Legacy file fallback
        if not self._password_file.exists():
            return (False, None)
        stored = self._password_file.read_text().strip()
        ok, new_hash = verify_and_maybe_rehash(password, stored)
        if ok:
            if new_hash:
                self._password_file.write_text(new_hash)
            return (True, None)
        return (False, None)

    @_serialized
    def change_password(self, username: str, current_password: str, new_password: str) -> bool:
        """Self-change, requires current password. Revokes all other sessions."""
        if not new_password or len(new_password) < 8:
            return False
        data = self._read_users()
        users = data.get("users", [])
        for i, u in enumerate(users):
            if u.get("username") == username:
                if not verify_password(current_password, u.get("password_hash", "")):
                    return False
                u["password_hash"] = hash_password(new_password)
                users[i] = u
                data["users"] = users
                self._write_users(data)
                self.revoke_user_sessions(u.get("id", ""))
                return True
        return False

    @_serialized
    def update_profile(
        self, username: str, full_name: str | None, email: str | None,
        country: str | None = None,
    ) -> dict:
        """Update own profile fields. ``country`` is an ISO 3166-1 alpha-2 code
        ("" clears it); the caller validates it."""
        data = self._read_users()
        users = data.get("users", [])
        for i, u in enumerate(users):
            if u.get("username") == username:
                if full_name is not None:
                    u["full_name"] = full_name
                if email is not None:
                    u["email"] = email
                if country is not None:
                    u["country"] = country
                users[i] = u
                data["users"] = users
                self._write_users(data)
                return self._public_user(u)
        raise ValueError(f"user '{username}' not found")

    def set_country(self, username: str, country: str) -> dict:
        """Set the person's country (ISO 3166-1 alpha-2)."""
        return self.update_profile(username, None, None, country=country)

    @_serialized
    def delete_user(self, username: str, by_admin_username: str) -> None:
        """Remove a user. Admin only, can't delete self, can't delete last admin."""
        caller = self.find_user(by_admin_username)
        if not caller or not caller.get("is_admin"):
            raise ValueError("caller is not an admin")
        if username == by_admin_username:
            raise ValueError("cannot delete yourself")
        data = self._read_users()
        users = data.get("users", [])
        target = None
        for u in users:
            if u.get("username") == username:
                target = u
                break
        if target is None:
            raise ValueError(f"user '{username}' not found")
        # Guard: don't remove the last admin
        if target.get("is_admin"):
            admins = [u for u in users if u.get("is_admin") and u.get("username") != username]
            if not admins:
                raise ValueError("cannot delete the last admin")
        # Revoke sessions then remove
        self.revoke_user_sessions(target["id"])
        data["users"] = [u for u in users if u.get("username") != username]
        self._write_users(data)

    # ------------------------------------------------------------------ #
    #  Sessions                                                            #
    # ------------------------------------------------------------------ #

    def create_session(
        self, user_id: str = "", long_lived: bool = False,
        user_agent: str | None = None, console: bool = False,
    ) -> str:
        """Mint a session. ``console`` marks one signed in at the device's own
        screen, so locking that screen can end exactly those sessions."""
        token = secrets.token_urlsafe(32)
        ttl = self.long_session_ttl if long_lived else self.session_ttl
        entry: dict = {
            "user_id": user_id,
            "expires_at": time.time() + ttl,
            "long_lived": long_lived,
        }
        if console:
            entry["console"] = True
            entry["last_seen"] = time.time()
        if user_agent:
            entry["user_agent_hash"] = hashlib.sha256(user_agent.encode()).hexdigest()
        self._sessions.set_capped(token, entry, self.max_sessions_per_user)
        return token

    def session_ttl_for(self, long_lived: bool = False) -> int:
        return self.long_session_ttl if long_lived else self.session_ttl

    def _get_session_entry(self, token: str) -> dict | None:
        entry = self._sessions.get(token)
        if entry is None:
            return None
        # Legacy: old entries were plain floats (expires_at)
        if isinstance(entry, (int, float)):
            return {"user_id": "", "expires_at": float(entry), "long_lived": False}
        return entry

    def validate_session(self, token: str, user_agent: str | None = None) -> str | None:
        """Return user_id if the session is valid, else None.

        When *user_agent* is provided and the session was created with a
        User-Agent hash, the hash is verified as a basic stolen-cookie check.
        Sessions created without a User-Agent hash (legacy) continue to
        validate regardless.
        """
        entry = self._get_session_entry(token)
        if entry is None:
            return None
        if time.time() >= entry["expires_at"]:
            try:
                del self._sessions[token]
            except (KeyError, Exception):
                pass
            return None
        if entry.get("console"):
            now = time.time()
            last = float(entry.get("last_seen", now))
            if now - last > CONSOLE_IDLE_S:
                self._sessions.pop(token, None)
                return None
            if now - last > 60:
                entry["last_seen"] = now
                self._sessions[token] = entry
        # Client-binding check: only when the session was created with a
        # user_agent_hash.  When the header is omitted the caller cannot prove
        # it is the same browser that created the session, so a stored hash
        # MUST reject -- a missing User-Agent with a stored hash is a mismatch,
        # not a free pass.
        stored_ua = entry.get("user_agent_hash")
        if stored_ua:
            if not user_agent:
                return None
            if not secrets.compare_digest(
                stored_ua, hashlib.sha256(user_agent.encode()).hexdigest()
            ):
                return None
        uid = entry.get("user_id", "") or ""
        if not uid and self._accounts_exist():
            # An empty-id session belongs to the legacy single-password mode.
            # Once accounts exist it names nobody, and must never be read as
            # the first (admin) user.
            return None
        return uid

    def _accounts_exist(self) -> bool:
        """True when any account exists; an unreadable store counts as yes."""
        try:
            return bool(self._read_users().get("users"))
        except Exception:
            return True

    def revoke_session(self, token: str) -> None:
        self._sessions.pop(token, None)

    def revoke_console_sessions(self) -> int:
        """End every session that was signed in at the device's own screen.

        Locking the console must not depend on the console's browser still
        holding (or being the only holder of) the cookie. Returns the count.
        """
        doomed = [
            token for token, entry in self._sessions.items()
            if isinstance(entry, dict) and entry.get("console")
        ]
        for token in doomed:
            self._sessions.pop(token, None)
        return len(doomed)

    def revoke_user_sessions(self, user_id: str) -> int:
        """Wipe all sessions for a user. Returns count revoked."""
        to_revoke = []
        for token, entry in self._sessions.items():
            if isinstance(entry, (int, float)):
                # Legacy entry with no user_id — skip unless user_id is empty string
                if user_id == "":
                    to_revoke.append(token)
            elif entry.get("user_id") == user_id:
                to_revoke.append(token)
        for token in to_revoke:
            self._sessions.pop(token, None)
        return len(to_revoke)

    def session_user(self, token: str, user_agent: str | None = None) -> dict | None:
        """Return public profile of the user owning this session."""
        user_id = self.validate_session(token, user_agent=user_agent)
        if user_id is None:
            return None
        if user_id:
            record = self._find_user_by_id(user_id)
            if record:
                return self._public_user(record)
        # Legacy single-password session (no user_id): only valid while no
        # account exists; with accounts it names nobody.
        if self._accounts_exist():
            return None
        return self.get_user()

    def session_user_for_request(self, request: Request) -> dict | None:
        """Return public profile of the user owning this session, reading user-agent from request."""
        user_agent = request.headers.get("user-agent", "")
        token = request.cookies.get("taos_session", "")
        if not token:
            return None
        return self.session_user(token, user_agent=user_agent)

    def validate_session_for_request(self, request: Request) -> str | None:
        """Return user_id if the session is valid, reading user-agent from request."""
        user_agent = request.headers.get("user-agent", "")
        token = request.cookies.get("taos_session", "")
        if not token:
            return None
        return self.validate_session(token, user_agent=user_agent)

    def cleanup_sessions(self) -> None:
        now = time.time()
        expired = []
        for token, entry in self._sessions.items():
            exp = entry["expires_at"] if isinstance(entry, dict) else float(entry)
            if now >= exp:
                expired.append(token)
        for t in expired:
            del self._sessions[t]

    # ------------------------------------------------------------------ #
    #  Local token (programmatic / script access)                         #
    # ------------------------------------------------------------------ #

    def local_token_path(self) -> Path:
        """Return the path to the persistent local auth token file."""
        return self.data_dir / ".auth_local_token"

    def get_local_token(self) -> str:
        """Return the local auth token, creating the file if it does not exist.

        The file is written with 0600 permissions so only the owner can read
        it. Possession of the file is treated as same-user-on-the-host trust.
        Never rotated automatically — delete the file to force regeneration.
        """
        path = self.local_token_path()
        if path.exists():
            return path.read_text().strip()
        token = secrets.token_urlsafe(32)
        atomic_write_text(path, token, mode=0o600)
        logger.info("local auth token written to %s", path)
        return token

    def validate_local_token(self, presented: str) -> bool:
        """Return True if *presented* matches the on-disk local token or any
        bound agent token.

        Always re-reads the file so rotating the file takes effect on the
        next request. Uses ``secrets.compare_digest`` to avoid timing leaks.
        Bound agent tokens are accepted too: each per-agent token is minted at
        deploy time and its hash is stored in the bindings file.
        """
        if not presented:
            return False
        path = self.local_token_path()
        if path.exists():
            stored = path.read_text().strip()
            if secrets.compare_digest(presented, stored):
                return True
        bindings_path = self._local_token_agent_path()
        if not bindings_path.exists():
            return False
        try:
            data = json.loads(bindings_path.read_text())
        except (json.JSONDecodeError, OSError):
            return False
        if not isinstance(data, dict):
            return False
        presented_hash = hashlib.sha256(presented.encode()).hexdigest()
        for stored_hash in data:
            if secrets.compare_digest(presented_hash, stored_hash):
                return True
        return False

    def mint_agent_local_token(self, agent_name: str, canonical_id: str | None = None) -> str:
        """Mint a distinct local token for *agent_name* and bind it.

        Returns the new token. The caller is responsible for delivering it to
        the agent (e.g. via ``TAOS_LOCAL_TOKEN`` env var at deploy time).

        A new deploy under *agent_name* revokes any token still bound to that
        name: the agent that held it has been archived or purged (deploy
        refuses a live name), and leaving it bound would fence it to the new
        agent instead.
        """
        token = secrets.token_urlsafe(32)
        self.bind_local_token_agent(
            token, agent_name, exclusive=True, canonical_id=canonical_id
        )
        return token

    def _local_token_agent_path(self) -> Path:
        return self.data_dir / ".auth_local_token_bindings.json"

    def _local_token_agent_lock_path(self) -> Path:
        return self._local_token_agent_path().with_name(
            self._local_token_agent_path().name + ".lock"
        )

    @staticmethod
    def _binding_name(binding: Any) -> str | None:
        if isinstance(binding, str):
            return binding
        if isinstance(binding, dict):
            name = binding.get("name")
            if isinstance(name, str):
                return name
        return None

    @staticmethod
    def _binding_canonical_id(binding: Any) -> str | None:
        if not isinstance(binding, dict):
            return None
        canonical_id = binding.get("canonical_id")
        if isinstance(canonical_id, str):
            return canonical_id
        return None

    def bind_local_token_agent(
        self,
        token: str,
        agent_name: str,
        exclusive: bool = False,
        canonical_id: str | None = None,
    ) -> None:
        """Record that *token* is bound to *agent_name* for skill-exec identity.

        The bindings file maps ``sha256(token)`` to a legacy name string or to
        ``{"name": agent_name, "canonical_id": canonical_id}`` so the raw token
        is never written to disk a second time. A process-shared file lock
        serialises the read-modify-write cycle so concurrent deploys cannot
        lose one another's binding. The bindings file must be readable and
        a valid JSON object; a corrupt or mis-shaped file raises rather than
        being silently replaced. With *exclusive*, any other token bound to
        *agent_name* is dropped in the same locked write.
        """
        token_hash = hashlib.sha256(token.encode()).hexdigest()
        value: Any = agent_name
        if canonical_id is not None:
            value = {"name": agent_name, "canonical_id": canonical_id}
        with self._edit_local_token_bindings() as data:
            if exclusive:
                for h in [
                    h
                    for h, binding in data.items()
                    if self._binding_name(binding) == agent_name
                ]:
                    del data[h]
            data[token_hash] = value

    def unbind_local_token_agent(self, agent_name: str) -> int:
        """Revoke every token bound to *agent_name*; return how many were bound."""
        with self._edit_local_token_bindings() as data:
            stale = [
                h
                for h, binding in data.items()
                if self._binding_name(binding) == agent_name
            ]
            for h in stale:
                del data[h]
        return len(stale)

    @contextlib.contextmanager
    def _edit_local_token_bindings(self):
        """Yield the bindings dict under the file lock, then write it back."""
        path = self._local_token_agent_path()
        lock_path = self._local_token_agent_lock_path()
        lock = FileLock(str(lock_path), timeout=10)
        with lock:
            if path.exists():
                try:
                    raw = path.read_text()
                except OSError as exc:
                    raise AuthStoreCorruptError(
                        f"cannot read bindings file {path}: {exc}"
                    ) from exc
                try:
                    data = json.loads(raw)
                except json.JSONDecodeError as exc:
                    raise AuthStoreCorruptError(
                        f"bindings file {path} is not valid JSON: {exc}"
                    ) from exc
                if not isinstance(data, dict):
                    raise AuthStoreCorruptError(
                        f"bindings file {path} is a "
                        f"{type(data).__name__}, expected an object"
                    )
            else:
                data = {}

            yield data
            atomic_write_text(path, json.dumps(data), mode=0o600)

    def get_local_token_binding(self, presented: str) -> tuple[str, str | None] | None:
        """Return ``(name, canonical_id)`` for *presented*, or ``None``."""
        if not presented:
            return None
        path = self._local_token_agent_path()
        if not path.exists():
            return None
        try:
            data = json.loads(path.read_text())
        except (json.JSONDecodeError, OSError):
            return None
        if not isinstance(data, dict):
            return None
        token_hash = hashlib.sha256(presented.encode()).hexdigest()
        binding = data.get(token_hash)
        name = self._binding_name(binding)
        if name is None:
            return None
        return (name, self._binding_canonical_id(binding))

    def get_local_token_agent(self, presented: str) -> str | None:
        """Return the agent name bound to this local token, or ``None``."""
        bound = self.get_local_token_binding(presented)
        return bound[0] if bound is not None else None

    def update_last_login(self, user_id: str) -> None:
        data = self._read_users()
        users = data.get("users", [])
        for i, u in enumerate(users):
            if u.get("id") == user_id:
                u["last_login_at"] = int(time.time())
                users[i] = u
                data["users"] = users
                self._write_users(data)
                return


# ---------------------------------------------------------------------------
# FastAPI dependency
# ---------------------------------------------------------------------------


def get_current_user(request: Request) -> dict[str, Any]:
    """FastAPI dependency — return the current session user or raise 401.

    Reads the ``taos_session`` cookie.  The auth middleware already blocks
    unauthenticated requests before they reach route handlers, but this
    dependency also handles the case where the middleware was bypassed (e.g.
    direct TestClient calls without a cookie) and returns the capability-rich
    user dict needed for capability checks.
    """
    auth_mgr = request.app.state.auth
    user = auth_mgr.session_user_for_request(request)
    if user is None:
        raise HTTPException(status_code=401, detail="Authentication required")
    return user
