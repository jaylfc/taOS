"""The catalogue gate refuses a plugin category the Store has no page for."""
from __future__ import annotations

import importlib.util
from pathlib import Path

import yaml


def _checker():
    path = Path(__file__).resolve().parent.parent / "scripts" / "check_manifests.py"
    spec = importlib.util.spec_from_file_location("check_manifests_category", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_plugin_category_must_be_a_section_of_the_store(tmp_path: Path) -> None:
    for name, kind, category in (("a", "plugin", "mcp"), ("b", "plugin", None), ("c", "plugin", "mpc"), ("d", "service", "ai-app")):
        (tmp_path / name).mkdir()
        doc = {"id": name, "type": kind, **({"category": category} if category else {})}
        (tmp_path / name / "manifest.yaml").write_text(yaml.safe_dump(doc), encoding="utf-8")
    errors = _checker().lint_plugin_categories(tmp_path)
    assert len(errors) == 1
    assert "'mpc'" in errors[0] and str(tmp_path / "c") in errors[0]


def test_a_category_line_without_a_value_is_refused(tmp_path: Path) -> None:
    """The registry refuses null there and drops the plugin; no line at all and an empty text are fine."""
    for name, line in (("null", "category:"), ("empty", 'category: ""'), ("none", "")):
        (tmp_path / name).mkdir()
        (tmp_path / name / "manifest.yaml").write_text(f"id: {name}\ntype: plugin\n{line}\n", encoding="utf-8")
    errors = _checker().lint_plugin_categories(tmp_path)
    assert len(errors) == 1
    assert str(tmp_path / "null") in errors[0] and "no value" in errors[0]
