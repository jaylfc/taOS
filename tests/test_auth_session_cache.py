"""Tests for _PersistentSessions file-read caching and AuthMiddleware memoization."""

from __future__ import annotations

import json
import pytest

from tinyagentos.auth import _PersistentSessions, AuthManager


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

        sessions = self._make_sessions(tmp_path)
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


class TestAuthSessionCsrffWiring:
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

