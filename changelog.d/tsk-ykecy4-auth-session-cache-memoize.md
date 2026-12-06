### Fixed: Cache _PersistentSessions reads and memoize session on request.state

- Added file-stat-based caching to `_PersistentSessions._load()` keyed by
  `(st_mtime_ns, st_size, st_ino)`, with automatic reload when the
  `.auth_sessions` file changes externally.
- Cache is invalidated immediately on local writes (__setitem__, __delitem__,
  pop, set_capped), session revocation (revoke_session, revoke_user_sessions),
  and logout.
- Memoized the validated session on `request.state` in `AuthMiddleware.dispatch()`
  so that `verify_csrf()` reuses it without a second `_load()`/disk read.
- Added `_stat_file()`, `_cache_key`, and `_cached_data` attributes to
  `_PersistentSessions`. Updated `_load()`, `__setitem__`, `__delitem__`,
  `pop`, and `set_capped` to support caching and invalidation.
- Updated `verify_csrf()` in `tinyagentos/middleware/csrf.py` to check
  `conn.state.user_id` (set by `AuthMiddleware`) before calling
  `auth_mgr.validate_session()`, eliminating the second disk read on mutating
  requests.
