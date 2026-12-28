"""Tests for the Library app — store, pipeline, routes, and collections handoff."""

from __future__ import annotations

import json
import logging
import tempfile
from pathlib import Path

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from tinyagentos.library_pipeline import (
    FileProcessor,
    HeavyDownloadProcessor,
    ImageProcessor,
    PdfProcessor,
    TextProcessor,
    WebProcessor,
    YouTubeProcessor,
    detect_kind,
    get_processor,
    run_pipeline,
    _extract_readable_text,
)
from tinyagentos.library_store import LibraryStore
from tinyagentos.library_collections import handoff_to_collections


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


@pytest_asyncio.fixture
async def lib_store():
    """Create a LibraryStore backed by a temporary SQLite database."""
    with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as f:
        db_path = Path(f.name)

    store = LibraryStore(db_path)
    await store.init()

    yield store

    await store.close()
    try:
        db_path.unlink()
    except OSError:
        pass


@pytest.fixture
def storage_dir():
    """Create a temporary directory for file artifacts."""
    with tempfile.TemporaryDirectory() as d:
        yield Path(d)


# ---------------------------------------------------------------------------
# Kind detection
# ---------------------------------------------------------------------------


class TestKindDetection:
    def test_detect_youtube_url(self):
        assert detect_kind(source_url="https://www.youtube.com/watch?v=abc123") == "url:youtube"
        assert detect_kind(source_url="https://youtube.com/watch?v=abc123") == "url:youtube"
        assert detect_kind(source_url="https://youtu.be/abc123") == "url:youtube"
        assert detect_kind(source_url="https://m.youtube.com/watch?v=abc123") == "url:youtube"

    def test_detect_web_url(self):
        assert detect_kind(source_url="https://example.com") == "url:web"
        assert detect_kind(source_url="http://blog.example.com/post") == "url:web"

    def test_detect_by_mime(self):
        assert detect_kind(content_type="text/plain") == "text"
        assert detect_kind(content_type="application/pdf") == "pdf"
        assert detect_kind(content_type="image/png") == "image"
        assert detect_kind(content_type="image/jpeg") == "image"
        assert detect_kind(content_type="application/zip") == "archive"

    def test_detect_by_filename(self):
        assert detect_kind(file_path="doc.txt") == "text"
        assert detect_kind(file_path="report.pdf") == "pdf"
        assert detect_kind(file_path="photo.jpg") == "image"
        assert detect_kind(file_path="icon.png") == "image"

    def test_detect_fallback(self):
        assert detect_kind(file_path="unknown.xyz") == "file"
        assert detect_kind() == "file"


class TestDetectKindParity:
    """Parity tests ensuring every extension and content type that origin/dev
    classified as text still classifies as text after the mimetypes refactor."""

    @pytest.mark.parametrize("ext,expected_kind", [
        (".txt", "text"),
        (".md", "text"),
        (".csv", "text"),
        (".json", "text"),
        (".xml", "text"),
        (".html", "text"),
        (".pdf", "pdf"),
        (".png", "image"),
        (".jpg", "image"),
        (".jpeg", "image"),
        (".gif", "image"),
        (".webp", "image"),
        (".svg", "image"),
        (".zip", "archive"),
        (".gz", "archive"),
        (".tar", "archive"),
        (".yaml", "text"),
        (".yml", "text"),
        (".toml", "text"),
        (".log", "text"),
    ])
    def test_extension_parity(self, ext: str, expected_kind: str):
        assert detect_kind(file_path=f"x{ext}") == expected_kind

    @pytest.mark.parametrize("content_type,expected_kind", [
        ("application/json", "text"),
        ("application/xml", "text"),
        ("text/xml", "text"),
        ("text/markdown", "text"),
        ("text/csv", "text"),
        ("text/html", "text"),
        ("text/plain", "text"),
    ])
    def test_content_type_parity(self, content_type: str, expected_kind: str):
        assert detect_kind(content_type=content_type) == expected_kind


# ---------------------------------------------------------------------------
# LibraryStore
# ---------------------------------------------------------------------------


class TestLibraryStore:
    @pytest.mark.asyncio
    async def test_create_and_get_item(self, lib_store):
        item_id = await lib_store.create_item(
            kind="text",
            title="test.txt",
            source_url="",
            storage_path="/tmp/test.txt",
            size_bytes=42,
        )
        assert item_id

        item = await lib_store.get_item(item_id)
        assert item is not None
        assert item["kind"] == "text"
        assert item["title"] == "test.txt"
        assert item["status"] == "pending"
        assert item["bytes"] == 42

    @pytest.mark.asyncio
    async def test_get_nonexistent_item(self, lib_store):
        item = await lib_store.get_item("nonexistent")
        assert item is None

    @pytest.mark.asyncio
    async def test_list_items(self, lib_store):
        id1 = await lib_store.create_item(kind="text", title="a.txt")
        id2 = await lib_store.create_item(kind="pdf", title="b.pdf")
        id3 = await lib_store.create_item(kind="image", title="c.png")

        items = await lib_store.list_items()
        assert len(items) == 3

        text_items = await lib_store.list_items(kind="text")
        assert len(text_items) == 1
        assert text_items[0]["title"] == "a.txt"

        assert len(await lib_store.list_items(status="pending")) == 3
        assert len(await lib_store.list_items(status="ready")) == 0

    @pytest.mark.asyncio
    async def test_update_item(self, lib_store):
        item_id = await lib_store.create_item(kind="text", title="old")
        await lib_store.update_item(item_id, title="new", status="ready")

        item = await lib_store.get_item(item_id)
        assert item["title"] == "new"
        assert item["status"] == "ready"

    @pytest.mark.asyncio
    async def test_update_item_meta(self, lib_store):
        item_id = await lib_store.create_item(kind="text", title="test")
        await lib_store.update_item(item_id, meta_json={"preview": "hello"})

        item = await lib_store.get_item(item_id)
        meta = json.loads(item["meta_json"])
        assert meta["preview"] == "hello"

    @pytest.mark.asyncio
    async def test_update_invalid_status(self, lib_store):
        item_id = await lib_store.create_item(kind="text", title="test")
        with pytest.raises(ValueError):
            await lib_store.update_item_status(item_id, "invalid_status")

    @pytest.mark.asyncio
    async def test_delete_item(self, lib_store):
        item_id = await lib_store.create_item(kind="text", title="test")
        item = await lib_store.get_item(item_id)
        assert item is not None

        await lib_store.delete_item(item_id)
        item = await lib_store.get_item(item_id)
        assert item is None

    @pytest.mark.asyncio
    async def test_artifacts(self, lib_store):
        item_id = await lib_store.create_item(kind="text", title="test")
        art_id = await lib_store.add_artifact(item_id, kind="text", path="/tmp/test.txt")

        artifacts = await lib_store.get_artifacts(item_id)
        assert len(artifacts) == 1
        assert artifacts[0]["kind"] == "text"

        await lib_store.delete_artifact(art_id)
        assert len(await lib_store.get_artifacts(item_id)) == 0

    @pytest.mark.asyncio
    async def test_cascade_delete_artifacts(self, lib_store):
        item_id = await lib_store.create_item(kind="text", title="test")
        await lib_store.add_artifact(item_id, kind="text", path="/tmp/a.txt")
        await lib_store.add_artifact(item_id, kind="thumbnail", path="/tmp/thumb.jpg")

        await lib_store.delete_item(item_id)
        assert len(await lib_store.get_artifacts(item_id)) == 0

    @pytest.mark.asyncio
    async def test_jobs(self, lib_store):
        item_id = await lib_store.create_item(kind="text", title="test")
        job_id = await lib_store.create_job(item_id, "ingest")

        job = await lib_store.get_job(job_id)
        assert job is not None
        assert job["stage"] == "ingest"
        assert job["state"] == "queued"

        await lib_store.update_job(job_id, state="done")
        job = await lib_store.get_job(job_id)
        assert job["state"] == "done"


# ---------------------------------------------------------------------------
# Pipeline processors
# ---------------------------------------------------------------------------


class TestFileProcessor:
    @pytest.mark.asyncio
    async def test_process_existing_file(self, lib_store, storage_dir):
        file_path = storage_dir / "test.txt"
        file_path.write_text("hello world")

        item_id = await lib_store.create_item(
            kind="file", title="test.txt", storage_path=str(file_path)
        )
        item = await lib_store.get_item(item_id)

        proc = FileProcessor(lib_store, storage_dir)
        artifacts = await proc.process(item)
        assert len(artifacts) == 1
        assert artifacts[0]["kind"] == "metadata"

    @pytest.mark.asyncio
    async def test_process_missing_file(self, lib_store, storage_dir):
        item_id = await lib_store.create_item(
            kind="file", title="missing.txt", storage_path="/nonexistent/file.txt"
        )
        item = await lib_store.get_item(item_id)

        proc = FileProcessor(lib_store, storage_dir)
        artifacts = await proc.process(item)
        assert len(artifacts) == 0


class TestTextProcessor:
    @pytest.mark.asyncio
    async def test_extract_text(self, lib_store, storage_dir):
        file_path = storage_dir / "notes.txt"
        file_path.write_text("line one\nline two\nline three")

        item_id = await lib_store.create_item(
            kind="text", title="notes.txt", storage_path=str(file_path)
        )
        item = await lib_store.get_item(item_id)

        proc = TextProcessor(lib_store, storage_dir)
        artifacts = await proc.process(item)
        assert len(artifacts) == 1
        assert artifacts[0]["kind"] == "text"
        assert artifacts[0]["meta"]["line_count"] == 3
        assert artifacts[0]["meta"]["char_count"] == 28

        text_path = Path(artifacts[0]["path"])
        assert text_path.exists()
        assert "line one" in text_path.read_text()

    @pytest.mark.asyncio
    async def test_text_auto_title(self, lib_store, storage_dir):
        file_path = storage_dir / "notes.txt"
        file_path.write_text("My Title\nmore content here")

        item_id = await lib_store.create_item(
            kind="text", title="", storage_path=str(file_path)
        )
        item = await lib_store.get_item(item_id)

        proc = TextProcessor(lib_store, storage_dir)
        await proc.process(item)

        updated = await lib_store.get_item(item_id)
        assert updated["title"] == "My Title"

    @pytest.mark.asyncio
    async def test_text_preview(self, lib_store, storage_dir):
        file_path = storage_dir / "long.txt"
        file_path.write_text("A" * 500)

        item_id = await lib_store.create_item(
            kind="text", title="long.txt", storage_path=str(file_path)
        )
        item = await lib_store.get_item(item_id)

        proc = TextProcessor(lib_store, storage_dir)
        await proc.process(item)

        updated = await lib_store.get_item(item_id)
        meta = json.loads(updated["meta_json"])
        assert "preview" in meta
        assert len(meta["preview"]) == 200


class TestPdfProcessor:
    @pytest.mark.asyncio
    async def test_process_pdf(self, lib_store, storage_dir):
        file_path = storage_dir / "test.pdf"
        _create_minimal_pdf(file_path)

        item_id = await lib_store.create_item(
            kind="pdf", title="test.pdf", storage_path=str(file_path)
        )
        item = await lib_store.get_item(item_id)

        proc = PdfProcessor(lib_store, storage_dir)
        artifacts = await proc.process(item)

        meta_artifacts = [a for a in artifacts if a["kind"] == "metadata"]
        assert len(meta_artifacts) >= 1
        assert meta_artifacts[0]["meta"]["page_count"] >= 0

    @pytest.mark.asyncio
    async def test_process_missing_pdf(self, lib_store, storage_dir):
        item_id = await lib_store.create_item(
            kind="pdf", title="missing.pdf", storage_path="/nonexistent/file.pdf"
        )
        item = await lib_store.get_item(item_id)

        proc = PdfProcessor(lib_store, storage_dir)
        artifacts = await proc.process(item)
        assert len(artifacts) == 0

    @pytest.mark.asyncio
    async def test_process_pdf_extracts_text(self, lib_store, storage_dir):
        """RED-FIRST: PDF with text content must extract text artifact.
        Currently FAILS because pypdf is not a declared dependency."""
        fixture_path = Path(__file__).parent / "fixtures" / "test_with_text.pdf"
        file_path = storage_dir / "test_with_text.pdf"
        file_path.write_bytes(fixture_path.read_bytes())

        item_id = await lib_store.create_item(
            kind="pdf", title="test_with_text.pdf", storage_path=str(file_path)
        )
        item = await lib_store.get_item(item_id)

        proc = PdfProcessor(lib_store, storage_dir)
        artifacts = await proc.process(item)

        # Should produce a text artifact with extracted content
        text_artifacts = [a for a in artifacts if a["kind"] == "text"]
        assert len(text_artifacts) == 1, (
            f"Expected 1 text artifact, got {len(text_artifacts)}. "
            f"Artifacts: {[a['kind'] for a in artifacts]}"
        )
        text_path = Path(text_artifacts[0]["path"])
        assert text_path.exists()
        content = text_path.read_text()
        assert "Hello World from test PDF" in content
        assert "extractable text" in content

    @pytest.mark.asyncio
    async def test_process_pdf_import_error_fails_item(self, lib_store, storage_dir):
        """RED-FIRST: When pypdf is missing, PDF processor must fail the item
        (status=error with message), not mark it ready with empty text."""
        from unittest.mock import patch

        file_path = storage_dir / "test.pdf"
        _create_minimal_pdf(file_path)

        item_id = await lib_store.create_item(
            kind="pdf", title="test.pdf", storage_path=str(file_path)
        )
        item = await lib_store.get_item(item_id)

        # Force ImportError by patching the import inside PdfProcessor.process
        with patch.dict("sys.modules", {"pypdf": None}):
            proc = PdfProcessor(lib_store, storage_dir)
            with pytest.raises(ModuleNotFoundError):
                await proc.process(item)

        # The exception propagates to run_pipeline which marks item as error
        # This test verifies the processor no longer swallows ImportError

    @staticmethod
    def _write_pdf(path: Path, content: bytes, page_filter: bytes) -> None:
        """A one-page PDF whose page stream is ``content``, stored under ``page_filter``."""
        objs = [
            b"<</Type/Catalog/Pages 2 0 R>>",
            b"<</Type/Pages/Kids[3 0 R]/Count 1>>",
            b"<</Type/Page/Parent 2 0 R/MediaBox[0 0 300 300]/Contents 4 0 R"
            b"/Resources<</Font<</F1 5 0 R>>>>>>",
            b"<</Length %d%s>>stream\n%s\nendstream" % (len(content), page_filter, content),
            b"<</Type/Font/Subtype/Type1/BaseFont/Helvetica>>",
        ]
        out, offsets = b"%PDF-1.4\n", []
        for number, obj in enumerate(objs, 1):
            offsets.append(len(out))
            out += b"%d 0 obj%sendobj\n" % (number, obj)
        start = len(out)
        out += b"xref\n0 6\n0000000000 65535 f \n"
        out += b"".join(b"%010d 00000 n \n" % offset for offset in offsets)
        out += b"trailer<</Size 6/Root 1 0 R>>\nstartxref\n%d\n%%%%EOF" % start
        path.write_bytes(out)

    @pytest.mark.asyncio
    async def test_pdf_with_a_short_filter_name_on_the_page_says_why(self, lib_store, storage_dir):
        """pypdf 7 refuses /A85 on a page stream; the item says so instead of
        the generic "Pipeline failed for kind=pdf"."""
        import base64

        text = b"BT /F1 12 Tf 20 100 Td (Hello) Tj ET"
        file_path = storage_dir / "short.pdf"
        self._write_pdf(file_path, base64.a85encode(text) + b"~>", b"/Filter/A85")
        item_id = await lib_store.create_item(
            kind="pdf", title="short.pdf", storage_path=str(file_path)
        )

        await run_pipeline(lib_store, item_id, storage_dir)

        item = await lib_store.get_item(item_id)
        assert item["status"] == "error"
        assert "not built to the PDF standard" in json.loads(item["meta_json"])["error"]

    @pytest.mark.asyncio
    async def test_pdf_with_a_short_filter_name_on_an_inline_image_is_read(self, lib_store, storage_dir):
        """The standard allows /A85 for an image inside a page: that stays readable."""
        import base64

        image = (
            b"q 10 0 0 10 0 0 cm BI /W 2 /H 2 /CS /RGB /BPC 8 /F /A85 ID "
            + base64.a85encode(bytes(range(12))) + b"~>\nEI Q\n"
        )
        file_path = storage_dir / "inline.pdf"
        self._write_pdf(
            file_path,
            b"BT /F1 12 Tf 20 100 Td (Before) Tj ET\n" + image
            + b"BT /F1 12 Tf 20 50 Td (After) Tj ET",
            b"",
        )
        item_id = await lib_store.create_item(
            kind="pdf", title="inline.pdf", storage_path=str(file_path)
        )

        await run_pipeline(lib_store, item_id, storage_dir)

        assert (await lib_store.get_item(item_id))["status"] == "ready"
        written = (storage_dir / "text" / f"{item_id}_pdf.txt").read_text()
        assert "Before" in written and "After" in written


