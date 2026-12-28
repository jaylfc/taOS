"""Per-source storage cap enforcement + resume on cap raise (taOS #2057).

The Library P3 remainder: the global storage cap is kept, but a per-source cap
can pause heavy downloads for ONE source without touching the others, and
raising that cap automatically resumes the downloads it paused.

RED before this card: `tinyagentos.library_cap` does not exist (the cap is
global-only), so every test here fails at collection or on the first assertion.
"""
from __future__ import annotations

import tempfile
from pathlib import Path

import pytest
import pytest_asyncio

from tinyagentos import library_cap
from tinyagentos.library_store import LibraryStore


@pytest_asyncio.fixture
async def store():
    with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as f:
        db_path = Path(f.name)
    st = LibraryStore(db_path)
    await st.init()
    yield st
    await st.close()
    try:
        db_path.unlink()
    except OSError:
        pass


@pytest.fixture
def storage_dir():
    with tempfile.TemporaryDirectory() as d:
        yield Path(d)


def _async_return(value):
    async def _inner(*args, **kwargs):
        return value
    return _inner


# ---------------------------------------------------------------------------
# Per-source accounting
# ---------------------------------------------------------------------------


class TestPerSourceAccounting:
    @pytest.mark.asyncio
    async def test_source_bytes_groups_by_source_key(self, store):
        """Bytes are accounted per source key (URL host for URL items)."""
        await store.create_item(
            kind="url:youtube", source_url="https://youtube.com/watch?v=a",
            title="a", size_bytes=300,
        )
        await store.create_item(
            kind="url:youtube", source_url="https://youtube.com/watch?v=b",
            title="b", size_bytes=200,
        )
        await store.create_item(
            kind="url:web", source_url="https://vimeo.com/x", title="x",
            size_bytes=50,
        )
        assert await library_cap.source_bytes(store, "youtube.com") == 500
        assert await library_cap.source_bytes(store, "vimeo.com") == 50

    @pytest.mark.asyncio
    async def test_per_source_cap_status_pauses_only_over_cap(self, store):
        """per_source_cap_status reports paused_at_cap for the over-cap source."""
        await store.create_item(
            kind="url:youtube", source_url="https://youtube.com/watch?v=a",
            title="a", size_bytes=300,
        )
        await library_cap.set_source_cap(store, "youtube.com", 100)
        status = await library_cap.per_source_cap_status(
            store, {"kind": "url:youtube",
                    "source_url": "https://youtube.com/watch?v=b"},
        )
        assert status["cap_bytes"] == 100
        assert status["source_bytes"] == 300
        assert status["paused_at_cap"] is True


# ---------------------------------------------------------------------------
# Enforcement: only the capped source pauses
# ---------------------------------------------------------------------------


class TestPerSourceCapPausesOnlyThatSource:
    @pytest.mark.asyncio
    async def test_per_source_cap_pauses_only_that_source_and_resume_on_raise(
        self, store, storage_dir,
    ):
        """The card's headline test: two sources, cap one, only it pauses;
        raise the cap, it resumes."""
        from unittest.mock import patch

        from tinyagentos.library_pipeline import run_heavy_pipeline

        # Source A (youtube.com) already holds 300 bytes; source B (vimeo.com)
        # holds 50. Cap ONLY youtube.com at 100, so A is over and B is under.
        await store.create_item(
            kind="url:youtube", source_url="https://youtube.com/watch?v=old",
            title="old", size_bytes=300,
        )
        await store.create_item(
            kind="url:youtube", source_url="https://vimeo.com/watch?v=old",
            title="old-b", size_bytes=50,
        )
        await library_cap.set_source_cap(store, "youtube.com", 100)

        item_a = await store.create_item(
            kind="url:youtube", source_url="https://youtube.com/watch?v=new",
            title="new-a",
        )
        item_b = await store.create_item(
            kind="url:youtube", source_url="https://vimeo.com/watch?v=new",
            title="new-b",
        )
        storage_dir.joinpath("downloads").mkdir(parents=True, exist_ok=True)
        mock_path = str(storage_dir / "downloads" / "test.mp4")
        storage_dir.joinpath("downloads", "test.mp4").write_text("fake data")

        with patch(
            "tinyagentos.knowledge_fetchers.youtube.download_video",
            _async_return(mock_path),
        ):
            result_a = await run_heavy_pipeline(
                store, item_a, storage_dir, quality="720",
            )
            result_b = await run_heavy_pipeline(
                store, item_b, storage_dir, quality="720",
            )

        # Source A is over its per-source cap: paused, not downloaded.
        assert result_a is not None
        assert result_a.get("status") == "paused"
        assert result_a.get("reason") == "source_cap"
        jobs_a = [j for j in await store.get_item_jobs(item_a)
                  if j["stage"] == "heavy_download"]
        assert any(j["state"] == "paused" for j in jobs_a)

        # Source B is under its cap (no cap set): downloaded, not paused.
        assert result_b is not None
        assert result_b.get("status") != "paused"
        jobs_b = [j for j in await store.get_item_jobs(item_b)
                  if j["stage"] == "heavy_download"]
        assert not any(j["state"] == "paused" for j in jobs_b)

        # Raise youtube.com's cap above its current bytes: the paused download
        # for source A resumes automatically. The download mock must stay
        # active through the resume (set_source_cap re-runs the pipeline).
        with patch(
            "tinyagentos.knowledge_fetchers.youtube.download_video",
            _async_return(mock_path),
        ):
            await library_cap.set_source_cap(
                store, "youtube.com", 1000, storage_dir=storage_dir,
            )
        jobs_a_after = [j for j in await store.get_item_jobs(item_a)
                        if j["stage"] == "heavy_download"]
        assert not any(j["state"] == "paused" for j in jobs_a_after), (
            f"source A should have resumed after the cap raise: {jobs_a_after}"
        )


# ---------------------------------------------------------------------------
# Cap config surface
# ---------------------------------------------------------------------------


class TestSourceCapSettings:
    @pytest.mark.asyncio
    async def test_default_cap_and_overrides_round_trip(self, store):
        await library_cap.set_source_cap(store, "youtube.com", 500)
        await library_cap.set_source_cap(store, None, 2000)  # default
        settings = await library_cap.get_source_cap_settings(store)
        assert settings["overrides"]["youtube.com"] == 500
        assert settings["default_cap_bytes"] == 2000

    @pytest.mark.asyncio
    async def test_zero_or_absent_cap_never_pauses(self, store):
        """A cap of 0 (or unset) disables the per-source cap."""
        await store.create_item(
            kind="url:youtube", source_url="https://youtube.com/watch?v=a",
            title="a", size_bytes=99999,
        )
        status = await library_cap.per_source_cap_status(
            store, {"kind": "url:youtube",
                    "source_url": "https://youtube.com/watch?v=b"},
        )
        assert status["cap_bytes"] in (None, 0)
        assert status["paused_at_cap"] is False


if __name__ == "__main__":
    raise SystemExit(pytest.main([__file__, "-v"]))