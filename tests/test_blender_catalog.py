"""The blender catalogue record: facts only, not offered by the Store until it can be installed.

There is no way yet to install an engine next to a card, so the record must not
be a manifest the Store lists (a Get that cannot finish).
"""
from __future__ import annotations

from pathlib import Path

import yaml

from tinyagentos.registry import AppRegistry

REPO = Path(__file__).resolve().parent.parent
FOLDER = REPO / "app-catalog" / "services" / "blender"


def test_the_record_names_version_address_checksum_licence_and_sizes():
    record = yaml.safe_load((FOLDER / "release.yaml").read_text())
    assert record["version"] and record["license"].startswith("GPL")
    assert record["url"].startswith("https://download.blender.org/release/")
    assert record["version"] in record["url"]
    assert len(record["sha256"]) == 64 and int(record["sha256"], 16) >= 0
    assert record["download_bytes"] > 100_000_000 and record["installed_bytes"] > record["download_bytes"]


def test_the_store_does_not_offer_it():
    assert not (FOLDER / "manifest.yaml").exists()
    registry = AppRegistry(catalog_dir=REPO / "app-catalog", installed_path=Path("/nonexistent/installed.json"))
    assert registry.get("blender") is None
    assert "blender" not in [a.id for a in registry.list_available()]
    assert "comfyui" in [a.id for a in registry.list_available()]  # the catalogue did load
