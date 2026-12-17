"""The "grok-build" framework: registry entry, adapter registry, catalog
manifest with its icon, and the deployer's bridge-directory mapping (the id
has a hyphen; the pushed Python package must be importable)."""
from __future__ import annotations

from pathlib import Path
from unittest.mock import AsyncMock, patch

import pytest
import yaml

from tinyagentos.frameworks import FRAMEWORKS, validate_framework_manifest
from tinyagentos.shortcuts.validation import validate_shortcuts

REPO_ROOT = Path(__file__).resolve().parent.parent
MANIFEST = REPO_ROOT / "app-catalog" / "agents" / "grok-build" / "manifest.yaml"


def test_framework_entry():
    entry = FRAMEWORKS["grok-build"]
    assert entry["name"] == "Grok Build"
    assert entry["verification_status"] == "experimental"
    desc = entry["description"].lower()
    assert "per-agent" in desc and "harness" in desc
    shell = next(s for s in entry["shortcuts"] if s["kind"] == "container-terminal")
    assert shell["requires_capability"] == "agent.shell"
    validate_shortcuts(entry["shortcuts"])
    validate_framework_manifest("grok-build", entry)


def test_adapter_registry_lists_grok_build():
    from tinyagentos.adapters import list_frameworks

    entry = next((a for a in list_frameworks() if a["id"] == "grok-build"), None)
    assert entry is not None, "grok-build missing from the adapter registry"
    assert entry["name"] == "Grok Build"
    assert entry["verification_status"] == "experimental"


def test_catalog_manifest_and_icon():
    data = yaml.safe_load(MANIFEST.read_text(encoding="utf-8"))
    assert data["id"] == "grok-build" and data["type"] == "agent-framework"
    assert data["name"] == "Grok Build"
    icon = data["icon"]
    assert icon == "/static/app-icons/grok-build.svg"
    svg = (REPO_ROOT / icon.lstrip("/")).read_text(encoding="utf-8")
    assert svg.startswith("<svg") and "currentColor" in svg, "theme-coloured icon"


def test_catalog_manifest_loads_through_the_registry(tmp_path):
    from tinyagentos.registry import AppRegistry

    reg = AppRegistry(catalog_dir=REPO_ROOT / "app-catalog", installed_path=tmp_path / "installed.json")
    app = reg.get("grok-build")
    assert app is not None and app.icon == "/static/app-icons/grok-build.svg"


@pytest.mark.asyncio
async def test_bridge_dir_for_hyphenated_framework_is_importable(tmp_path):
    from tinyagentos import deployer

    pushed: list[str] = []

    async def push(name, local, remote):
        pushed.append(remote)
        return 0, ""

    with patch.object(deployer, "exec_in_container", AsyncMock(return_value=(0, ""))), \
         patch.object(deployer, "push_file", side_effect=push):
        n = await deployer.push_framework_bridge_dir(
            "c1", REPO_ROOT / "tinyagentos" / "scripts", "grok_build")
    assert n >= 4
    assert all(r.startswith("/tmp/grok_build_bridge/") for r in pushed)
