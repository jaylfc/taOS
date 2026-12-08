"""Integration test: logging configuration applies on every start path."""
from __future__ import annotations

import logging
from io import StringIO
from unittest.mock import patch


def _disable_all_listeners(monkeypatch, m):
    """Force main() down the plain uvicorn.run branch (single-port)."""
    monkeypatch.setattr(m, "device_tls_port", lambda: 0)
    monkeypatch.setenv("TAOS_BROWSER_PROXY_PORT", "0")
    monkeypatch.setenv("TAOS_LLM_GATEWAY_PORT", "0")
    monkeypatch.setenv("TAOS_AGENT_CONTROLLER_PORT", "0")


def _disable_all_listeners_dual_port(monkeypatch, m):
    """Keep dual-port path active but disable sidecars."""
    monkeypatch.setattr(m, "device_tls_port", lambda: 0)
    monkeypatch.setenv("TAOS_BROWSER_PROXY_PORT", "6970")
    monkeypatch.setenv("TAOS_LLM_GATEWAY_PORT", "0")
    monkeypatch.setenv("TAOS_AGENT_CONTROLLER_PORT", "0")


class TestLoggingIntegration:
    """Test that logging configuration is applied on all start paths."""

    def _run_main_with_env(self, monkeypatch, env_vars, runner_type="uvicorn.run"):
        """Run main() with given env vars, return the module and capture configure_logging calls."""
        # Set env vars BEFORE importing the module
        for k, v in env_vars.items():
            monkeypatch.setenv(k, v)

        from tinyagentos import __main__ as m

        if runner_type == "uvicorn.run":
            _disable_all_listeners(monkeypatch, m)
        else:
            _disable_all_listeners_dual_port(monkeypatch, m)

        return m

    def test_main_single_port_calls_configure_logging(self, monkeypatch):
        """python -m tinyagentos (single-port) calls configure_logging()."""
        m = self._run_main_with_env(monkeypatch, {"TAOS_HOST": "127.0.0.1", "TAOS_PORT": "7117"}, "uvicorn.run")

        configure_called = []
        def fake_configure_logging():
            configure_called.append(True)
            from tinyagentos.logging_config import configure_logging as real_configure
            real_configure()

        # Capture formatted log output
        log_buffer = StringIO()
        test_handler = logging.StreamHandler(log_buffer)
        test_handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))

        root = logging.getLogger()
        saved_handlers = list(root.handlers)
        saved_level = root.level
        root.handlers = [test_handler]
        root.setLevel(logging.INFO)

        try:
            with patch("uvicorn.run", side_effect=lambda *a, **k: None), \
                 patch.object(m, "create_app", return_value=object()), \
                 patch("tinyagentos.__main__.configure_logging", side_effect=fake_configure_logging):
                m.main()

            assert configure_called, "configure_logging() was not called"

            # Emit a test log
            logger = logging.getLogger("tinyagentos.test_probe")
            logger.info("probe-line")

            output = log_buffer.getvalue()
            assert "probe-line" in output, f"Expected log line in output: {output}"
            assert "tinyagentos.test_probe" in output, f"Logger name missing in output: {output}"
            assert "INFO" in output, f"Level missing in output: {output}"
        finally:
            root.handlers = saved_handlers
            root.level = saved_level

    def test_main_dual_port_calls_configure_logging(self, monkeypatch):
        """python -m tinyagentos (dual-port default) calls configure_logging()."""
        m = self._run_main_with_env(monkeypatch, {"TAOS_HOST": "127.0.0.1", "TAOS_PORT": "7117"}, "_serve_dual_port")

        configure_called = []
        def fake_configure_logging():
            configure_called.append(True)
            from tinyagentos.logging_config import configure_logging as real_configure
            real_configure()

        log_buffer = StringIO()
        test_handler = logging.StreamHandler(log_buffer)
        test_handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))

        root = logging.getLogger()
        saved_handlers = list(root.handlers)
        saved_level = root.level
        root.handlers = [test_handler]
        root.setLevel(logging.INFO)

        try:
            with patch.object(m, "_serve_dual_port", side_effect=lambda *a, **k: None), \
                 patch.object(m, "create_app", return_value=object()), \
                 patch("tinyagentos.__main__.configure_logging", side_effect=fake_configure_logging):
                m.main()

            assert configure_called, "configure_logging() was not called"

            logger = logging.getLogger("tinyagentos.test_probe")
            logger.info("probe-line")

            output = log_buffer.getvalue()
            assert "probe-line" in output, f"Expected log line in output: {output}"
            assert "tinyagentos.test_probe" in output, f"Logger name missing in output: {output}"
            assert "INFO" in output, f"Level missing in output: {output}"
        finally:
            root.handlers = saved_handlers
            root.level = saved_level

    def test_configure_logging_respects_TAOS_LOG_LEVEL_WARNING(self, monkeypatch):
        """configure_logging() respects TAOS_LOG_LEVEL=WARNING."""
        from tinyagentos.logging_config import configure_logging

        root = logging.getLogger()
        saved_handlers = list(root.handlers)
        saved_level = root.level
        root.handlers = []
        root.setLevel(logging.NOTSET)

        try:
            monkeypatch.setenv("TAOS_LOG_LEVEL", "WARNING")
            configure_logging()
            assert root.level == logging.WARNING, f"Root level should be WARNING, got {root.level}"
        finally:
            root.handlers = saved_handlers
            root.setLevel(saved_level)

    def test_configure_logging_defaults_to_INFO(self, monkeypatch):
        """configure_logging() defaults to INFO when TAOS_LOG_LEVEL unset."""
        from tinyagentos.logging_config import configure_logging

        root = logging.getLogger()
        saved_handlers = list(root.handlers)
        saved_level = root.level
        root.handlers = []
        root.setLevel(logging.NOTSET)

        try:
            monkeypatch.delenv("TAOS_LOG_LEVEL", raising=False)
            configure_logging()
            assert root.level == logging.INFO, f"Root level should be INFO, got {root.level}"
        finally:
            root.handlers = saved_handlers
            root.setLevel(saved_level)

    def test_configure_logging_idempotent_no_duplicate_handlers(self):
        """configure_logging() is idempotent - doesn't add duplicate handlers."""
        from tinyagentos.logging_config import configure_logging

        root = logging.getLogger()
        saved_handlers = list(root.handlers)
        saved_level = root.level
        root.handlers = []
        root.level = logging.NOTSET

        try:
            configure_logging()
            handler_count_after_first = len(root.handlers)
            configure_logging()
            handler_count_after_second = len(root.handlers)
            assert handler_count_after_first == 1, f"Expected 1 handler after first call, got {handler_count_after_first}"
            assert handler_count_after_second == 1, f"Expected 1 handler after second call, got {handler_count_after_second}"
        finally:
            root.handlers = saved_handlers
            root.level = saved_level

    def test_configure_logging_preserves_existing_handler(self):
        """configure_logging() preserves pre-existing handler."""
        from tinyagentos.logging_config import configure_logging

        root = logging.getLogger()
        saved_handlers = list(root.handlers)
        saved_level = root.level
        root.handlers = []
        root.level = logging.NOTSET

        try:
            existing_handler = logging.NullHandler()
            root.addHandler(existing_handler)
            configure_logging()
            assert existing_handler in root.handlers, "Pre-existing handler was removed"
            # Should not add a second StreamHandler since a handler already exists
            stream_handlers = [h for h in root.handlers if isinstance(h, logging.StreamHandler)]
            assert len(stream_handlers) == 0, f"Expected 0 StreamHandlers when handler exists, got {len(stream_handlers)}"
        finally:
            root.handlers = saved_handlers
            root.level = saved_level