class TestImageProcessor:
    @pytest.mark.asyncio
    async def test_process_image(self, lib_store, storage_dir):
        file_path = storage_dir / "test.png"
        _create_test_image(file_path)

        item_id = await lib_store.create_item(
            kind="image", title="test.png", storage_path=str(file_path)
        )
        item = await lib_store.get_item(item_id)

        proc = ImageProcessor(lib_store, storage_dir)
        artifacts = await proc.process(item)

        kinds = {a["kind"] for a in artifacts}
        assert "metadata" in kinds
        assert "thumbnail" in kinds

        thumb_art = [a for a in artifacts if a["kind"] == "thumbnail"][0]
        assert Path(thumb_art["path"]).exists()

    @pytest.mark.asyncio
    async def test_process_missing_image(self, lib_store, storage_dir):
        item_id = await lib_store.create_item(
            kind="image", title="missing.png", storage_path="/nonexistent/file.png"
        )
        item = await lib_store.get_item(item_id)

        proc = ImageProcessor(lib_store, storage_dir)
        artifacts = await proc.process(item)
        assert len(artifacts) == 0

    @pytest.mark.asyncio
    async def test_process_pa_mode_image(self, lib_store, storage_dir):
        """RED-FIRST: a PA-mode (palette + alpha) image must convert to JPEG
        without raising, producing a thumbnail artifact."""
        from PIL import Image

        file_path = storage_dir / "test_pa.tiff"
        img = Image.new("PA", (100, 50), color=(128, 255))
        img.save(file_path, format="TIFF")

        item_id = await lib_store.create_item(
            kind="image", title="test_pa.tiff", storage_path=str(file_path)
        )
        item = await lib_store.get_item(item_id)

        proc = ImageProcessor(lib_store, storage_dir)
        artifacts = await proc.process(item)

        kinds = {a["kind"] for a in artifacts}
        assert "thumbnail" in kinds, (
            f"PA-mode image should produce a thumbnail, got kinds: {kinds}"
        )
        thumb_art = [a for a in artifacts if a["kind"] == "thumbnail"][0]
        assert Path(thumb_art["path"]).exists()

    @pytest.mark.asyncio
    async def test_process_la_mode_image(self, lib_store, storage_dir):
        """RED-FIRST: an LA-mode (grayscale + alpha) PNG must convert to JPEG
        without raising, producing a thumbnail artifact."""
        from PIL import Image

        file_path = storage_dir / "test_la.png"
        img = Image.new("LA", (100, 50), color=(128, 255))
        img.save(file_path, format="PNG")

        item_id = await lib_store.create_item(
            kind="image", title="test_la.png", storage_path=str(file_path)
        )
        item = await lib_store.get_item(item_id)

        proc = ImageProcessor(lib_store, storage_dir)
        artifacts = await proc.process(item)

        kinds = {a["kind"] for a in artifacts}
        assert "thumbnail" in kinds, (
            f"LA-mode image should produce a thumbnail, got kinds: {kinds}"
        )


# ---------------------------------------------------------------------------
# run_pipeline
# ---------------------------------------------------------------------------


class TestYamlLogExtraction:
    @pytest.mark.asyncio
    async def test_yaml_file_extracts_text(self, lib_store, storage_dir):
        file_path = storage_dir / "config.yaml"
        file_path.write_text("key: value\nport: 8080\n")

        kind = detect_kind(file_path=str(file_path))

        item_id = await lib_store.create_item(
            kind=kind, title="config.yaml", storage_path=str(file_path)
        )
        await run_pipeline(lib_store, item_id, storage_dir)

        item = await lib_store.get_item(item_id)
        assert item["status"] == "ready"

        artifacts = await lib_store.get_artifacts(item_id)
        artifact_kinds = {a["kind"] for a in artifacts}
        assert "text" in artifact_kinds

        text_artifacts = [a for a in artifacts if a["kind"] == "text"]
        assert len(text_artifacts) == 1
        assert "key: value" in Path(text_artifacts[0]["path"]).read_text()

    @pytest.mark.asyncio
    async def test_log_file_extracts_text(self, lib_store, storage_dir):
        file_path = storage_dir / "app.log"
        file_path.write_text("2026-01-01 INFO started\n")

        kind = detect_kind(file_path=str(file_path))

        item_id = await lib_store.create_item(
            kind=kind, title="app.log", storage_path=str(file_path)
        )
        await run_pipeline(lib_store, item_id, storage_dir)

        item = await lib_store.get_item(item_id)
        assert item["status"] == "ready"

        artifacts = await lib_store.get_artifacts(item_id)
        artifact_kinds = {a["kind"] for a in artifacts}
        assert "text" in artifact_kinds

        text_artifacts = [a for a in artifacts if a["kind"] == "text"]
        assert len(text_artifacts) == 1
        assert "started" in Path(text_artifacts[0]["path"]).read_text()


class TestRunPipeline:
    @pytest.mark.asyncio
    async def test_pipeline_text(self, lib_store, storage_dir):
        file_path = storage_dir / "notes.txt"
        file_path.write_text("sample content")

        item_id = await lib_store.create_item(
            kind="text", title="notes.txt", storage_path=str(file_path)
        )
        await run_pipeline(lib_store, item_id, storage_dir)

        item = await lib_store.get_item(item_id)
        assert item["status"] == "ready"

        artifacts = await lib_store.get_artifacts(item_id)
        artifact_kinds = {a["kind"] for a in artifacts}
        assert "metadata" in artifact_kinds
        assert "text" in artifact_kinds

    @pytest.mark.asyncio
    async def test_pipeline_file(self, lib_store, storage_dir):
        file_path = storage_dir / "unknown.xyz"
        file_path.write_text("raw data")

        item_id = await lib_store.create_item(
            kind="file", title="unknown.xyz", storage_path=str(file_path)
        )
        await run_pipeline(lib_store, item_id, storage_dir)

        item = await lib_store.get_item(item_id)
        assert item["status"] == "ready"

    @pytest.mark.asyncio
    async def test_pipeline_error_status(self, lib_store, storage_dir):
        item_id = await lib_store.create_item(
            kind="file", title="missing.txt", storage_path="/missing/file.txt"
        )
        await run_pipeline(lib_store, item_id, storage_dir)
        item = await lib_store.get_item(item_id)
        assert item["status"] == "error"


# ---------------------------------------------------------------------------
# YouTube processor
# ---------------------------------------------------------------------------


class TestYouTubeProcessor:
    @pytest.mark.asyncio
    async def test_process_youtube_url(self, lib_store, storage_dir):
        """YouTube processor fetches metadata, transcript, chapters."""
        item_id = await lib_store.create_item(
            kind="url:youtube",
            source_url="https://youtube.com/watch?v=test123",
        )
        item = await lib_store.get_item(item_id)

        mock_result = {
            "title": "Test Video",
            "author": "TestChannel",
            "content": "This is a transcript.",
            "thumbnail": None,
            "metadata": {
                "video_id": "test123",
                "channel": "TestChannel",
                "duration": 120,
                "views": 1000,
                "upload_date": "20260101",
                "chapters": [
                    {"start_time": 0, "title": "Intro"},
                    {"start_time": 60, "title": "Main"},
                ],
            },
        }

        from unittest.mock import patch
        with patch(
            "tinyagentos.knowledge_fetchers.youtube.fetch",
            _async_return(mock_result),
        ):
            proc = YouTubeProcessor(lib_store, storage_dir)
            artifacts = await proc.process(item)

        kinds = {a["kind"] for a in artifacts}
        assert "metadata" in kinds
        assert "transcript" in kinds
        assert "chapters" in kinds

        updated = await lib_store.get_item(item_id)
        meta = json.loads(updated["meta_json"])
        assert meta["video_id"] == "test123"
        assert meta["channel"] == "TestChannel"

    @pytest.mark.asyncio
    async def test_process_youtube_url_no_source(self, lib_store, storage_dir):
        """YouTube processor returns empty when source_url is missing."""
        item_id = await lib_store.create_item(
            kind="url:youtube", source_url="", title="",
        )
        item = await lib_store.get_item(item_id)

        proc = YouTubeProcessor(lib_store, storage_dir)
        artifacts = await proc.process(item)
        assert artifacts == []

    @pytest.mark.asyncio
    async def test_youtube_pipeline_integration(self, lib_store, storage_dir):
        """run_pipeline routes url:youtube items to YouTubeProcessor."""
        item_id = await lib_store.create_item(
            kind="url:youtube",
            source_url="https://youtube.com/watch?v=pipeline-test",
        )

        mock_result = {
            "title": "Pipeline Video",
            "author": "PipelineChannel",
            "content": "Pipeline transcript.",
            "thumbnail": None,
            "metadata": {
                "video_id": "pipeline-test",
                "channel": "PipelineChannel",
            },
        }

        from unittest.mock import patch
        with patch(
            "tinyagentos.knowledge_fetchers.youtube.fetch",
            _async_return(mock_result),
        ):
            await run_pipeline(lib_store, item_id, storage_dir)

        item = await lib_store.get_item(item_id)
        assert item["status"] == "ready"

        artifacts = await lib_store.get_artifacts(item_id)
        artifact_kinds = {a["kind"] for a in artifacts}
        assert "metadata" in artifact_kinds
        assert "transcript" in artifact_kinds


# ---------------------------------------------------------------------------
# Web processor
# ---------------------------------------------------------------------------


class TestWebProcessor:
    @pytest.mark.asyncio
    async def test_process_web_url(self, lib_store, storage_dir):
        """Web processor fetches HTML, extracts text, stores artifacts."""
        html = (
            "<html><head><title>Test Page</title></head>"
            "<body><article><p>This is the main article text "
            "with enough content to pass the readability minimum "
            "character count for extraction purposes now.</p>"
            "<p>Second paragraph with more detailed content about "
            "the topic being discussed on this test page.</p></article></body>"
            "</html>"
        )

        item_id = await lib_store.create_item(
            kind="url:web",
            source_url="https://example.com/article",
            title="",
        )
        item = await lib_store.get_item(item_id)

        proc = WebProcessor(lib_store, storage_dir)

        mock_resp = _mock_httpx_response(html, 200)
        from unittest.mock import patch
        with (
            patch("httpx.AsyncClient") as mock_client_cls,
            patch(
                "tinyagentos.routes.desktop_browser.ssrf.validate_url_or_raise",
            ),
        ):
            mock_client_cls.return_value.__aenter__.return_value.stream = (
                _mock_stream_callable(mock_resp)
            )
            artifacts = await proc.process(item)

        kinds = {a["kind"] for a in artifacts}
        assert "metadata" in kinds
        assert "text" in kinds

        text_artifacts = [a for a in artifacts if a["kind"] == "text"]
        assert len(text_artifacts) == 1
        text_path = Path(text_artifacts[0]["path"])
        assert text_path.exists()

        updated = await lib_store.get_item(item_id)
        meta = json.loads(updated["meta_json"])
        assert "preview" in meta

    @pytest.mark.asyncio
    async def test_process_web_url_no_source(self, lib_store, storage_dir):
        """Web processor returns empty when source_url is missing."""
        item_id = await lib_store.create_item(
            kind="url:web", source_url="", title="",
        )
        item = await lib_store.get_item(item_id)

        proc = WebProcessor(lib_store, storage_dir)
        artifacts = await proc.process(item)
        assert artifacts == []

    @pytest.mark.asyncio
    async def test_web_extracts_title_from_html(self, lib_store, storage_dir):
        """Web processor auto-titles from <title> tag when item has no title."""
        html = (
            "<html><head><title>Auto Title Here</title></head>"
            "<body><article><p>This article has enough text content "
            "to ensure that the readability extractor returns a full "
            "result instead of falling back to the simple tag stripper "
            "which would otherwise happen for very short pages.</p></article>"
            "</body></html>"
        )

        item_id = await lib_store.create_item(
            kind="url:web",
            source_url="https://example.com/titled",
            title="https://example.com/titled",
        )
        item = await lib_store.get_item(item_id)

        proc = WebProcessor(lib_store, storage_dir)

        mock_resp = _mock_httpx_response(html, 200)
        from unittest.mock import patch
        with (
            patch("httpx.AsyncClient") as mock_client_cls,
            patch(
                "tinyagentos.routes.desktop_browser.ssrf.validate_url_or_raise",
            ),
        ):
            mock_client_cls.return_value.__aenter__.return_value.stream = (
                _mock_stream_callable(mock_resp)
            )
            await proc.process(item)

        updated = await lib_store.get_item(item_id)
        assert "Auto Title Here" in updated["title"]

    @pytest.mark.asyncio
    async def test_web_pipeline_integration(self, lib_store, storage_dir):
        """run_pipeline routes url:web items to WebProcessor."""
        html = (
            "<html><head><title>Pipeline Web</title></head>"
            "<body><p>Pipeline test content that is sufficiently "
            "long to pass the readability minimum character count."
            "</p></body></html>"
        )

        item_id = await lib_store.create_item(
            kind="url:web",
            source_url="https://example.com/pipeline-web",
        )

        mock_resp = _mock_httpx_response(html, 200)
        from unittest.mock import patch
        with (
            patch("httpx.AsyncClient") as mock_client_cls,
            patch(
                "tinyagentos.routes.desktop_browser.ssrf.validate_url_or_raise",
            ),
        ):
            mock_client_cls.return_value.__aenter__.return_value.stream = (
                _mock_stream_callable(mock_resp)
            )
            await run_pipeline(lib_store, item_id, storage_dir)

        item = await lib_store.get_item(item_id)
        assert item["status"] == "ready"

        artifacts = await lib_store.get_artifacts(item_id)
        artifact_kinds = {a["kind"] for a in artifacts}
        assert "metadata" in artifact_kinds
        assert "text" in artifact_kinds

    # -- SSRF, size cap, content-type, and redirect tests — these test
    #    actual guard paths rather than patching them out.

    @pytest.mark.asyncio
    async def test_web_ssrf_block_loopback(self, lib_store, storage_dir):
        """validate_url_or_raise blocks loopback addresses."""
        from tinyagentos.routes.desktop_browser.ssrf import (
            SsrfBlockedError,
            validate_url_or_raise,
        )
        import pytest as _pytest
        with _pytest.raises(SsrfBlockedError):
            validate_url_or_raise("http://127.0.0.1:8080/")

    @pytest.mark.asyncio
    async def test_web_ssrf_block_private(self, lib_store, storage_dir):
        """validate_url_or_raise blocks RFC1918 private addresses."""
        from tinyagentos.routes.desktop_browser.ssrf import (
            SsrfBlockedError,
            validate_url_or_raise,
        )
        import pytest as _pytest
        with _pytest.raises(SsrfBlockedError):
            validate_url_or_raise("http://10.0.0.1/admin")

    @pytest.mark.asyncio
    async def test_web_redirect_hop_validated(self, lib_store, storage_dir):
        """Each redirect hop passes through validate_url_or_raise."""
        from tinyagentos.routes.desktop_browser.ssrf import (
            SsrfBlockedError,
            validate_url_or_raise,
        )
        from unittest.mock import patch, MagicMock, AsyncMock
        import pytest as _pytest

        html = "<html><p>Redirected content that is long enough for readability extraction now.</p></html>"
        item_id = await lib_store.create_item(
            kind="url:web",
            source_url="https://safe.example.com/page",
        )
        item = await lib_store.get_item(item_id)
        proc = WebProcessor(lib_store, storage_dir)

        # Simulate one redirect: safe → safe
        mock_resp1 = MagicMock()
        mock_resp1.status_code = 302
        mock_resp1.headers = {"location": "https://safe.example.com/real", "content-type": "text/html"}
        mock_resp1.is_redirect = True

        mock_resp2 = _mock_httpx_response(html, 200)

        mock_client = MagicMock()
        mock_client.__aenter__ = AsyncMock(return_value=mock_client)
        mock_client.__aexit__ = AsyncMock(return_value=None)
        mock_client.stream = MagicMock(
            side_effect=[_mock_stream_ctx(mock_resp1), _mock_stream_ctx(mock_resp2)]
        )

        with (
            patch("httpx.AsyncClient", return_value=mock_client),
            patch(
                "tinyagentos.routes.desktop_browser.ssrf.validate_url_or_raise",
            ) as mock_validate,
        ):
            artifacts = await proc.process(item)

        # Both hops should have been validated
        assert mock_validate.call_count == 2

    @pytest.mark.asyncio
    async def test_web_redirect_reuses_single_guarded_client(self, lib_store, storage_dir):
        """One `guarded_async_client()` call must serve every hop of a
        multi-hop redirect chain — not a fresh client (pool, SSL context,
        pinned backend) built and torn down on each hop."""
        from unittest.mock import patch, MagicMock, AsyncMock
        import tinyagentos.routes.desktop_browser.ssrf as ssrf_mod

        html = "<html><p>Final hop content, long enough to pass the readability minimum threshold for extraction.</p></html>"
        item_id = await lib_store.create_item(
            kind="url:web",
            source_url="https://safe.example.com/start",
        )
        item = await lib_store.get_item(item_id)
        proc = WebProcessor(lib_store, storage_dir)

        # Two redirects then a final 200: 3 hops total.
        mock_resp1 = MagicMock()
        mock_resp1.status_code = 302
        mock_resp1.headers = {"location": "https://safe.example.com/hop1"}
        mock_resp1.is_redirect = True

        mock_resp2 = MagicMock()
        mock_resp2.status_code = 302
        mock_resp2.headers = {"location": "https://safe.example.com/final"}
        mock_resp2.is_redirect = True

        mock_resp3 = _mock_httpx_response(html, 200)

        mock_client = MagicMock()
        mock_client.__aenter__ = AsyncMock(return_value=mock_client)
        mock_client.__aexit__ = AsyncMock(return_value=None)
        mock_client.stream = MagicMock(
            side_effect=[
                _mock_stream_ctx(mock_resp1),
                _mock_stream_ctx(mock_resp2),
                _mock_stream_ctx(mock_resp3),
            ]
        )

        counting = MagicMock(side_effect=lambda *a, **kw: mock_client)

        with (
            patch.object(ssrf_mod, "guarded_async_client", counting),
            patch.object(ssrf_mod, "validate_url_or_raise"),
        ):
            await proc.process(item)

        assert counting.call_count == 1, (
            f"guarded_async_client entered {counting.call_count} times "
            "for a 3-hop fetch — it must be entered exactly once and reused "
            "across every redirect hop"
        )

    @pytest.mark.asyncio
    async def test_web_size_cap(self, lib_store, storage_dir):
        """Responses exceeding the size cap raise ValueError."""
        from unittest.mock import patch, MagicMock
        import pytest as _pytest

        html = "x" * 1000  # small content
        item_id = await lib_store.create_item(
            kind="url:web",
            source_url="https://example.com/huge",
        )
        item = await lib_store.get_item(item_id)
        proc = WebProcessor(lib_store, storage_dir)

        # Override cap to a tiny value for test speed
        proc._MAX_WEB_BYTES = 100

        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.headers = {"content-type": "text/html; charset=utf-8"}
        mock_resp.encoding = "utf-8"

        async def _aiter_bytes_oversized(_chunk_size=8192):
            yield b"x" * 200

        mock_resp.aiter_bytes = _aiter_bytes_oversized

        with (
            patch("httpx.AsyncClient") as mock_client_cls,
            patch(
                "tinyagentos.routes.desktop_browser.ssrf.validate_url_or_raise",
            ),
        ):
            mock_client_cls.return_value.__aenter__.return_value.stream = (
                _mock_stream_callable(mock_resp)
            )
            with _pytest.raises(ValueError, match="exceeds"):
                await proc.process(item)

    @pytest.mark.asyncio
    async def test_web_content_type_gate(self, lib_store, storage_dir):
        """Non-text/* content types raise ValueError."""
        from unittest.mock import patch, MagicMock
        import pytest as _pytest

        item_id = await lib_store.create_item(
            kind="url:web",
            source_url="https://example.com/video.mp4",
        )
        item = await lib_store.get_item(item_id)
        proc = WebProcessor(lib_store, storage_dir)

        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.headers = {"content-type": "video/mp4"}

        with (
            patch("httpx.AsyncClient") as mock_client_cls,
            patch(
                "tinyagentos.routes.desktop_browser.ssrf.validate_url_or_raise",
            ),
        ):
            mock_client_cls.return_value.__aenter__.return_value.stream = (
                _mock_stream_callable(mock_resp)
            )
            with _pytest.raises(ValueError, match="Non-text content-type"):
                await proc.process(item)


