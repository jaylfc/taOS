"""Card tsk-klcpil: the doc gate must cover the native tree and the
component READMEs, so a native code change cannot drift from its docs.

The rules live in docs/doc-gate.toml as data (no engine changes were
needed for the rules themselves); the one engine addition is the
``optional_tree`` pre-flight exemption, because ``native/`` exists on the
``native`` branch and not on ``dev``, and Layer A0 must keep failing loudly
on every OTHER unresolvable name.

Every rule below is pinned three ways, per the card's TEST FIRST:
a fixture diff that changes the code path without the doc FAILS the gate,
the same diff plus the doc PASSES, and the Docs-Reviewed trailer escape
still passes.
"""
from __future__ import annotations

import shutil
import subprocess
import sys
import tomllib
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "scripts"))
import check_doc_gate as dg  # noqa: E402

CONFIG_PATH = REPO_ROOT / "docs" / "doc-gate.toml"
GATE_SCRIPT = REPO_ROOT / "scripts" / "check_doc_gate.py"

# The four rules the card asks for, by name.
NATIVE_RULE_NAMES = (
    "native-component",
    "native-workspace",
    "python-env-docs",
    "llm-gateway-docs",
)


def _real_config() -> dict:
    with open(CONFIG_PATH, "rb") as f:
        return tomllib.load(f)


def _rule(name: str) -> dict:
    for rule in _real_config()["rules"]:
        if rule.get("name") == name:
            return rule
    raise AssertionError(f"doc-gate.toml has no rule named {name!r}")


def _git(repo: Path, *args: str) -> str:
    return subprocess.run(
        ["git", *args], cwd=repo, check=True, capture_output=True, text=True,
    ).stdout


def _commit_files(repo: Path, message: str, files: dict[str, str]) -> str:
    for rel, content in files.items():
        full = repo / rel
        full.parent.mkdir(parents=True, exist_ok=True)
        full.write_text(content, encoding="utf-8")
        _git(repo, "add", rel)
    _git(repo, "commit", "--allow-empty", "-m", message)
    return _git(repo, "rev-parse", "HEAD").strip()


# ---------------------------------------------------------------------------
# The real config carries the four rules
# ---------------------------------------------------------------------------


class TestRealConfigCarriesTheNativeRules:
    @pytest.mark.parametrize("name", NATIVE_RULE_NAMES)
    def test_rule_exists(self, name: str):
        rule = _rule(name)
        assert rule.get("when_changed"), f"{name} has no when_changed"
        assert rule.get("require_doc"), f"{name} has no require_doc"
        assert rule.get("hint"), f"{name} has no hint"

    def test_native_component_rule_shape(self):
        rule = _rule("native-component")
        assert rule["on_modify"] is True, "a plain edit of a native source file must fire"
        assert "native/*/**" in rule["when_changed"], (
            "the trigger must match any file under a native/<component>/ dir"
        )
        assert "native/README.md" in rule["require_doc"]
        assert any("native/*/README.md" in p for p in rule["require_doc"]), (
            "editing the component's own README must satisfy the rule"
        )

    def test_native_workspace_rule_shape(self):
        rule = _rule("native-workspace")
        assert rule["on_modify"] is True
        assert "native/Cargo.toml" in rule["when_changed"]
        assert "native/*/Cargo.toml" in rule["when_changed"]
        assert rule["require_doc"] == ["native/README.md"]

    def test_python_env_rule_shape(self):
        rule = _rule("python-env-docs")
        assert rule["on_modify"] is True
        assert rule["when_changed"] == ["pyproject.toml"]
        assert rule["require_doc"] == ["CONTRIBUTING.md"]

    def test_llm_gateway_rule_shape(self):
        rule = _rule("llm-gateway-docs")
        assert rule["on_modify"] is True
        assert "tinyagentos/llm_gateway/**" in rule["when_changed"]
        assert "README.md" in rule["require_doc"]
        assert any("docs/agent-manual/" in p for p in rule["require_doc"])

    def test_native_rules_declare_their_optional_tree(self):
        """native/ exists on the native branch and not on dev, so the two
        native rules must carry optional_tree = "native" or Layer A0 fails
        the whole gate on a dev checkout."""
        for name in ("native-component", "native-workspace"):
            rule = _rule(name)
            assert rule.get("optional_tree") == "native", (
                f"{name} must declare optional_tree = \"native\""
            )

    def test_only_the_native_rules_use_optional_tree(self):
        """A blanket optional_tree on a rule that does resolve would hide a
        genuine config error, so no other rule may carry it."""
        for rule in _real_config()["rules"]:
            if rule.get("optional_tree") is not None:
                assert rule["name"] in ("native-component", "native-workspace")
                assert rule["optional_tree"] == "native"

    def test_real_config_still_resolves(self):
        """The acceptance the card inherits: with the new rules in place the
        pre-flight must still pass on this checkout (dev has no native/)."""
        assert dg.check_config_targets_resolve(REPO_ROOT, _real_config()) == []


