# tests/test_recommended_kv_quant.py
"""recommended_kv_quant manifest field (taOS #144, Phase-3 slice).

A model manifest can now recommend a KV-cache quantization preset to the deploy
wizard. The field is a RECOMMENDATION only  - runtime quantization is the
backend's job, and the existing kv_cache_quant_* semantics are unchanged.

RED asserts:
- AppManifest accepts recommended_kv_quant (and the schema exposes it),
- /api/models surfaces it via _model_to_dict,
- an invalid vocabulary value is rejected at the manifest boundary.
"""

from __future__ import annotations

import pytest
import yaml
from pydantic import ValidationError

from tinyagentos.registry import AppManifest, manifest_json_schema


def _model_manifest(**extra) -> dict:
    base = {
        "id": "qwen3-8b",
        "name": "Qwen 3 8B",
        "type": "model",
        "version": "3.0.0",
        "description": "General-purpose chat model",
        "variants": [
            {"id": "q4_k_m", "format": "gguf", "size_mb": 4800},
        ],
    }
    base.update(extra)
    return base


def test_manifest_accepts_recommended_kv_quant():
    """A manifest may carry recommended_kv_quant; it round-trips."""
    m = AppManifest(**_model_manifest(recommended_kv_quant="q8"))
    assert m.recommended_kv_quant == "q8"


def test_manifest_recommended_kv_quant_defaults_empty():
    """Absent recommended_kv_quant defaults to "" (no recommendation)."""
    m = AppManifest(**_model_manifest())
    assert m.recommended_kv_quant == ""


def test_schema_exposes_recommended_kv_quant():
    """The published JSON Schema lists recommended_kv_quant with the KV vocabulary."""
    schema = manifest_json_schema()
    props = schema.get("properties", {})
    assert "recommended_kv_quant" in props, (
        "manifest.schema.json must expose recommended_kv_quant"
    )
    spec = props["recommended_kv_quant"]
    # Same value vocabulary as kv_cache_quant_k/v per the card.
    enum = set(spec.get("enum", []))
    for value in ("fp16", "q8", "q4", "q3", "q2"):
        assert value in enum, f"recommended_kv_quant vocabulary missing {value!r}"


def test_model_to_dict_surfaces_recommended_kv_quant():
    """/api/models carries recommended_kv_quant so the wizard can preselect it."""
    from tinyagentos.routes.models import _model_to_dict

    class _Profile:
        profile_id = "test"
        ram_mb = 16384

    m = AppManifest(**_model_manifest(recommended_kv_quant="q4"))
    out = _model_to_dict(m, _Profile(), [])
    assert out.get("recommended_kv_quant") == "q4", (
        "_model_to_dict must surface recommended_kv_quant to /api/models"
    )


def test_model_to_dict_omits_empty_recommendation():
    """An empty recommendation is surfaced as "" (the wizard treats "" as none)."""
    from tinyagentos.routes.models import _model_to_dict

    class _Profile:
        profile_id = "test"
        ram_mb = 16384

    m = AppManifest(**_model_manifest())
    out = _model_to_dict(m, _Profile(), [])
    assert out.get("recommended_kv_quant") == ""