# ---------------------------------------------------------------------------
# Readability extraction (R2-13)
# ---------------------------------------------------------------------------


class TestExtractReadableText:
    """Verify _extract_readable_text handles entities, `>` in attributes,
    and short articles (no length threshold)."""

    def test_gt_in_attribute_is_handled(self):
        """`>` inside an HTML attribute must not break tag stripping."""
        html = '<a title="x > y">text</a>'
        assert _extract_readable_text(html) == "text"

    def test_html_entities_are_unescaped(self):
        """HTML entities like &amp; must be unescaped to their character form."""
        assert _extract_readable_text("&amp;") == "&"

    def test_short_article_not_dropped_by_length_threshold(self):
        """A 50-char article must be kept, not dropped by a length threshold."""
        article = "Tom &amp; Jerry have exactly fifty chars in text end!!"
        assert len(article.replace("&amp;", "&")) == 50
        html = f"<html><body><article>{article}</article></body></html>"
        result = _extract_readable_text(html)
        assert result == "Tom & Jerry have exactly fifty chars in text end!!"


# ---------------------------------------------------------------------------
# Collections handoff
# ---------------------------------------------------------------------------


class TestCollectionsHandoff:
    @pytest.mark.asyncio
    async def test_handoff_files_copied(self, lib_store, storage_dir):
        """Text artifacts are copied to collections dir even without qmd;
        returns 0 when qmd is unreachable (no silent ImportError success)."""
        file_path = storage_dir / "notes.txt"
        file_path.write_text("content for collections")

        item_id = await lib_store.create_item(
            kind="text", title="notes.txt", storage_path=str(file_path)
        )
        item = await lib_store.get_item(item_id)

        proc = TextProcessor(lib_store, storage_dir)
        await proc.process(item)

        collections_dir = storage_dir / "collections"
        count = await handoff_to_collections(lib_store, item_id, collections_dir)

        # Files copied but no qmd → 0 indexed
        assert count == 0

        # Verify files were still copied to collections dir
        item_dir = collections_dir / item_id
        assert item_dir.exists()
        text_files = list(item_dir.glob("*.txt"))
        assert len(text_files) >= 1
        assert "content for collections" in text_files[0].read_text()

    @pytest.mark.asyncio
    async def test_handoff_with_qmd(self, lib_store, storage_dir):
        """Handoff indexes into taosmd when the API is reachable."""
        from unittest.mock import AsyncMock, patch

        file_path = storage_dir / "notes.txt"
        file_path.write_text("hello from library")

        item_id = await lib_store.create_item(
            kind="text", title="notes.txt", storage_path=str(file_path)
        )
        item = await lib_store.get_item(item_id)

        proc = TextProcessor(lib_store, storage_dir)
        await proc.process(item)

        collections_dir = storage_dir / "collections"
        taosmd_url = "http://localhost:17900"
        taosmd_token = "test-admin-token"

        # Mock httpx.AsyncClient to simulate a working taosmd
        from unittest.mock import AsyncMock, MagicMock

        mock_client = MagicMock()
        mock_client.__aenter__ = AsyncMock(return_value=mock_client)
        mock_client.__aexit__ = AsyncMock(return_value=None)

        # POST /collections → nested response shape (taosmd 0.4.0)
        mock_create_resp = MagicMock()
        mock_create_resp.status_code = 200
        mock_create_resp.json.return_value = {"collection": {"id": "coll-123"}}

        # POST /collections/{id}/index → 202 (no body)
        mock_index_resp = MagicMock()
        mock_index_resp.status_code = 202

        # POST /collections/{id}/link → 200
        mock_link_resp = MagicMock()
        mock_link_resp.status_code = 200

        # GET /collections/{id} → nested shape (taosmd 0.4.0), status=ready with stats
        mock_poll_resp = MagicMock()
        mock_poll_resp.status_code = 200
        mock_poll_resp.json.return_value = {
            "collection": {
                "status": "ready",
                "stats": {
                    "files_indexed": 1,
                    "files_total": 1,
                    "chunks_ingested": 3,
                    "chunks_skipped": 0,
                },
            },
        }

        mock_client.post = AsyncMock(
            side_effect=[mock_create_resp, mock_index_resp, mock_link_resp]
        )
        mock_client.get = AsyncMock(return_value=mock_poll_resp)

        with patch("httpx.AsyncClient", return_value=mock_client):
            count = await handoff_to_collections(
                lib_store, item_id, collections_dir,
                taosmd_url=taosmd_url,
                taosmd_admin_token=taosmd_token,
            )

        assert count == 1  # One file indexed per stats

        # Verify request sequence — create → index → link
        assert mock_client.post.call_count == 3
        post_calls = [c.args[0] for c in mock_client.post.call_args_list]
        assert post_calls[0] == f"{taosmd_url}/collections"
        assert post_calls[1] == f"{taosmd_url}/collections/coll-123/index"
        assert post_calls[2] == f"{taosmd_url}/collections/coll-123/link"

        # Verify POST /collections body contains required fields
        create_kwargs = mock_client.post.call_args_list[0].kwargs
        create_body = create_kwargs.get("json", {})
        assert create_body["name"] == f"library-{item_id[:12]}"
        assert create_body["kind"] == "mixed"
        assert create_body["source_path"] == str(collections_dir / item_id)

        # Verify poll GET called
        mock_client.get.assert_called_once_with(
            f"{taosmd_url}/collections/coll-123",
            headers={"Authorization": f"Bearer {taosmd_token}"},
        )


# ---------------------------------------------------------------------------
# API routes
# ---------------------------------------------------------------------------


class TestLibraryRoutes:
    @pytest.mark.asyncio
    async def test_library_page_gone(self, client):
        """The server-rendered /library page was dropped (fold 6) —
        the Library UI is the React desktop app."""
        resp = await client.get("/library")
        assert resp.status_code == 404

    @pytest.mark.asyncio
    async def test_ingest_no_input(self, client):
        resp = await client.post("/api/library/ingest")
        assert resp.status_code == 400
        data = resp.json()
        assert "error" in data

    @pytest.mark.asyncio
    async def test_ingest_url(self, client):
        resp = await client.post("/api/library/ingest", data={"url": "https://example.com/page"})
        assert resp.status_code == 202
        data = resp.json()
        assert "item_id" in data
        assert data["status"] == "pending"

    @pytest.mark.asyncio
    async def test_ingest_file(self, client, tmp_path):
        test_file = tmp_path / "hello.txt"
        test_file.write_text("hello world")

        with open(test_file, "rb") as f:
            resp = await client.post(
                "/api/library/ingest",
                files={"file": ("hello.txt", f, "text/plain")},
            )
        assert resp.status_code == 202
        data = resp.json()
        assert "item_id" in data

    @pytest.mark.asyncio
    async def test_list_items(self, client):
        resp = await client.get("/api/library/items")
        assert resp.status_code == 200
        data = resp.json()
        assert "items" in data
        assert "count" in data

    @pytest.mark.asyncio
    async def test_get_nonexistent_item(self, client):
        resp = await client.get("/api/library/items/nonexistent")
        assert resp.status_code == 404

    @pytest.mark.asyncio
    async def test_delete_nonexistent_item(self, client):
        resp = await client.delete("/api/library/items/nonexistent")
        assert resp.status_code == 404

    @pytest.mark.asyncio
    async def test_reprocess_nonexistent_item(self, client):
        resp = await client.post("/api/library/items/nonexistent/reprocess")
        assert resp.status_code == 404

    @pytest.mark.asyncio
    async def test_ingest_and_get(self, client):
        resp = await client.post("/api/library/ingest", data={"url": "https://example.com"})
        assert resp.status_code == 202
        item_id = resp.json()["item_id"]

        resp = await client.get(f"/api/library/items/{item_id}")
        assert resp.status_code == 200
        data = resp.json()
        assert data["item"]["id"] == item_id
        assert "artifacts" in data

    @pytest.mark.asyncio
    async def test_filter_by_kind(self, client):
        await client.post("/api/library/ingest", data={"url": "https://example.com"})
        await client.post("/api/library/ingest", data={"url": "https://youtube.com/watch?v=abc"})

        resp = await client.get("/api/library/items", params={"kind": "url:youtube"})
        data = resp.json()
        for item in data["items"]:
            assert item["kind"] == "url:youtube"

    # -- Auth: all endpoints require a session (CSRF is bypassed in tests, but
    #    unauthenticated requests still hit the global auth middleware).  Test
    #    that the 6 new endpoints return 401 when no session cookie/header is
    #    present.

    @pytest.mark.asyncio
    async def test_unauth_library_endpoints(self, app):
        """All 6 library endpoints return 401 without authentication."""
        from httpx import ASGITransport, AsyncClient

        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as unauth_client:
            endpoints: list[tuple[str, str]] = [
                ("post", "/api/library/ingest"),
                ("get", "/api/library/items"),
                ("get", "/api/library/items/abc123"),
                ("delete", "/api/library/items/abc123"),
                ("post", "/api/library/items/abc123/reprocess"),
            ]
            for method, url in endpoints:
                if method == "post":
                    resp = await unauth_client.post(url, data={"url": "https://example.com"})
                elif method == "delete":
                    resp = await unauth_client.delete(url)
                else:
                    resp = await unauth_client.get(url)
                assert resp.status_code == 401, f"{method.upper()} {url} returned {resp.status_code}, expected 401"

    # -- 413: oversized upload (tested at the HTTP level in integration;
    #    ASGI transport does not propagate Content-Length to file.size)

    @pytest.mark.asyncio
    async def test_reprocess_idempotent(self, client, tmp_path):
        """Reprocessing an item deletes old artifacts first — no duplicates."""
        test_file = tmp_path / "notes.txt"
        test_file.write_text("test content")

        with open(test_file, "rb") as f:
            resp = await client.post(
                "/api/library/ingest",
                files={"file": ("notes.txt", f, "text/plain")},
            )
        assert resp.status_code == 202
        item_id = resp.json()["item_id"]

        # Wait for pipeline to finish (background task)
        import asyncio
        await asyncio.sleep(0.5)

        # Check initial artifact count
        resp = await client.get(f"/api/library/items/{item_id}")
        data = resp.json()
        initial_artifact_count = len(data["artifacts"])
        assert initial_artifact_count > 0, "Pipeline should produce artifacts"

        # First reprocess
        resp = await client.post(f"/api/library/items/{item_id}/reprocess")
        assert resp.status_code == 202
        await asyncio.sleep(0.5)

        # After first reprocess — exact same artifact count, not doubled.
        resp = await client.get(f"/api/library/items/{item_id}")
        data = resp.json()
        after_first = len(data["artifacts"])
        assert after_first == initial_artifact_count, (
            f"Reprocess should not duplicate artifacts: "
            f"initial={initial_artifact_count} after_first={after_first}"
        )
        assert data["item"].get("status") == "ready", (
            f"Item status should be ready after reprocess, got {data['item'].get('status')}"
        )

        # Second reprocess — should still work, no duplicates
        resp = await client.post(f"/api/library/items/{item_id}/reprocess")
        assert resp.status_code == 202

    @pytest.mark.asyncio
    async def test_reprocess_while_processing_returns_409(self, client, app):
        """Reprocessing an item that is already pending/processing returns 409."""
        # Ingest normally and wait for pipeline to finish
        import asyncio

        resp = await client.post(
            "/api/library/ingest",
            data={"url": "https://example.com"},
        )
        assert resp.status_code == 202
        item_id = resp.json()["item_id"]
        await asyncio.sleep(0.5)

        # Force status to "processing" to simulate an in-flight pipeline
        store = app.state.library_store
        await store.update_item_status(item_id, "processing")

        # Reprocess should be rejected
        resp = await client.post(f"/api/library/items/{item_id}/reprocess")
        assert resp.status_code == 409

    # -- Jobs endpoints --

    @pytest.mark.asyncio
    async def test_list_jobs_empty(self, client):
        resp = await client.get("/api/library/jobs")
        assert resp.status_code == 200
        data = resp.json()
        assert "jobs" in data
        assert data["jobs"] == []

    @pytest.mark.asyncio
    async def test_list_jobs_filter_by_state(self, client, app):
        """?state=error returns only error jobs, not jobs in other states."""
        resp = await client.get("/api/library/jobs")
        assert resp.status_code == 200
        store = app.state.library_store
        item_id = await store.create_item(kind="text", title="test")
        error_job_id = await store.create_job(item_id, "ingest")
        done_job_id = await store.create_job(item_id, "transcript")
        await store.update_job(error_job_id, state="error", error="boom")
        await store.update_job(done_job_id, state="done")

        resp = await client.get("/api/library/jobs", params={"state": "error"})
        assert resp.status_code == 200
        data = resp.json()
        returned_ids = {j["id"] for j in data["jobs"]}
        assert error_job_id in returned_ids
        assert done_job_id not in returned_ids

    @pytest.mark.asyncio
    async def test_retry_error_job(self, client, app):
        """POST /api/library/jobs/{id}/retry re-queues an error job."""
        resp = await client.get("/api/library/jobs")
        assert resp.status_code == 200
        store = app.state.library_store
        item_id = await store.create_item(kind="text", title="test")
        job_id = await store.create_job(item_id, "ingest")
        await store.update_job(job_id, state="error", error="boom")

        resp = await client.post(f"/api/library/jobs/{job_id}/retry")
        assert resp.status_code == 200
        data = resp.json()
        assert data["job_id"] == job_id
        assert data["status"] == "queued"

        job = await store.get_job(job_id)
        assert job["state"] == "queued"
        assert job["error"] == ""

    @pytest.mark.asyncio
    async def test_retry_unknown_job_returns_404(self, client):
        resp = await client.post("/api/library/jobs/nonexistent/retry")
        assert resp.status_code == 404

    @pytest.mark.asyncio
    async def test_retry_non_error_job_returns_409(self, client, app):
        """Retrying a job that is not in error state is rejected."""
        resp = await client.get("/api/library/jobs")
        assert resp.status_code == 200
        store = app.state.library_store
        item_id = await store.create_item(kind="text", title="test")
        job_id = await store.create_job(item_id, "ingest")
        await store.update_job(job_id, state="done")

        resp = await client.post(f"/api/library/jobs/{job_id}/retry")
        assert resp.status_code == 409


