"""Framework <-> app-catalog parity (tsk-qf-kilo-catalog-unify).

The app catalog (app-catalog/agents/*/manifest.yaml, type: agent-framework)
is the SINGLE SOURCE OF TRUTH for which agent frameworks exist and are
deployable. ``POST /api/agents/deploy`` validates ``framework`` against the
catalog (tinyagentos/routes/agent_deploy.py:validate_framework_and_ram calls
``registry.list_available(type_filter="agent-framework")``), while
``tinyagentos/frameworks.py:FRAMEWORKS`` is UI metadata keyed by catalog id.

These two lists drifted: kilo was added to FRAMEWORKS (#4704) but never to the
catalog, so deploy returned 400 "Unknown framework 'kilo'". This guard pins the
two lists together so drift fails CI:

  1. every FRAMEWORKS key has an agent-framework catalog manifest;
  2. every agent-framework catalog manifest has a FRAMEWORKS entry, unless it
     is a documented default (see _DOCUMENTED_FRAMEWORK_DEFAULTS);
  3. deploy validation accepts every FRAMEWORKS key (the kilo case, through the
     real catalog-backed registry, not a mock).

A framework that is genuinely not deployable belongs in
_DOCUMENTED_FRAMEWORK_DEFAULTS with a reason, not in a silent gap.
"""
from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from tinyagentos.frameworks import FRAMEWORKS

PROJECT_DIR = Path(__file__).resolve().parent.parent
CATALOG_AGENTS = PROJECT_DIR / "app-catalog" / "agents"

#: agent-framework catalog ids that intentionally have NO FRAMEWORKS UI entry.
#: Each needs a one-line reason. Empty today: every catalog framework is also
#: surfaced in the Agents app via FRAMEWORKS.
_DOCUMENTED_FRAMEWORK_DEFAULTS: dict[str, str] = {}

#: FRAMEWORKS keys that intentionally have NO deployable catalog manifest. Each
#: needs a one-line reason. The card's parity requirement is "every FRAMEWORKS
#: key has an agent-framework manifest OR is a documented default"; these are
#: the non-deployable FRAMEWORKS entries:
#: - generic: the adapter_manager fallback (generic_adapter.py echoes); there is
#:   no installable "generic" framework, it is the no-adapter safety net.
#: - claude_code: a system taOS Agent harness runtime (claude_code_runtime.py),
#:   not a deployable container framework; its CLI needs the operator's own
#:   setup-token secret and is never deployed as a per-agent container.
#: - opencrabs: a per-arch GitHub release binary (adolfousier/opencrabs) with no
#:   PyPI package and no in-repo install script; not deployable via the catalog
#:   installer today. (test_doc_audit_counts also asserts OpenCrabs stays out of
#:   the README framework table.)
_FRAMEWORKS_WITHOUT_MANIFEST: dict[str, str] = {
    "generic": "adapter_manager fallback echo adapter; not an installable framework",
    "claude_code": "system taOS Agent harness runtime, not a deployable container framework",
    "opencrabs": "per-arch GitHub release binary; no PyPI package or install script yet",
}


def _catalog_framework_ids() -> dict[str, Path]:
    """{manifest id: manifest path} for every type: agent-framework catalog app."""
    out: dict[str, Path] = {}
    for manifest in sorted(CATALOG_AGENTS.glob("*/manifest.yaml")):
        data = yaml.safe_load(manifest.read_text(encoding="utf-8")) or {}
        if data.get("type") == "agent-framework":
            out[str(data.get("id"))] = manifest
    return out


def test_every_framework_has_a_catalog_manifest():
    """FRAMEWORKS key -> agent-framework catalog manifest (deploy needs it).

    A FRAMEWORKS key with no manifest cannot be deployed (the catalog is the
    source of truth), unless it is a documented non-deployable default in
    _FRAMEWORKS_WITHOUT_MANIFEST.
    """
    catalog = _catalog_framework_ids()
    missing = sorted(set(FRAMEWORKS) - set(catalog) - set(_FRAMEWORKS_WITHOUT_MANIFEST))
    assert not missing, (
        "FRAMEWORKS entries with no app-catalog agent-framework manifest "
        "(deploy would 400 'Unknown framework'): "
        f"{missing}. Add app-catalog/agents/<id>/manifest.yaml, or document a "
        "default in _FRAMEWORKS_WITHOUT_MANIFEST."
    )


