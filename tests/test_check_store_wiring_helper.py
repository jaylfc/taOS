"""The store wiring guard follows a helper module that app.py calls."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent / "scripts"))
import _store_wiring_detect as detect  # noqa: E402

APP = """
def create_app(app, data_dir):
    from tinyagentos.things.wiring import build, register
    thing_store = build(data_dir)
    register(app, thing_store)
"""
HELPER = """
def build(data_dir):
    from tinyagentos.things.store import ThingStore
    thing_store = ThingStore(data_dir / "things.db")
    return thing_store


def register(app, thing_store):
    app.state.thing_store = thing_store
"""


def _wired(tmp_path, app: str = APP, helper: str | None = HELPER) -> bool:
    path = tmp_path / "tinyagentos" / "things" / "wiring.py"
    path.parent.mkdir(parents=True)
    if helper is not None:
        path.write_text(helper, encoding="utf-8")
    return detect.is_wired_through_helper(app, "ThingStore", tmp_path)


def test_a_store_wired_by_a_called_helper_is_wired(tmp_path):
    assert _wired(tmp_path)


def test_a_store_assigned_where_it_is_built_is_wired(tmp_path):
    helper = "def build(app):\n    app.state.thing_store = ThingStore('x')\n"
    app = "from tinyagentos.things.wiring import build as b\nb(app)\n"
    assert _wired(tmp_path, app, helper)


@pytest.mark.parametrize("app, helper", [
    pytest.param(APP.replace("    register(app, thing_store)\n", ""), HELPER, id="register-not-called"),
    pytest.param(APP.replace("= build(data_dir)", "= None"), HELPER, id="build-not-called"),
    pytest.param(APP, HELPER.replace("app.state.thing_store = thing_store", "pass"), id="never-on-app-state"),
    pytest.param(APP, HELPER.replace("ThingStore(", "OtherStore("), id="another-store"),
    pytest.param(APP, "# ThingStore app.state.thing_store\n", id="only-a-comment"),
    pytest.param(APP, None, id="no-such-module"),
    pytest.param("def create_app():\n    pass\n", HELPER, id="helper-not-imported"),
])
def test_an_unwired_store_stays_unwired(tmp_path, app, helper):
    assert not _wired(tmp_path, app, helper)


def test_the_guard_uses_the_helper_rule_and_still_refuses_an_unwired_store(tmp_path, monkeypatch):
    import check_store_wiring as csw

    def _write(rel: str, text: str) -> None:
        path = tmp_path / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    _write("tinyagentos/base_store.py", "class BaseStore:\n    pass\n")
    _write("tinyagentos/things/store.py", "class ThingStore(BaseStore):\n    SCHEMA = 'x'\n")
    _write("tinyagentos/things/wiring.py", HELPER)
    monkeypatch.setattr(csw, "_git_changed", lambda *_a: [("A", "tinyagentos/things/store.py")])

    _write("tinyagentos/app.py", APP)
    assert csw.check_store_wiring("base", tmp_path, "")[0] == []
    _write("tinyagentos/app.py", APP.replace("    register(app, thing_store)\n", ""))
    assert [v.class_name for v in csw.check_store_wiring("base", tmp_path, "")[0]] == ["ThingStore"]