# ---------------------------------------------------------------------------
# P3: LibraryStore — rules + storage accounting
# ---------------------------------------------------------------------------


class TestLibraryStoreRules:
    @pytest.mark.asyncio
    async def test_create_and_list_rules(self, lib_store):
        rid = await lib_store.create_rule(
            source_pattern="*.youtube.com/*",
            quality="1080",
            auto_download=True,
        )
        assert rid

        rules = await lib_store.list_rules()
        assert len(rules) == 1
        assert rules[0]["source_pattern"] == "*.youtube.com/*"
        assert rules[0]["quality"] == "1080"
        assert rules[0]["auto_download"] == 1

    @pytest.mark.asyncio
    async def test_get_rule(self, lib_store):
        rid = await lib_store.create_rule(source_pattern="*.example.com/*")
        rule = await lib_store.get_rule(rid)
        assert rule is not None
        assert rule["source_pattern"] == "*.example.com/*"

        assert await lib_store.get_rule("nonexistent") is None

    @pytest.mark.asyncio
    async def test_delete_rule(self, lib_store):
        rid = await lib_store.create_rule(source_pattern="*.youtube.com/*")
        await lib_store.delete_rule(rid)
        assert len(await lib_store.list_rules()) == 0

    @pytest.mark.asyncio
    async def test_match_rules(self, lib_store):
        await lib_store.create_rule(
            source_pattern="*youtube.com/*", quality="720", auto_download=True,
        )
        await lib_store.create_rule(
            source_pattern="*vimeo.com/*", quality="1080", auto_download=False,
        )

        matched = await lib_store.match_rules("https://www.youtube.com/watch?v=abc")
        assert len(matched) == 1
        assert matched[0]["quality"] == "720"

        matched_vimeo = await lib_store.match_rules("https://vimeo.com/12345")
        assert len(matched_vimeo) == 1

        matched_none = await lib_store.match_rules("https://example.com")
        assert len(matched_none) == 0

    @pytest.mark.asyncio
    async def test_match_rules_disabled_ignored(self, lib_store):
        rid = await lib_store.create_rule(
            source_pattern="*example.com/*",
            enabled=False,
        )
        matched = await lib_store.match_rules("https://example.com/page")
        assert len(matched) == 0

    @pytest.mark.asyncio
    async def test_storage_summary(self, lib_store):
        await lib_store.create_item(kind="text", title="a.txt", size_bytes=100)
        await lib_store.create_item(kind="pdf", title="b.pdf", size_bytes=500)
        await lib_store.create_item(kind="url:youtube", title="c", size_bytes=0)

        summary = await lib_store.get_storage_summary()
        assert summary["total_count"] == 3
        assert summary["total_bytes"] == 600
        assert "text" in summary["by_kind"]
        assert "pdf" in summary["by_kind"]

    @pytest.mark.asyncio
    async def test_storage_summary_empty(self, lib_store):
        summary = await lib_store.get_storage_summary()
        assert summary["total_count"] == 0
        assert summary["total_bytes"] == 0


# ---------------------------------------------------------------------------
# P3: HeavyDownloadProcessor
# ---------------------------------------------------------------------------

    @pytest.mark.asyncio
    async def test_create_rule_duplicate_pattern_rejected(self, lib_store):
        """Rule patterns are unique case-insensitively, enforced by the
        store insert itself, not just a route pre-check."""
        await lib_store.create_rule(source_pattern="*youtube.com/*")
        with pytest.raises(ValueError):
            await lib_store.create_rule(source_pattern="*YouTube.com/*")
        rules = await lib_store.list_rules()
        assert len(rules) == 1


class TestHeavyDownloadProcessor:
    @pytest.mark.asyncio
    async def test_process_heavy_download(self, lib_store, storage_dir):
        item_id = await lib_store.create_item(
            kind="url:youtube",
            source_url="https://youtube.com/watch?v=heavy-test",
        )
        await lib_store.update_item(item_id, quality="480")
        item = await lib_store.get_item(item_id)

        proc = HeavyDownloadProcessor(lib_store, storage_dir)

        from unittest.mock import patch

        mock_path = str(storage_dir / "downloads" / "test123.mp4")
        storage_dir.joinpath("downloads").mkdir(parents=True, exist_ok=True)
        storage_dir.joinpath("downloads", "test123.mp4").write_text("fake video data")

        with patch(
            "tinyagentos.knowledge_fetchers.youtube.download_video",
            _async_return(mock_path),
        ):
            artifacts = await proc.process(item)

        assert len(artifacts) == 1
        assert artifacts[0]["kind"] == "download"
        assert artifacts[0]["meta"]["quality"] == "480"

        updated = await lib_store.get_item(item_id)
        assert updated["download_path"] == mock_path
        assert updated["download_bytes"] > 0

    @pytest.mark.asyncio
    async def test_process_heavy_download_non_youtube(self, lib_store, storage_dir):
        item_id = await lib_store.create_item(
            kind="url:web",
            source_url="https://example.com",
        )
        item = await lib_store.get_item(item_id)

        proc = HeavyDownloadProcessor(lib_store, storage_dir)
        artifacts = await proc.process(item)
        assert artifacts == []

    @pytest.mark.asyncio
    async def test_process_heavy_download_no_source(self, lib_store, storage_dir):
        item_id = await lib_store.create_item(
            kind="url:youtube", source_url="",
        )
        item = await lib_store.get_item(item_id)

        proc = HeavyDownloadProcessor(lib_store, storage_dir)
        artifacts = await proc.process(item)
        assert artifacts == []

    @pytest.mark.asyncio
    async def test_process_heavy_download_invalid_quality(self, lib_store, storage_dir):
        """Invalid quality should fall back to 720."""
        item_id = await lib_store.create_item(
            kind="url:youtube",
            source_url="https://youtube.com/watch?v=qtest",
        )
        await lib_store.update_item(item_id, quality="9999")
        item = await lib_store.get_item(item_id)

        proc = HeavyDownloadProcessor(lib_store, storage_dir)

        from unittest.mock import patch

        mock_path = str(storage_dir / "downloads" / "test.mp4")
        storage_dir.joinpath("downloads").mkdir(parents=True, exist_ok=True)
        storage_dir.joinpath("downloads", "test.mp4").write_text("data")

        with patch(
            "tinyagentos.knowledge_fetchers.youtube.download_video",
            _async_return(mock_path),
        ):
            artifacts = await proc.process(item)

        # Quality should have been normalized to 720
        assert artifacts[0]["meta"]["quality"] == "720"


# ---------------------------------------------------------------------------
# P3: run_heavy_pipeline
# ---------------------------------------------------------------------------


class TestRunHeavyPipeline:
    @pytest.mark.asyncio
    async def test_run_heavy_pipeline_rule_quality(self, lib_store, storage_dir):
        """When a matching rule exists, its quality is used."""
        await lib_store.create_rule(
            source_pattern="*youtube.com/*",
            quality="480",
            auto_download=False,
        )

        item_id = await lib_store.create_item(
            kind="url:youtube",
            source_url="https://youtube.com/watch?v=rule-test",
        )
        storage_dir.joinpath("downloads").mkdir(parents=True, exist_ok=True)

        mock_path = str(storage_dir / "downloads" / "test.mp4")
        storage_dir.joinpath("downloads", "test.mp4").write_text("fake data")

        from unittest.mock import patch
        from tinyagentos.library_pipeline import run_heavy_pipeline

        with patch(
            "tinyagentos.knowledge_fetchers.youtube.download_video",
            _async_return(mock_path),
        ):
            result = await run_heavy_pipeline(
                lib_store, item_id, storage_dir, quality="",
            )

        assert result is not None
        assert result["quality"] == "480"  # From rule

    @pytest.mark.asyncio
    async def test_run_heavy_pipeline_explicit_quality(self, lib_store, storage_dir):
        """Explicit quality parameter overrides rule quality."""
        await lib_store.create_rule(
            source_pattern="*youtube.com/*",
            quality="480",
        )

        item_id = await lib_store.create_item(
            kind="url:youtube",
            source_url="https://youtube.com/watch?v=explicit-test",
        )
        storage_dir.joinpath("downloads").mkdir(parents=True, exist_ok=True)

        mock_path = str(storage_dir / "downloads" / "test.mp4")
        storage_dir.joinpath("downloads", "test.mp4").write_text("fake data")

        from unittest.mock import patch
        from tinyagentos.library_pipeline import run_heavy_pipeline

        with patch(
            "tinyagentos.knowledge_fetchers.youtube.download_video",
            _async_return(mock_path),
        ):
            result = await run_heavy_pipeline(
                lib_store, item_id, storage_dir, quality="1080",
            )

        assert result["quality"] == "1080"  # Explicit wins

    @pytest.mark.asyncio
    async def test_run_heavy_pipeline_non_youtube(self, lib_store, storage_dir):
        """run_heavy_pipeline returns None for non-YouTube items."""
        item_id = await lib_store.create_item(
            kind="url:web",
            source_url="https://example.com/page",
        )

        from tinyagentos.library_pipeline import run_heavy_pipeline
        result = await run_heavy_pipeline(
            lib_store, item_id, storage_dir,
        )
        assert result is None

    @pytest.mark.asyncio
    async def test_run_heavy_pipeline_creates_job(self, lib_store, storage_dir):
        """Heavy pipeline creates a job entry."""
        item_id = await lib_store.create_item(
            kind="url:youtube",
            source_url="https://youtube.com/watch?v=job-test",
        )
        storage_dir.joinpath("downloads").mkdir(parents=True, exist_ok=True)

        mock_path = str(storage_dir / "downloads" / "test.mp4")
        storage_dir.joinpath("downloads", "test.mp4").write_text("fake data")

        from unittest.mock import patch
        from tinyagentos.library_pipeline import run_heavy_pipeline

        with patch(
            "tinyagentos.knowledge_fetchers.youtube.download_video",
            _async_return(mock_path),
        ):
            await run_heavy_pipeline(lib_store, item_id, storage_dir, quality="720")

        jobs = await lib_store.get_item_jobs(item_id)
        heavy_jobs = [j for j in jobs if j["stage"] == "heavy_download"]
        assert len(heavy_jobs) >= 1

    @pytest.mark.asyncio
    async def test_run_heavy_pipeline_updates_own_job(self, lib_store, storage_dir):
        """The pipeline completes the job IT created, even when a newer
        job for the same item appears while the download runs."""
        item_id = await lib_store.create_item(
            kind="url:youtube",
            source_url="https://youtube.com/watch?v=own-job",
        )
        storage_dir.joinpath("downloads").mkdir(parents=True, exist_ok=True)
        mock_path = str(storage_dir / "downloads" / "test.mp4")
        storage_dir.joinpath("downloads", "test.mp4").write_text("fake data")

        async def _download_with_interloper(*args, **kwargs):
            # A second trigger lands while this download is running.
            await lib_store.create_job(item_id, "heavy_download")
            return mock_path

        from unittest.mock import patch

        from tinyagentos.library_pipeline import run_heavy_pipeline

        with patch(
            "tinyagentos.knowledge_fetchers.youtube.download_video",
            _download_with_interloper,
        ):
            result = await run_heavy_pipeline(
                lib_store, item_id, storage_dir, quality="720",
            )

        assert result is not None
        jobs = await lib_store.get_item_jobs(item_id)
        heavy = [j for j in jobs if j["stage"] == "heavy_download"]
        assert len(heavy) == 2
        assert heavy[0]["state"] == "done"    # the pipeline's own job
        assert heavy[1]["state"] == "queued"  # the interloper, untouched


# ---------------------------------------------------------------------------
# P3: Library routes — download, rules, usage
# ---------------------------------------------------------------------------


