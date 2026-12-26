"""Guard README catalog counts and the Catalog status table against drift."""

from __future__ import annotations

import re
import sys
from collections import Counter
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from tinyagentos.adapters import list_frameworks  # noqa: E402

README_PATH = REPO_ROOT / "README.md"
CATALOG_DIR = REPO_ROOT / "app-catalog"
STATUS_DOC_REL = "docs/catalog-platform-status.md"


def _count_manifests(subdir: str) -> int:
    return len(list((CATALOG_DIR / subdir).glob("*/manifest.yaml")))


def _catalog_counts() -> dict[str, int]:
    agents = _count_manifests("agents")
    services = _count_manifests("services")
    streaming = _count_manifests("streaming")
    plugins = _count_manifests("plugins")
    models = _count_manifests("models")
    return {
        "agents": agents,
        "services": services,
        "streaming": streaming,
        "catalog_apps": agents + services + streaming,
        "plugins": plugins,
        "models": models,
    }


def _extract_heads_up_line(readme: str) -> str:
    for line in readme.splitlines():
        if "**A heads-up on the catalogs:**" in line:
            return line
    raise AssertionError("README.md is missing the catalogs heads-up line")


def _extract_catalog_status_section(readme: str) -> str:
    match = re.search(
        r"^### Catalog status\s*$(.*?)(?=^## |\Z)",
        readme,
        flags=re.MULTILINE | re.DOTALL,
    )
    assert match is not None, "README.md is missing the '### Catalog status' section"
    return match.group(1)


def test_heads_up_matches_body_and_catalog_counts():
    readme = README_PATH.read_text(encoding="utf-8")
    counts = _catalog_counts()
    heads_up = _extract_heads_up_line(readme)

    fw_match = re.search(r"\*\*Agent Frameworks \((\d+)\)\*\*", readme)
    assert fw_match is not None, "README.md App Catalog table missing Agent Frameworks count"
    fw_count = int(fw_match.group(1))

    assert "100+ apps" not in heads_up
    assert "16 frameworks" not in heads_up
    assert f"{counts['catalog_apps']} catalog apps" in heads_up
    assert f"{fw_count} agent frameworks" in heads_up
    assert "#catalog-status" in heads_up
    assert STATUS_DOC_REL in heads_up
    assert (REPO_ROOT / STATUS_DOC_REL).is_file()


def test_app_catalog_heading_and_model_manifest_counts_match_disk():
    readme = README_PATH.read_text(encoding="utf-8")
    counts = _catalog_counts()

    heading_match = re.search(
        r"^## App Catalog \((\d+) Catalog Apps \+ \d+ Desktop Apps \+ (\d+) MCP Plugins\)",
        readme,
        flags=re.MULTILINE,
    )
    assert heading_match is not None, "README.md is missing the App Catalog heading"
    assert int(heading_match.group(1)) == counts["catalog_apps"]
    assert int(heading_match.group(2)) == counts["plugins"]

    model_pattern = re.compile(
        r"(?i)(?:local model catalog(?: of|,)\s+|catalog of\s+)(\d+)\s+"
        r"(?:vetted\s+model\s+)?manifests\b|\b(\d+)-manifest local catalog\b"
    )
    found = [int(m.group(1) or m.group(2)) for m in model_pattern.finditer(readme)]
    assert found, "Expected README.md to report the local model manifest count"
    assert all(n == counts["models"] for n in found), (
        f"README.md model manifest counts {found} do not match on-disk {counts['models']}"
    )


def test_catalog_status_table_reflects_live_catalog_and_adapter_counts():
    readme = README_PATH.read_text(encoding="utf-8")
    counts = _catalog_counts()
    section = _extract_catalog_status_section(readme)

    fw_match = re.search(r"\*\*Agent Frameworks \((\d+)\)\*\*", readme)
    assert fw_match is not None
    fw_count = int(fw_match.group(1))

    adapters = list_frameworks()
    statuses = Counter(entry["verification_status"] for entry in adapters)

    expected_rows = [
        "**Agent frameworks**",
        "**Services**",
        "**Streaming apps**",
        "**MCP plugins**",
        "**Local models**",
        "**LLM backends**",
    ]
    for label in expected_rows:
        assert label in section, f"Catalog status table missing row {label}"

    assert f"{fw_count} ({counts['agents']} manifests" in section
    assert f"{counts['services']} manifests" in section
    assert f"{counts['streaming']} manifests" in section
    assert f"{counts['plugins']} manifests" in section
    assert f"{counts['models']} manifests" in section
    assert f"{statuses['tested']} `tested`" in section
    assert f"{statuses['beta']} `beta`" in section
    assert f"{statuses['experimental']} `experimental`" in section
    assert f"{len(adapters)} entries" in section
    assert STATUS_DOC_REL in section
    assert "tinyagentos/adapters/__init__.py" in section
