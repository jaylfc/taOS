#!/usr/bin/env python3
"""Catalog manifest lints that run in CI (separate from audit-manifests.py,
which is a one-off migration checker and is not wired into CI).

Currently implements the managed-backend-service contract lint (Phase 1 of the
cluster-aware backend service management design,
docs/design/cluster-backend-service-management.md):

    A service manifest whose ``lifecycle.auto_manage`` is true MUST declare
    ``lifecycle.unit`` (systemd unit name), ``lifecycle.scope`` ("system" or
    "user"), and ``lifecycle.health`` with ``url`` + ``expect``. This is what
    lets taOS treat the backend as a managed systemd service uniformly across
    cluster nodes (boot persistence, the Activity "Restart AI Services"
    recovery, and placement/migration all depend on it). Without the lint a
    backend can ship claiming auto_manage while giving taOS no unit to manage,
    which is how the production rkllama ended up a hand-started orphan.

Usage:
    python scripts/check_manifests.py managed-lint [--root app-catalog]
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import yaml

# Services that declare auto_manage but are legitimately not yet a systemd unit
# on the host (or are managed by a non-manifest installer). Empty today; add an
# id here with a one-line reason only as a deliberate, temporary exception.
GRANDFATHER: dict[str, str] = {}

VALID_SCOPES = {"system", "user"}


def lint_managed(root: Path) -> list[str]:
    """Return a list of human-readable errors for the managed-service contract.

    ``lifecycle.health.expect`` is a literal substring matched against the
    backend's health-endpoint response body (a 200 body must contain it).
    """
    # Validate every manifest against the same pydantic model the runtime
    # uses, so a typo'd manifest (e.g. ``requires: ollama`` as a string)
    # fails the gate instead of silently shipping. The CI mirror-image
    # bug was: `if not isinstance(lifecycle, dict): continue` skipped
    # malformed manifests, so a bad one passed the gate.
    from pydantic import ValidationError

    from tinyagentos.registry import AppManifest

    errors: list[str] = []
    services_dir = root / "services"
    for manifest in sorted(services_dir.glob("*/manifest.yaml")):
        sid_dir = manifest.parent.name
        # An unparseable or non-mapping manifest is an error, not a silent skip
        # (silently skipping gave a false "clean").
        try:
            data = yaml.safe_load(manifest.read_text(encoding="utf-8"))
        except (yaml.YAMLError, OSError, UnicodeError) as exc:
            if isinstance(exc, (OSError, UnicodeError)):
                errors.append(f"{sid_dir}: manifest.yaml could not be read ({type(exc).__name__})")
            else:
                first = str(exc).splitlines()[0] if str(exc) else "parse error"
                errors.append(f"{sid_dir}: manifest.yaml is not valid YAML ({first[:120]})")
            continue
        if not isinstance(data, dict):
            errors.append(f"{sid_dir}: manifest.yaml top-level is not a mapping")
            continue

        # Boundary validation: same model the runtime loads with.
        try:
            AppManifest.model_validate({**data, "manifest_dir": manifest.parent})
        except ValidationError as exc:
            errors.append(f"{sid_dir}: manifest failed schema validation: {exc}")
            continue

        sid = str(data.get("id") or sid_dir)
        lifecycle = data.get("lifecycle")
        if not isinstance(lifecycle, dict):
            continue

        auto_manage = lifecycle.get("auto_manage")
        if not auto_manage:
            continue  # None / False / 0 / "" -> not claiming to be managed

        if sid in GRANDFATHER:
            continue

        # Truthy but not a real bool (e.g. quoted "true", 1) would otherwise slip
        # past an identity check and bypass the contract -- flag it, and still
        # enforce the rest since it is clearly meant to be managed.
        if auto_manage is not True:
            errors.append(
                f"{sid}: lifecycle.auto_manage must be a boolean true, got {auto_manage!r}"
            )

        missing: list[str] = []
        unit = lifecycle.get("unit")
        if not unit:
            missing.append("lifecycle.unit")
        elif not str(unit).endswith(".service"):
            errors.append(
                f"{sid}: lifecycle.unit '{unit}' should be a systemd unit name ending in .service"
            )

        scope = lifecycle.get("scope")
        if not scope:
            missing.append("lifecycle.scope")
        elif scope not in VALID_SCOPES:
            errors.append(
                f"{sid}: lifecycle.scope is '{scope}', must be one of {sorted(VALID_SCOPES)}"
            )

        health = lifecycle.get("health")
        if not isinstance(health, dict):
            missing.append("lifecycle.health")
        else:
            if not health.get("url"):
                missing.append("lifecycle.health.url")
            expect = health.get("expect")
            if not expect:
                missing.append("lifecycle.health.expect")
            elif not isinstance(expect, str):
                errors.append(
                    f"{sid}: lifecycle.health.expect must be a string (a substring "
                    f"matched against the health response body), got {type(expect).__name__}"
                )

        if missing:
            errors.append(
                f"{sid}: lifecycle.auto_manage is true but is missing "
                f"{', '.join(missing)} (managed backends must declare their "
                f"systemd unit + health so taOS can manage them per node)"
            )
    return errors


def lint_model_fields(root: Path) -> tuple[list[str], list[str]]:
    """Return ``(warnings, errors)`` for model manifests.

    Missing capability fields are warnings, not errors: the 119 existing
    model manifests have not been backfilled yet, so a hard error would go
    red immediately. Once the backfill lands (Phase 2), promote the
    missing-``family`` warning to an error.

    A manifest this lint cannot read at all is an *error*: ``lint_managed``
    scans only ``services/``, so nothing else would report it and the gate
    would print "clean" over a broken model manifest. A gate that skips bad
    input cannot fail on it.

    Checked fields (taOS #146/#148 Phase 0):
    - ``family`` -- model family grouping (e.g. "qwen3").
    - ``min_context`` / ``max_context`` -- context window range (0 = unknown).
    - Per-variant ``vram_floor_mb`` and ``approx_tok_s_by_profile`` -- the
      capability envelope pick_variant() reads. Only warned when the variant
      has no envelope keys at all.
    """
    warnings: list[str] = []
    errors: list[str] = []
    models_dir = root / "models"
    if not models_dir.is_dir():
        return warnings, errors
    for manifest in sorted(models_dir.glob("*/manifest.yaml")):
        mid_dir = manifest.parent.name
        try:
            data = yaml.safe_load(manifest.read_text(encoding="utf-8"))
        except (yaml.YAMLError, OSError, UnicodeError) as exc:
            if isinstance(exc, (OSError, UnicodeError)):
                errors.append(f"{mid_dir}: manifest.yaml could not be read ({type(exc).__name__})")
            else:
                first = str(exc).splitlines()[0] if str(exc) else "parse error"
                errors.append(f"{mid_dir}: manifest.yaml is not valid YAML ({first[:120]})")
            continue
        if not isinstance(data, dict):
            errors.append(f"{mid_dir}: manifest.yaml top-level is not a mapping")
            continue
        if data.get("type") != "model":
            continue
        mid = str(data.get("id") or mid_dir)
        if not data.get("family"):
            warnings.append(
                f"{mid}: missing 'family' (capability registry groups variants "
                f"by family; backfill in taOS #148 Phase 2)"
            )
        if not data.get("min_context") and not data.get("max_context"):
            warnings.append(
                f"{mid}: missing 'min_context'/'max_context' (context window "
                f"range; 0 = unknown)"
            )
        variants = data.get("variants") or []
        if isinstance(variants, list):
            for v in variants:
                if not isinstance(v, dict):
                    continue
                vid = str(v.get("id") or "?")
                if "vram_floor_mb" not in v and "approx_tok_s_by_profile" not in v:
                    warnings.append(
                        f"{mid} variant {vid}: no capability envelope "
                        f"('vram_floor_mb' / 'approx_tok_s_by_profile')"
                    )
    return warnings, errors


def lint_plugin_categories(root: Path) -> list[str]:
    """Plugins may only carry a known Store section category.

    The Store groups plugin entries by ``category``: an empty category
    keeps the entry under "Plugins", ``mcp`` moves it under "Tool servers".
    Anything else is a typo or a section that does not exist, so refuse it.
    """
    errors: list[str] = []
    for path in sorted(root.glob("**/manifest.yaml")):
        try:
            doc = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        except (yaml.YAMLError, OSError, UnicodeDecodeError) as exc:
            errors.append(f"{path}: plugin category lint could not read manifest ({type(exc).__name__})")
            continue
        if not isinstance(doc, dict):
            continue
        if doc.get("type") != "plugin":
            continue
        cat = doc.get("category", "")
        if cat is None:
            errors.append(f"{path}: 'category:' has no value; the Store leaves such an entry out. Remove the line")
        elif cat not in ("", "mcp"):
            errors.append(
                f"{path}: unknown category for plugin: {cat!r} "
                "(known: mcp)"
            )
    return errors


def lint_licenses(root: Path) -> list[str]:
    """Every licence string in every manifest must be on the policy allowlist.

    ``tinyagentos.license_policy`` knows which strings are permissive and which
    are restrictive (and so need a person's acceptance). A string it does not
    know is an error, never a skip: someone has to classify it first.
    """
    from tinyagentos import license_policy

    errors: list[str] = []
    for path in sorted(root.glob("**/manifest.yaml")):
        try:
            doc = yaml.safe_load(path.read_text()) or {}
        except (yaml.YAMLError, OSError, UnicodeDecodeError) as exc:
            errors.append(f"{path}: licence lint could not read manifest ({type(exc).__name__})")
            continue
        if not isinstance(doc, dict):
            continue
        for fld in license_policy.LICENCE_FIELDS:
            value = doc.get(fld)
            if value in (None, ""):
                continue
            if not isinstance(value, str) or license_policy.classify(value)[0] == "unknown":
                errors.append(
                    f"{path}: unknown licence string in {fld}: {value!r} "
                    "(add it to tinyagentos/license_policy.py as permissive or restrictive)"
                )
        cls = doc.get("license_class")
        if cls not in (None, "", "permissive") and cls not in license_policy.RESTRICTIVE_CLASSES:
            errors.append(f"{path}: unknown license_class: {cls!r}")
    return errors


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["managed-lint"])
    parser.add_argument("--root", default="app-catalog", help="catalog root dir")
    parser.add_argument("--verbose", action="store_true", help="show all warnings")
    args = parser.parse_args(argv)

    root = Path(args.root)
    errors = lint_managed(root)
    warnings, model_errors = lint_model_fields(root)
    errors.extend(model_errors)
    errors.extend(lint_licenses(root))
    errors.extend(lint_plugin_categories(root))
    if warnings:
        print(f"{len(warnings)} model capability field warnings", file=sys.stderr)
        if args.verbose:
            for w in warnings:
                print(f"  warn: {w}", file=sys.stderr)
        else:
            shown = 0
            for w in warnings:
                if shown < 10:
                    print(f"  warn: {w}", file=sys.stderr)
                    shown += 1
                else:
                    print("  ... (more warnings hidden, use --verbose to see all)", file=sys.stderr)
                    break
    if errors:
        print("MANIFEST-LINT FAIL:", file=sys.stderr)
        for e in errors:
            print(f"  - {e}", file=sys.stderr)
        return 1
    print("manifest managed-lint: clean")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