class TestLibraryRoutesP3:
    @pytest.mark.asyncio
    async def test_trigger_download(self, client):
        """POST /api/library/items/{id}/download triggers heavy download."""
        # Ingest a YouTube URL first
        resp = await client.post(
            "/api/library/ingest", data={"url": "https://youtube.com/watch?v=dl-test"}
        )
        assert resp.status_code == 202
        item_id = resp.json()["item_id"]

        # Allow pipeline to finish
        import asyncio as _asyncio
        await _asyncio.sleep(0.5)

        resp = await client.post(
            f"/api/library/items/{item_id}/download",
            data={"quality": "480"},
        )
        assert resp.status_code == 202
        data = resp.json()
        assert data["status"] == "downloading"
        assert data["quality"] == "480"

    @pytest.mark.asyncio
    async def test_trigger_download_nonexistent(self, client):
        resp = await client.post("/api/library/items/nonexistent/download")
        assert resp.status_code == 404

    @pytest.mark.asyncio
    async def test_trigger_download_non_youtube(self, client):
        """Download endpoint rejects non-YouTube items."""
        resp = await client.post(
            "/api/library/ingest", data={"url": "https://example.com/page"}
        )
        assert resp.status_code == 202
        item_id = resp.json()["item_id"]

        import asyncio as _asyncio
        await _asyncio.sleep(0.5)

        resp = await client.post(f"/api/library/items/{item_id}/download")
        assert resp.status_code == 400

    @pytest.mark.asyncio
    async def test_download_status(self, client):
        resp = await client.post(
            "/api/library/ingest", data={"url": "https://youtube.com/watch?v=status"}
        )
        item_id = resp.json()["item_id"]

        import asyncio as _asyncio
        await _asyncio.sleep(0.5)

        resp = await client.get(f"/api/library/items/{item_id}/download/status")
        assert resp.status_code == 200
        data = resp.json()
        assert data["item_id"] == item_id
        assert "downloaded" in data

    @pytest.mark.asyncio
    async def test_create_rule(self, client):
        resp = await client.post(
            "/api/library/rules",
            data={"source_pattern": "*.youtube.com/*", "quality": "1080", "auto_download": "true"},
        )
        assert resp.status_code == 201
        data = resp.json()
        assert data["rule_id"]
        assert data["source_pattern"] == "*.youtube.com/*"

    @pytest.mark.asyncio
    async def test_list_rules(self, client):
        # Create a rule first
        await client.post(
            "/api/library/rules", data={"source_pattern": "*.example.com/*"}
        )
        resp = await client.get("/api/library/rules")
        assert resp.status_code == 200
        data = resp.json()
        assert "rules" in data
        assert data["count"] >= 1

    @pytest.mark.asyncio
    async def test_delete_rule(self, client):
        resp = await client.post(
            "/api/library/rules", data={"source_pattern": "*.test.com/*"}
        )
        rule_id = resp.json()["rule_id"]

        resp = await client.delete(f"/api/library/rules/{rule_id}")
        assert resp.status_code == 200
        assert resp.json()["status"] == "deleted"

        # Verify it's gone
        resp = await client.get("/api/library/rules")
        data = resp.json()
        rule_ids = [r["id"] for r in data["rules"]]
        assert rule_id not in rule_ids

    @pytest.mark.asyncio
    async def test_delete_nonexistent_rule(self, client):
        resp = await client.delete("/api/library/rules/nonexistent")
        assert resp.status_code == 404

    @pytest.mark.asyncio
    async def test_storage_usage(self, client):
        resp = await client.get("/api/library/usage")
        assert resp.status_code == 200
        data = resp.json()
        assert "total_count" in data
        assert "total_bytes" in data
        assert "by_kind" in data


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _create_minimal_pdf(path: Path):
    """Create a minimal valid PDF file for testing."""
    pdf_content = (
        b"%PDF-1.4\n"
        b"1 0 obj<</Type/Catalog/Pages 2 0 R>>endobj\n"
        b"2 0 obj<</Type/Pages/Kids[3 0 R]/Count 1>>endobj\n"
        b"3 0 obj<</Type/Page/MediaBox[0 0 612 792]/Parent 2 0 R>>endobj\n"
        b"xref\n0 4\n0000000000 65535 f \n0000000009 00000 n \n0000000058 00000 n \n0000000115 00000 n \n"
        b"trailer<</Size 4/Root 1 0 R>>\n"
        b"startxref\n190\n%%EOF\n"
    )
    path.write_bytes(pdf_content)


def _create_test_image(path: Path):
    """Create a simple test image using PIL."""
    from PIL import Image
    img = Image.new("RGB", (100, 50), color="blue")
    img.save(path)


def _async_return(value):
    """Return an async callable that returns ``value`` (for mocking async functions)."""
    async def _inner(*args, **kwargs):
        return value
    return _inner


def _mock_httpx_response(html: str, status_code: int = 200):
    """Return a mock httpx Response with the given HTML body."""
    from unittest.mock import MagicMock
    mock = MagicMock()
    mock.text = html
    mock.status_code = status_code
    mock.is_redirect = False
    mock.encoding = "utf-8"
    mock.headers = {"content-type": "text/html; charset=utf-8"}

    async def _aiter_bytes(_chunk_size: int = 8192):
        yield html.encode("utf-8")

    mock.aiter_bytes = _aiter_bytes
    return mock


def _mock_stream_ctx(mock_resp):
    """Return an async context manager that yields ``mock_resp`` from stream()."""
    class _StreamCtx:
        async def __aenter__(self):
            return mock_resp

        async def __aexit__(self, *args):
            pass

    return _StreamCtx()


def _mock_stream_callable(mock_resp):
    """Return a callable that when invoked returns a stream async context manager."""
    from unittest.mock import MagicMock
    ctx = _mock_stream_ctx(mock_resp)
    fn = MagicMock(return_value=ctx)
    return fn


class TestDocxProcessor:
    @pytest.mark.asyncio
    async def test_extract_docx(self, lib_store, storage_dir, tmp_path):
        pytest.importorskip(
            "docx",
            reason="python-docx is the optional `library` extra; CI shards install no extras",
        )
        from docx import Document
        file_path = tmp_path / "doc.docx"
        doc = Document()
        doc.add_paragraph("Hello DOCX world")
        doc.add_paragraph("Second paragraph here")
        table = doc.add_table(rows=1, cols=2)
        table.rows[0].cells[0].text = "Cell A"
        table.rows[0].cells[1].text = "Cell B"
        doc.save(file_path)
        item_id = await lib_store.create_item(kind="docx", title="doc.docx", storage_path=str(file_path))
        item = await lib_store.get_item(item_id)
        from tinyagentos.library_pipeline import DocxProcessor
        proc = DocxProcessor(lib_store, storage_dir)
        artifacts = await proc.process(item)
        assert len(artifacts) == 1
        assert artifacts[0]["kind"] == "text"
        text_path = Path(artifacts[0]["path"])
        content = text_path.read_text()
        assert "Hello DOCX world" in content
        assert "Second paragraph here" in content
        assert "Cell A | Cell B" in content

    @pytest.mark.asyncio
    async def test_docx_kind_detection(self):
        assert detect_kind(file_path="report.docx") == "docx"
        assert detect_kind(content_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document") == "docx"


class TestPptxProcessor:
    @pytest.mark.asyncio
    async def test_extract_pptx(self, lib_store, storage_dir, tmp_path):
        pytest.importorskip(
            "pptx",
            reason="python-pptx is the optional `library` extra; CI shards install no extras",
        )
        from pptx import Presentation
        from pptx.util import Inches
        file_path = tmp_path / "deck.pptx"
        prs = Presentation()
        slide = prs.slides.add_slide(prs.slide_layouts[5])
        slide.shapes.title.text = "Hello PPTX world"
        slide.shapes.add_textbox(Inches(1), Inches(1), Inches(4), Inches(1)).text_frame.text = "Second slide text"
        prs.save(file_path)
        item_id = await lib_store.create_item(kind="pptx", title="deck.pptx", storage_path=str(file_path))
        item = await lib_store.get_item(item_id)
        from tinyagentos.library_pipeline import PptxProcessor
        proc = PptxProcessor(lib_store, storage_dir)
        artifacts = await proc.process(item)
        assert len(artifacts) == 1
        assert artifacts[0]["kind"] == "text"
        content = Path(artifacts[0]["path"]).read_text()
        assert "Hello PPTX world" in content
        assert "Second slide text" in content

    @pytest.mark.asyncio
    async def test_pptx_kind_detection(self):
        assert detect_kind(file_path="deck.pptx") == "pptx"


class TestXlsxProcessor:
    @pytest.mark.asyncio
    async def test_extract_xlsx(self, lib_store, storage_dir, tmp_path):
        pytest.importorskip(
            "openpyxl",
            reason="openpyxl is the optional `library` extra; CI shards install no extras",
        )
        import openpyxl
        file_path = tmp_path / "data.xlsx"
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = "Sheet1"
        ws.append(["Name", "Value"])
        ws.append(["Alpha", 42])
        ws.append(["Hello XLSX", "test"])
        ws2 = wb.create_sheet("Sheet2")
        ws2.append(["Extra", "data"])
        wb.save(file_path)
        item_id = await lib_store.create_item(kind="xlsx", title="data.xlsx", storage_path=str(file_path))
        item = await lib_store.get_item(item_id)
        from tinyagentos.library_pipeline import XlsxProcessor
        proc = XlsxProcessor(lib_store, storage_dir)
        artifacts = await proc.process(item)
        assert len(artifacts) == 1
        assert artifacts[0]["kind"] == "text"
        content = Path(artifacts[0]["path"]).read_text()
        assert "Name" in content and "Value" in content
        assert "Alpha" in content and "42" in content
        assert "Hello XLSX" in content
        assert artifacts[0]["meta"]["sheet_count"] == 2

    @pytest.mark.asyncio
    async def test_xlsx_kind_detection(self):
        assert detect_kind(file_path="data.xlsx") == "xlsx"


class TestEpubProcessor:
    @pytest.mark.asyncio
    async def test_extract_epub(self, lib_store, storage_dir, tmp_path):
        import zipfile
        file_path = tmp_path / "book.epub"
        # Minimal EPUB: mimetype + container + OPF + 2 chapters
        container = """<?xml version="1.0" encoding="UTF-8"?>
<container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container">
  <rootfiles><rootfile full-path="OEBPS/content.opf" media-type="application/oebps-package+xml"/></rootfiles>
</container>"""
        opf = """<?xml version="1.0" encoding="UTF-8"?>
<package xmlns="http://www.idpf.org/2007/opf" unique-identifier="BookId" version="2.0">
  <metadata xmlns:dc="http://purl.org/dc/elements/1.1/"><dc:title>Test</dc:title><dc:language>en</dc:language><dc:identifier id="BookId">test</dc:identifier></metadata>
  <manifest><item id="ch1" href="ch1.xhtml" media-type="application/xhtml+xml"/><item id="ch2" href="ch2.xhtml" media-type="application/xhtml+xml"/></manifest>
  <spine><itemref idref="ch1"/><itemref idref="ch2"/></spine>
</package>"""
        ch1 = "<html><body><p>Hello EPUB chapter one</p></body></html>"
        ch2 = "<html><body><p>Chapter two content here</p></body></html>"
        with zipfile.ZipFile(file_path, "w") as z:
            z.writestr("mimetype", "application/epub+zip")
            z.writestr("META-INF/container.xml", container)
            z.writestr("OEBPS/content.opf", opf)
            z.writestr("OEBPS/ch1.xhtml", ch1)
            z.writestr("OEBPS/ch2.xhtml", ch2)
        item_id = await lib_store.create_item(kind="epub", title="book.epub", storage_path=str(file_path))
        item = await lib_store.get_item(item_id)
        from tinyagentos.library_pipeline import EpubProcessor
        proc = EpubProcessor(lib_store, storage_dir)
        artifacts = await proc.process(item)
        assert len(artifacts) == 1
        assert artifacts[0]["kind"] == "text"
        content = Path(artifacts[0]["path"]).read_text()
        assert "Hello EPUB chapter one" in content
        assert "Chapter two content here" in content
        assert artifacts[0]["meta"]["chapter_count"] == 2

    @pytest.mark.asyncio
    async def test_epub_kind_detection(self):
        assert detect_kind(file_path="book.epub") == "epub"


# ---------------------------------------------------------------------------
# Legacy Office routing + EPUB hardening (review Majors 1 and 2)
# ---------------------------------------------------------------------------

_EPUB_CONTAINER_XML = """<?xml version="1.0" encoding="UTF-8"?>
<container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container">
  <rootfiles><rootfile full-path="OEBPS/content.opf" media-type="application/oebps-package+xml"/></rootfiles>
</container>"""


def _write_epub(path: Path, chapters: dict[str, str | bytes]) -> Path:
    """Write a minimal EPUB at ``path``.

    ``chapters`` maps a chapter stem to its XHTML payload, and the generated
    OPF lists every stem in spine order.
    """
    import zipfile

    stems = list(chapters)
    manifest = "".join(
        f'<item id="{stem}" href="{stem}.xhtml" media-type="application/xhtml+xml"/>'
        for stem in stems
    )
    spine = "".join(f'<itemref idref="{stem}"/>' for stem in stems)
    opf = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<package xmlns="http://www.idpf.org/2007/opf" version="2.0">'
        f"<manifest>{manifest}</manifest><spine>{spine}</spine></package>"
    )
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("mimetype", "application/epub+zip")
        zf.writestr("META-INF/container.xml", _EPUB_CONTAINER_XML)
        zf.writestr("OEBPS/content.opf", opf)
        for stem, payload in chapters.items():
            zf.writestr(f"OEBPS/{stem}.xhtml", payload)
    return path


class TestLegacyOfficeRouting:
    """RED PROOF (review Major 1): .doc/.ppt/.xls must not be handed to the
    OOXML processors, which cannot read them and returned no artifacts at all.
    They fall back to kind "file" and FileProcessor."""

    def test_legacy_extensions_detect_as_plain_file(self):
        for ext in (".doc", ".ppt", ".xls"):
            assert detect_kind(file_path=f"legacy{ext}") == "file"

    def test_legacy_mime_types_detect_as_plain_file(self):
        for ct in (
            "application/msword",
            "application/vnd.ms-powerpoint",
            "application/vnd.ms-excel",
        ):
            assert detect_kind(content_type=ct) == "file"

    def test_legacy_extensions_use_file_processor(self):
        for ext in (".doc", ".ppt", ".xls"):
            kind = detect_kind(file_path=f"legacy{ext}")
            proc = get_processor(kind, store=None, storage_dir=Path("."))
            assert type(proc) is FileProcessor

    @pytest.mark.asyncio
    async def test_legacy_doc_still_records_metadata(self, lib_store, storage_dir, tmp_path):
        """A .doc upload keeps the metadata artifact FileProcessor used to
        produce -- the regression the OOXML mis-routing caused."""
        legacy = tmp_path / "letter.doc"
        legacy.write_bytes(b"\xd0\xcf\x11\xe0 legacy OLE2 payload")
        item_id = await lib_store.create_item(
            kind=detect_kind(file_path=str(legacy)),
            title=legacy.name,
            storage_path=str(legacy),
        )
        item = await lib_store.get_item(item_id)
        proc = get_processor(item["kind"], lib_store, storage_dir)
        artifacts = await proc.process(item)
        assert len(artifacts) == 1
        assert artifacts[0]["kind"] == "metadata"
        assert artifacts[0]["meta"]["size_bytes"] == legacy.stat().st_size