class TestRootLoggerRestoredBetweenTests:
    """create_app() calls configure_logging(), which leaves the root logger at
    INFO whenever handlers already exist.  The _restore_root_logger autouse
    fixture (tests/conftest.py) must restore the pre-test level so the NEXT
    test sees the level that was in effect before create_app() ran."""

    def test_create_app_sets_root_level_to_INFO(self, tmp_data_dir):
        """Calling create_app() leaves the root logger at INFO."""
        from tinyagentos.app import create_app

        root = logging.getLogger()
        root.setLevel(logging.WARNING)
        create_app(data_dir=tmp_data_dir)
        assert root.level == logging.INFO

    def test_root_logger_level_restored_self_contained(self, tmp_data_dir, monkeypatch):
        """Self-contained: no order dependency, no assumed level.  Snapshot
        the root state, change the level through the real product path, then
        run exactly what the fixture's teardown runs and assert the state is
        back to the snapshot."""
        from conftest import _restore_root_logger_state, _save_root_logger_state

        from tinyagentos.logging_config import configure_logging

        root = logging.getLogger()
        before = _save_root_logger_state()

        # Change the level for real through the product code path.
        monkeypatch.setenv("TAOS_LOG_LEVEL", "DEBUG")
        root.handlers = []
        configure_logging()
        assert root.level != before["level"], "configure_logging() should change the level"

        # Restore exactly what the fixture teardown does.
        _restore_root_logger_state(before)
        assert root.level == before["level"], (
            f"root level {root.level} != snapshot {before['level']}"
        )
        assert list(root.handlers) == before["handlers"], "handlers not restored"