def test_every_catalog_framework_has_a_frameworks_entry():
    """agent-framework catalog manifest -> FRAMEWORKS entry (or documented default)."""
    catalog = _catalog_framework_ids()
    orphans = sorted(
        set(catalog) - set(FRAMEWORKS) - set(_DOCUMENTED_FRAMEWORK_DEFAULTS)
    )
    assert not orphans, (
        "agent-framework catalog manifests with no FRAMEWORKS entry and no "
        "documented default (the Agents app would not list them): "
        f"{orphans}. Add a FRAMEWORKS entry, or document the default."
    )


def test_kilo_is_in_the_catalog():
    """The card's regression case: kilo must be a deployable catalog framework."""
    assert "kilo" in _catalog_framework_ids(), (
        "kilo has no app-catalog/agents/kilo/manifest.yaml, so "
        "POST /api/agents/deploy framework=kilo returns 400"
    )


def _make_request(app):
    from starlette.requests import Request

    # A real Request so validate_framework_and_ram's ``request.app.state``
    # lookup resolves exactly as it does on a live deploy.
    return Request(
        {
            "type": "http",
            "method": "POST",
            "path": "/api/agents/deploy",
            "headers": [],
            "query_string": b"",
            "client": ("127.0.0.1", 0),
            "server": ("testserver", 80),
            "scheme": "http",
            "app": app,
        }
    )


@pytest.mark.asyncio
async def test_deploy_validation_accepts_kilo(client):
    """The card's deploy case: validation accepts framework=kilo (no 400).

    Uses the real catalog-backed registry that create_app wires (no mock), so
    this is the actual validate_framework_and_ram path a deploy hits.
    """
    from tinyagentos.routes.agent_deploy import validate_framework_and_ram
    from tinyagentos.routes.agents import DeployAgentRequest

    app = client._transport.app
    request = _make_request(app)
    known = {a.id for a in app.state.registry.list_available(type_filter="agent-framework")}
    assert "kilo" in known, f"kilo missing from the deploy catalog: {sorted(known)}"
    body = DeployAgentRequest(name="parity-probe", framework="kilo")
    result = validate_framework_and_ram(request, body)
    assert result is None, f"kilo rejected by deploy validation: {result}"


@pytest.mark.asyncio
async def test_deploy_validation_accepts_every_deployable_framework(client):
    """Deploy validation and the catalog/FRAMEWORKS list use the same set.

    Every FRAMEWORKS key that has a catalog manifest must be accepted by deploy
    validation (return None, not a 400). This is the unification guarantee: what
    the catalog declares deployable is what validation accepts. The
    documented non-deployable FRAMEWORKS keys (_FRAMEWORKS_WITHOUT_MANIFEST) are
    excluded because they have no manifest to deploy.
    """
    from tinyagentos.routes.agent_deploy import validate_framework_and_ram
    from tinyagentos.routes.agents import DeployAgentRequest

    app = client._transport.app
    request = _make_request(app)
    known = {a.id for a in app.state.registry.list_available(type_filter="agent-framework")}
    catalog = _catalog_framework_ids()
    deployable = sorted((set(FRAMEWORKS) & set(catalog)) - set(_FRAMEWORKS_WITHOUT_MANIFEST))
    assert deployable, "no deployable frameworks found; the parity guard is vacuous"
    for fw_id in deployable:
        assert fw_id in known, f"framework {fw_id!r} has a manifest but is not in the deploy catalog"
        body = DeployAgentRequest(name="parity-probe", framework=fw_id)
        result = validate_framework_and_ram(request, body)
        assert result is None, f"framework {fw_id!r} rejected by deploy validation: {result}"