class TestEpubHardening:
    """RED PROOF (review Major 2): untrusted EPUBs must not be able to make
    the processor materialise unbounded data or expand XML entities."""

    @pytest.mark.asyncio
    async def test_zip_bomb_rejected(self, lib_store, storage_dir, tmp_path, caplog):
        """A tiny EPUB whose chapter declares more than the per-entry cap is
        rejected instead of being decompressed in full."""
        from tinyagentos.library_pipeline import EPUB_MAX_ENTRY_BYTES, EpubProcessor

        payload = (
            "<html><body><p>"
            + ("0" * (EPUB_MAX_ENTRY_BYTES + 1024))
            + "</p></body></html>"
        )
        bomb = _write_epub(tmp_path / "bomb.epub", {
            "ch1": payload,
            "ch2": "<html><body><p>Clean chapter</p></body></html>",
        })
        # The archive on disk is thousands of times smaller than its payload.
        assert bomb.stat().st_size < EPUB_MAX_ENTRY_BYTES // 100

        item_id = await lib_store.create_item(
            kind="epub", title="bomb.epub", storage_path=str(bomb),
        )
        item = await lib_store.get_item(item_id)
        with caplog.at_level(logging.ERROR):
            artifacts = await EpubProcessor(lib_store, storage_dir).process(item)

        assert artifacts == []
        assert not (storage_dir / "text").exists()
        assert "rejected" in caplog.text
        assert "cap" in caplog.text

    @pytest.mark.asyncio
    async def test_total_bytes_cap_rejected(
        self, lib_store, storage_dir, tmp_path, caplog, monkeypatch,
    ):
        """Several chapters that are each under the per-entry cap but together
        exceed the total cap are rejected mid-archive."""
        import tinyagentos.library_pipeline as library_pipeline

        monkeypatch.setattr(library_pipeline, "EPUB_MAX_ENTRY_BYTES", 1024 * 1024)
        monkeypatch.setattr(library_pipeline, "EPUB_MAX_TOTAL_BYTES", 2 * 1024 * 1024)
        # 768 KiB fillers: each chapter sits comfortably under the per-entry
        # cap, so only the *total* cap can reject this book (review, #3783).
        filler = "1" * (768 * 1024)
        book = _write_epub(tmp_path / "wide.epub", {
            "ch1": f"<html><body><p>{filler}</p></body></html>",
            "ch2": f"<html><body><p>{filler}</p></body></html>",
            "ch3": f"<html><body><p>{filler}</p></body></html>",
        })
        item_id = await lib_store.create_item(
            kind="epub", title="wide.epub", storage_path=str(book),
        )
        item = await lib_store.get_item(item_id)
        with caplog.at_level(logging.ERROR):
            artifacts = await library_pipeline.EpubProcessor(
                lib_store, storage_dir,
            ).process(item)
        assert artifacts == []
        assert "rejected" in caplog.text

    @pytest.mark.asyncio
    async def test_entry_count_cap_rejected(
        self, lib_store, storage_dir, tmp_path, caplog, monkeypatch,
    ):
        """An archive with more entries than the cap is rejected before any
        chapter is read."""
        import tinyagentos.library_pipeline as library_pipeline

        monkeypatch.setattr(library_pipeline, "EPUB_MAX_ENTRIES", 3)
        chapters = {
            f"ch{i}": f"<html><body><p>chapter {i}</p></body></html>"
            for i in range(6)
        }
        book = _write_epub(tmp_path / "many.epub", chapters)
        item_id = await lib_store.create_item(
            kind="epub", title="many.epub", storage_path=str(book),
        )
        item = await lib_store.get_item(item_id)
        with caplog.at_level(logging.ERROR):
            artifacts = await library_pipeline.EpubProcessor(
                lib_store, storage_dir,
            ).process(item)
        assert artifacts == []
        assert "entries exceeds the cap" in caplog.text

    @pytest.mark.asyncio
    async def test_xxe_external_entity_not_resolved(
        self, lib_store, storage_dir, tmp_path, caplog,
    ):
        """An XHTML chapter declaring an external entity must not read the
        file it points at, and must not silently pass through as text."""
        from tinyagentos.library_pipeline import EpubProcessor

        secret = tmp_path / "secret.txt"
        secret.write_text("SECRET_XXE_TOKEN")
        xxe_chapter = (
            '<?xml version="1.0"?>'
            f'<!DOCTYPE html [<!ENTITY xxe SYSTEM "file://{secret}">]>'
            "<html><body><p>&xxe;</p></body></html>"
        )
        book = _write_epub(tmp_path / "xxe.epub", {
            "ch1": xxe_chapter,
            "ch2": "<html><body><p>Clean chapter</p></body></html>",
        })
        item_id = await lib_store.create_item(
            kind="epub", title="xxe.epub", storage_path=str(book),
        )
        item = await lib_store.get_item(item_id)
        with caplog.at_level(logging.ERROR):
            artifacts = await EpubProcessor(lib_store, storage_dir).process(item)

        assert artifacts == []
        text_dir = storage_dir / "text"
        written = (
            "".join(p.read_text() for p in text_dir.glob("*"))
            if text_dir.exists() else ""
        )
        assert "SECRET_XXE_TOKEN" not in written
        assert "Clean chapter" not in written  # whole upload rejected, not half-read
        assert "rejected" in caplog.text

    @pytest.mark.asyncio
    async def test_entity_expansion_not_performed(
        self, lib_store, storage_dir, tmp_path, caplog,
    ):
        """Billion-laughs style internal entities must not be expanded: the
        stdlib parser would have expanded them into the extracted text."""
        from tinyagentos.library_pipeline import EpubProcessor

        laughs = (
            '<?xml version="1.0"?>'
            '<!DOCTYPE html ['
            '<!ENTITY a "LOL">'
            '<!ENTITY b "&a;&a;&a;&a;&a;&a;&a;&a;">'
            '<!ENTITY c "&b;&b;&b;&b;&b;&b;&b;&b;">'
            ']>'
            "<html><body><p>&c;</p></body></html>"
        )
        book = _write_epub(tmp_path / "laughs.epub", {
            "ch1": laughs,
            "ch2": "<html><body><p>Clean chapter</p></body></html>",
        })
        item_id = await lib_store.create_item(
            kind="epub", title="laughs.epub", storage_path=str(book),
        )
        item = await lib_store.get_item(item_id)
        with caplog.at_level(logging.ERROR):
            artifacts = await EpubProcessor(lib_store, storage_dir).process(item)

        assert artifacts == []
        text_dir = storage_dir / "text"
        written = (
            "".join(p.read_text() for p in text_dir.glob("*"))
            if text_dir.exists() else ""
        )
        assert "LOL" not in written
        assert "rejected" in caplog.text


# ---------------------------------------------------------------------------
# Review round 2 (taOS #3783): DOCTYPE books, UTF-16 scan, OOXML envelope,
# rejection visibility, OPF resolution, grouped PPTX shapes
# ---------------------------------------------------------------------------


class TestEpubDoctypeChapters:
    """A bare DOCTYPE is not an attack: EPUB 2 chapters carry the XHTML 1.1
    DOCTYPE and EPUB 3 chapters carry <!DOCTYPE html>. Only entity
    declarations and DTD internal subsets are rejected."""

    @pytest.mark.asyncio
    async def test_doctype_chapters_extract_text(self, lib_store, storage_dir, tmp_path):
        from tinyagentos.library_pipeline import EpubProcessor

        epub2 = (
            '<?xml version="1.0" encoding="utf-8"?>'
            '<!DOCTYPE html PUBLIC "-//W3C//DTD XHTML 1.1//EN" '
            '"http://www.w3.org/TR/xhtml11/DTD/xhtml11.dtd">'
            '<html xmlns="http://www.w3.org/1999/xhtml"><body>'
            "<p>EPUB2 chapter text</p></body></html>"
        )
        epub3 = (
            '<?xml version="1.0" encoding="utf-8"?>'
            "<!DOCTYPE html>"
            '<html xmlns="http://www.w3.org/1999/xhtml"><body>'
            "<p>EPUB3 chapter text</p></body></html>"
        )
        book = _write_epub(tmp_path / "doctypes.epub", {"ch1": epub2, "ch2": epub3})
        item_id = await lib_store.create_item(
            kind="epub", title="doctypes.epub", storage_path=str(book),
        )
        item = await lib_store.get_item(item_id)
        artifacts = await EpubProcessor(lib_store, storage_dir).process(item)
        assert len(artifacts) == 1
        content = Path(artifacts[0]["path"]).read_text()
        assert "EPUB2 chapter text" in content
        assert "EPUB3 chapter text" in content
        assert artifacts[0]["meta"]["chapter_count"] == 2

    @pytest.mark.asyncio
    async def test_utf16_entity_chapter_rejected(
        self, lib_store, storage_dir, tmp_path, caplog,
    ):
        """A UTF-16 chapter's markup is interleaved with NUL bytes, so a
        byte-level scan never sees its entity declaration; the scan must
        decode before it judges (review item, taOS #3783)."""
        from tinyagentos.library_pipeline import EpubProcessor

        chapter = (
            '<?xml version="1.0" encoding="UTF-16"?>'
            '<!DOCTYPE html [<!ENTITY boom "UTF16_ENTITY_TOKEN">]>'
            "<html><body><p>&boom;</p></body></html>"
        )
        book = _write_epub(tmp_path / "utf16.epub", {
            "ch1": chapter.encode("utf-16"),
            "ch2": "<html><body><p>Clean chapter</p></body></html>",
        })
        item_id = await lib_store.create_item(
            kind="epub", title="utf16.epub", storage_path=str(book),
        )
        item = await lib_store.get_item(item_id)
        with caplog.at_level(logging.ERROR):
            artifacts = await EpubProcessor(lib_store, storage_dir).process(item)
        assert artifacts == []
        text_dir = storage_dir / "text"
        written = (
            "".join(p.read_text() for p in text_dir.glob("*"))
            if text_dir.exists() else ""
        )
        assert "UTF16_ENTITY_TOKEN" not in written
        assert "rejected" in caplog.text


class TestEpubParserLevelEntityRejection:
    """The entity check lives in the parser, not in a decode-and-scan
    pass: expat reads the document's real encoding, so UTF-16 shapes a
    text scan misreads -- big-endian with no BOM (decoded as
    little-endian by the scan), little-endian starting with whitespace
    (never detected as UTF-16 at all) -- are rejected too, while plain
    UTF-16 chapters still extract (review item, taOS #3783)."""

    async def _process(self, lib_store, storage_dir, book, title):
        from tinyagentos.library_pipeline import EpubProcessor

        item_id = await lib_store.create_item(
            kind="epub", title=title, storage_path=str(book),
        )
        item = await lib_store.get_item(item_id)
        return await EpubProcessor(lib_store, storage_dir).process(item)

    @staticmethod
    def _written_text(storage_dir) -> str:
        text_dir = storage_dir / "text"
        if not text_dir.exists():
            return ""
        return "".join(p.read_text() for p in text_dir.glob("*"))

    @pytest.mark.asyncio
    async def test_utf16be_no_bom_entity_chapter_rejected(
        self, lib_store, storage_dir, tmp_path, caplog,
    ):
        chapter = (
            '<?xml version="1.0" encoding="UTF-16"?>'
            '<!DOCTYPE html [<!ENTITY boom "BE_ENTITY_TOKEN">]>'
            "<html><body><p>&boom;</p></body></html>"
        )
        book = _write_epub(tmp_path / "be.epub", {
            "ch1": chapter.encode("utf-16-be"),
            "ch2": "<html><body><p>Clean chapter</p></body></html>",
        })
        with caplog.at_level(logging.ERROR):
            artifacts = await self._process(lib_store, storage_dir, book, "be.epub")
        assert artifacts == []
        assert "BE_ENTITY_TOKEN" not in self._written_text(storage_dir)
        assert "rejected" in caplog.text

    @pytest.mark.asyncio
    async def test_utf16le_leading_whitespace_entity_chapter_rejected(
        self, lib_store, storage_dir, tmp_path, caplog,
    ):
        chapter = (
            "\n"
            '<!DOCTYPE html [<!ENTITY boom "LE_ENTITY_TOKEN">]>'
            "<html><body><p>&boom;</p></body></html>"
        )
        book = _write_epub(tmp_path / "le.epub", {
            "ch1": chapter.encode("utf-16-le"),
            "ch2": "<html><body><p>Clean chapter</p></body></html>",
        })
        with caplog.at_level(logging.ERROR):
            artifacts = await self._process(lib_store, storage_dir, book, "le.epub")
        assert artifacts == []
        assert "LE_ENTITY_TOKEN" not in self._written_text(storage_dir)
        assert "rejected" in caplog.text

    @pytest.mark.asyncio
    async def test_utf16_chapters_without_entities_extract_text(
        self, lib_store, storage_dir, tmp_path,
    ):
        """Regression guard: plain UTF-16 chapters (LE with a BOM, BE
        without one) carry no entities and must still extract."""
        le = (
            '<?xml version="1.0" encoding="UTF-16"?>'
            "<html><body><p>UTF16 LE chapter text</p></body></html>"
        )
        be = (
            '<?xml version="1.0" encoding="UTF-16"?>'
            "<html><body><p>UTF16 BE chapter text</p></body></html>"
        )
        book = _write_epub(tmp_path / "plain16.epub", {
            "ch1": le.encode("utf-16"),
            "ch2": be.encode("utf-16-be"),
        })
        artifacts = await self._process(lib_store, storage_dir, book, "plain16.epub")
        assert len(artifacts) == 1
        content = Path(artifacts[0]["path"]).read_text()
        assert "UTF16 LE chapter text" in content
        assert "UTF16 BE chapter text" in content


class TestRejectionRecordedOnItem:
    """A rejected document must not leave its item "ready" with no text
    and no explanation: the rejection is recorded in the item meta."""

    @pytest.mark.asyncio
    async def test_rejected_epub_records_error_in_meta(
        self, lib_store, storage_dir, tmp_path,
    ):
        from tinyagentos.library_pipeline import EPUB_MAX_ENTRY_BYTES

        payload = (
            "<html><body><p>"
            + ("0" * (EPUB_MAX_ENTRY_BYTES + 1024))
            + "</p></body></html>"
        )
        bomb = _write_epub(tmp_path / "bomb.epub", {"ch1": payload})
        item_id = await lib_store.create_item(
            kind="epub", title="bomb.epub", storage_path=str(bomb),
        )
        await run_pipeline(lib_store, item_id, storage_dir)
        item = await lib_store.get_item(item_id)
        # LibraryItemCard only surfaces meta.error on "error" items,
        # so a rejection must move the status too (review item, #3783).
        assert item["status"] == "error"
        meta = json.loads(item["meta_json"])
        assert "error" in meta
        assert "rejected" in meta["error"]


def _write_custom_epub(path: Path, *, manifest_href: str, entries: dict[str, str]) -> Path:
    """Write an EPUB whose OPF lists one chapter under ``manifest_href``
    while the chapter bytes live at the ``entries`` keys."""
    import zipfile

    opf = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<package xmlns="http://www.idpf.org/2007/opf" version="2.0">'
        f'<manifest><item id="ch1" href="{manifest_href}" '
        'media-type="application/xhtml+xml"/></manifest>'
        '<spine><itemref idref="ch1"/></spine></package>'
    )
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr("mimetype", "application/epub+zip")
        zf.writestr("META-INF/container.xml", _EPUB_CONTAINER_XML)
        zf.writestr("OEBPS/content.opf", opf)
        for name, payload in entries.items():
            zf.writestr(name, payload)
    return path


class TestEpubOpfResolution:
    """Manifest hrefs are URI-escaped and may not resolve against the
    archive the way the spine assumes; when no spine entry matches an
    archive entry, fall back to alphabetical order."""

    @pytest.mark.asyncio
    async def test_percent_encoded_href_resolves(self, lib_store, storage_dir, tmp_path):
        from tinyagentos.library_pipeline import EpubProcessor

        book = _write_custom_epub(
            tmp_path / "escaped.epub",
            manifest_href="ch%201.xhtml",
            entries={"OEBPS/ch 1.xhtml": "<html><body><p>Escaped href chapter</p></body></html>"},
        )
        item_id = await lib_store.create_item(
            kind="epub", title="escaped.epub", storage_path=str(book),
        )
        item = await lib_store.get_item(item_id)
        artifacts = await EpubProcessor(lib_store, storage_dir).process(item)
        assert len(artifacts) == 1
        assert "Escaped href chapter" in Path(artifacts[0]["path"]).read_text()

    @pytest.mark.asyncio
    async def test_unmatched_spine_falls_back_to_alphabetical(
        self, lib_store, storage_dir, tmp_path,
    ):
        from tinyagentos.library_pipeline import EpubProcessor

        book = _write_custom_epub(
            tmp_path / "stray.epub",
            manifest_href="elsewhere/ch1.xhtml",
            entries={"OEBPS/ch1.xhtml": "<html><body><p>Fallback chapter</p></body></html>"},
        )
        item_id = await lib_store.create_item(
            kind="epub", title="stray.epub", storage_path=str(book),
        )
        item = await lib_store.get_item(item_id)
        artifacts = await EpubProcessor(lib_store, storage_dir).process(item)
        assert len(artifacts) == 1
        assert "Fallback chapter" in Path(artifacts[0]["path"]).read_text()


