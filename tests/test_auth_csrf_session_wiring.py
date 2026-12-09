"""AuthMiddleware <-> verify_csrf session memoization wiring (tsk-ykecy4 round 3).

Split out of tests/test_auth_session_cache.py so that file stays under the
500-line file-size cap: these tests drive a REAL AuthMiddleware dispatch and
verify_csrf (defects 1/2/b of the round-3 security review), which is a distinct
concern from the _PersistentSessions cache unit tests.
"""

from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from starlette.testclient import TestClient

from tinyagentos.auth import AuthManager
from tinyagentos.auth_middleware import AuthMiddleware
from tinyagentos.middleware.csrf import verify_csrf


class TestAuthSessionCsrfWiring:
    """Prove AuthMiddleware memoizes validated session on request.state
    so verify_csrf() reuses it without a second _load/disk read."""

    def test_verify_csrf_reuses_session_from_request_state_disk_reads(self, tmp_path):
        """REAL (tsk-ykecy4 round 3 defect 2): AuthMiddleware -> verify_csrf, 1 disk read.

        The old test never called verify_csrf: it mocked read_text, called
        validate_session once and asserted the mock saw 1 read -- trivially true and
        vacuous. This drives a REAL mutating request through AuthMiddleware with a
        valid session cookie and counts the sessions-file reads: AuthMiddleware
        validates (1 read) and stamps ``session_validated``; verify_csrf must reuse
        that memo and add NO second read.
        """

        (tmp_path / ".setup_complete").touch()
        mgr = AuthManager(tmp_path)
        mgr.setup_user("user1", "Test", "", "password123")
        token = mgr.create_session("user1", long_lived=True)

        app = FastAPI()
        app.state.auth = mgr
        captured = {}

        @app.post("/mutate")
        async def mutate(request: Request):
            # The middleware must have stamped the cookie-only memo BEFORE
            # verify_csrf runs (FastAPI injects the dependency at call time).
            captured["session_validated"] = getattr(request.state, "session_validated", None)
            verify_csrf(request)
            return JSONResponse({"ok": True})

        app.add_middleware(AuthMiddleware)
        client = TestClient(app)

        reads = {"n": 0}
        real_read = Path.read_text

        def counting_read(self, *a, **kw):
            if self.name == ".auth_sessions":
                reads["n"] += 1
            return real_read(self, *a, **kw)

        with patch.object(Path, "read_text", counting_read):
            # A mutating request with a valid session cookie. It 403s on the
            # double-submit CSRF check (no csrf cookie sent), but that is AFTER
            # the session was validated -- the read count is the assertion.
            client.post("/mutate", cookies={"taos_session": token})

        assert reads["n"] == 1, (
            f"DEFECT 2: expected exactly 1 sessions-file read (AuthMiddleware "
            f"validates, verify_csrf reuses the memo); got {reads['n']}"
        )
        assert captured["session_validated"] is True, (
            "DEFECT 2: AuthMiddleware did not stamp the cookie-only session_validated "
            "memo, so verify_csrf could not reuse it"
        )

    def test_verify_csrf_bearer_auth_with_stale_cookie_not_treated_as_session(self, tmp_path):
        """NEGATIVE (tsk-ykecy4 round 3 defect 2): a local-token identity is not a
        validated cookie session.

        Local/agent-token auth stamps ``request.state.user_id`` (via
        ``local_token``/``agent_token``) WITHOUT the ``Authorization: Bearer``
        header, so verify_csrf's bearer early-return does NOT fire and the request
        reaches the cookie block with user_id already set. The old check reused the
        generic ``user_id`` and skipped cookie validation, conflating the two: the
        stale cookie was never validated nor marked for clearing. The cookie-only
        ``session_validated`` memo must NOT be confused with that user_id: verify_csrf
        validates the stale cookie independently and marks it for clearing.
        """

        mgr = AuthManager(tmp_path)
        mgr.setup_user("user1", "Test", "", "password123")

        class _AppState:
            auth = mgr  # real manager: the stale token below is not in it

        class _App:
            state = _AppState

        # A real Request (not a bare HTTPConnection) so verify_csrf sees the HTTP
        # method and reaches the cookie block, exactly as FastAPI injects it.
        req = Request({
            "type": "http",
            "method": "POST",
            "path": "/mutate",
            "headers": [(b"cookie", b"taos_session=stale-token")],
            "app": _App(),
            # local-token auth stamped this; NO session_validated memo, NO Bearer header
            "state": {"user_id": "user1", "via": "local_token"},
        })
        verify_csrf(req)
        assert getattr(req.state, "clear_stale_session", False) is True, (
            "DEFECT 2: a local-token request's stale taos_session cookie was not "
            "validated/cleared -- user_id was conflated with cookie-session validation"
        )

    def test_exempt_path_with_session_sets_user_id(self, tmp_path, monkeypatch):
        """REAL (tsk-ykecy4 round 3 defect b): exempt path + session sets identity.

        The old test never dispatched the middleware: it called validate_session
        and asserted the return value, which proves nothing about AuthMiddleware.
        This drives a REAL exempt GET with a valid session cookie through
        AuthMiddleware and asserts the middleware stamped user_id + is_admin +
        the session_validated memo on request.state.
        """

        (tmp_path / ".setup_complete").touch()
        mgr = AuthManager(tmp_path)
        mgr.setup_user("user1", "Test", "", "password123")
        token = mgr.create_session("user1", long_lived=True)

        app = FastAPI()
        app.state.auth = mgr
        captured = {}

        @app.get("/api/cluster/workers")
        async def workers(request: Request):
            # Echo what AuthMiddleware stamped on request.state for this exempt GET.
            captured["user_id"] = getattr(request.state, "user_id", None)
            captured["via"] = getattr(request.state, "via", None)
            captured["session_validated"] = getattr(request.state, "session_validated", None)
            return JSONResponse({"ok": True})

        app.add_middleware(AuthMiddleware)
        client = TestClient(app)
        resp = client.get("/api/cluster/workers", cookies={"taos_session": token})
        assert resp.status_code == 200
        assert captured["user_id"] == "user1", (
            "DEFECT (round 3 b): exempt path with a session did not stamp user_id"
        )
        assert captured["via"] == "session"
        assert captured["session_validated"] is True, (
            "DEFECT (round 3 b): exempt path with a session did not stamp the "
            "cookie-only session_validated memo"
        )
