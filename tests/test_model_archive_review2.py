"""Model archive promotion: automatic promotion when a worker joins COPIES the model
and KEEPS the archive copy. Removing the archive copy happens only when a person
asks. A model already in the home is not copied again, and a copy that does not fit
is refused with a plain reason before it starts. The full copy must not run on the
event loop (asyncio.to_thread).

Written red first; not run on this host (CI runs them). See work/orduod-plan.md.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from tinyagentos.cluster.model_archive import (
    list_archived_models,
    promote_model,
    promote_compatible_models,
)


def _write_manifest(archive_dir: Path, model_id: str, *, backend: str = "llama-cpp",
                    family: str = "example", payload: str = "fake-model-data",
                    requirements: dict | None = None) -> dict:
    manifest = {
        "model_id": model_id,
        "backend": backend,
        "family": family,
        "files": [f"{model_id}-Q4_K_M.gguf"],
        "requirements": requirements or {"min_vram_mb": 4096},
        "archived_at": 1700000000.0,
    }
    (archive_dir / f"{model_id}.json").write_text(json.dumps(manifest))
    files_dir = archive_dir / model_id
    files_dir.mkdir(parents=True, exist_ok=True)
    (files_dir / f"{model_id}-Q4_K_M.gguf").write_text(payload)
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
# Promote COPIES and KEEPS the archive copy
# ---------------------------------------------------------------------------


def test_promote_copies_and_keeps_the_archive_copy(dirs):
    """The archive copy stays until a person asks; promotion is a copy, not a move."""
    archive_dir, active_dir = dirs
    _write_manifest(archive_dir, "example-4b")
    model = list_archived_models(archive_dir)[0]

    ok = promote_model(model)
    assert ok is True

    target = active_dir / "llama-cpp" / "example" / "example-4b"
    assert target.is_dir(), "the model was copied into the home"
    assert (target / "example-4b-Q4_K_M.gguf").read_text() == "fake-model-data"

    # The archive copy is KEPT: promotion is a copy, not a move.
    assert (archive_dir / "example-4b.json").exists(), "archive manifest must stay"
    assert (archive_dir / "example-4b" / "example-4b-Q4_K_M.gguf").exists(), \
        "archive files must stay until a person asks"


def test_a_model_already_in_the_home_is_not_copied_again(dirs):
    """Promoting a model whose target already exists does not copy it a second time,
    and still keeps the archive copy."""
    archive_dir, active_dir = dirs
    _write_manifest(archive_dir, "example-4b")
    target = active_dir / "llama-cpp" / "example" / "example-4b"
    target.mkdir(parents=True)
    (target / "existing.gguf").write_text("preexisting")

    model = list_archived_models(archive_dir)[0]
    ok = promote_model(model)
    assert ok is True
    # The existing target is untouched (no second copy, no overwrite).
    assert (target / "existing.gguf").read_text() == "preexisting"
    assert not (target / "example-4b-Q4_K_M.gguf").exists(), "did not copy over an existing model"
    # Archive copy still kept.
    assert (archive_dir / "example-4b.json").exists()


def test_a_copy_that_does_not_fit_is_refused_before_it_starts(dirs, monkeypatch):
    """A promotion that would not fit is refused with a plain reason, before any copy."""
    archive_dir, active_dir = dirs
    _write_manifest(archive_dir, "example-4b")
    model = list_archived_models(archive_dir)[0]

    # The free space on the home drive is smaller than the model.
    monkeypatch.setattr(
        "tinyagentos.cluster.model_archive._free_bytes", lambda path: 10, raising=False
    )
    refused: dict[str, str] = {}

    async def run():
        return await promote_compatible_models(
            {"ram_mb": 8192, "gpu": {"type": "nvidia", "cuda": True, "vram_mb": 8192},
             "cpu": {"arch": "x86_64"}, "npu": {"type": "none"}},
            "worker-1", archive_dir=archive_dir, refused=refused,
        )

    import asyncio
    promoted = asyncio.run(run())
    assert promoted == [], "a model that does not fit is not promoted"
    # Refused with a plain reason, and nothing was copied.
    assert refused, "a plain refusal reason is recorded"
    target = active_dir / "llama-cpp" / "example" / "example-4b"
    assert not target.exists(), "no partial copy was started"
    # Archive copy untouched.
    assert (archive_dir / "example-4b.json").exists()


# ---------------------------------------------------------------------------
# The full copy runs off the event loop
# ---------------------------------------------------------------------------


def test_promotion_runs_the_copy_off_the_event_loop(dirs, monkeypatch):
    """promote_compatible_models must not run the full copy on the event loop.

    Pinned by making promote_model record the thread it ran on: it must be a worker
    thread (asyncio.to_thread), not the main thread the loop runs on.
    """
    import threading

    archive_dir, active_dir = dirs
    _write_manifest(archive_dir, "example-4b")

    main_thread = threading.get_ident()
    ran_on: list[int] = []
    real = promote_model

    def spy(model):
        ran_on.append(threading.get_ident())
        return real(model)

    monkeypatch.setattr("tinyagentos.cluster.model_archive.promote_model", spy)

    async def run():
        return await promote_compatible_models(
            {"ram_mb": 8192, "gpu": {"type": "nvidia", "cuda": True, "vram_mb": 8192},
             "cpu": {"arch": "x86_64"}, "npu": {"type": "none"}},
            "worker-1", archive_dir=archive_dir,
        )

    import asyncio
    asyncio.run(run())
    assert ran_on, "promote_model was called"
    assert all(t != main_thread for t in ran_on), \
        "the full copy must run in a worker thread (asyncio.to_thread), not on the loop"
