# tests/test_registry_manifest.py
"""Schema validation at the catalog boundary.

App manifests come from an externally-authored git repo (see
tinyagentos/catalog_sync.py) and were previously parsed with ``data.get(...)
`` defaults and no type checks, so a single malformed entry broke the whole
store listing at install time. These tests pin the boundary contract: wrong
types are rejected with a named ``ValidationError`` *at load time*, and one
bad manifest does not abort the rest of the catalog.
"""
from __future__ import annotations

import logging
from pathlib import Path

import pytest
import yaml
from pydantic import ValidationError

from tinyagentos.registry import AppManifest, AppRegistry


# -- helpers ----------------------------------------------------------------

def _write_manifest(app_dir, manifest: dict) -> None:
    app_dir.mkdir(parents=True, exist_ok=True)
    (app_dir / "manifest.yaml").write_text(yaml.dump(manifest))


def _good_manifest(mid: str = "good-app") -> dict:
    return {
        "id": mid,
        "name": "Good App",
        "type": "agent-framework",
        "version": "1.0.0",
    }


# -- RED tests --------------------------------------------------------------

class TestBoundaryRejectsWrongTypes:
    def test_string_requires_is_rejected(self, tmp_path, caplog):
        """A string where ``requires`` should be a mapping would otherwise
        travel into the install path and raise AttributeError deep in
        install code, with no indication which manifest was malformed."""
        import logging

        bad = _good_manifest("bad-requires")
        bad["requires"] = "ollama"  # YAML string, not a mapping
        d = tmp_path / "agents" / "bad-requires"
        _write_manifest(d, bad)
        with caplog.at_level(logging.WARNING):
            with pytest.raises(ValidationError) as exc:
                AppManifest.from_file(d / "manifest.yaml")
        # ValidationError names the offending field...
        assert "requires" in str(exc.value)
        # ...and the load-time log names the offending manifest by id and path.
        assert any("bad-requires" in r.getMessage() for r in caplog.records)

    def test_string_context_window_is_coerced_or_rejected(self, tmp_path):
        """A string-valued ``context_window`` flowed into model-selection
        arithmetic. Either coerce to int or reject; a silent string is
        not acceptable."""
        bad = _good_manifest("bad-window")
        bad["type"] = "model"
        bad["context_window"] = "8192"  # YAML string
        d = tmp_path / "models" / "bad-window"
        _write_manifest(d, bad)
        try:
            m = AppManifest.from_file(d / "manifest.yaml")
        except ValidationError:
            return  # rejected is fine
        # If coerced, it must be the int 8192, not the string.
        assert m.context_window == 8192
        assert isinstance(m.context_window, int)


class TestCatalogResilience:
    def test_one_bad_manifest_does_not_abort_catalog(self, tmp_path):
        """A manifest missing the required ``id`` field used to raise bare
        ``KeyError`` from from_dict, which the loop swallowed -- but every
        subsequent manifest in the same type_dir was loaded into the same
        loop, and a later exception propagated. Per the audit, one bad
        manifest must NOT take down the store listing: the rest load."""
        catalog = tmp_path
        agents = catalog / "agents"
        # Good manifest before the bad one.
        _write_manifest(agents / "alpha", _good_manifest("alpha"))
        # Bad manifest: missing required id field.
        bad = agents / "broken"
        bad.mkdir(parents=True, exist_ok=True)
        (bad / "manifest.yaml").write_text(
            yaml.dump({"name": "Broken", "type": "agent-framework", "version": "1.0.0"})
        )
        # Good manifest after the bad one.
        _write_manifest(agents / "zeta", _good_manifest("zeta"))

        reg = AppRegistry(catalog_dir=catalog, installed_path=tmp_path / "installed.json")
        apps = reg.list_available()
        ids = {a.id for a in apps}
        # Both good manifests are listed, the bad one is skipped.
        assert "alpha" in ids
        assert "zeta" in ids
        assert "broken" not in ids


class TestWellFormedManifestStillLoads:
    def test_well_formed_manifest_loads(self, tmp_path):
        """Sanity: a well-formed manifest still loads cleanly through the
        new pydantic model."""
        d = tmp_path / "agents" / "happy"
        _write_manifest(d, _good_manifest("happy"))
        m = AppManifest.from_file(d / "manifest.yaml")
        assert m.id == "happy"
        assert m.type == "agent-framework"


class TestNonMappingYAML:
    def test_list_yaml_skipped_with_warning(self, tmp_path, caplog):
        """A manifest whose YAML top level is a list is skipped with a
        warning naming its directory, and the rest of the catalog still
        loads."""
        catalog = tmp_path
        services = catalog / "services"
        _write_manifest(services / "good", _good_manifest("good"))
        listy = services / "listy"
        listy.mkdir(parents=True, exist_ok=True)
        (listy / "manifest.yaml").write_text("- a\n- b\n")
        empty = services / "empty"
        empty.mkdir(parents=True, exist_ok=True)
        (empty / "manifest.yaml").write_text("")
        with caplog.at_level(logging.WARNING):
            reg = AppRegistry(
                catalog_dir=catalog,
                installed_path=tmp_path / "installed.json",
            )
            apps = reg.list_available()
        ids = {a.id for a in apps}
        assert "good" in ids
        assert any("listy" in r.getMessage() for r in caplog.records)
        assert any("empty" in r.getMessage() for r in caplog.records)

    def test_from_file_list_yaml_raises_validation_error(self, tmp_path, caplog):
        """from_file on a list-YAML manifest must raise ValidationError
        whose string contains the manifest path."""
        d = tmp_path / "services" / "listy"
        d.mkdir(parents=True, exist_ok=True)
        (d / "manifest.yaml").write_text("- a\n- b\n")
        with pytest.raises(ValidationError) as exc:
            AppManifest.from_file(d / "manifest.yaml")
        assert str(d / "manifest.yaml") in str(exc.value)


