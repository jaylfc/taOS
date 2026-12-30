"""Public-doc counts must not lag or overclaim the tree (doc-audit slice 2).

Regression test for the remaining 2026-12-06 audit findings (R2-R11, C4-C8,
bus msg 8954) with floor semantics per lead review (bus msg 8959):

- Volatile sets (route modules, catalog apps, adapters, skills, manifests,
  template categories) are stated in the docs as floors ("170+ route
  modules"). The floor is parsed FROM the docs (they are the single source
  of truth): the test asserts floor <= actual (the doc may lag but never
  overclaims) plus slack (actual < 1.5 x floor, so a doc that falls badly
  behind still fails). Raising a floor in the docs needs no test edit, and
  a PR that adds routes/apps/etc. does NOT fail CI until the doc floor is
  badly behind.
- Small stable sets where an addition should touch the doc (connectors,
  agent frameworks) keep exact-equality asserts.

Scope is disjoint from the unmerged patches #4697 (tsk-uhks7t: README LLM
section + CONTRIBUTING setup lines), #4701 (security_headers.py) and #4711
(slice 1 doc refs): the lines this slice touches are line-disjoint from all
three (verified against their diffs).
"""
from __future__ import annotations

import importlib.util
import re
from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parent.parent
README = REPO / "README.md"
CONTRIBUTING = REPO / "CONTRIBUTING.md"

SLACK = 1.5

# kind -> (docs regex with one capture group for the floor, actual-counter).
# The floor is parsed from the docs, so raising it there needs no test edit.
FLOOR_SPECS = {
    "route modules": (r"(\d+)\+ route modules",),
    "catalog apps": (r"(\d+)\+ [Cc]atalog [Aa]pps", r"(\d+)\+ apps"),
    "framework adapters": (r"(\d+)\+ [Ff]ramework adapters", r"(\d+)\+ adapters"),
    "built-in skills": (r"(\d+)\+ built-in skills",),
    "manifests": (r"(\d+)\+ manifests",),
    "template categories": (r"\((\d+)\+ categories\)",),
}


def _readme() -> str:
    return README.read_text(encoding="utf-8")


def _contributing() -> str:
    return CONTRIBUTING.read_text(encoding="utf-8")


def _catalog_apps() -> list[dict]:
    data = yaml.safe_load((REPO / "app-catalog" / "catalog.yaml").read_text(encoding="utf-8"))
    return data["apps"]


def _count_connectors() -> int:
    hub = REPO / "tinyagentos" / "channel_hub"
    return len(list(hub.glob("*_connector.py")))


def _count_adapters() -> int:
    ad = REPO / "tinyagentos" / "adapters"
    return len([p for p in ad.glob("*_adapter.py") if p.name != "__init__.py"])


def _count_routes() -> int:
    rt = REPO / "tinyagentos" / "routes"
    return len([p for p in rt.glob("*.py") if p.name != "__init__.py"])


def _count_framework_dirs() -> int:
    return len([p for p in (REPO / "app-catalog" / "agents").iterdir() if p.is_dir()])


def _count_model_manifests() -> int:
    return len(list((REPO / "app-catalog" / "models").rglob("*.yaml")))


def _count_builtin_skills() -> int:
    # skills.py and the lists split off from it (skills_<part>.py)
    files = (REPO / "tinyagentos").glob("skills*.py")
    return sum(f.read_text(encoding="utf-8").count('"install_method": "builtin"') for f in files)


