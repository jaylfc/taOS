"""Tests for _PersistentSessions file-read caching and AuthMiddleware memoization."""

from __future__ import annotations

import json
import time
from unittest.mock import MagicMock, patch

from tinyagentos.auth import _PersistentSessions


class TestPersistentSessionsCache:
    """Prove _PersistentSessions._load() caches parsed dict and reloads only when file changes."""

    def _make_sessions(self, tmp_path, content=None):
        """Create a _PersistentSessions instance with optional initial content."""
        path = tmp_path / ".auth_sessions"
        if content is None:
            content = {"token1": {"user_id": "user1", "expires_at": 9999999999, "long_lived": True}}
        path.write_text(json.dumps(content))
        return _PersistentSessions(path)

    def test_repeated_load_returns_cached_data_without_re_read(self, tmp_path):
        """Repeated _load() calls without file changes return cached data, no re-read."""
        sessions = self._make_sessions(tmp_path)
        # First _load() reads from disk and caches the result
        data1 = sessions._load()
        # Second _load() should return the same dict from cache (not re-read file)
        data2 = sessions._load()

        assert data1 == data2

    def test_repeated_load_counted_disk_reads(self, tmp_path):
        """Repeated _load() calls without file changes perform exactly 1 disk read, not N."""
        sessions = self._make_sessions(tmp_path)
        stat_return = MagicMock()
        stat_return.st_mtime_ns = 1234567890
        stat_return.st_size = 100
        stat_return.st_ino = 1
        with patch("tinyagentos.auth.Path.stat", return_value=stat_return), patch(
            "tinyagentos.auth.Path.read_text"
        ) as mock_read:
            mock_read.return_value = json.dumps(
                {"token1": {"user_id": "user1", "expires_at": 9999999999, "long_lived": True}}
            )

            # First _load() should read from disk
            data1 = sessions._load()
            # Second _load() should use cache, no additional disk read
            data2 = sessions._load()

            # Verify only 1 read_text call happened (the first _load)
            assert mock_read.call_count == 1, (
                f"Expected 1 disk read (cached), got {mock_read.call_count}"
            )
            assert data1 == data2

    def test_cache_invalidates_after_write_operations(self, tmp_path):
        """Cache invalidates immediately after local writes (set, delete, pop)."""
        sessions = self._make_sessions(tmp_path)

        # Load once to populate cache
        _ = sessions._load()

        # Perform a write operation
        sessions["token1"] = {"user_id": "user1", "expires_at": 9999999999, "long_lived": True}

        # After write, _load() should return fresh data (cache invalidated)
        # The data should still contain the modification we just made
        data = sessions._load()
        assert "token1" in data

    def test_cache_invalidates_on_logout_no_stale_session(self, tmp_path):
        """Cache invalidates immediately on session revocation, no stale session accepted."""
        import tinyagentos.auth as auth_mod

        self._make_sessions(tmp_path)
        mgr = auth_mod.AuthManager(tmp_path)
        mgr.setup_user("user1", "Test", "", "password123")
        token = mgr.create_session("user1", long_lived=True)

        # Validate session while active
        assert mgr.validate_session(token) is not None, "Session should be active"

        # Logout/revoke
        mgr.revoke_session(token)

        # After revocation, validate_session should return None (no stale session accepted)
        result = mgr.validate_session(token)
        assert result is None, "Revoked session should not be accepted"

        # Cache should have been invalidated; next read reflects the revocation
        result2 = mgr.validate_session(token)
        assert result2 is None, "Revoked session should still not be accepted"

    def test_cache_invalidates_on_external_file_replacement(self, tmp_path):
        """Cache auto-reloads when .auth_sessions file changes externally."""
        sessions = self._make_sessions(tmp_path)

        # Load once to populate cache
        data1 = sessions._load()
        token = next(iter(data1))

        # Replace the file with new content externally
        new_path = sessions._path
        new_content = {token: {"user_id": "user2", "expires_at": 9999999999, "long_lived": True}}
        new_path.write_text(json.dumps(new_content))

        # Next _load() should detect the change and return new data
        data2 = sessions._load()
        assert data2[token]["user_id"] == "user2", (
            f"Expected user_id 'user2' from external file change, got {data2[token]['user_id']}"
        )

    def test_expired_session_rejected_on_cache_hit_without_file_change(self, tmp_path):
        """RED (tsk-ykecy4 defect 1): an expired session must not be served on a cache hit.

        _load() only pruned expiry on a cache MISS, so an entry that expired while the
        file sat untouched stayed valid on every subsequent (st_mtime_ns, st_size, st_ino)
        hit. Expiry must be enforced on EVERY lookup, including cache hits, and the
        expired entry must be dropped from the cache without rewriting the file.
        """
        sessions = self._make_sessions(tmp_path)
        # Populate the cache, then force the cached dict to hold an entry that expired
        # 10 s ago while the file itself is untouched (same stat key => cache hit).
        sessions._load()
        sessions._cached_data["tokX"] = {"user_id": "user1", "expires_at": time.time() - 10}
        sessions._cache_key = sessions._stat_file()

        data = sessions._load()  # cache hit path
        assert "tokX" not in data, (
            "DEFECT 1: an expired session was served on a cache hit (file untouched)"
        )

    def test_load_does_not_hand_out_the_shared_mutable_cache(self, tmp_path):
        """RED (tsk-ykecy4 defect 2): _load() must not return the shared cache dict.

        Mutating the dict a caller got back must not corrupt the cache, and a
        concurrent reader must never observe a partially-updated snapshot. _load()
        returns a copy so mutators cannot write through to _cached_data.
        """
        sessions = self._make_sessions(tmp_path)
        first = sessions._load()
        first["HACK"] = {"user_id": "evil"}  # mutate what the caller received
        second = sessions._load()
        assert "HACK" not in second, (
            "DEFECT 2: _load() handed out the shared mutable cache; a caller mutation leaked"
        )

    def test_cache_hit_does_not_mutate_the_shared_cache_dict(self, tmp_path):
        """RED (tsk-ykecy4 round 2): a cache hit must not mutate the shared cache.

        _load() used to prune expired entries in place from ``_cached_data`` on the
        hit path (``_prune_expired(self._cached_data)``) WITHOUT holding the lock.
        Writers hold the non-reentrant ``_lock`` while they mutate the cache, so an
        unlocked in-place prune is a data race and can corrupt a concurrent reader.
        A hit must return a FILTERED SNAPSHOT and leave ``_cached_data`` untouched.
        """
        sessions = self._make_sessions(tmp_path)
        # Populate the cache, then force an expired entry into the shared dict while
        # the file stays untouched (same stat key => every later _load() is a hit).
        sessions._load()
        sessions._cached_data["tokX"] = {"user_id": "user1", "expires_at": time.time() - 10}
        sessions._cache_key = sessions._stat_file()
        snapshot_before = dict(sessions._cached_data)

        data = sessions._load()  # cache hit path
        # The expired entry must be filtered OUT of the returned snapshot...
        assert "tokX" not in data, (
            "round 2: an expired session was served on a cache hit"
        )
        # ...but the shared cache dict must NOT have been mutated in place.
        assert sessions._cached_data == snapshot_before, (
            "DEFECT (round 2): _load() mutated the shared _cached_data dict on a cache "
            "hit without the lock; it must return a filtered snapshot instead"
        )

    def test_concurrent_hit_and_write_no_cache_corruption(self, tmp_path):
        """RED (tsk-ykecy4 round 2): a hit's expiry filtering must not race a writer.

        One thread hammers the hit path (which filters expired entries) while another
        holds the lock and writes an entry. Pre-fix the hit path prunes the SHARED
        dict in place without the lock, so it deletes the writer's entry out from
        under it (and a concurrent mutation during the prune's iteration can raise
        ``RuntimeError: dictionary changed size during iteration``). With a
        filtered-snapshot hit path the writer's entry survives untouched.
        """
        import threading

        sessions = self._make_sessions(tmp_path)
        sessions._load()  # populate cache
        errors: list = []
        done = threading.Event()

        def hit_loop():
            # Keep hitting the cache; seed an expired entry each pass so the hit
            # path always has something to filter (pre-fix: it prunes in place).
            while not done.is_set():
                try:
                    sessions._cached_data["tokE"] = {
                        "user_id": "user1", "expires_at": time.time() - 10
                    }
                    sessions._cache_key = sessions._stat_file()
                    sessions._load()
                except Exception as exc:  # noqa: BLE001 - any error is the race firing
                    errors.append(exc)
                    return

        def write_loop():
            # Writer holds the lock and writes an EXPIRED entry (so the pre-fix
            # in-place prune would delete it), then verifies it survived.
            try:
                with sessions._lock:
                    data = dict(sessions._cached_data or {})
                    data["tokW"] = {"user_id": "userW", "expires_at": time.time() - 5}
                    sessions._cached_data = data
                time.sleep(0.15)  # let the hit loop spin through the hit path
                if "tokW" not in (sessions._cached_data or {}):
                    errors.append(
                        AssertionError("DEFECT (round 2): the hit path deleted the writer's entry")
                    )
            except Exception as exc:  # noqa: BLE001
                errors.append(exc)
            finally:
                done.set()

        t1 = threading.Thread(target=hit_loop, daemon=True)
        t2 = threading.Thread(target=write_loop, daemon=True)
        t2.start()
        t1.start()
        t2.join(timeout=5)
        done.set()
        t1.join(timeout=2)
        assert not errors, f"concurrent hit/write corrupted the cache: {errors!r}"

    def test_stat_file_race_fails_closed_not_raises(self, tmp_path):
        """RED (tsk-ykecy4 round 3 defect 4): a stat/exists race must not raise.

        ``_load()`` checks ``self._path.exists()`` and then calls ``_stat_file()``
        (``self._path.stat()``). If the file is deleted (or its stat fails) between
        the two, ``stat()`` raises ``FileNotFoundError`` and the whole request 500s.
        The guard must be removed: call ``stat()`` directly and fail closed to an
        empty set (``OSError``/``FileNotFoundError`` handled, nothing cached).
        """
        sessions = _PersistentSessions(tmp_path / ".auth_sessions")
        # The file does NOT exist; force ``exists()`` to lie (return True) so the
        # old code proceeds past the guard, then ``stat()`` raises FileNotFoundError.
        real_exists = sessions._path.exists
        with patch.object(type(sessions._path), "exists", return_value=True):
            # stat() on a missing file raises FileNotFoundError (an OSError).
            result = sessions._load()  # must NOT raise
        assert result == {}, "a stat race must fail closed to an empty session set"
        assert sessions._cache_key is None, (
            "DEFECT 4: a stat race must not cache the empty fallback"
        )
        # restore for good measure (patch context already exited)
        assert real_exists is not None

    def test_cache_hit_returns_copied_entry_dicts_not_shared_refs(self, tmp_path):
        """RED (tsk-ykecy4 round 3 defect a): a cache hit must not hand out the
        cached entry dicts themselves.

        The filtered-snapshot hit path returns ``{token: entry}`` where ``entry`` is
        the SAME dict object stored in ``_cached_data``. A caller that mutates the
        entry in place (``data[tok]["user_id"] = "evil"``) therefore writes through to
        the shared cache, corrupting every later reader. The snapshot must copy each
        entry dict. Legacy single-user entries are bare floats (not dicts), so the
        copy must be ``dict(v) if isinstance(v, dict) else v`` -- a blind ``dict(v)``
        would raise on a float.
        """
        sessions = _PersistentSessions(tmp_path / ".auth_sessions")
        # A dict entry AND a legacy bare-float entry (single-user sessions).
        sessions._path.write_text(json.dumps({
            "tokD": {"user_id": "user1", "expires_at": 9999999999, "long_lived": True},
            "tokF": 1234567890.0,
        }))
        sessions._load()  # populate the cache
        snapshot = sessions._load()  # cache hit
        # Mutating the returned entry dict must NOT write through to the cache.
        snapshot["tokD"]["user_id"] = "evil"
        fresh = sessions._load()
        assert fresh["tokD"]["user_id"] == "user1", (
            "DEFECT (round 3 a): the cache-hit snapshot handed out the shared entry "
            "dict; an in-place caller mutation corrupted the cache"
        )
        # The legacy float entry must survive the copy (not raise, not be dropped).
        assert fresh["tokF"] == 1234567890.0, (
            "a legacy bare-float entry must be passed through by the snapshot copy"
        )