def _group_slide_shapes(slide) -> None:
    """Move a slide's shapes into one group shape (test fixture).

    python-pptx cannot create group shapes, so the group element is
    assembled in the slide XML directly; PowerPoint files do this
    routinely whenever an author groups shapes.
    """
    from pptx.oxml import parse_xml
    from pptx.oxml.ns import nsdecls, qn

    sp_tree = slide.shapes._spTree
    shape_els = [
        el for el in sp_tree
        if el.tag in (qn("p:sp"), qn("p:graphicFrame"), qn("p:pic"), qn("p:cxnSp"))
    ]
    grp_sp = parse_xml(
        '<p:grpSp %s>'
        '<p:nvGrpSpPr><p:cNvPr id="900" name="Group 900"/>'
        "<p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr>"
        "<p:grpSpPr><a:xfrm><a:off x=\"0\" y=\"0\"/>"
        '<a:ext cx="914400" cy="914400"/><a:chOff x="0" y="0"/>'
        '<a:chExt cx="914400" cy="914400"/></a:xfrm></p:grpSpPr>'
        "</p:grpSp>" % nsdecls("p", "a")
    )
    sp_tree.append(grp_sp)
    for el in shape_els:
        grp_sp.append(el)


class TestOfficeHardening:
    """The OOXML processors get the same decompression envelope as EPUB
    before the parser runs, rejections land on the item meta, and PPTX
    extraction walks grouped shapes."""

    @pytest.mark.asyncio
    async def test_docx_over_cap_rejected(self, lib_store, storage_dir, tmp_path, monkeypatch):
        pytest.importorskip(
            "docx",
            reason="python-docx is the optional `library` extra; CI shards install no extras",
        )
        import tinyagentos.library_pipeline as library_pipeline
        from docx import Document

        file_path = tmp_path / "doc.docx"
        doc = Document()
        doc.add_paragraph("Hello DOCX world")
        doc.save(file_path)
        monkeypatch.setattr(library_pipeline, "OFFICE_MAX_TOTAL_BYTES", 64)
        item_id = await lib_store.create_item(
            kind="docx", title="doc.docx", storage_path=str(file_path),
        )
        item = await lib_store.get_item(item_id)
        artifacts = await library_pipeline.DocxProcessor(lib_store, storage_dir).process(item)
        assert artifacts == []
        meta = json.loads((await lib_store.get_item(item_id))["meta_json"])
        assert "rejected" in meta["error"]

    @pytest.mark.asyncio
    async def test_pptx_over_cap_rejected(self, lib_store, storage_dir, tmp_path, monkeypatch):
        pytest.importorskip(
            "pptx",
            reason="python-pptx is the optional `library` extra; CI shards install no extras",
        )
        import tinyagentos.library_pipeline as library_pipeline
        from pptx import Presentation

        file_path = tmp_path / "deck.pptx"
        prs = Presentation()
        slide = prs.slides.add_slide(prs.slide_layouts[5])
        slide.shapes.title.text = "Hello PPTX world"
        prs.save(file_path)
        monkeypatch.setattr(library_pipeline, "OFFICE_MAX_TOTAL_BYTES", 64)
        item_id = await lib_store.create_item(
            kind="pptx", title="deck.pptx", storage_path=str(file_path),
        )
        item = await lib_store.get_item(item_id)
        artifacts = await library_pipeline.PptxProcessor(lib_store, storage_dir).process(item)
        assert artifacts == []
        meta = json.loads((await lib_store.get_item(item_id))["meta_json"])
        assert "rejected" in meta["error"]

    @pytest.mark.asyncio
    async def test_xlsx_over_cap_rejected(self, lib_store, storage_dir, tmp_path, monkeypatch):
        pytest.importorskip(
            "openpyxl",
            reason="openpyxl is the optional `library` extra; CI shards install no extras",
        )
        import openpyxl
        import tinyagentos.library_pipeline as library_pipeline

        file_path = tmp_path / "data.xlsx"
        wb = openpyxl.Workbook()
        wb.active.append(["Hello XLSX"])
        wb.save(file_path)
        monkeypatch.setattr(library_pipeline, "OFFICE_MAX_TOTAL_BYTES", 64)
        item_id = await lib_store.create_item(
            kind="xlsx", title="data.xlsx", storage_path=str(file_path),
        )
        item = await lib_store.get_item(item_id)
        artifacts = await library_pipeline.XlsxProcessor(lib_store, storage_dir).process(item)
        assert artifacts == []
        meta = json.loads((await lib_store.get_item(item_id))["meta_json"])
        assert "rejected" in meta["error"]

    @pytest.mark.asyncio
    async def test_pptx_grouped_shape_text_extracted(self, lib_store, storage_dir, tmp_path):
        pytest.importorskip(
            "pptx",
            reason="python-pptx is the optional `library` extra; CI shards install no extras",
        )
        from pptx import Presentation
        from pptx.util import Inches

        file_path = tmp_path / "grouped.pptx"
        prs = Presentation()
        slide = prs.slides.add_slide(prs.slide_layouts[6])
        box = slide.shapes.add_textbox(Inches(1), Inches(1), Inches(4), Inches(1))
        box.text_frame.text = "Grouped shape text"
        _group_slide_shapes(slide)
        prs.save(file_path)
        item_id = await lib_store.create_item(
            kind="pptx", title="grouped.pptx", storage_path=str(file_path),
        )
        item = await lib_store.get_item(item_id)
        from tinyagentos.library_pipeline import PptxProcessor
        artifacts = await PptxProcessor(lib_store, storage_dir).process(item)
        assert len(artifacts) == 1
        assert "Grouped shape text" in Path(artifacts[0]["path"]).read_text()


# ---------------------------------------------------------------------------
# Library P2 (#2059): YouTube all-language transcripts, description artifact,
# and failure states on the item card data
# ---------------------------------------------------------------------------


def _async_raise(exc):
    """Return an async callable that raises ``exc`` (for mocking fetch)."""
    async def _inner(*args, **kwargs):
        raise exc
    return _inner


class TestYouTubeProcessorP2:
    @pytest.mark.asyncio
    async def test_description_and_all_language_transcripts(self, lib_store, storage_dir):
        """Description becomes an indexable artifact; every transcript
        language gets its own transcript artifact with the right language."""
        from unittest.mock import patch

        from tinyagentos.library_collections import _TEXT_ARTIFACT_KINDS

        item_id = await lib_store.create_item(
            kind="url:youtube",
            source_url="https://youtube.com/watch?v=multi123",
        )
        item = await lib_store.get_item(item_id)

        mock_result = {
            "title": "Multi Video",
            "author": "Chan",
            "content": "English transcript.",
            "description": "A full description of the video.",
            "thumbnail": None,
            "transcripts": [
                {"language": "en", "content": "English transcript."},
                {"language": "es", "content": "Transcripción en español."},
            ],
            "metadata": {
                "video_id": "multi123",
                "channel": "Chan",
                "duration": 60,
                "upload_date": "20260101",
                "chapters": [],
            },
        }

        with patch(
            "tinyagentos.knowledge_fetchers.youtube.fetch",
            _async_return(mock_result),
        ):
            proc = YouTubeProcessor(lib_store, storage_dir)
            artifacts = await proc.process(item)

        kinds = {a["kind"] for a in artifacts}
        assert "description" in kinds
        # The collections handoff only indexes known text kinds; the
        # description artifact must be one of them or it never reaches agents.
        assert "description" in _TEXT_ARTIFACT_KINDS

        desc = [a for a in artifacts if a["kind"] == "description"][0]
        assert Path(desc["path"]).read_text(encoding="utf-8") == (
            "A full description of the video."
        )

        transcripts = [a for a in artifacts if a["kind"] == "transcript"]
        assert len(transcripts) == 2
        assert {a["meta"]["language"] for a in transcripts} == {"en", "es"}

        updated = await lib_store.get_item(item_id)
        meta = json.loads(updated["meta_json"])
        assert meta["transcript_status"] == "available"
        assert set(meta["transcript_languages"]) == {"en", "es"}

    @pytest.mark.asyncio
    async def test_no_transcript_records_card_state(self, lib_store, storage_dir):
        """A video with no captions must say so on the item card data —
        not silently land with metadata only (issue #2059, pitfall 8)."""
        from unittest.mock import patch

        item_id = await lib_store.create_item(
            kind="url:youtube",
            source_url="https://youtube.com/watch?v=nocaps123",
        )

        mock_result = {
            "title": "No Captions",
            "author": "Chan",
            "content": "",
            "description": "Has a description but no captions.",
            "thumbnail": None,
            "transcripts": [],
            "metadata": {
                "video_id": "nocaps123",
                "channel": "Chan",
                "chapters": [],
            },
        }

        with patch(
            "tinyagentos.knowledge_fetchers.youtube.fetch",
            _async_return(mock_result),
        ):
            await run_pipeline(lib_store, item_id, storage_dir)

        item = await lib_store.get_item(item_id)
        # The cheap artifacts that DO exist still land, so the item is ready…
        assert item["status"] == "ready"
        artifacts = await lib_store.get_artifacts(item_id)
        kinds = {a["kind"] for a in artifacts}
        assert "description" in kinds
        assert "transcript" not in kinds
        # …but the missing transcript is explicit on the card data.
        meta = json.loads(item["meta_json"])
        assert meta["transcript_status"] == "unavailable"

    @pytest.mark.asyncio
    async def test_unavailable_video_records_failure_state(self, lib_store, storage_dir):
        """An unavailable video ends in error with the specific reason on
        the card, not the pipeline's generic failure message."""
        from unittest.mock import patch

        item_id = await lib_store.create_item(
            kind="url:youtube",
            source_url="https://youtube.com/watch?v=gone123",
        )

        with patch(
            "tinyagentos.knowledge_fetchers.youtube.fetch",
            _async_raise(RuntimeError(
                "yt-dlp metadata fetch failed for "
                "'https://youtube.com/watch?v=gone123': ERROR: Video unavailable"
            )),
        ):
            await run_pipeline(lib_store, item_id, storage_dir)

        item = await lib_store.get_item(item_id)
        assert item["status"] == "error"
        meta = json.loads(item["meta_json"])
        assert meta["youtube_fetch_state"] == "unavailable"
        assert "unavailable" in meta["error"].lower()
        assert meta["error"] != "Pipeline failed for kind=url:youtube"

    @pytest.mark.asyncio
    async def test_geo_blocked_video_records_failure_state(self, lib_store, storage_dir):
        """A geo-blocked video is classified as such on the item card."""
        from unittest.mock import patch

        item_id = await lib_store.create_item(
            kind="url:youtube",
            source_url="https://youtube.com/watch?v=geo123",
        )

        with patch(
            "tinyagentos.knowledge_fetchers.youtube.fetch",
            _async_raise(RuntimeError(
                "yt-dlp metadata fetch failed for "
                "'https://youtube.com/watch?v=geo123': ERROR: The uploader "
                "has not made this video available in your country"
            )),
        ):
            await run_pipeline(lib_store, item_id, storage_dir)

        item = await lib_store.get_item(item_id)
        assert item["status"] == "error"
        meta = json.loads(item["meta_json"])
        assert meta["youtube_fetch_state"] == "geo_blocked"
        assert "geo" in meta["error"].lower()


class TestWebProcessorP2:
    @pytest.mark.asyncio
    async def test_page_with_no_extractable_text_records_state(self, lib_store, storage_dir):
        """A fetched page with no readable text records that state on the
        item instead of silently producing a metadata-only success."""
        from unittest.mock import patch

        html = (
            "<html><body><script>var tracker = 1;</script>"
            "<img src=\"/pixel.png\"></body></html>"
        )

        item_id = await lib_store.create_item(
            kind="url:web",
            source_url="https://example.com/empty-article",
            title="",
        )
        item = await lib_store.get_item(item_id)

        proc = WebProcessor(lib_store, storage_dir)
        mock_resp = _mock_httpx_response(html, 200)
        with (
            patch("httpx.AsyncClient") as mock_client_cls,
            patch(
                "tinyagentos.routes.desktop_browser.ssrf.validate_url_or_raise",
            ),
        ):
            mock_client_cls.return_value.__aenter__.return_value.stream = (
                _mock_stream_callable(mock_resp)
            )
            artifacts = await proc.process(item)

        kinds = {a["kind"] for a in artifacts}
        assert "text" not in kinds

        updated = await lib_store.get_item(item_id)
        meta = json.loads(updated["meta_json"])
        assert meta["text_status"] == "no_text_extracted"

class TestYouTubeProcessorP2Regressions:
    @pytest.mark.asyncio
    async def test_private_video_with_geo_in_id_is_not_geo_blocked(self, lib_store, storage_dir):
        """A private-video failure whose URL contains "geo" (in the video
        ID) must classify as private, not geo_blocked."""
        from unittest.mock import patch

        item_id = await lib_store.create_item(
            kind="url:youtube",
            source_url="https://youtube.com/watch?v=geoABCDEFGH",
        )

        with patch(
            "tinyagentos.knowledge_fetchers.youtube.fetch",
            _async_raise(RuntimeError(
                "yt-dlp metadata fetch failed for "
                "'https://youtube.com/watch?v=geoABCDEFGH': "
                "ERROR: This video is private"
            )),
        ):
            await run_pipeline(lib_store, item_id, storage_dir)

        item = await lib_store.get_item(item_id)
        assert item["status"] == "error"
        meta = json.loads(item["meta_json"])
        assert meta["youtube_fetch_state"] == "private"

    @pytest.mark.asyncio
    async def test_preview_prefers_primary_transcript(self, lib_store, storage_dir):
        """The card preview uses the primary transcript (fetch's content),
        not whichever language sorts first in the transcripts list."""
        from unittest.mock import patch

        item_id = await lib_store.create_item(
            kind="url:youtube",
            source_url="https://youtube.com/watch?v=preview123",
        )
        item = await lib_store.get_item(item_id)

        mock_result = {
            "title": "Preview Video",
            "author": "Chan",
            "content": "Primary English transcript text.",
            "description": "",
            "thumbnail": None,
            "transcripts": [
                {"language": "ar", "content": "Arabic transcript text here."},
                {"language": "en", "content": "Primary English transcript text."},
            ],
            "metadata": {"video_id": "preview123", "channel": "Chan", "chapters": []},
        }

        with patch(
            "tinyagentos.knowledge_fetchers.youtube.fetch",
            _async_return(mock_result),
        ):
            proc = YouTubeProcessor(lib_store, storage_dir)
            await proc.process(item)

        updated = await lib_store.get_item(item_id)
        meta = json.loads(updated["meta_json"])
        assert meta["preview"] == "Primary English transcript text."


    @pytest.mark.asyncio
    async def test_failure_classification_ignores_keywords_in_url(self, lib_store, storage_dir):
        """A generic fetch failure for a URL that happens to contain
        "private", "unavailable" and "timeout" must classify as
        fetch_failed: classification matches on the error text with the
        source URL stripped, never on the URL itself."""
        from unittest.mock import patch

        url = "https://youtube.com/watch?v=private-unavailable-timeout"
        item_id = await lib_store.create_item(
            kind="url:youtube",
            source_url=url,
        )

        with patch(
            "tinyagentos.knowledge_fetchers.youtube.fetch",
            _async_raise(RuntimeError(
                f"yt-dlp metadata fetch failed for {url!r}: "
                "ERROR: something unexpected happened"
            )),
        ):
            await run_pipeline(lib_store, item_id, storage_dir)

        item = await lib_store.get_item(item_id)
        assert item["status"] == "error"
        meta = json.loads(item["meta_json"])
        assert meta["youtube_fetch_state"] == "fetch_failed"