# ---------------------------------------------------------------------------
# End-to-end over a temp repo that HAS the native tree (the native branch)
# ---------------------------------------------------------------------------


class TestNativeRulesEndToEnd:
    """A fixture repo shaped like the native branch: native/ present with a
    component, READMEs, Cargo.toml files, and the dev-side trees the real
    config's other rules name. The real doc-gate.toml is run against real
    diffs through main(), so the verdict is the gate's own."""

    def _setup(self, tmp_path: Path, monkeypatch) -> tuple[Path, Path]:
        repo = tmp_path / "repo"
        repo.mkdir()
        # Every tree the REAL doc-gate.toml names must resolve in the fixture
        # or Layer A0 fails the whole gate before any rule is evaluated (the
        # same discipline tests/test_doc_gate.py follows via
        # _make_gateable_trees). Token-regex prefixes first, then every
        # rule trigger/target tree the config references.
        for tree in (
            "scripts", "tinyagentos", "docs", "desktop", "changelog.d",
            "app-catalog", ".github/workflows",
            "tinyagentos/routes", "tinyagentos/installers", "tinyagentos/mcp",
            "tinyagentos/worker", "tinyagentos/llm_gateway",
            "desktop/src/apps", "docs/agent-manual", "docs/runbooks",
            ".claude/skills/taos-development-skill", ".claude/skills/taos-agent",
            "native/store/src", "native/shell",
        ):
            (repo / tree).mkdir(parents=True, exist_ok=True)
        # The native tree, shaped like origin/native.
        (repo / "native" / "README.md").write_text("# taOS native\n", encoding="utf-8")
        (repo / "native" / "store" / "README.md").write_text("# store\n", encoding="utf-8")
        (repo / "native" / "shell" / "README.md").write_text("# shell\n", encoding="utf-8")
        (repo / "native" / "Cargo.toml").write_text(
            '[workspace]\nmembers = ["store"]\n', encoding="utf-8"
        )
        (repo / "native" / "store" / "Cargo.toml").write_text(
            '[package]\nname = "taos-store"\n', encoding="utf-8"
        )
        (repo / "native" / "shell" / "CMakeLists.txt").write_text(
            "cmake_minimum_required(VERSION 3.16)\n", encoding="utf-8"
        )
        (repo / "native" / "store" / "src" / "main.cpp").write_text(
            "int main() { return 0; }\n", encoding="utf-8"
        )
        # Docs the real config's invariants and rules reference.
        (repo / "README.md").write_text("# taOS\n", encoding="utf-8")
        (repo / "CONTRIBUTING.md").write_text("# Contributing\n", encoding="utf-8")
        (repo / "CHANGELOG.md").write_text("# Changelog\n", encoding="utf-8")
        (repo / "docs" / "agent-coordination.md").write_text("# Coordination\n", encoding="utf-8")
        (repo / "docs" / "agent-onboarding.md").write_text("# Onboarding\n", encoding="utf-8")
        (repo / "docs" / "RELEASING.md").write_text("# Releasing\n", encoding="utf-8")
        (repo / "docs" / "contributor-pitfalls.md").write_text("# Pitfalls\n", encoding="utf-8")
        (repo / "docs" / "UPDATE_BREAKAGE_LOG.md").write_text("# Breakage\n", encoding="utf-8")
        (repo / "docs" / "agent-manual" / "00-identity.md").write_text("# Identity\n", encoding="utf-8")
        (repo / "docs" / "runbooks" / "example.md").write_text("# Runbook\n", encoding="utf-8")
        (repo / "tinyagentos" / "worker" / "README.md").write_text("# Worker\n", encoding="utf-8")
        (repo / "tinyagentos" / "auth_middleware.py").write_text("# mw\n", encoding="utf-8")
        (repo / ".claude" / "skills" / "taos-development-skill" / "SKILL.md").write_text(
            "# Skill\n", encoding="utf-8"
        )
        (repo / ".claude" / "skills" / "taos-agent" / "SKILL.md").write_text(
            "# Agent skill\n", encoding="utf-8"
        )
        (repo / ".github" / "workflows" / "doc-gate.yml").write_text(
            "name: doc-gate\non: push\n", encoding="utf-8"
        )
        (repo / "pyproject.toml").write_text(
            '[project]\nname = "taos"\nrequires-python = ">=3.11"\n', encoding="utf-8"
        )
        # The gate scripts, copied out so REPO_ROOT is the fixture.
        for name in ("check_doc_gate.py", "_gitutil.py"):
            shutil.copy(REPO_ROOT / "scripts" / name, repo / "scripts" / name)
        cfg = repo / "docs" / "doc-gate.toml"
        shutil.copy(CONFIG_PATH, cfg)
        _git(repo, "init", "-q", "-b", "main")
        _git(repo, "config", "user.email", "dev@example.com")
        _git(repo, "config", "user.name", "dev")
        _git(repo, "config", "commit.gpgsign", "false")
        _commit_files(repo, "initial", {
            "native/store/src/main.cpp": "int main() { return 0; }\n",
            "native/Cargo.toml": '[workspace]\nmembers = ["store"]\n',
            "native/store/Cargo.toml": '[package]\nname = "taos-store"\n',
        })
        _git(repo, "branch", "base")
        _git(repo, "checkout", "-q", "-b", "pr")
        monkeypatch.setattr(dg, "REPO_ROOT", repo)
        return repo, cfg

    def _gate(self, cfg: Path, base: str = "base") -> int:
        return dg.main(["--config", str(cfg), "diff-gate", "--base", base])

    # -- native-component ---------------------------------------------------

    def test_native_source_change_without_doc_fails(self, tmp_path, monkeypatch, capsys):
        repo, cfg = self._setup(tmp_path, monkeypatch)
        _commit_files(repo, "native: tweak store main", {
            "native/store/src/main.cpp": "int main() { return 1; }\n",
        })
        rc = self._gate(cfg)
        out = capsys.readouterr().out
        assert rc == dg.EXIT_VIOLATION, out
        assert "DOC-GATE FAIL: native-component" in out
        assert "native/store/src/main.cpp" in out

    def test_native_source_change_with_top_readme_passes(self, tmp_path, monkeypatch, capsys):
        repo, cfg = self._setup(tmp_path, monkeypatch)
        _commit_files(repo, "native: tweak store main + readme", {
            "native/store/src/main.cpp": "int main() { return 1; }\n",
            "native/README.md": "# taOS native\n\nStore returns 1 now.\n",
        })
        rc = self._gate(cfg)
        assert rc == dg.EXIT_OK, capsys.readouterr().out

    def test_native_source_change_with_component_readme_passes(self, tmp_path, monkeypatch, capsys):
        """Editing the component's OWN README satisfies the rule: the card
        names native/<component>/README.md OR native/README.md."""
        repo, cfg = self._setup(tmp_path, monkeypatch)
        _commit_files(repo, "native: tweak store main + its readme", {
            "native/store/src/main.cpp": "int main() { return 1; }\n",
            "native/store/README.md": "# store\n\nReturns 1 now.\n",
        })
        rc = self._gate(cfg)
        assert rc == dg.EXIT_OK, capsys.readouterr().out

    def test_native_source_change_with_trailer_passes(self, tmp_path, monkeypatch, capsys):
        repo, cfg = self._setup(tmp_path, monkeypatch)
        _commit_files(repo, "native: tweak store main\n\nDocs-Reviewed: comment typo only\n", {
            "native/store/src/main.cpp": "int main() { return 1; }\n",
        })
        rc = self._gate(cfg)
        out = capsys.readouterr().out
        assert rc == dg.EXIT_OK, out
        assert "trailer override used in" in out

    def test_native_cmake_change_without_doc_fails(self, tmp_path, monkeypatch, capsys):
        repo, cfg = self._setup(tmp_path, monkeypatch)
        _commit_files(repo, "native: add a shell source file", {
            "native/shell/CMakeLists.txt": (
                "cmake_minimum_required(VERSION 3.16)\nadd_subdirectory(new)\n"
            ),
        })
        rc = self._gate(cfg)
        out = capsys.readouterr().out
        assert rc == dg.EXIT_VIOLATION, out
        assert "DOC-GATE FAIL: native-component" in out

    # -- native-workspace ---------------------------------------------------

    def test_workspace_cargo_change_without_readme_fails(self, tmp_path, monkeypatch, capsys):
        repo, cfg = self._setup(tmp_path, monkeypatch)
        _commit_files(repo, "native: add a workspace member", {
            "native/Cargo.toml": '[workspace]\nmembers = ["store", "new-crate"]\n',
        })
        rc = self._gate(cfg)
        out = capsys.readouterr().out
        assert rc == dg.EXIT_VIOLATION, out
        assert "DOC-GATE FAIL: native-workspace" in out

    def test_component_cargo_change_without_readme_fails(self, tmp_path, monkeypatch, capsys):
        repo, cfg = self._setup(tmp_path, monkeypatch)
        _commit_files(repo, "native: bump a crate dependency", {
            "native/store/Cargo.toml": '[package]\nname = "taos-store"\n[dependencies]\nlibc = "0.2"\n',
        })
        rc = self._gate(cfg)
        out = capsys.readouterr().out
        assert rc == dg.EXIT_VIOLATION, out
        assert "DOC-GATE FAIL: native-workspace" in out

    def test_workspace_cargo_change_with_readme_passes(self, tmp_path, monkeypatch, capsys):
        repo, cfg = self._setup(tmp_path, monkeypatch)
        _commit_files(repo, "native: add a member + document it", {
            "native/Cargo.toml": '[workspace]\nmembers = ["store", "new-crate"]\n',
            "native/README.md": "# taOS native\n\nEight crates now.\n",
        })
        rc = self._gate(cfg)
        assert rc == dg.EXIT_OK, capsys.readouterr().out

    def test_workspace_cargo_change_with_trailer_passes(self, tmp_path, monkeypatch, capsys):
        repo, cfg = self._setup(tmp_path, monkeypatch)
        _commit_files(repo, "native: cargo tweak\n\nDocs-Reviewed: resolver pin only\n", {
            "native/Cargo.toml": '[workspace]\nresolver = "3"\nmembers = ["store"]\n',
        })
        rc = self._gate(cfg)
        assert rc == dg.EXIT_OK, capsys.readouterr().out

    # -- python-env-docs ----------------------------------------------------

    def test_pyproject_dependency_change_without_contributing_fails(
        self, tmp_path, monkeypatch, capsys
    ):
        repo, cfg = self._setup(tmp_path, monkeypatch)
        _commit_files(repo, "deps: add a runtime dependency", {
            "pyproject.toml": (
                '[project]\nname = "taos"\nrequires-python = ">=3.11"\n'
                'dependencies = ["rich>=13"]\n'
            ),
        })
        rc = self._gate(cfg)
        out = capsys.readouterr().out
        assert rc == dg.EXIT_VIOLATION, out
        assert "DOC-GATE FAIL: python-env-docs" in out

    def test_pyproject_requires_python_change_without_contributing_fails(
        self, tmp_path, monkeypatch, capsys
    ):
        repo, cfg = self._setup(tmp_path, monkeypatch)
        _commit_files(repo, "deps: raise the python floor", {
            "pyproject.toml": (
                '[project]\nname = "taos"\nrequires-python = ">=3.12"\n'
            ),
        })
        rc = self._gate(cfg)
        out = capsys.readouterr().out
        assert rc == dg.EXIT_VIOLATION, out
        assert "DOC-GATE FAIL: python-env-docs" in out

    def test_pyproject_change_with_contributing_passes(self, tmp_path, monkeypatch, capsys):
        repo, cfg = self._setup(tmp_path, monkeypatch)
        # Editing pyproject.toml AND CONTRIBUTING.md also trips the existing
        # contributor-skill rule (pyproject.toml is one of its triggers), so
        # the fixture carries a docs/*.md edit to satisfy that rule too. The
        # point of this test is that python-env-docs is satisfied by the
        # CONTRIBUTING.md edit, not that the whole PR is doc-free.
        _commit_files(repo, "deps: add rich + document it", {
            "pyproject.toml": (
                '[project]\nname = "taos"\nrequires-python = ">=3.11"\n'
                'dependencies = ["rich>=13"]\n'
            ),
            "CONTRIBUTING.md": "# Contributing\n\nInstall with `uv sync --extra dev`; rich is now required.\n",
            "docs/dependency-notes.md": "# Dependencies\n\nrich was added to the runtime dependencies.\n",
        })
        rc = self._gate(cfg)
        assert rc == dg.EXIT_OK, capsys.readouterr().out

    def test_pyproject_change_with_trailer_passes(self, tmp_path, monkeypatch, capsys):
        repo, cfg = self._setup(tmp_path, monkeypatch)
        _commit_files(repo, "deps: comment typo\n\nDocs-Reviewed: comment only\n", {
            "pyproject.toml": '[project]\nname = "taos"  # typo fix\nrequires-python = ">=3.11"\n',
        })
        rc = self._gate(cfg)
        assert rc == dg.EXIT_OK, capsys.readouterr().out

    # -- llm-gateway-docs ---------------------------------------------------

    def test_gateway_change_without_doc_fails(self, tmp_path, monkeypatch, capsys):
        repo, cfg = self._setup(tmp_path, monkeypatch)
        (repo / "tinyagentos" / "llm_gateway").mkdir(parents=True, exist_ok=True)
        _commit_files(repo, "gateway: tweak auth", {
            "tinyagentos/llm_gateway/auth.py": "# auth v2\n",
        })
        rc = self._gate(cfg)
        out = capsys.readouterr().out
        assert rc == dg.EXIT_VIOLATION, out
        assert "DOC-GATE FAIL: llm-gateway-docs" in out

    def test_gateway_change_with_manual_page_passes(self, tmp_path, monkeypatch, capsys):
        repo, cfg = self._setup(tmp_path, monkeypatch)
        (repo / "tinyagentos" / "llm_gateway").mkdir(parents=True, exist_ok=True)
        # A tinyagentos/ change also trips the user-visible-changelog rule,
        # so the fixture carries a changelog fragment alongside the manual
        # page; the point is that llm-gateway-docs is satisfied by the
        # agent-manual edit.
        _commit_files(repo, "gateway: tweak auth + document", {
            "tinyagentos/llm_gateway/auth.py": "# auth v2\n",
            "docs/agent-manual/03-facts.md": "# Facts\n\nGateway auth updated.\n",
            "changelog.d/9999-gateway-auth.md": "### Changed\n\n- Gateway auth behaviour note.\n",
        })
        rc = self._gate(cfg)
        assert rc == dg.EXIT_OK, capsys.readouterr().out

    def test_gateway_change_with_top_readme_passes(self, tmp_path, monkeypatch, capsys):
        repo, cfg = self._setup(tmp_path, monkeypatch)
        (repo / "tinyagentos" / "llm_gateway").mkdir(parents=True, exist_ok=True)
        _commit_files(repo, "gateway: tweak auth + readme", {
            "tinyagentos/llm_gateway/auth.py": "# auth v2\n",
            "README.md": "# taOS\n\nThe in-process gateway handles auth.\n",
            "changelog.d/9999-gateway-auth.md": "### Changed\n\n- Gateway auth behaviour note.\n",
        })
        rc = self._gate(cfg)
        assert rc == dg.EXIT_OK, capsys.readouterr().out

    def test_gateway_change_with_trailer_passes(self, tmp_path, monkeypatch, capsys):
        repo, cfg = self._setup(tmp_path, monkeypatch)
        (repo / "tinyagentos" / "llm_gateway").mkdir(parents=True, exist_ok=True)
        _commit_files(repo, "gateway: comment typo\n\nDocs-Reviewed: comment only\n", {
            "tinyagentos/llm_gateway/auth.py": "# auth v2 (comment)\n",
        })
        rc = self._gate(cfg)
        assert rc == dg.EXIT_OK, capsys.readouterr().out

    # -- the native tree absent (the dev branch shape) ----------------------

    def test_absent_native_tree_is_config_clean_not_a_violation(
        self, tmp_path, monkeypatch, capsys
    ):
        """On dev (no native/) the native rules must be a legal config: the
        pre-flight passes and the gate does not exit 3 (config error) on a
        tree the repo legitimately does not have. This is the optional_tree
        exemption.

        Exercised through diff-gate, which runs the same Layer-A0 pre-flight
        before any rule: if the native rules were not exempt, the run would
        exit 3 (config error) instead of reaching the rule engine.
        """
        repo, cfg = self._setup(tmp_path, monkeypatch)
        # Remove the WHOLE native tree, not just its README: optional_tree
        # keys off the tree's absence, and a leftover native/ directory would
        # keep the rules resolving (and firing) instead of exempt.
        shutil.rmtree(repo / "native")
        _git(repo, "add", "-A")
        _git(repo, "commit", "-m", "remove the native tree")
        rc = self._gate(cfg)
        out = capsys.readouterr().out
        # Not a config error (3): the pre-flight passed with native/ absent.
        # (The native files show as DELETED in the diff, which triggers the
        # native rules -- that is correct: deleting native code without a doc
        # update is a violation. The point is that the config itself is legal.)
        assert rc != dg.EXIT_CONFIG_ERROR, out
        # The native rules fired on the deletion (correct: deleting native
        # code without a doc update is a violation), not the config error.
        assert "DOC-GATE FAIL: native-component" in out


# ---------------------------------------------------------------------------
# The workflow must run the gate on PRs to native as well
# ---------------------------------------------------------------------------


class TestDocGateWorkflowTriggers:
    WORKFLOW = REPO_ROOT / ".github" / "workflows" / "doc-gate.yml"

    def test_workflow_triggers_on_native_pull_requests(self):
        import yaml  # type: ignore[import-not-found]

        text = self.WORKFLOW.read_text(encoding="utf-8")
        data = yaml.safe_load(text)
        # PyYAML parses the bare `on:` key as the boolean True.
        triggers = data.get("on", data.get(True))
        pr = triggers["pull_request"]
        branches = pr["branches"] if isinstance(pr, dict) else pr
        assert "native" in branches, (
            "doc-gate.yml must run on pull_request branches including native"
        )

    def test_workflow_still_triggers_on_dev_and_master(self):
        import yaml  # type: ignore[import-not-found]

        text = self.WORKFLOW.read_text(encoding="utf-8")
        data = yaml.safe_load(text)
        triggers = data.get("on", data.get(True))
        pr = triggers["pull_request"]
        branches = pr["branches"] if isinstance(pr, dict) else pr
        for branch in ("master", "dev"):
            assert branch in branches