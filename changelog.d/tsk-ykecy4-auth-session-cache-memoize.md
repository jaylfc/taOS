### Fixed: Cache _PersistentSessions reads and memoize session on request.state

- Added file-stat-based caching to `_PersistentSessions._load()` keyed by `(st_mtime_ns, st_size, st_ino)`, with automatic reload when the `.auth_sessions` file changes externally.
- Cache is invalidated immediately on local writes (__setitem__, __delitem__, pop, set_capped), session revocation (revoke_session, revoke_user_sessions), and logout.
- Memoized the validated session on `request.state` in `AuthMiddleware.dispatch()` so that `verify_csrf()` reuses it without a second `_load()`/disk read.
- Added `_stat_file()`, `_cache_key`, and `_cached_data` attributes to `_PersistentSessions`. Updated `_load()`, `__setitem__`, `__delitem__`, `pop`, and `set_capped` to support caching and invalidation.
- Updated `verify_csrf()` in `tinyagentos/middleware/csrf.py` to check `conn.state.user_id` (set by `AuthMiddleware`) before calling `auth_mgr.validate_session()`, eliminating the second disk read on mutating requests.

### Fixed: session-cache security round (tsk-ykecy4, PR 4692)

- `_load()` now enforces session expiry on EVERY lookup, including cache hits, not only on a cache miss: an entry that expired while the file sat untouched (same stat key) used to stay valid on every subsequent hit (session-expiry bypass).
- `_load()` returns a copy instead of the shared mutable cache dict, so a caller mutation cannot write through to `_cached_data` and concurrent readers never observe a partially-updated snapshot.
- Read/parse failures no longer cache the empty fallback: a transient `OSError`/`JSONDecodeError` used to pin an empty session set under the current stat key, so no session validated again until the file changed; the next lookup now retries.
- Tests: three new red-first tests in `tests/test_auth_session_cache.py` (expiry enforced on a cache hit, copy semantics, transient failure not cached).

### Fixed: session-cache round 2 (tsk-ykecy4, PR 4692)

- `_load()` no longer mutates the shared `_cached_data` dict on a cache hit. The hit path used to prune expired entries in place (`_prune_expired(self._cached_data)`) without holding the lock, racing writers and concurrent readers (the lock is non-reentrant and held by mutators); a hit now returns a filtered snapshot built from a fresh comprehension, leaving `_cached_data` untouched.
- Expiry is still enforced on every lookup: expired entries are filtered out of the returned snapshot and remain in the cache until the next reload or a write invalidates it, so the round-1 expiry-bypass fix is preserved.
- Added `_is_expired(entry, now)` static helper and reused it in both the hit-path filter and `_prune_expired`, removing the duplicated expiry predicate.
- Tests: two new red-first tests in `tests/test_auth_session_cache.py` (a cache hit does not mutate the shared dict; a concurrent hit/write does not delete the writer's entry).

### Fixed: session-cache round 3 (tsk-ykecy4, PR 4692)

- `verify_csrf()` no longer reuses the generic `conn.state.user_id` as proof of a validated cookie session: bearer/local-token auth also sets `user_id`, which conflated bearer identity with cookie-session validation. `AuthMiddleware` now stamps a cookie-only `session_validated` memo exactly when it validates a `taos_session` cookie, and `verify_csrf()` reuses only that memo; a stale cookie on a bearer-authenticated request is validated independently and marked for clearing.
- `_load()` no longer has a stat/exists TOCTOU: the `exists()` guard was removed and `_stat_file()`/`_load()` handle `FileNotFoundError`/`OSError` by failing closed to an empty session set without caching the failure, so a file removed between the check and the `stat()` can no longer raise.
- The `_load()` cache-hit snapshot now copies each entry dict (`dict(v)` for dict entries, passed through for legacy bare-float entries), so a caller mutating a returned entry can no longer write through to the cached session.
- `_PersistentSessions` moved out of `tinyagentos/auth.py` into a new `tinyagentos/auth_sessions.py` (re-exported from `auth.py`), clearing the file-size ratchet for `auth.py` without a waiver.
- Tests: replaced two vacuous tests with real `AuthMiddleware` dispatch tests (a mutating request reuses the memo with exactly 1 sessions-file read; an exempt-path GET stamps `user_id` + `session_validated`), added a negative test that a local-token identity is not treated as a validated cookie session, fixed the write-invalidation test to assert updated values across set/delete/pop/set_capped, dropped a duplicate revocation test, and split the CSRF wiring tests into `tests/test_auth_csrf_session_wiring.py`.