class TestEveryManifestLoads:
    def test_all_app_catalog_manifests_load(self):
        """Every manifest.yaml under app-catalog/agents, models, services,
        plugins must load through the real AppRegistry loader without being
        skipped. Guards against silent regressions such as a YAML numeric
        version being parsed as float when the schema expects str."""
        import pathlib
        import tempfile

        catalog_dir = pathlib.Path(__file__).resolve().parent.parent / "app-catalog"
        reg = AppRegistry(
            catalog_dir=catalog_dir,
            installed_path=pathlib.Path(tempfile.mktemp()),
        )
        apps = reg.list_available()

        expected_ids = []
        for type_name in ("agents", "models", "services", "plugins"):
            base = catalog_dir / type_name
            if not base.exists():
                continue
            for app_dir in sorted(base.iterdir()):
                if (app_dir / "manifest.yaml").exists():
                    expected_ids.append(app_dir.name)

        loaded_ids = {a.id for a in apps}
        missing = sorted(set(expected_ids) - loaded_ids)
        assert len(apps) == len(expected_ids), (
            f"Catalog loaded {len(apps)} manifests but {len(expected_ids)} "
            f"manifest.yaml files exist under app-catalog/. Missing ids: {missing}"
        )


# -- per-agent permissions schema (jaylfc/taOS#133, recorded not enforced) --


def _agent_with(name: str = "recorder", **extra) -> dict:
    agent = {"name": name, "display_name": name.title()}
    agent.update(extra)
    return agent


class TestManifestPermissionsSchema:
    """The permissions section validates and records (taOS #133).

    Recording only: nothing in this suite may imply enforcement. The schema
    exists so enforcement can be layered on later without a migration.
    """

    def test_manifest_permissions_schema_validated_and_recorded(self, tmp_path):
        """A manifest with a permissions section validates; invalid values
        are rejected; the declared grants are persisted on the agent record."""
        from tinyagentos import agent_permissions as ap

        # 1. A valid permissions section validates and round-trips.
        perms = {
            "filesystem": "write",
            "network": "allowlist",
            "network_allowlist": ["example.com"],
            "clipboard": "no",
            "camera": "no",
            "audio": "yes",
        }
        manifest = _good_manifest("perms-app")
        manifest["permissions"] = perms
        m = AppManifest(**manifest)
        assert m.permissions is not None
        assert m.permissions.filesystem == "write"
        assert m.permissions.network == "allowlist"
        assert m.permissions.network_allowlist == ["example.com"]
        assert m.permissions.clipboard == "no"
        assert m.permissions.camera == "no"
        assert m.permissions.audio == "yes"

        # 2. An invalid value is rejected (filesystem must be one of the enum).
        bad = _good_manifest("bad-perms")
        bad["permissions"] = {"filesystem": "yeet"}
        with pytest.raises(ValidationError):
            AppManifest(**bad)

        # 3. The declared grants are recorded on the agent (config.agents).
        config = _load_config(tmp_path)
        config.agents.append(_agent_with("recorder"))
        recorded = ap.record_agent_permissions(
            config, "recorder", manifest["permissions"]
        )
        assert recorded is not None
        assert config.agents[0]["permissions"] == manifest["permissions"]

        # 4. Invalid grants are rejected before recording.
        with pytest.raises(ValidationError):
            ap.record_agent_permissions(
                config, "recorder", {"filesystem": "yeet"}
            )

    def test_permissions_recorded_only_never_enforced(self):
        """The recording seam exposes no enforcement decision function.

        Guard: enforcement is explicitly later (Jay, 2026-12-09). If a future
        card adds one, it must come with its own tests and a lead decision.
        """
        from tinyagentos import agent_permissions as ap

        # No function that decides "may this agent do X" may exist yet.
        for name in dir(ap):
            assert not name.startswith("enforce"), (
                f"agent_permissions grew an enforcement symbol {name!r}; "
                "this card is recording-only"
            )


def _load_config(tmp_path):
    """Load a fresh AppConfig from a minimal YAML file."""
    from tinyagentos.config import load_config

    cfg_path = tmp_path / "config.yaml"
    cfg_path.write_text("server:\n  host: 127.0.0.1\n")
    return load_config(cfg_path)


class TestPluginCategoryRealCatalog:
    def test_real_catalog_has_mcp_plugins(self, tmp_path):
        catalog_dir = Path(__file__).resolve().parent.parent / "app-catalog"
        reg = AppRegistry(catalog_dir=catalog_dir, installed_path=tmp_path / "installed.json")
        plugins = [a for a in reg.list_available() if a.type == "plugin"]
        mcp_plugins = [a for a in plugins if a.category == "mcp"]

        assert len(mcp_plugins) >= 40
        assert all(a.type == "plugin" for a in mcp_plugins)
        for a in plugins:
            assert a.category in ("", "mcp"), (a.id, a.category)

        by_id = {a.id: a for a in plugins}
        assert by_id["mcpo"].category == ""
        assert by_id["supergateway"].category == ""
        assert by_id["camoufox"].category == ""