class TestYouTubeProcessorP2Reprocess:
    @pytest.mark.asyncio
    async def test_successful_reprocess_clears_stale_failure_state(self, lib_store, storage_dir):
        """Reprocessing after a failed, uncaptioned attempt must not keep
        the old youtube_fetch_state or transcript_note once the retry
        lands with captions."""
        from unittest.mock import patch

        item_id = await lib_store.create_item(
            kind="url:youtube",
            source_url="https://youtube.com/watch?v=retry123",
        )
        await lib_store.update_item(item_id, meta_json={
            "youtube_fetch_state": "unavailable",
            "transcript_status": "unavailable",
            "transcript_note": (
                "No subtitles or captions were available for this video."
            ),
        })
        item = await lib_store.get_item(item_id)

        mock_result = {
            "title": "Retry Video",
            "author": "Chan",
            "content": "English transcript.",
            "description": "",
            "thumbnail": None,
            "transcripts": [
                {"language": "en", "content": "English transcript."},
            ],
            "metadata": {
                "video_id": "retry123",
                "channel": "Chan",
                "chapters": [],
            },
        }

        with patch(
            "tinyagentos.knowledge_fetchers.youtube.fetch",
            _async_return(mock_result),
        ):
            proc = YouTubeProcessor(lib_store, storage_dir)
            await proc.process(item)

        updated = await lib_store.get_item(item_id)
        meta = json.loads(updated["meta_json"])
        assert "youtube_fetch_state" not in meta
        assert meta["transcript_status"] == "available"
        assert meta["transcript_languages"] == ["en"]
        assert "transcript_note" not in meta

    @pytest.mark.asyncio
    async def test_uncaptioned_reprocess_clears_stale_languages(self, lib_store, storage_dir):
        """A reprocess that finds no captions must drop the previous
        attempt's transcript_languages."""
        from unittest.mock import patch

        item_id = await lib_store.create_item(
            kind="url:youtube",
            source_url="https://youtube.com/watch?v=retry456",
        )
        await lib_store.update_item(item_id, meta_json={
            "transcript_status": "available",
            "transcript_languages": ["en", "es"],
        })
        item = await lib_store.get_item(item_id)

        mock_result = {
            "title": "Retry Video",
            "author": "Chan",
            "content": "",
            "description": "",
            "thumbnail": None,
            "transcripts": [],
            "metadata": {
                "video_id": "retry456",
                "channel": "Chan",
                "chapters": [],
            },
        }

        with patch(
            "tinyagentos.knowledge_fetchers.youtube.fetch",
            _async_return(mock_result),
        ):
            proc = YouTubeProcessor(lib_store, storage_dir)
            await proc.process(item)

        updated = await lib_store.get_item(item_id)
        meta = json.loads(updated["meta_json"])
        assert meta["transcript_status"] == "unavailable"
        assert "transcript_languages" not in meta
        assert meta["transcript_note"]


# ---------------------------------------------------------------------------
# P3 settings: persisted library settings + storage-cap enforcement (#2060)
# ---------------------------------------------------------------------------


class TestLibrarySettingsStore:
    @pytest.mark.asyncio
    async def test_settings_defaults(self, lib_store):
        """Unset settings return the documented defaults."""
        settings = await lib_store.get_settings()
        assert settings["preferred_quality"] == "720"
        assert settings["storage_cap_bytes"] == 50 * 1024 * 1024 * 1024

    @pytest.mark.asyncio
    async def test_settings_round_trip(self, lib_store):
        await lib_store.update_settings(
            preferred_quality="1080", storage_cap_bytes=12345,
        )
        settings = await lib_store.get_settings()
        assert settings["preferred_quality"] == "1080"
        assert settings["storage_cap_bytes"] == 12345

    @pytest.mark.asyncio
    async def test_settings_partial_update_keeps_other_fields(self, lib_store):
        await lib_store.update_settings(preferred_quality="480")
        await lib_store.update_settings(storage_cap_bytes=999)
        settings = await lib_store.get_settings()
        assert settings["preferred_quality"] == "480"
        assert settings["storage_cap_bytes"] == 999

    @pytest.mark.asyncio
    async def test_settings_invalid_quality_rejected(self, lib_store):
        """Qualities are stored in the backend vocabulary only — the old
        pane labels (low/medium/high) are not valid stored values."""
        with pytest.raises(ValueError):
            await lib_store.update_settings(preferred_quality="high")

    @pytest.mark.asyncio
    async def test_settings_negative_cap_rejected(self, lib_store):
        with pytest.raises(ValueError):
            await lib_store.update_settings(storage_cap_bytes=-1)

    @pytest.mark.asyncio
    async def test_settings_persist_in_db(self, lib_store):
        """Settings live in the library DB, not in process memory."""
        await lib_store.update_settings(preferred_quality="360")
        other = LibraryStore(lib_store.db_path)
        await other.init()
        try:
            settings = await other.get_settings()
            assert settings["preferred_quality"] == "360"
        finally:
            await other.close()

    @pytest.mark.asyncio
    async def test_storage_cap_status(self, lib_store):
        await lib_store.create_item(kind="file", title="a", size_bytes=300)
        await lib_store.update_settings(storage_cap_bytes=200)
        status = await lib_store.storage_cap_status()
        assert status["cap_bytes"] == 200
        assert status["total_bytes"] == 300
        assert status["paused_at_cap"] is True

    @pytest.mark.asyncio
    async def test_storage_cap_status_zero_cap_never_pauses(self, lib_store):
        """A cap of 0 disables the cap entirely."""
        await lib_store.create_item(kind="file", title="a", size_bytes=300)
        await lib_store.update_settings(storage_cap_bytes=0)
        status = await lib_store.storage_cap_status()
        assert status["paused_at_cap"] is False

    @pytest.mark.asyncio
    async def test_update_settings_rejected_update_writes_nothing(self, lib_store):
        """Validation runs before any write: a combined update with a
        valid quality and an invalid cap persists neither field."""
        with pytest.raises(ValueError):
            await lib_store.update_settings(
                preferred_quality="1080", storage_cap_bytes=-1
            )
        settings = await lib_store.get_settings()
        assert settings["preferred_quality"] == "720"


class TestHeavyDownloadStorageCap:
    @pytest.mark.asyncio
    async def test_download_paused_at_cap(self, lib_store, storage_dir):
        """At cap: a paused job is recorded and yt-dlp is never invoked."""
        await lib_store.update_settings(storage_cap_bytes=100)
        await lib_store.create_item(kind="file", title="big", size_bytes=200)
        item_id = await lib_store.create_item(
            kind="url:youtube",
            source_url="https://youtube.com/watch?v=cap-test",
        )

        calls: list = []

        async def _spy(*args, **kwargs):
            calls.append((args, kwargs))
            return None

        from unittest.mock import patch

        from tinyagentos.library_pipeline import run_heavy_pipeline

        with patch("tinyagentos.knowledge_fetchers.youtube.download_video", _spy):
            result = await run_heavy_pipeline(
                lib_store, item_id, storage_dir, quality="720",
            )

        assert calls == []
        assert result is not None
        assert result.get("status") == "paused"
        assert result.get("reason") == "storage_cap"
        jobs = await lib_store.get_item_jobs(item_id)
        heavy = [j for j in jobs if j["stage"] == "heavy_download"]
        assert heavy and heavy[-1]["state"] == "paused"
        assert "cap" in heavy[-1]["error"].lower()

    @pytest.mark.asyncio
    async def test_download_proceeds_below_cap(self, lib_store, storage_dir):
        await lib_store.update_settings(storage_cap_bytes=10_000)
        item_id = await lib_store.create_item(
            kind="url:youtube",
            source_url="https://youtube.com/watch?v=below-cap",
        )
        storage_dir.joinpath("downloads").mkdir(parents=True, exist_ok=True)
        mock_path = str(storage_dir / "downloads" / "test.mp4")
        storage_dir.joinpath("downloads", "test.mp4").write_text("fake data")

        from unittest.mock import patch

        from tinyagentos.library_pipeline import run_heavy_pipeline

        with patch(
            "tinyagentos.knowledge_fetchers.youtube.download_video",
            _async_return(mock_path),
        ):
            result = await run_heavy_pipeline(
                lib_store, item_id, storage_dir, quality="720",
            )
        assert result is not None
        assert result.get("quality") == "720"

    @pytest.mark.asyncio
    async def test_preferred_quality_is_default(self, lib_store, storage_dir):
        """With no explicit/rule/item quality, the settings preference wins
        over the hard-coded 720 fallback."""
        await lib_store.update_settings(preferred_quality="480")
        item_id = await lib_store.create_item(
            kind="url:youtube",
            source_url="https://youtube.com/watch?v=pref-test",
        )
        storage_dir.joinpath("downloads").mkdir(parents=True, exist_ok=True)
        mock_path = str(storage_dir / "downloads" / "test.mp4")
        storage_dir.joinpath("downloads", "test.mp4").write_text("fake data")

        from unittest.mock import patch

        from tinyagentos.library_pipeline import run_heavy_pipeline

        with patch(
            "tinyagentos.knowledge_fetchers.youtube.download_video",
            _async_return(mock_path),
        ):
            result = await run_heavy_pipeline(lib_store, item_id, storage_dir)
        assert result is not None
        assert result["quality"] == "480"


class TestLibrarySettingsRoutes:
    @pytest.mark.asyncio
    async def test_get_settings_defaults(self, client):
        resp = await client.get("/api/library/settings")
        assert resp.status_code == 200
        data = resp.json()
        assert data["preferred_quality"] == "720"
        assert data["storage_cap_bytes"] == 50 * 1024 * 1024 * 1024

    @pytest.mark.asyncio
    async def test_put_settings_round_trip(self, client):
        resp = await client.put(
            "/api/library/settings",
            json={"preferred_quality": "1080", "storage_cap_bytes": 4096},
        )
        assert resp.status_code == 200
        resp = await client.get("/api/library/settings")
        data = resp.json()
        assert data["preferred_quality"] == "1080"
        assert data["storage_cap_bytes"] == 4096

    @pytest.mark.asyncio
    async def test_put_settings_partial(self, client):
        resp = await client.put(
            "/api/library/settings", json={"storage_cap_bytes": 777},
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["storage_cap_bytes"] == 777
        assert data["preferred_quality"] == "720"

    @pytest.mark.asyncio
    async def test_put_settings_invalid_quality(self, client):
        resp = await client.put(
            "/api/library/settings", json={"preferred_quality": "high"},
        )
        assert resp.status_code == 400

    @pytest.mark.asyncio
    async def test_put_settings_negative_cap(self, client):
        resp = await client.put(
            "/api/library/settings", json={"storage_cap_bytes": -5},
        )
        assert resp.status_code == 400

    @pytest.mark.asyncio
    async def test_put_settings_empty_body(self, client):
        resp = await client.put("/api/library/settings", json={})
        assert resp.status_code == 400

    @pytest.mark.asyncio
    async def test_trigger_download_paused_at_cap(self, client, tmp_path):
        """Route-level: at cap the trigger surfaces a paused state (202)
        and records a paused heavy_download job instead of downloading."""
        resp = await client.put(
            "/api/library/settings", json={"storage_cap_bytes": 100},
        )
        assert resp.status_code == 200

        big = tmp_path / "big.txt"
        big.write_bytes(b"x" * 200)
        with open(big, "rb") as f:
            resp = await client.post(
                "/api/library/ingest",
                files={"file": ("big.txt", f, "text/plain")},
            )
        assert resp.status_code == 202

        resp = await client.post(
            "/api/library/ingest",
            data={"url": "https://youtube.com/watch?v=route-cap"},
        )
        assert resp.status_code == 202
        item_id = resp.json()["item_id"]

        resp = await client.post(f"/api/library/items/{item_id}/download")
        assert resp.status_code == 202
        data = resp.json()
        assert data["status"] == "paused"
        assert data["reason"] == "storage_cap"

        resp = await client.get(f"/api/library/items/{item_id}/download/status")
        assert resp.status_code == 200
        jobs = resp.json()["jobs"]
        assert jobs and jobs[-1]["state"] == "paused"

    @pytest.mark.asyncio
    async def test_usage_includes_cap_and_source_breakdown(self, client, tmp_path):
        resp = await client.put(
            "/api/library/settings", json={"storage_cap_bytes": 1000},
        )
        assert resp.status_code == 200

        small = tmp_path / "small.txt"
        small.write_bytes(b"y" * 50)
        with open(small, "rb") as f:
            resp = await client.post(
                "/api/library/ingest",
                files={"file": ("small.txt", f, "text/plain")},
            )
        assert resp.status_code == 202

        resp = await client.get("/api/library/usage")
        assert resp.status_code == 200
        data = resp.json()
        assert data["cap_bytes"] == 1000
        assert data["paused_at_cap"] is False
        assert data["total_bytes"] >= 50
        assert "by_source" in data
        assert isinstance(data["sources"], list)
        assert isinstance(data["items"], list)

    @pytest.mark.asyncio
    async def test_create_duplicate_rule_conflict(self, client):
        resp = await client.post(
            "/api/library/rules", data={"source_pattern": "*.dup.com/*"},
        )
        assert resp.status_code == 201
        resp = await client.post(
            "/api/library/rules", data={"source_pattern": "*.dup.com/*"},
        )
        assert resp.status_code == 409

    @pytest.mark.asyncio
    async def test_trigger_download_rule_quality_beats_settings(self, client):
        """Manual-trigger quality precedence: a matching rule beats the
        settings preferred quality; the setting is only the fallback
        the pipeline applies last."""
        resp = await client.put(
            "/api/library/settings", json={"preferred_quality": "1080"}
        )
        assert resp.status_code == 200
        resp = await client.post(
            "/api/library/rules",
            data={"source_pattern": "*youtube.com/*", "quality": "480"},
        )
        assert resp.status_code == 201

        resp = await client.post(
            "/api/library/ingest",
            data={"url": "https://youtube.com/watch?v=rule-prec"},
        )
        assert resp.status_code == 202
        item_id = resp.json()["item_id"]

        import asyncio as _asyncio
        await _asyncio.sleep(0.5)

        resp = await client.post(f"/api/library/items/{item_id}/download")
        assert resp.status_code == 202
        assert resp.json()["quality"] == "480"


async def _library_member_client(app) -> AsyncClient:
    """Cookie'd client for a non-admin member session on *app*.

    Mirrors tests/test_settings_authz.py::_member_client: the ``client``
    fixture's admin invites a plain member, who gets a session cookie.
    Callers must depend on ``client`` (or otherwise set up the admin)
    before calling this.
    """
    from taos_test_csrf import csrf_event_hooks

    auth_mgr = app.state.auth
    invite_code = auth_mgr.add_user_invite("member", "admin")
    auth_mgr.complete_invite(
        "member", invite_code, "Test Member", "", "memberlibrarypass123"
    )
    member = auth_mgr.find_user("member")
    token = auth_mgr.create_session(member["username"])
    return AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://test",
        cookies={"taos_session": token},
        # Behave like the SPA for CSRF (echo the bound token into the
        # header); without this every mutating request 403s on CSRF
        # before the route's own authorization ever runs.
        event_hooks=csrf_event_hooks(),
    )


class TestLibrarySettingsAdminOnly:
    """#2060 review (jaylfc): the library settings are library-wide, so a
    plain member must not be able to change them for everyone. Writes are
    admin-only (tinyagentos.auth_context.require_admin); reads stay open
    to any signed-in user, matching the mixed-router pattern and the
    desktop pane, which loads the settings for every user."""

    @pytest.mark.asyncio
    async def test_member_put_settings_refused_and_unchanged(self, client, app):
        member_client = await _library_member_client(app)
        try:
            resp = await member_client.put(
                "/api/library/settings",
                json={"preferred_quality": "1080", "storage_cap_bytes": 1},
            )
        finally:
            await member_client.aclose()
        assert resp.status_code == 403
        # The refusal happens before any state changes: the admin's view
        # still shows the untouched defaults.
        resp = await client.get("/api/library/settings")
        assert resp.status_code == 200
        data = resp.json()
        assert data["preferred_quality"] == "720"
        assert data["storage_cap_bytes"] == 50 * 1024 * 1024 * 1024

    @pytest.mark.asyncio
    async def test_member_get_settings_allowed(self, client, app):
        member_client = await _library_member_client(app)
        try:
            resp = await member_client.get("/api/library/settings")
        finally:
            await member_client.aclose()
        assert resp.status_code == 200
        data = resp.json()
        assert data["preferred_quality"] == "720"
        assert data["storage_cap_bytes"] == 50 * 1024 * 1024 * 1024

    @pytest.mark.asyncio
    async def test_admin_put_settings_still_works(self, client):
        resp = await client.put(
            "/api/library/settings",
            json={"preferred_quality": "1080", "storage_cap_bytes": 4096},
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["preferred_quality"] == "1080"
        assert data["storage_cap_bytes"] == 4096