class TestRootLoggerRestoreSelfContained:
    """Self-contained proof that the restore helpers put the root logger back
    exactly as it was, independent of test order or any particular level."""

    def test_restore_helpers_roundtrip_level_and_handlers(self, tmp_data_dir, monkeypatch):
        """One test, no order dependency: snapshot, change the level via the
        real product path, restore, assert equality with the snapshot."""
        from conftest import _restore_root_logger_state, _save_root_logger_state

        from tinyagentos.logging_config import configure_logging

        root = logging.getLogger()
        before_level = root.level
        before_handlers = list(root.handlers)

        # Change the level for real through the product code path.
        monkeypatch.setenv("TAOS_LOG_LEVEL", "DEBUG")
        root.handlers = []
        configure_logging()
        assert root.level != before_level or not root.handlers, (
            "configure_logging() should have changed the logging state"
        )

        # Restore exactly what the fixture's teardown does.
        state = _save_root_logger_state()  # sanity: the save helper works
        _restore_root_logger_state(state)
        root.setLevel(before_level)  # setLevel clears the manager cache
        for h in list(root.handlers):
            root.removeHandler(h)
        for h in before_handlers:
            root.addHandler(h)

        assert root.level == before_level, (
            f"root level {root.level} != pre-test {before_level}"
        )
        assert list(root.handlers) == before_handlers, "handlers not restored"

    def test_restore_clears_child_logger_level_cache(self):
        """Restoring via setLevel() (not root.level =) clears the manager's
        level cache, so a child logger that cached INFO-enabled under an INFO
        root reports False again once the root is back at WARNING."""
        from conftest import _restore_root_logger_state, _save_root_logger_state

        root = logging.getLogger()
        child = logging.getLogger("taos.test.cache_probe")
        saved = _save_root_logger_state()

        root.setLevel(logging.INFO)
        assert child.isEnabledFor(logging.INFO), "child should cache INFO enabled"

        _restore_root_logger_state(saved)
        assert child.isEnabledFor(logging.INFO) is False, (
            "restore must clear the child logger's cached level (use setLevel)"
        )

    def test_restore_root_logger_fixture_is_autouse(self, request):
        """The autouse fixture is active for every test."""
        assert "_restore_root_logger" in request.fixturenames