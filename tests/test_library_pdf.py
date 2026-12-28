"""PDFs with short filter names (/A85, /Fl) in the Library, read with pypdf 7."""
from __future__ import annotations

import base64
import json
import threading
from pathlib import Path

import pytest
import pytest_asyncio

from tinyagentos import library_pipeline
from tinyagentos.library_pipeline import run_pipeline
from tinyagentos.library_store import LibraryStore


@pytest_asyncio.fixture
async def lib_store(tmp_path):
    store = LibraryStore(tmp_path / "library.db")
    await store.init()
    yield store
    await store.close()


@pytest.fixture
def storage_dir(tmp_path):
    path = tmp_path / "library"
    path.mkdir()
    return path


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
async def test_pdf_with_a_short_filter_name_on_the_page_says_why(lib_store, storage_dir):
    """pypdf 7 refuses /A85 on a page stream; the item says so instead of
    the generic "Pipeline failed for kind=pdf"."""
    text = b"BT /F1 12 Tf 20 100 Td (Hello) Tj ET"
    file_path = storage_dir / "short.pdf"
    _write_pdf(file_path, base64.a85encode(text) + b"~>", b"/Filter/A85")
    item_id = await lib_store.create_item(
        kind="pdf", title="short.pdf", storage_path=str(file_path)
    )

    await run_pipeline(lib_store, item_id, storage_dir)

    item = await lib_store.get_item(item_id)
    assert item["status"] == "error"
    assert "not built to the PDF standard" in json.loads(item["meta_json"])["error"]


@pytest.mark.asyncio
async def test_pdf_with_a_short_filter_name_on_an_inline_image_is_read(lib_store, storage_dir):
    """The standard allows /A85 for an image inside a page: that stays readable."""
    image = (
        b"q 10 0 0 10 0 0 cm BI /W 2 /H 2 /CS /RGB /BPC 8 /F /A85 ID "
        + base64.a85encode(bytes(range(12))) + b"~>\nEI Q\n"
    )
    file_path = storage_dir / "inline.pdf"
    _write_pdf(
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


@pytest.mark.asyncio
async def test_pdf_is_read_outside_the_event_loop(lib_store, storage_dir, monkeypatch):
    """A large PDF must not hold up other requests while its text is read."""
    threads = []
    real = library_pipeline.read_pdf

    def spy(path):
        threads.append(threading.get_ident())
        return real(path)

    monkeypatch.setattr(library_pipeline, "read_pdf", spy)
    file_path = storage_dir / "plain.pdf"
    _write_pdf(file_path, b"BT /F1 12 Tf 20 100 Td (Hello) Tj ET", b"")
    item_id = await lib_store.create_item(
        kind="pdf", title="plain.pdf", storage_path=str(file_path)
    )

    await run_pipeline(lib_store, item_id, storage_dir)

    assert (await lib_store.get_item(item_id))["status"] == "ready"
    assert threads and threading.get_ident() not in threads
