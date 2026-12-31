import logging
import re
import subprocess
import sys
from pathlib import Path

import httpx
import pytest

import tinyagentos.__main__ as entry
from tinyagentos import logging_config
from tinyagentos.logging_config import configure_logging


@pytest.fixture(autouse=True)
def _isolate_root_logger():
    root = logging.getLogger()
    saved_handlers = list(root.handlers)
    saved_level = root.level
    libraries = {name: logging.getLogger(name).level for name in logging_config._QUIET_LOGGERS}
    try:
        yield
    finally:
        root.handlers = saved_handlers
        root.setLevel(saved_level)
        for name, level in libraries.items():
            logging.getLogger(name).setLevel(level)


class TestConfigureLogging:
    def test_installs_single_handler_with_expected_formatter_when_empty(self):
        root = logging.getLogger()
        root.handlers = []
        root.setLevel(logging.WARNING)

        configure_logging()

        assert len(root.handlers) == 1
        handler = root.handlers[0]
        assert isinstance(handler, logging.StreamHandler)
        assert handler.formatter is not None
        fmt = handler.formatter._fmt
        assert "%(asctime)s" in fmt
        assert "%(levelname)s" in fmt
        assert "%(name)s" in fmt

    def test_idempotent_does_not_add_second_handler(self):
        root = logging.getLogger()
        root.handlers = []
        root.setLevel(logging.WARNING)

        configure_logging()
        configure_logging()

        assert len(root.handlers) == 1

    def test_preserves_pre_existing_handler(self):
        root = logging.getLogger()
        root.handlers = []
        root.setLevel(logging.WARNING)
        null_handler = logging.NullHandler()
        root.addHandler(null_handler)

        configure_logging()

        assert null_handler in root.handlers

    def test_debug_env_sets_root_level_debug(self, monkeypatch):
        monkeypatch.setenv("TAOS_LOG_LEVEL", "DEBUG")
        root = logging.getLogger()
        root.handlers = []
        root.setLevel(logging.WARNING)

        configure_logging()

        assert root.level == logging.DEBUG

    def test_unset_env_defaults_root_level_info(self, monkeypatch):
        monkeypatch.delenv("TAOS_LOG_LEVEL", raising=False)
        root = logging.getLogger()
        root.handlers = []
        root.setLevel(logging.WARNING)

        configure_logging()

        assert root.level == logging.INFO


def _just_started():
    """The root logger of a program that has only just started. Called in the test: pytest adds its own handlers late."""
    root = logging.getLogger()
    root.handlers = []
    root.setLevel(logging.WARNING)
    return root


class _App:
    def __init__(self):
        self.state = type("State", (), {})()


