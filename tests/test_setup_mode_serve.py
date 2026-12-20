"""RED tests: the controller serve path honours setup mode (fix round item 2).

`taos -m tinyagentos` (main()) must bind 127.0.0.1 only while TAOS_SETUP_MODE=local,
so a fresh install's controller is not reachable from the LAN during setup. This
pins the source-structure decision (main() routes the bind host through
setup_mode.server_bind_host) plus the behavioural bind decision.
"""
from __future__ import annotations

import ast
from pathlib import Path


APP_PY = Path(__file__).resolve().parent.parent / "tinyagentos" / "app.py"


def _main_source() -> str:
    return APP_PY.read_text()


def _main_function_source() -> str:
    tree = ast.parse(_main_source())
    for node in tree.body:
        if isinstance(node, ast.FunctionDef) and node.name == "main":
            return ast.get_source_segment(_main_source(), node) or ""
    raise AssertionError("main() not found in tinyagentos/app.py")


class TestServePathUsesSetupMode:
    def test_main_routes_bind_host_through_setup_mode(self):
        src = _main_function_source()
        assert "server_bind_host" in src, (
            "main() must route the uvicorn bind host through "
            "setup_mode.server_bind_host so setup mode binds 127.0.0.1 only"
        )

    def test_main_imports_setup_mode(self):
        src = _main_function_source()
        assert "setup_mode" in src, "main() must reference the setup_mode module"

    def test_main_does_not_bind_config_host_directly(self):
        # the old direct bind (config.server.get("host", "0.0.0.0")) must be
        # wrapped so setup mode can collapse it to loopback.
        src = _main_function_source()
        assert 'host=config.server.get("host", "0.0.0.0")' not in src, (
            "main() must not pass the configured host straight to uvicorn.run; "
            "route it through setup_mode.server_bind_host"
        )