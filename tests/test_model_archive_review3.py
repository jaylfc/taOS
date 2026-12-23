"""Model archive promotion round 3: a worker joining announces ONLY the models
that were really copied into the home (a model already there is not re-announced
every join), and a model a person uninstalled stays archived (automatic
promotion must not bring it back).

Written red first; not run on this host (CI runs them). See work/orduod-plan.md.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from tinyagentos.cluster.model_archive import (
    _forget_uninstalled,
    _remember_uninstalled,
    find_promotable,
    promote_compatible_models,
    promote_model,
)


def _write_manifest(archive_dir: Path, model_id: str, *, backend: str = "llama-cpp",
                    requirements: dict | None = None) -> dict:
    manifest = {
        "model_id": model_id,
        "backend": backend,
        "family": "example",
        "files": [f"{model_id}-Q4_K_M.gguf"],
        "requirements": requirements or {"min_vram_mb": 4096},
        "archived_at": 1700000000.0,
    }
    (archive_dir / f"{model_id}.json").write_text(json.dumps(manifest))
    files_dir = archive_dir / model_id
    files_dir.mkdir(parents=True, exist_ok=True)
    (files_dir / f"{model_id}-Q4_K_M.gguf").write_text("fake-model-data")
    return manifest


@pytest.fixture
def dirs(tmp_path, monkeypatch):
    archive_dir = tmp_path / "archive"
    active_dir = tmp_path / "active"
    archive_dir.mkdir(parents=True)
    active_dir.mkdir(parents=True)
    monkeypatch.setattr("tinyagentos.cluster.model_archive._archive_root", lambda: archive_dir)
    monkeypatch.setattr("tinyagentos.cluster.model_archive._active_models_root", lambda: active_dir)
    return archive_dir, active_dir


# ---------------------------------------------------------------------------
# Announce ONLY what was really copied
# ---------------------------------------------------------------------------


def test_promote_model_reports_present_when_already_in_the_home(dirs):
    """promote_model distinguishes "copied" from "present" so the caller can
    announce only real copies."""
    archive_dir, active_dir = dirs
    _write_manifest(archive_dir, "example-4b")
    model = find_promotable({"ram_mb": 8192, "gpu": {"type": "nvidia", "cuda": True,
                                                       "vram_mb": 8192},
                             "cpu": {"arch": "x86_64"}, "npu": {"type": "none"}},
                            "worker-1", archive_dir=archive_dir)[0]

    # A first promotion really copies.
    assert promote_model(model) == "copied"
    target = active_dir / "llama-cpp" / "example" / "example-4b"
    assert target.is_dir()

    # The same model promoted again is already present: nothing copied, and the
    # return value says so (the caller must not announce it again).
    model2 = find_promotable({"ram_mb": 8192, "gpu": {"type": "nvidia", "cuda": True,
                                                       "vram_mb": 8192},
                              "cpu": {"arch": "x86_64"}, "npu": {"type": "none"}},
                             "worker-1", archive_dir=archive_dir)[0]
    assert promote_model(model2) == "present"


@pytest.mark.asyncio
async def test_a_worker_rejoining_does_not_reannounce_a_present_model(dirs):
    """promote_compatible_models announces ONLY models really copied: a model
    already in the home is not announced again on a later worker join."""
    archive_dir, active_dir = dirs
    _write_manifest(archive_dir, "example-4b")
    hardware = {"ram_mb": 8192, "gpu": {"type": "nvidia", "cuda": True, "vram_mb": 8192},
                "cpu": {"arch": "x86_64"}, "npu": {"type": "none"}}

    announced: list[str] = []

    class _Notifications:
        async def emit_event(self, kind, title, body, level="info"):
            announced.append(kind)

    # First join: the model is copied and announced once.
    promoted = await promote_compatible_models(hardware, "worker-1",
                                               archive_dir=archive_dir,
                                               notifications=_Notifications())
    assert promoted == ["example-4b"]
    assert announced.count("model.promoted") == 1

    # Second join (same worker, model already in the home): NOT re-announced.
    promoted2 = await promote_compatible_models(hardware, "worker-1",
                                                archive_dir=archive_dir,
                                                notifications=_Notifications())
    assert promoted2 == [], "a model already in the home is not promoted again"
    assert announced.count("model.promoted") == 1, "the model was re-announced"


# ---------------------------------------------------------------------------
# Remember an uninstall so automatic promotion leaves the model alone
# ---------------------------------------------------------------------------


def test_a_uninstalled_model_stays_archived(dirs):
    """A model a person uninstalled is not promoted again on a worker join:
    the uninstall marker keeps it archived."""
    archive_dir, active_dir = dirs
    _write_manifest(archive_dir, "example-4b")
    hardware = {"ram_mb": 8192, "gpu": {"type": "nvidia", "cuda": True, "vram_mb": 8192},
                "cpu": {"arch": "x86_64"}, "npu": {"type": "none"}}

    # Before the uninstall it is promotable.
    assert [m["model_id"] for m in find_promotable(hardware, "worker-1",
                                                    archive_dir=archive_dir)] == ["example-4b"]

    # The uninstall is recorded (as the model uninstall route does).
    _remember_uninstalled("example-4b", archive_root=archive_dir)

    # Now automatic promotion leaves it alone.
    assert find_promotable(hardware, "worker-1", archive_dir=archive_dir) == []
    assert active_dir.joinpath("llama-cpp", "example", "example-4b").exists() is False


def test_a_later_install_clears_the_uninstall_memory(dirs):
    """A later explicit install clears the marker: the person asked for the model
    again, so automatic promotion may bring it back."""
    archive_dir, active_dir = dirs
    _write_manifest(archive_dir, "example-4b")
    hardware = {"ram_mb": 8192, "gpu": {"type": "nvidia", "cuda": True, "vram_mb": 8192},
                "cpu": {"arch": "x86_64"}, "npu": {"type": "none"}}

    _remember_uninstalled("example-4b", archive_root=archive_dir)
    assert find_promotable(hardware, "worker-1", archive_dir=archive_dir) == []

    # The install route clears the memory.
    _forget_uninstalled("example-4b", archive_root=archive_dir)
    assert [m["model_id"] for m in find_promotable(hardware, "worker-1",
                                                    archive_dir=archive_dir)] == ["example-4b"]


@pytest.mark.asyncio
async def test_an_uninstalled_model_is_not_promoted_on_a_worker_join(dirs):
    """End to end through promote_compatible_models: an uninstalled model stays
    archived and is not announced."""
    archive_dir, active_dir = dirs
    _write_manifest(archive_dir, "example-4b")
    hardware = {"ram_mb": 8192, "gpu": {"type": "nvidia", "cuda": True, "vram_mb": 8192},
                "cpu": {"arch": "x86_64"}, "npu": {"type": "none"}}

    _remember_uninstalled("example-4b", archive_root=archive_dir)

    class _Notifications:
        def __init__(self):
            self.kinds: list[str] = []

        async def emit_event(self, kind, title, body, level="info"):
            self.kinds.append(kind)

    notifications = _Notifications()
    promoted = await promote_compatible_models(hardware, "worker-1",
                                               archive_dir=archive_dir,
                                               notifications=notifications)
    assert promoted == [], "an uninstalled model must not be promoted"
    assert "model.promoted" not in notifications.kinds
    assert active_dir.joinpath("llama-cpp", "example", "example-4b").exists() is False