def _count_template_categories() -> int:
    spec = importlib.util.spec_from_file_location("_ta", REPO / "tinyagentos" / "agent_templates.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return len(mod.CATEGORIES)


def _actual(kind: str) -> int:
    return {
        "route modules": _count_routes,
        "catalog apps": lambda: len(_catalog_apps()),
        "framework adapters": _count_adapters,
        "built-in skills": _count_builtin_skills,
        "manifests": _count_model_manifests,
        "template categories": _count_template_categories,
    }[kind]()


def _assert_floor(kind: str) -> None:
    """Parse the doc floor, then floor <= actual < SLACK*floor."""
    docs = _readme() + "\n" + _contributing()
    floors = set()
    for pattern in FLOOR_SPECS[kind]:
        floors.update(int(m) for m in re.findall(pattern, docs))
    assert floors, f"docs state no floor for {kind} (patterns: {FLOOR_SPECS[kind]})"
    actual = _actual(kind)
    for floor in sorted(floors):
        assert floor <= actual, f"{kind}: doc floor {floor} overclaims the tree (actual {actual})"
        assert actual < SLACK * floor, (
            f"{kind}: tree grew to {actual} but the doc floor is still {floor}; "
            f"raise the floor in the docs ({actual} >= {SLACK} x {floor})"
        )


def test_route_module_floor() -> None:
    _assert_floor("route modules")


def test_catalog_app_floor() -> None:
    _assert_floor("catalog apps")
    readme = _readme()
    assert "108 apps" not in readme and "109 catalog apps" not in readme, "stale catalog-app count remains"


def test_adapter_floor() -> None:
    _assert_floor("framework adapters")


def test_builtin_skill_floor() -> None:
    _assert_floor("built-in skills")
    readme = _readme()
    assert "28 default skills" not in readme, "stale default-skill count remains"


def test_model_manifest_floor() -> None:
    _assert_floor("manifests")


def test_template_category_floor() -> None:
    _assert_floor("template categories")
    readme = _readme()
    assert "(28 categories)" not in readme, "stale category count remains"


def test_connector_count_exact() -> None:
    # Small stable set: an addition here should touch the doc.
    n = _count_connectors()
    readme = _readme()
    assert f"**{n} connectors**" in readme, f"README does not state {n} connectors"
    assert f"({n} connectors," in readme, "README architecture line does not state the connector count"
    assert "(6 connectors" not in readme and "(7 connectors" not in readme, "stale connector count remains"
    contrib = _contributing()
    assert f"({n} connectors" in contrib, "CONTRIBUTING does not state the connector count"


def test_framework_count_exact() -> None:
    # Small stable set: an addition here should touch the doc.
    n = _count_framework_dirs()
    readme = _readme()
    assert f"{n} agent frameworks" in readme, f"README does not state {n} agent frameworks"
    assert "16 frameworks" not in readme and "17 agent frameworks" not in readme, "stale framework count remains"
    # The catalog table must list exactly the framework dirs, no phantom names.
    table_line = next((l for l in readme.splitlines() if l.startswith("| **Agent Frameworks")), "")
    for phantom in ("OpenCrabs",):
        assert phantom not in table_line, f"framework table lists {phantom}, which is not a catalog framework dir"


def test_streaming_apps_are_not_sold_as_shipped() -> None:
    n_streaming = len([a for a in _catalog_apps() if a.get("type") == "streaming"])
    shipped_dirs = len([p for p in (REPO / "app-catalog" / "streaming").iterdir() if p.is_dir()])
    readme = _readme()
    # Only neko-browser ships; the 13-name list is design-stage. The README
    # must not present 13 streaming apps as shipped catalog apps.
    assert "including 13 Streaming Apps" not in readme, "README still sells 13 streaming apps as shipped"
    assert shipped_dirs >= 1 and n_streaming == 0, "streaming tree shape changed; re-audit this test"


def test_test_count_figures_removed() -> None:
    # The audit found ~10,250 and ~3,590 in the SAME CONTRIBUTING.md while a
    # fresh collect-only run measured 22,154. Hardcoded test counts rot on
    # every PR, so the doc must not carry a specific figure.
    contrib = _contributing()
    assert "~10,250 tests" not in contrib and "~3,590 tests" not in contrib, (
        "CONTRIBUTING carries a stale specific test count; remove the figure"
    )


def test_taosmd_pin_not_hardcoded_in_shared_readme() -> None:
    # README is shared between dev (taosmd[onnx]==0.5.24) and native
    # (taosmd==0.4.0); a hardcoded pin is wrong on one branch and rots. The
    # doc must point at pyproject.toml instead of a fixed version.
    readme = _readme()
    assert "pinned to 0.4.0" not in readme and "pinned to 0.5.24" not in readme, (
        "README hardcodes a taosmd version pin; reference pyproject.toml instead"
    )


def test_every_agent_framework_has_a_platform_status_row() -> None:
    """The README sends readers to this page to see what has been tested, so a
    framework in the catalog without a row there looks like an oversight at
    best and like a tested one at worst."""
    page = (REPO / "docs" / "catalog-platform-status.md").read_text(encoding="utf-8")
    section = page.split("## Agent frameworks", 1)[1].split("\n## ", 1)[0]
    rows = dict(re.findall(r"^\| `([^`]+)` \| (\S+) \|", section, flags=re.M))
    catalog = {p.parent.name for p in (REPO / "app-catalog" / "agents").glob("*/manifest.yaml")}
    assert catalog, "no agent manifests found"
    missing = sorted(f for f in catalog if rows.get(f, "—") == "—")
    assert not missing, f"catalog frameworks without a status row: {missing}"
