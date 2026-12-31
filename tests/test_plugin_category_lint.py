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
