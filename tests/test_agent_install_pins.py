"""Regression guard for tsk-33cbjm: new OpenClaw/Hermes agents must install.

The July regression recurred because nothing tied the version pins in the agent
install scripts to what the registries actually serve, and nothing kept the
openclaw Node floor consistent with the base-image workflow that bakes the same
package. These tests are offline (they parse the repo files, they do not hit
npm/PyPI) so they run in every CI job, and they fail loudly the moment a pin
drifts back to a phantom version or the Node floor regresses below what the
pinned OpenClaw requires.
"""
from __future__ import annotations

import re
import subprocess
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]

OPENCLAW_INSTALL = REPO / "app-catalog" / "agents" / "openclaw" / "scripts" / "install.sh"
HERMES_CATALOG_INSTALL = REPO / "app-catalog" / "agents" / "hermes" / "scripts" / "install.sh"
BUILD_WORKFLOW = REPO / ".github" / "workflows" / "build-agent-images.yml"


# ---------------------------------------------------------------------------
# OpenClaw: the npm pin must be a real, extractable literal (weekly bake reads it)
# ---------------------------------------------------------------------------

def test_openclaw_npm_pin_is_a_literal_not_a_variable():
    """The bake extracts `openclaw@<version>` from a LITERAL token; a shell
    variable there would make the weekly extract step find zero versions."""
    text = OPENCLAW_INSTALL.read_text()
    m = re.search(r"npm install -g --unsafe-perm openclaw@([0-9][0-9A-Za-z.+-]*)", text)
    assert m, "no literal `npm install -g ... openclaw@<version>` line in openclaw install.sh"
    assert "${" not in m.group(0), f"openclaw npm pin uses a shell variable: {m.group(0)!r}"


def test_openclaw_pin_is_not_the_phantom_0_2_0():
    """openclaw@0.2.0 was never published on npm (ETARGET); guard against a
    regression back to it."""
    text = OPENCLAW_INSTALL.read_text()
    m = re.search(r"npm install -g --unsafe-perm openclaw@([0-9][0-9A-Za-z.+-]*)", text)
    assert m, "no openclaw npm pin found"
    version = m.group(1)
    assert version != "0.2.0", "openclaw pin regressed to the phantom 0.2.0"
    # A real npm version is X.Y.Z numeric (CalVer like 2026.12.24 or semver).
    assert re.fullmatch(r"\d+\.\d+\.\d+", version), f"openclaw pin {version!r} is not X.Y.Z"


def test_openclaw_weekly_extract_finds_exactly_one_version():
    """Replicates the weekly job's extraction: grep the literal token, sort -u,
    must yield exactly one version, else the bake step fails."""
    text = OPENCLAW_INSTALL.read_text()
    versions = sorted(set(re.findall(r"openclaw@([0-9]+(?:\.[0-9]+)+)", text)))
    assert len(versions) == 1, (
        f"weekly bake expects exactly one distinct openclaw version, got {versions}"
    )
    assert re.fullmatch(r"\d+(\.\d+)+", versions[0]), f"version {versions[0]!r} fails the bake format check"


# ---------------------------------------------------------------------------
# OpenClaw: the Node floor must satisfy the pinned OpenClaw and match the workflow
# ---------------------------------------------------------------------------

@pytest.mark.parametrize(("version", "fits"), [
    ("v22.24.0", False), ("v24.15.9", False), ("v24.16.0", True), ("v24.24.0", True),
    ("v25.9.0", False), ("v26.0.3", False), ("v26.1.0", True), ("v27.0.0", True),
])
def test_openclaw_node_check_accepts_what_openclaw_accepts(tmp_path, version, fits):
    """Runs the installer's own check against a stand-in node: OpenClaw takes
    >=24.16 <25 or >=26.1, everything else must be replaced."""
    check = re.search(r"^_node_ok\(\) \{.*?^\}", OPENCLAW_INSTALL.read_text(), re.M | re.S)
    node = tmp_path / "node"
    node.write_text(f"#!/bin/sh\necho {version}\n")
    node.chmod(0o755)
    ran = subprocess.run(["bash", "-c", f"{check.group(0)}\n_node_ok"],
                         env={"PATH": f"{tmp_path}:/usr/bin:/bin"}, timeout=20)
    assert (ran.returncode == 0) is fits


