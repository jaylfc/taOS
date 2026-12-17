"""tsk-usdoq4: container runtime configured once; app version not hardcoded.

create_app() used to call configure_container_runtime() twice (once eagerly
during app construction, once inside lifespan). Both passes probe the host and
rebuild the backend object; the eager pass exists so tests that never run the
lifespan still get a backend, so the lifespan pass is the duplicate.

The FastAPI() constructor also hardcoded version="0.1.0" while the package
version lives in tinyagentos/__init__.py (__version__), so the OpenAPI docs
and any consumer reading app.version reported a stale number.
"""
from __future__ import annotations

import re
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
APP_PY = REPO / "tinyagentos" / "app.py"


def _app_source() -> str:
    return APP_PY.read_text(encoding="utf-8")


def test_container_runtime_configured_once_in_app() -> None:
    src = _app_source()
    calls = re.findall(r"^\s*configure_container_runtime\(", src, re.MULTILINE)
    assert len(calls) == 1, (
        f"configure_container_runtime() is called {len(calls)} times in app.py; "
        "the eager pass in create_app covers tests without lifespan, the "
        "lifespan pass is the duplicate"
    )


def test_remaining_call_is_the_eager_one() -> None:
    # The surviving call must stay the eager one (in the create_app body, not
    # inside the nested lifespan function), or tests that build the app
    # without entering lifespan lose their backend. AST ranges are exact;
    # indentation heuristics break on try/except wrappers.
    import ast

    tree = ast.parse(_app_source())
    funcs = {
        node.name: node
        for node in ast.walk(tree)
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
    }
    assert "create_app" in funcs and "lifespan" in funcs
    call_lines = [
        node.lineno
        for node in ast.walk(tree)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and node.func.id == "configure_container_runtime"
    ]
    assert len(call_lines) == 1, f"expected one call site, got {call_lines}"
    line = call_lines[0]
    lifespan = funcs["lifespan"]
    create_app = funcs["create_app"]
    assert not (lifespan.lineno <= line <= lifespan.end_lineno), (
        "the surviving call is inside lifespan; tests that never enter the "
        "lifespan would get no container backend"
    )
    assert create_app.lineno <= line <= create_app.end_lineno, (
        "the surviving call is outside create_app entirely"
    )


def test_app_version_comes_from_package_not_hardcoded() -> None:
    src = _app_source()
    m = re.search(r"""FastAPI\([^)]*version\s*=\s*["']""", src)
    assert m is None, (
        "FastAPI(...) still hardcodes a string-literal version; it must use "
        "the package version (tinyagentos.__version__) so OpenAPI and "
        "consumers report the real release"
    )
    assert "version=tinyagentos.__version__" in src, (
        "app.py no longer wires the package version into the FastAPI app; "
        "confirm the intended replacement"
    )