@pytest.mark.parametrize("proxy_port", ["6970", "0"], ids=["two ports", "one port"])
def test_every_start_records_information_lines(monkeypatch, tmp_path, capsys, proxy_port):
    """From the first line on: also what is logged while the app is being built."""
    (tmp_path / "config.yaml").write_text("server: {host: 127.0.0.1, port: 6969}\n")
    monkeypatch.setenv("TAOS_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("TAOS_BROWSER_PROXY_PORT", proxy_port)
    monkeypatch.delenv("TAOS_LOG_LEVEL", raising=False)

    def build(**_kw):
        logging.getLogger("tinyagentos.probe").info("while building")
        return _App()

    def serve(*_a, **_kw):
        logging.getLogger("tinyagentos.probe").info("while serving")

    monkeypatch.setattr(entry, "_seed_data_dir", lambda _d: None)
    monkeypatch.setattr(entry, "create_app", build)
    monkeypatch.setattr(entry, "_serve_dual_port", serve)
    monkeypatch.setattr("uvicorn.run", serve)

    _just_started()
    entry.main()

    lines = [line for line in capsys.readouterr().err.splitlines() if "tinyagentos.probe" in line]
    assert [line.rsplit(": ", 1)[1] for line in lines] == ["while building", "while serving"]
    assert all(re.match(r"\d{4}-\d\d-\d\d \d\d:\d\d:\d\d,\d+ INFO tinyagentos\.probe: ", line) for line in lines)


@pytest.mark.parametrize("level", ["", "INFO", "DEBUG"])
def test_a_key_in_an_address_never_reaches_the_log(monkeypatch, capsys, level):
    monkeypatch.setenv("TAOS_LOG_LEVEL", level)
    _just_started()
    configure_logging()

    with httpx.Client(transport=httpx.MockTransport(lambda _r: httpx.Response(200))) as client:
        client.get("http://controller.example/x?token=SECRET")
    logging.getLogger("tinyagentos.probe").warning("the log works")

    err = capsys.readouterr().err
    assert "the log works" in err
    assert "SECRET" not in err


def test_warning_hides_information_lines(monkeypatch, capsys):
    monkeypatch.setenv("TAOS_LOG_LEVEL", "warning")
    _just_started()
    configure_logging()
    logging.getLogger("tinyagentos.probe").info("hidden")
    logging.getLogger("tinyagentos.probe").warning("shown")
    err = capsys.readouterr().err
    assert "shown" in err
    assert "hidden" not in err


@pytest.mark.parametrize("value", ["LOUD", "Handler", "10"])
def test_an_unknown_level_is_named_and_information_is_kept(monkeypatch, capsys, value):
    monkeypatch.setenv("TAOS_LOG_LEVEL", value)
    root = _just_started()
    configure_logging()
    assert root.level == logging.INFO
    assert f"Unknown TAOS_LOG_LEVEL {value!r}" in capsys.readouterr().err


def test_the_installed_command_sets_up_logging_before_the_app_is_built(monkeypatch, tmp_path, capsys):
    """``taos`` and ``tinyagentos`` run ``tinyagentos.app:main``, not the module entry."""
    import tinyagentos.app as app_module

    (tmp_path / "config.yaml").write_text("server: {host: 127.0.0.1, port: 6969}\n")
    monkeypatch.setenv("TAOS_DATA_DIR", str(tmp_path))
    monkeypatch.delenv("TAOS_LOG_LEVEL", raising=False)
    monkeypatch.setattr("sys.argv", ["taos"])
    monkeypatch.setattr(app_module, "create_app",
                        lambda: logging.getLogger("tinyagentos.probe").info("while building"))
    monkeypatch.setattr("uvicorn.run", lambda *_a, **_kw: None)

    _just_started()
    app_module.main()

    assert "INFO tinyagentos.probe: while building" in capsys.readouterr().err


@pytest.mark.parametrize("name", ["aiosqlite", "websockets.client", "websockets.server"])
def test_values_and_headers_stay_out_at_debug(monkeypatch, capsys, name):
    monkeypatch.setenv("TAOS_LOG_LEVEL", "DEBUG")
    _just_started()
    configure_logging()

    logging.getLogger(name).debug("Authorization: Bearer s3cret")
    logging.getLogger("tinyagentos.probe").debug("own line")

    err = capsys.readouterr().err
    assert "own line" in err
    assert "s3cret" not in err


SCRIPTS = Path(entry.__file__).parent / "scripts"
BRIDGES = sorted(p for pattern in ("install_*.sh", "*_bridge/main.py") for p in SCRIPTS.glob(pattern)
                 if "logging.basicConfig(" in p.read_text(encoding="utf-8"))


def test_the_bridges_are_found():
    assert len(BRIDGES) >= 11


@pytest.mark.parametrize("path", BRIDGES, ids=lambda p: p.parent.name + "/" + p.name)
def test_an_agents_bridge_keeps_request_addresses_out_of_its_log(path):
    """Runs the bridge's own logging lines in a fresh Python, then logs as httpx does."""
    setup = re.search(r"^logging\.basicConfig\((?:.*\)\n|\n(?:    .*\n)+\)\n)(?:(?:for |    ).*\n)*",
                      path.read_text(encoding="utf-8"), re.M).group()
    code = ("import logging, os, sys\nLOG_LEVEL = 'INFO'\n" + setup
            + "logging.getLogger('httpx').info('GET http://x/?key=s3cret')\nlogging.getLogger('own').info('own line')\n")
    done = subprocess.run([sys.executable, "-I", "-c", code], capture_output=True, text=True, timeout=30)
    assert done.returncode == 0, done.stderr
    assert "own line" in done.stderr + done.stdout
    assert "s3cret" not in done.stderr + done.stdout