def test_openclaw_installs_node_from_the_24_line():
    text = OPENCLAW_INSTALL.read_text()
    assert "node_24.x" in text and "node_22.x" not in text


def test_openclaw_base_image_workflow_uses_node_24():
    """The shared base-image dependency step bakes the Node that openclaw runs
    on; it must be Node 24 (setup_24.x), matching the install.sh floor."""
    text = BUILD_WORKFLOW.read_text()
    assert "setup_24.x" in text, "build-agent-images.yml base step does not install Node 24"
    assert "setup_22.x" not in text, "build-agent-images.yml base step still installs Node 22"


def test_openclaw_base_bake_uses_pinned_version_from_install_sh():
    """The bake step must read the version from install.sh (OPENCLAW_VERSION env
    from the extract step), never @latest and never a hardcoded copy. Scoped to
    the bake step so an unrelated comment elsewhere cannot trip it."""
    import yaml

    wf = yaml.safe_load(BUILD_WORKFLOW.read_text())
    build_steps = wf["jobs"]["build"]["steps"]
    bake_step = next(s for s in build_steps if s.get("name") == "Bake openclaw into the base container")
    run_content = bake_step["run"]
    assert "openclaw@latest" not in run_content, "bake step uses openclaw@latest"
    assert "openclaw@${OPENCLAW_VERSION}" in run_content, (
        "bake step does not use the extracted OPENCLAW_VERSION"
    )


# ---------------------------------------------------------------------------
# Hermes: the catalogue pip pin must be a real PyPI version
# ---------------------------------------------------------------------------

def test_hermes_catalog_pin_is_not_the_phantom_0_2_0():
    """hermes-agent==0.2.0 does not exist on PyPI (starts at 0.13.0). The
    catalogue install.sh must pin a real release. Anchored to the pip3 command
    line so an explanatory comment cannot be mistaken for the pin."""
    text = HERMES_CATALOG_INSTALL.read_text()
    m = re.search(
        r"^pip3 install --break-system-packages hermes-agent==([0-9][0-9A-Za-z.+-]*)",
        text, re.M,
    )
    assert m, "no `pip3 install ... hermes-agent==<version>` line in hermes catalogue install.sh"
    version = m.group(1)
    assert version != "0.2.0", "hermes catalogue pin regressed to the phantom 0.2.0"
    # PyPI hermes-agent releases are X.Y.Z.
    assert re.fullmatch(r"\d+\.\d+\.\d+", version), f"hermes pin {version!r} is not X.Y.Z"


def test_hermes_catalog_pin_is_at_least_0_13_0():
    """PyPI hermes-agent starts at 0.13.0; the pin must be at or above it."""
    text = HERMES_CATALOG_INSTALL.read_text()
    m = re.search(
        r"^pip3 install --break-system-packages hermes-agent==([0-9]+)\.([0-9]+)\.([0-9]+)",
        text, re.M,
    )
    assert m, "no parseable hermes-agent==X.Y.Z pip pin"
    major, minor, _ = int(m.group(1)), int(m.group(2)), int(m.group(3))
    assert (major, minor) >= (0, 13), f"hermes pin {major}.{minor} is below PyPI's first release 0.13.0"


# ---------------------------------------------------------------------------
# Manifest honesty: the openclaw manifest note must describe the npm install
# ---------------------------------------------------------------------------

def test_openclaw_manifest_note_matches_npm_install():
    """The manifest note previously claimed a stale 'clone + pip' method. It must
    describe the npm install the script actually performs."""
    manifest = (REPO / "app-catalog" / "agents" / "openclaw" / "manifest.yaml").read_text()
    assert "installs with pip" not in manifest, "openclaw manifest note still claims pip install"
    assert "npm" in manifest.lower(), "openclaw manifest note does not mention npm"
