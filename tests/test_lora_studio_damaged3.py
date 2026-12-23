"""LoRA Studio round 3 (SMALL b): a damaged storage-homes file refuses a LoRA
write. ``loras_root()`` would otherwise fall back to the system disk and
``connected.require`` does not check a root that is not on a stored drive, so
the ingest job checks ``homes.fault()`` first and fails the row loudly.

Written red first; not run on this host (CI runs them). See work/orduod-plan.md.
"""
from __future__ import annotations

import tempfile
from pathlib import Path

import pytest
import pytest_asyncio

from tinyagentos.lora_store import LoraStore
from tinyagentos.routes import lora_studio as ls
from tinyagentos.routes.lora_studio import CivitaiIngestError, run_civitai_ingest
from tinyagentos.storage import homes


@pytest_asyncio.fixture
async def lora_store():
    with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as f:
        db_path = Path(f.name)
    store = LoraStore(db_path)
    await store.init()
    yield store
    await store.close()
    try:
        db_path.unlink()
    except OSError:
        pass


@pytest.fixture
def isolated_loras_root(tmp_path, monkeypatch):
    fake_root = tmp_path / "loras"
    monkeypatch.setattr(ls, "loras_root", lambda: fake_root)
    return fake_root


@pytest.fixture
def damaged_homes_file(tmp_path, monkeypatch):
    """Point the homes file at a damaged one and clear the read cache so the
    fault is seen live."""
    broken = tmp_path / "storage-homes.json"
    broken.write_text("{ this is not valid json")
    monkeypatch.setenv(homes.HOMES_FILE_ENV, str(broken))
    homes._cache["key"] = None  # force a re-read
    return broken


class TestDamagedHomesFileRefusesWrite:
    @pytest.mark.asyncio
    async def test_a_damaged_homes_file_refuses_a_lora_write(
        self, lora_store, isolated_loras_root, damaged_homes_file
    ):
        """A damaged storage-homes file must refuse the LoRA write, not silently
        fall back to the system disk: the row fails loudly with the fault reason."""
        lora_id = "lora-test-2851174"
        await lora_store.create_pending(
            lora_id, source_url="https://civitai.com/models/2851174/test-lora",
            civitai_model_id=2851174, civitai_version_id=None,
        )

        with pytest.raises(CivitaiIngestError) as excinfo:
            await run_civitai_ingest(lora_store, lora_id, proxy_url="")

        # The refusal is the homes fault, reported plainly.
        assert "storage homes" in str(excinfo.value).lower()

        # The row is marked failed with the same reason (not left pending).
        row = await lora_store.get(lora_id)
        assert row["status"] == "failed"
        assert "storage homes" in row["error"].lower()

        # Nothing was written to the (system-disk) loras root.
        assert not (isolated_loras_root / "test-2851174").exists()

    @pytest.mark.asyncio
    async def test_a_healthy_homes_file_does_not_refuse(
        self, lora_store, isolated_loras_root, tmp_path, monkeypatch
    ):
        """Control: with a healthy (empty) homes file the fault guard passes, so
        the refusal in the test above is really the damaged file, not the guard
        firing unconditionally."""
        healthy = tmp_path / "storage-homes.json"
        healthy.write_text('{"content": {}}')
        monkeypatch.setenv(homes.HOMES_FILE_ENV, str(healthy))
        homes._cache["key"] = None

        assert homes.fault() is None  # the guard sees no fault