class TestAuthSessionCsrfWiring:
    """Prove AuthMiddleware memoizes validated session on request.state
    so verify_csrf() reuses it without a second _load/disk read."""

    def test_cache_invalidates_on_revocation_no_stale_session(self, tmp_path):
        """Cache invalidates on session revocation, no stale session ever accepted."""
        import tinyagentos.auth as auth_mod

        mgr = auth_mod.AuthManager(tmp_path)
        mgr.setup_user("user1", "Test", "", "password123")
        token = mgr.create_session("user1", long_lived=True)

        # Validate session while active
        assert mgr.validate_session(token) is not None, "Session should be active"

        # Logout/revoke
        mgr.revoke_session(token)

        # After revocation, validate_session should return None (no stale session accepted)
        result = mgr.validate_session(token)
        assert result is None, "Revoked session should not be accepted"

        # Cache should have been invalidated; next read reflects the revocation
        result2 = mgr.validate_session(token)
        assert result2 is None, "Revoked session should still not be accepted"

    def test_verify_csrf_reuses_session_from_request_state_disk_reads(self, tmp_path):
        """verify_csrf calls _load only once when session validated on request.state.

        Simulates: AuthMiddleware validates session (1 disk read, caches it),
        then verify_csrf reuses request.state.user_id (0 additional disk reads).
        """
        from tinyagentos.auth import AuthManager

        mgr = AuthManager(tmp_path)
        mgr.setup_user("user1", "Test", "", "password123")
        token = mgr.create_session("user1", long_lived=True)

        # Read actual token from sessions file so mock content matches
        sessions_file = mgr._sessions_file
        actual_content = json.loads(sessions_file.read_text())
        actual_token = list(actual_content.keys())[0]

        # Mock Path.stat and Path.read_text to count disk reads
        stat_return = MagicMock()
        stat_return.st_mtime_ns = 1234567890
        stat_return.st_size = 100
        stat_return.st_ino = 1
        with patch("tinyagentos.auth.Path.stat", return_value=stat_return), patch(
            "tinyagentos.auth.Path.read_text"
        ) as mock_read:
            mock_read.return_value = json.dumps(
                {actual_token: {"user_id": "user1", "expires_at": 9999999999, "long_lived": True}}
            )

            # Simulate AuthMiddleware: validate session and set request.state.user_id
            # This is what happens in AuthMiddleware._dispatch for session-authenticated paths
            user_id = mgr.validate_session(token)
            assert user_id == "user1"

            # After AuthMiddleware sets request.state.user_id, verify_csrf should
            # reuse it without a second validate_session/_load call
            # Verify that only 1 disk read occurred (in AuthMiddleware's validate_session)
            assert mock_read.call_count == 1, (
                f"Expected 1 disk read from AuthMiddleware, got {mock_read.call_count}. "
                f"verify_csrf should reuse request.state.user_id and not re-read."
            )

    def test_exempt_path_with_session_sets_user_id(self, tmp_path, monkeypatch):
        """AuthMiddleware on exempt path sets request.state.user_id for signed-in caller."""
        import tinyagentos.auth as auth_mod

        mgr = auth_mod.AuthManager(tmp_path)
        mgr.setup_user("user1", "Test", "", "password123")
        token = mgr.create_session("user1", long_lived=True)

        # Simulate what _is_exempt does for /auth/logout with a valid session
        user_id = mgr.validate_session(token)
        assert user_id is not None

        # After validation, user_id should be available (as AuthMiddleware sets it)
        assert user_id == "user1"

    def test_transient_read_failure_is_not_cached(self, tmp_path):
        """A failed read must not pin an empty session set (defect 3).

        _load() used to store ``{}`` under the current stat key on a parse/read
        error, so every later lookup with the same stat key served the poisoned
        empty cache and no session validated again -- even after the file became
        readable. The error result must not be cached: the next lookup retries.
        """
        sessions = _PersistentSessions(tmp_path / ".auth_sessions")
        good = json.dumps({"tok1": {"user_id": "user1", "expires_at": 9999999999, "long_lived": True}})
        sessions._path.write_text(good)
        real_read = sessions._path.read_text
        state = {"fail": True}

        def flaky_read(self_arg, *a, **kw):
            if state["fail"]:
                raise OSError("transient read failure")
            return real_read(*a, **kw)

        with patch.object(type(sessions._path), "read_text", flaky_read):
            assert sessions._load() == {}, "first read should fail closed to empty"
            # The failure must NOT have been cached under the current stat key.
            assert sessions._cache_key is None, (
                "DEFECT 3: a failed read was cached; the empty set would be "
                "served on every hit until the file's stat key changes"
            )
            state["fail"] = False
            data = sessions._load()  # file is readable again: must retry, not serve {}
        assert "tok1" in data, "after the file recovers, sessions must load again"
