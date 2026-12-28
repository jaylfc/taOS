"""Library ingest pipeline — processors for cheap-tier file/text/pdf/image ingestion.

Processors are registered per detected kind and run asynchronously after ingest.
Each processor produces artifacts (e.g. metadata, extracted text, thumbnails)
that are stored on the item and optionally handed off to taosmd collections.
"""

from __future__ import annotations

import asyncio
import json
import logging
import mimetypes
import posixpath
import re
import time
from pathlib import Path
from urllib.parse import unquote

from tinyagentos.library_store import LibraryStore

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Kind detection
# ---------------------------------------------------------------------------

_MIME_KIND_MAP: dict[str, str] = {
    "application/pdf": "pdf",
    "application/json": "text",
    "application/xml": "text",
    "text/xml": "text",
    "image/png": "image",
    "image/jpeg": "image",
    "image/gif": "image",
    "image/webp": "image",
    "image/svg+xml": "image",
    "application/zip": "archive",
    "application/gzip": "archive",
    "application/x-tar": "archive",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document": "docx",
    "application/vnd.openxmlformats-officedocument.presentationml.presentation": "pptx",
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": "xlsx",
    "application/epub+zip": "epub",
}

_EXT_OVERRIDE_MAP: dict[str, str] = {
    ".json": "text",
    ".xml": "text",
    ".log": "text",
    ".yaml": "text", ".yml": "text", ".toml": "text",
    ".pdf": "pdf",
    ".png": "image", ".jpg": "image", ".jpeg": "image",
    ".gif": "image", ".webp": "image", ".svg": "image",
    ".zip": "archive", ".gz": "archive", ".tar": "archive",
    # OOXML only. The legacy binary formats (.doc/.ppt/.xls) are NOT
    # readable by python-docx/python-pptx/openpyxl, so they must not be
    # routed to the OOXML processors: they fall through to kind "file" and
    # FileProcessor, which records metadata and byte size instead of
    # returning nothing.
    ".docx": "docx",
    ".pptx": "pptx",
    ".xlsx": "xlsx",
    ".epub": "epub",
}


def detect_kind(source_url: str = "", content_type: str = "",
                file_path: str = "") -> str:
    """Detect the library item kind from URL, MIME, or file path."""
    if source_url:
        lower = source_url.lower()
        if any(lower.startswith(p) for p in ("https://www.youtube.com/",
                                              "https://youtube.com/",
                                              "https://youtu.be/",
                                              "https://m.youtube.com/")):
            return "url:youtube"
        from tinyagentos.routes.lora_studio import is_civitai_url
        if is_civitai_url(source_url):
            return "url:civitai"
        if any(lower.startswith(p) for p in ("https://", "http://")):
            return "url:web"

    if content_type:
        ct = content_type.split(";")[0].strip().lower()
        if ct in _MIME_KIND_MAP:
            return _MIME_KIND_MAP[ct]
        if ct.startswith("text/"):
            return "text"

    if file_path:
        ext = Path(file_path).suffix.lower()
        if ext in _EXT_OVERRIDE_MAP:
            return _EXT_OVERRIDE_MAP[ext]
        mime_type, _ = mimetypes.guess_type(file_path)
        if mime_type:
            if mime_type.startswith("text/"):
                return "text"
            kind = _MIME_KIND_MAP.get(mime_type)
            if kind:
                return kind

    return "file"


# ---------------------------------------------------------------------------
# Processor registry
# ---------------------------------------------------------------------------

class Processor:
    """Base processor. Subclasses handle one kind of library item."""

    def __init__(self, store: LibraryStore, storage_dir: Path):
        self.store = store
        self.storage_dir = storage_dir

    async def process(self, item: dict) -> list[dict]:
        """Run processing on an item, return list of artifact dicts produced."""
        raise NotImplementedError

    async def _record_rejection(self, item: dict, message: str) -> None:
        """Record a rejected upload on the item's meta and mark it "error".

        A rejected document produces no text artifact, so without this the
        item would end up "ready" with nothing to show and no sign of why
        (review item, taOS #3783). The error lives in the meta where the
        UI surfaces it -- but LibraryItemCard only shows meta.error when
        the status is "error", so the status moves too, and run_pipeline
        leaves it standing instead of stamping "ready" over it.
        """
        meta_json = json.loads(item.get("meta_json", "{}"))
        meta_json["error"] = message
        await self.store.update_item(item["id"], meta_json=meta_json)
        await self.store.update_item_status(item["id"], "error")


class FileProcessor(Processor):
    """Generic file processor — records basic metadata only."""

    async def process(self, item: dict) -> list[dict]:
        item_id = item["id"]
        artifacts: list[dict] = []

        storage_path = item.get("storage_path", "")
        source_url = item.get("source_url", "")
        if storage_path:
            p = Path(storage_path)
            if p.exists():
                stat = p.stat()
                file_meta = {
                    "size_bytes": stat.st_size,
                    "mtime": stat.st_mtime,
                    "source_url": source_url,
                    "processed_at": time.time(),
                    "processor": "FileProcessor/v1",
                }
                # Try mimetype detection
                mime_type, _ = mimetypes.guess_type(p.name)
                if mime_type:
                    file_meta["mime_type"] = mime_type

                # path="" because storage_path is the user's original uploaded
                # file — the reprocess unlink loop must never delete it.
                await self.store.add_artifact(
                    item_id, kind="metadata", path="", meta=file_meta
                )
                artifacts.append({"kind": "metadata", "path": "", "meta": file_meta})

                # Update item bytes
                await self.store.update_item(item_id, bytes=stat.st_size)

        return artifacts


class TextProcessor(Processor):
    """Text file processor — extracts content as text artifact."""

    async def process(self, item: dict) -> list[dict]:
        item_id = item["id"]
        artifacts: list[dict] = []

        storage_path = item.get("storage_path", "")
        if not storage_path:
            return artifacts

        p = Path(storage_path)
        if not p.exists():
            logger.warning("Text processor: file not found %s", storage_path)
            return artifacts

        try:
            char_count = 0
            line_count = 1
            preview = ""
            text_dir = self.storage_dir / "text"
            text_dir.mkdir(parents=True, exist_ok=True)
            text_path = text_dir / f"{item_id}.txt"
            with open(p, "r", encoding="utf-8", errors="replace") as src:
                with open(text_path, "w", encoding="utf-8") as dst:
                    while True:
                        chunk = src.read(8192)
                        if not chunk:
                            break
                        dst.write(chunk)
                        char_count += len(chunk)
                        line_count += chunk.count("\n")
                        if len(preview) < 200:
                            preview += chunk
                            preview = preview[:200]
        except Exception:
            logger.warning("Text processor: could not read %s", storage_path,
                           exc_info=True)
            return artifacts

        text_meta = {
            "char_count": char_count,
            "line_count": line_count,
            "source_url": item.get("source_url", ""),
            "processed_at": time.time(),
            "processor": "TextProcessor/v1",
        }
        await self.store.add_artifact(
            item_id, kind="text", path=str(text_path), meta=text_meta
        )
        artifacts.append({"kind": "text", "path": str(text_path), "meta": text_meta})

        # Store a preview (first 200 chars)
        meta = json.loads(item.get("meta_json", "{}"))
        meta["preview"] = preview
        await self.store.update_item(item_id, meta_json=meta)

        # Auto-title from content if no title
        if not item.get("title"):
            title = preview.strip().split("\n", 1)[0][:100]
            if title:
                await self.store.update_item(item_id, title=title)

        return artifacts


class PdfProcessor(Processor):
    """PDF processor — extracts page count and OCR-ready text (when available)."""

    async def process(self, item: dict) -> list[dict]:
        item_id = item["id"]
        artifacts: list[dict] = []

        storage_path = item.get("storage_path", "")
        if not storage_path:
            return artifacts

        p = Path(storage_path)
        if not p.exists():
            return artifacts

        from pypdf import PdfReader
        from pypdf.errors import DeprecationError
        reader = PdfReader(str(p))
        pdf_meta = {"page_count": len(reader.pages), "has_text": False}

        # Extract text from all pages
        pages_text: list[str] = []
        try:
            for page in reader.pages:
                page_text = page.extract_text()
                if page_text:
                    pages_text.append(page_text)
        except DeprecationError as exc:
            # pypdf 7 refuses short filter names (/A85, /Fl) on a page stream.
            # The PDF standard allows them only for images inside a page.
            logger.error("PdfProcessor: rejected %s: %s", storage_path, exc)
            await self._record_rejection(
                item,
                "This PDF is not built to the PDF standard and cannot be read. "
                "Open it, save it as a new PDF and add that one.",
            )
            return artifacts

        if pages_text:
            text_content = "\n\n".join(pages_text)
            pdf_meta["has_text"] = True
            pdf_meta["char_count"] = len(text_content)

            text_dir = self.storage_dir / "text"
            text_dir.mkdir(parents=True, exist_ok=True)
            text_path = text_dir / f"{item_id}_pdf.txt"
            text_path.write_text(text_content, encoding="utf-8")

            await self.store.add_artifact(
                item_id, kind="text", path=str(text_path),
                meta={"char_count": len(text_content), "pages": len(reader.pages)},
            )
            artifacts.append({
                "kind": "text", "path": str(text_path),
                "meta": {"char_count": len(text_content), "pages": len(reader.pages)},
            })

            # Update item with preview
            preview = text_content[:200]
            meta = json.loads(item.get("meta_json", "{}"))
            meta["preview"] = preview
            await self.store.update_item(item_id, meta_json=meta)

        await self.store.add_artifact(
            item_id, kind="metadata", path="", meta=pdf_meta
        )
        artifacts.append({"kind": "metadata", "path": "", "meta": pdf_meta})

        return artifacts


class DocxProcessor(Processor):
    """DOCX processor — extracts paragraph + table text via python-docx.

    python-docx is an optional dependency: if it is not installed the
    processor logs a warning and returns no artifacts rather than failing
    the whole pipeline (taOS #128 Phase 1).
    """

    async def process(self, item: dict) -> list[dict]:
        item_id = item["id"]
        artifacts: list[dict] = []
        storage_path = item.get("storage_path", "")
        if not storage_path:
            return artifacts
        p = Path(storage_path)
        if not p.exists():
            return artifacts
        try:
            from docx import Document  # noqa: F401 -- presence check; the parse runs in a thread
        except ImportError:
            logger.warning("DocxProcessor: python-docx not installed, skipping %s", storage_path)
            return artifacts
        try:
            parts, paragraph_count = await asyncio.to_thread(self._extract, p)
        except DocumentSecurityError as exc:
            logger.error("DocxProcessor: rejected %s: %s", storage_path, exc)
            await self._record_rejection(item, f"DOCX rejected: {exc}")
            return artifacts
        except Exception:
            logger.warning("DocxProcessor: could not read %s", storage_path, exc_info=True)
            return artifacts
        if not parts:
            return artifacts
        text_content = "\n".join(parts)
        text_dir = self.storage_dir / "text"
        text_dir.mkdir(parents=True, exist_ok=True)
        text_path = text_dir / f"{item_id}_docx.txt"
        text_path.write_text(text_content, encoding="utf-8")
        meta = {"char_count": len(text_content), "paragraph_count": paragraph_count}
        await self.store.add_artifact(item_id, kind="text", path=str(text_path), meta=meta)
        artifacts.append({"kind": "text", "path": str(text_path), "meta": meta})
        meta_json = json.loads(item.get("meta_json", "{}"))
        meta_json["preview"] = text_content[:200]
        await self.store.update_item(item_id, meta_json=meta_json)
        return artifacts


    @staticmethod
    def _extract(p: Path) -> tuple[list[str], int]:
        """Parse one DOCX and return (text parts, paragraph count).

        Runs in a worker thread (see process()): the decompression envelope
        is checked before python-docx is allowed to inflate the archive.
        """
        from docx import Document

        _check_office_envelope(p)
        doc = Document(str(p))
        parts: list[str] = []
        for para in doc.paragraphs:
            if para.text.strip():
                parts.append(para.text)
        for table in doc.tables:
            for row in table.rows:
                cells = [c.text.strip() for c in row.cells if c.text.strip()]
                if cells:
                    parts.append(" | ".join(cells))
        return parts, len(doc.paragraphs)


class PptxProcessor(Processor):
    """PPTX processor — extracts text from all slides via python-pptx.

    python-pptx is an optional dependency: if it is not installed the
    processor logs a warning and returns no artifacts (taOS #128 Phase 1).
    """

    async def process(self, item: dict) -> list[dict]:
        item_id = item["id"]
        artifacts: list[dict] = []
        storage_path = item.get("storage_path", "")
        if not storage_path:
            return artifacts
        p = Path(storage_path)
        if not p.exists():
            return artifacts
        try:
            from pptx import Presentation  # noqa: F401 -- presence check; the parse runs in a thread
        except ImportError:
            logger.warning("PptxProcessor: python-pptx not installed, skipping %s", storage_path)
            return artifacts
        try:
            parts, slide_count = await asyncio.to_thread(self._extract, p)
        except DocumentSecurityError as exc:
            logger.error("PptxProcessor: rejected %s: %s", storage_path, exc)
            await self._record_rejection(item, f"PPTX rejected: {exc}")
            return artifacts
        except Exception:
            logger.warning("PptxProcessor: could not read %s", storage_path, exc_info=True)
            return artifacts
        if not parts:
            return artifacts
        text_content = "\n".join(parts)
        text_dir = self.storage_dir / "text"
        text_dir.mkdir(parents=True, exist_ok=True)
        text_path = text_dir / f"{item_id}_pptx.txt"
        text_path.write_text(text_content, encoding="utf-8")
        meta = {"char_count": len(text_content), "slide_count": slide_count}
        await self.store.add_artifact(item_id, kind="text", path=str(text_path), meta=meta)
        artifacts.append({"kind": "text", "path": str(text_path), "meta": meta})
        meta_json = json.loads(item.get("meta_json", "{}"))
        meta_json["preview"] = text_content[:200]
        await self.store.update_item(item_id, meta_json=meta_json)
        return artifacts


    @staticmethod
    def _extract(p: Path) -> tuple[list[str], int]:
        """Parse one PPTX and return (text parts, slide count).

        Runs in a worker thread (see process()): the decompression envelope
        is checked before python-pptx is allowed to inflate the archive.
        """
        from pptx import Presentation

        _check_office_envelope(p)
        prs = Presentation(str(p))
        parts: list[str] = []
        for slide in prs.slides:
            for shape in PptxProcessor._walk_shapes(slide.shapes):
                if shape.has_text_frame:
                    text = shape.text_frame.text.strip()
                    if text:
                        parts.append(text)
                if shape.has_table:
                    for row in shape.table.rows:
                        cells = [c.text.strip() for c in row.cells if c.text.strip()]
                        if cells:
                            parts.append(" | ".join(cells))
        return parts, len(prs.slides)

    @staticmethod
    def _walk_shapes(shapes):
        """Yield every shape in a shape tree, descending into groups.

        Grouped shapes keep their text on the group's children, so a flat
        iteration of a slide's top-level shapes silently drops any text
        an author grouped (review item, taOS #3783).
        """
        for shape in shapes:
            yield shape
            children = getattr(shape, "shapes", None)
            if children is not None:
                yield from PptxProcessor._walk_shapes(children)


class XlsxProcessor(Processor):
    """XLSX processor — extracts cell values as tab-separated rows via openpyxl.

    openpyxl is an optional dependency: if it is not installed the
    processor logs a warning and returns no artifacts (taOS #128 Phase 1).
    """

    async def process(self, item: dict) -> list[dict]:
        item_id = item["id"]
        artifacts: list[dict] = []
        storage_path = item.get("storage_path", "")
        if not storage_path:
            return artifacts
        p = Path(storage_path)
        if not p.exists():
            return artifacts
        try:
            from openpyxl import load_workbook  # noqa: F401 -- presence check; the parse runs in a thread
        except ImportError:
            logger.warning("XlsxProcessor: openpyxl not installed, skipping %s", storage_path)
            return artifacts
        try:
            parts, sheet_count = await asyncio.to_thread(self._extract, p)
        except DocumentSecurityError as exc:
            logger.error("XlsxProcessor: rejected %s: %s", storage_path, exc)
            await self._record_rejection(item, f"XLSX rejected: {exc}")
            return artifacts
        except Exception:
            logger.warning("XlsxProcessor: could not read %s", storage_path, exc_info=True)
            return artifacts
        if not parts:
            return artifacts
        text_content = "\n".join(parts)
        text_dir = self.storage_dir / "text"
        text_dir.mkdir(parents=True, exist_ok=True)
        text_path = text_dir / f"{item_id}_xlsx.txt"
        text_path.write_text(text_content, encoding="utf-8")
        meta = {"char_count": len(text_content), "sheet_count": sheet_count}
        await self.store.add_artifact(item_id, kind="text", path=str(text_path), meta=meta)
        artifacts.append({"kind": "text", "path": str(text_path), "meta": meta})
        meta_json = json.loads(item.get("meta_json", "{}"))
        meta_json["preview"] = text_content[:200]
        await self.store.update_item(item_id, meta_json=meta_json)
        return artifacts


    @staticmethod
    def _extract(p: Path) -> tuple[list[str], int]:
        """Parse one XLSX and return (text parts, sheet count).

        Runs in a worker thread (see process()): the decompression envelope
        is checked before openpyxl is allowed to inflate the archive, and
        the workbook is closed even when a sheet fails to read.
        """
        from openpyxl import load_workbook

        _check_office_envelope(p)
        wb = load_workbook(str(p), read_only=True, data_only=True)
        try:
            parts: list[str] = []
            sheet_count = 0
            for ws in wb.worksheets:
                sheet_count += 1
                parts.append(f"=== Sheet: {ws.title} ===")
                for row in ws.iter_rows(values_only=True):
                    cells = [str(c) for c in row if c is not None and str(c).strip()]
                    if cells:
                        parts.append("\t".join(cells))
            return parts, sheet_count
        finally:
            wb.close()


class DocumentSecurityError(Exception):
    """An uploaded Office document exceeded the decompression safety
    envelope (or is not a readable OOXML archive at all)."""


# EPUB uploads are untrusted, so decompression is bounded in three ways:
# entry count, per-entry bytes and total bytes read. A zip bomb (a small
# archive whose metadata declares gigabytes of content) is rejected before
# anything large is materialised. Real books sit far below these caps.
EPUB_MAX_ENTRIES = 2000
EPUB_MAX_ENTRY_BYTES = 16 * 1024 * 1024
EPUB_MAX_TOTAL_BYTES = 64 * 1024 * 1024


class EpubSecurityError(Exception):
    """An EPUB upload exceeded the decompression safety envelope or carried
    XML that is unsafe to parse (DTD / entity declarations)."""


# OOXML uploads are untrusted zips too: python-docx / python-pptx /
# openpyxl inflate whatever they are handed, so the declared entry count
# and total decompressed size are checked against the same envelope the
# EPUB path uses *before* the parser runs (review item, taOS #3783). The
# parsers read the file themselves, so unlike EPUB this is a declared-size
# gate, not a budgeted read -- which is also why the parse runs in a thread.
OFFICE_MAX_ENTRIES = EPUB_MAX_ENTRIES
OFFICE_MAX_TOTAL_BYTES = EPUB_MAX_TOTAL_BYTES


def _check_office_envelope(path: Path) -> None:
    """Reject an OOXML archive whose entry count or declared size busts the caps."""
    import zipfile

    try:
        with zipfile.ZipFile(str(path)) as zf:
            infos = zf.infolist()
    except (zipfile.BadZipFile, OSError) as exc:
        raise DocumentSecurityError(f"not a readable OOXML archive: {exc}") from exc
    if len(infos) > OFFICE_MAX_ENTRIES:
        raise DocumentSecurityError(
            f"{len(infos)} entries exceeds the cap of {OFFICE_MAX_ENTRIES}"
        )
    declared = sum(info.file_size for info in infos)
    if declared > OFFICE_MAX_TOTAL_BYTES:
        raise DocumentSecurityError(
            f"declared {declared} uncompressed bytes exceeds the cap of "
            f"{OFFICE_MAX_TOTAL_BYTES}"
        )


class _DtdConstructFound(Exception):
    """Internal signal: an expat handler saw an entity declaration or a
    DTD internal subset in an untrusted EPUB XML document."""


def _reject_dtd_constructs(raw: bytes) -> None:
    """Reject XML that declares entities, at the parser level.

    The check runs on expat itself (the parser the stdlib ElementTree is
    built on), which reads the document's own encoding from the bytes.
    A decode-and-scan pass misreads two UTF-16 shapes -- big-endian with
    no BOM (the scan decoded it as little-endian) and little-endian
    starting with whitespace (never detected as UTF-16 at all) -- and
    both sailed through with their entities expanded by the parser
    (review item, taOS #3783). Any entity declaration raises, as does a
    DOCTYPE with an internal subset, which is where entities live. A
    bare DOCTYPE is fine: real EPUB 2/3 chapters carry one.
    """
    from xml.parsers import expat

    def _entity_decl(*_args):
        raise _DtdConstructFound

    def _doctype(_name, _system_id, _public_id, has_internal_subset):
        if has_internal_subset:
            raise _DtdConstructFound

    parser = expat.ParserCreate()
    parser.EntityDeclHandler = _entity_decl
    parser.StartDoctypeDeclHandler = _doctype
    try:
        parser.Parse(raw, True)
    except _DtdConstructFound:
        raise EpubSecurityError(
            "XML declares an entity or a DTD internal subset -- rejected"
        ) from None
    except expat.ExpatError:
        # Not well-formed. That is not a rejection: the parse in
        # _parse_epub_xml reports it the way it always has (an unreadable
        # container/OPF, a skipped chapter).
        pass


def _parse_epub_xml(raw: bytes):
    """Parse one untrusted EPUB XML document with no entities.

    Entity declarations and DTD internal subsets are rejected by
    :func:`_reject_dtd_constructs` before any tree is built, whatever
    the document's encoding. ``defusedxml`` is used when installed (the
    ``library`` extra pulls it in); its own refusals are re-raised as
    :class:`EpubSecurityError` so they reject the book instead of
    surfacing as a ValueError the chapter loop would quietly skip.
    Without defusedxml the stdlib parser is used: it performs no
    network I/O, so an external entity can never be fetched, and the
    parser-level check has already cleared the document of entity
    declarations.
    """
    _reject_dtd_constructs(raw)
    try:
        from defusedxml.common import DefusedXmlException
        from defusedxml.ElementTree import fromstring as _defused_fromstring
    except ImportError:
        import xml.etree.ElementTree as ET  # noqa: S314 -- entities rejected at the parser level above
        return ET.fromstring(raw)
    try:
        return _defused_fromstring(raw)
    except DefusedXmlException as exc:
        raise EpubSecurityError(
            f"XML refused by defusedxml -- rejected: {exc}"
        ) from exc


def _check_epub_envelope(zf) -> None:
    """Reject an archive whose entry count or declared size busts the caps."""
    infos = zf.infolist()
    if len(infos) > EPUB_MAX_ENTRIES:
        raise EpubSecurityError(
            f"{len(infos)} entries exceeds the cap of {EPUB_MAX_ENTRIES}"
        )
    declared = sum(info.file_size for info in infos)
    if declared > EPUB_MAX_TOTAL_BYTES:
        raise EpubSecurityError(
            f"declared {declared} uncompressed bytes exceeds the cap of "
            f"{EPUB_MAX_TOTAL_BYTES}"
        )


def _read_epub_entry(zf, name: str, budget: int) -> bytes:
    """Read one zip entry, never decompressing more than ``budget`` bytes.

    Reading ``budget + 1`` bytes detects an entry that lies about its
    declared size in the central directory instead of trusting it.
    """
    with zf.open(name) as fh:
        raw = fh.read(budget + 1)
    if len(raw) > budget:
        raise EpubSecurityError(
            f"entry {name!r} decompresses past the {budget}-byte cap"
        )
    return raw


class EpubProcessor(Processor):
    """EPUB processor -- extracts chapter text via stdlib zipfile + XML.

    EPUB is a zip of XHTML files; no third-party dependency is needed.
    Reads the OPF spine for chapter order, falls back to alphabetical
    file order when the spine is absent or unreadable (taOS #128 Phase 1).
    Untrusted input: decompression is bounded and XML is parsed without
    DTDs or entity expansion.
    """

    async def process(self, item: dict) -> list[dict]:
        item_id = item["id"]
        artifacts: list[dict] = []
        storage_path = item.get("storage_path", "")
        if not storage_path:
            return artifacts
        p = Path(storage_path)
        if not p.exists():
            return artifacts
        import zipfile

        try:
            zf = zipfile.ZipFile(str(p))
        except (zipfile.BadZipFile, OSError):
            logger.warning("EpubProcessor: could not read %s", storage_path, exc_info=True)
            return artifacts
        try:
            try:
                parts = await asyncio.to_thread(self._extract_chapters, zf)
            except EpubSecurityError as exc:
                logger.error("EpubProcessor: rejected %s: %s", storage_path, exc)
                await self._record_rejection(item, f"EPUB rejected: {exc}")
                return artifacts
            if not parts:
                return artifacts
            text_content = "\n\n".join(parts)
            text_dir = self.storage_dir / "text"
            text_dir.mkdir(parents=True, exist_ok=True)
            text_path = text_dir / f"{item_id}_epub.txt"
            text_path.write_text(text_content, encoding="utf-8")
            meta = {"char_count": len(text_content), "chapter_count": len(parts)}
            await self.store.add_artifact(item_id, kind="text", path=str(text_path), meta=meta)
            artifacts.append({"kind": "text", "path": str(text_path), "meta": meta})
            meta_json = json.loads(item.get("meta_json", "{}"))
            meta_json["preview"] = text_content[:200]
            await self.store.update_item(item_id, meta_json=meta_json)
            return artifacts
        finally:
            zf.close()

    @staticmethod
    def _extract_chapters(zf) -> list[str]:
        """Return one text blob per chapter, in spine order when available.

        Raises :class:`EpubSecurityError` when the archive busts a
        decompression cap or any XML document declares an entity or a
        DTD internal subset.
        """
        import xml.etree.ElementTree as ET  # noqa: S314 -- names the parse-error type only

        # ET.ParseError derives from SyntaxError, defusedxml's errors from
        # ValueError; both mean "this document is unusable".
        xml_errors = (ValueError, ET.ParseError)

        _check_epub_envelope(zf)

        # Find the OPF file via container.xml
        opf_path = None
        try:
            container = _parse_epub_xml(
                _read_epub_entry(zf, "META-INF/container.xml", EPUB_MAX_ENTRY_BYTES)
            )
            ns = {"c": "urn:oasis:names:tc:opendocument:xmlns:container"}
            rootfile = container.find("c:rootfiles/c:rootfile", ns)
            if rootfile is not None:
                opf_path = rootfile.get("full-path")
        except KeyError:
            logger.debug("EpubProcessor: no META-INF/container.xml")
        except xml_errors as exc:
            logger.debug("EpubProcessor: unreadable container.xml: %s", exc)

        # Spine order from OPF, else alphabetical XHTML
        ordered: list[str] = []
        if opf_path:
            try:
                opf = _parse_epub_xml(
                    _read_epub_entry(zf, opf_path, EPUB_MAX_ENTRY_BYTES)
                )
                opf_ns = {"o": "http://www.idpf.org/2007/opf"}
                base = str(Path(opf_path).parent)
                id_to_href: dict[str, str] = {}
                for item_el in opf.findall(".//o:manifest/o:item", opf_ns):
                    if item_el.get("media-type") in ("application/xhtml+xml", "text/html"):
                        # Manifest hrefs are URI-escaped and may carry dot
                        # segments; archive entry names are neither. Unquote
                        # and normalise so the spine order can actually be
                        # matched against the archive (review item, #3783).
                        href = unquote(item_el.get("href", ""))
                        full = f"{base}/{href}" if base not in ("", ".") else href
                        id_to_href[item_el.get("id", "")] = posixpath.normpath(full)
                for ref in opf.findall(".//o:spine/o:itemref", opf_ns):
                    href = id_to_href.get(ref.get("idref", ""))
                    if href:
                        ordered.append(href)
            except KeyError:
                logger.debug("EpubProcessor: OPF %s missing from archive", opf_path)
            except xml_errors as exc:
                logger.debug("EpubProcessor: unreadable OPF %s: %s", opf_path, exc)
        if ordered:
            # A spine whose entries match nothing in the archive (a base
            # path the entries do not share, say) is no better than no
            # spine: fall back to alphabetical order (review item, #3783).
            names = set(zf.namelist())
            if not any(name in names for name in ordered):
                ordered = []
        if not ordered:
            ordered = sorted(
                n for n in zf.namelist()
                if n.lower().endswith((".xhtml", ".html", ".htm"))
            )

        parts: list[str] = []
        consumed = 0
        for name in ordered:
            remaining = EPUB_MAX_TOTAL_BYTES - consumed
            if remaining <= 0:
                raise EpubSecurityError(
                    f"decompressed content exceeds the cap of {EPUB_MAX_TOTAL_BYTES} bytes"
                )
            try:
                raw = _read_epub_entry(
                    zf, name, min(EPUB_MAX_ENTRY_BYTES, remaining)
                )
            except KeyError:
                continue
            consumed += len(raw)
            try:
                root = _parse_epub_xml(raw)
            except xml_errors:
                # One malformed chapter must not abort the whole book; an
                # entity declaration is fatal and raised above instead.
                logger.debug("EpubProcessor: skipping unparseable chapter %s", name)
                continue
            # Strip tags, keep text (namespace-agnostic)
            texts: list[str] = []
            for el in root.iter():
                if el.text and el.text.strip():
                    texts.append(el.text.strip())
                if el.tail and el.tail.strip():
                    texts.append(el.tail.strip())
            if texts:
                parts.append(" ".join(texts))
        return parts


class ImageProcessor(Processor):
    """Image processor — records dimensions, creates thumbnail.

    Thumbnail generation requires Pillow (PIL), which is always available in
    the taOS dev dependencies.
    """

    async def process(self, item: dict) -> list[dict]:
        item_id = item["id"]
        artifacts: list[dict] = []

        storage_path = item.get("storage_path", "")
        if not storage_path:
            return artifacts

        p = Path(storage_path)
        if not p.exists():
            return artifacts

        img_meta: dict = {"width": 0, "height": 0, "format": ""}

        try:
            from PIL import Image
            with Image.open(p) as img:
                img_meta["width"] = img.width
                img_meta["height"] = img.height
                img_meta["format"] = img.format or ""

                # Create thumbnail (max 320px on longest side)
                thumb_dir = self.storage_dir / "thumbs"
                thumb_dir.mkdir(parents=True, exist_ok=True)
                thumb_path = thumb_dir / f"{item_id}_thumb.jpg"

                img.thumbnail((320, 320))
                # Convert to RGB if needed (e.g. RGBA/PNG → JPEG).
                # JPEG supports only "L", "RGB", "CMYK"; all other modes
                # (including LA, PA, I;16) must be converted first.
                if img.mode not in ("RGB", "L", "CMYK"):
                    img = img.convert("RGB")
                img.save(thumb_path, "JPEG", quality=75)

                img_meta["thumbnail"] = str(thumb_path)
                await self.store.add_artifact(
                    item_id, kind="thumbnail", path=str(thumb_path),
                    meta={"width": img.width, "height": img.height},
                )
                artifacts.append({
                    "kind": "thumbnail", "path": str(thumb_path),
                    "meta": {"width": img.width, "height": img.height},
                })
        except ImportError:
            logger.debug("PIL not available — image processing skipped")
        except Exception:
            logger.warning("Image processing failed for %s", storage_path,
                           exc_info=True)

        await self.store.add_artifact(
            item_id, kind="metadata", path="", meta=img_meta
        )
        artifacts.append({"kind": "metadata", "path": "", "meta": img_meta})

        return artifacts


def _classify_youtube_failure(
    exc: BaseException, url: str = "",
) -> tuple[str, str]:
    """Classify a yt-dlp fetch failure into a card-visible state + label.

    The states are the failure states issue #2059 names for the item card
    data (unavailable video, geo-block, private video), plus timeout and
    a generic fetch failure for everything else.

    Keyword matching runs on the error text with URLs stripped: the
    message embeds the source URL (fetch() formats it into its
    RuntimeError, and yt-dlp echoes it), and a URL that happens to
    contain "private", "unavailable" or "timeout" must not drive the
    classification.
    """
    if isinstance(exc, asyncio.TimeoutError):
        return "timeout", "fetch timed out"
    message = str(exc).lower()
    if url:
        message = message.replace(url.lower(), " ")
    message = re.sub(r"https?://\S+", " ", message)
    if (
        "in your country" in message
        or "geo-block" in message
        or "geoblock" in message
        or "geographic" in message
    ):
        return "geo_blocked", "geo-blocked"
    if "private" in message:
        return "private", "private"
    if "unavailable" in message:
        return "unavailable", "unavailable"
    if "timed out" in message or "timeout" in message:
        return "timeout", "fetch timed out"
    return "fetch_failed", "could not be fetched"


class YouTubeProcessor(Processor):
    """YouTube URL processor — cheap tier: metadata, thumbnail, transcript, chapters.

    Uses yt-dlp via the knowledge_fetchers.youtube module to fetch video
    metadata and captions without downloading the video file. Produces
    artifacts that flow into taosmd collections for agent querying.

    The cheap tier (per the design doc, docs/design/library-app.md section 4)
    covers steps 1-4: canonical link, title, channel, description, thumbnail,
    duration, upload date, subtitles/transcript, chapters.
    """

    # Backstop for the whole fetch() call (seconds). fetch() enforces
    # its own per-step budgets (120 s for the metadata step and 120 s
    # for each caption step); this outer limit leaves room for all of
    # them and only guards against a fetch hanging outside its steps.
    _YTDLP_TIMEOUT = 390

    async def process(self, item: dict) -> list[dict]:
        item_id = item["id"]
        source_url = item.get("source_url", "")
        artifacts: list[dict] = []

        if not source_url:
            return artifacts

        # Fetch failures are recorded as an explicit failure state on the
        # item card (#2059 deliverable 3) rather than propagating into
        # run_pipeline's generic "Pipeline failed" message: the card shows
        # WHY (unavailable / geo-blocked / private / timed out), and the
        # item still ends in "error" via _record_rejection, so a failed
        # yt-dlp invocation never silently looks successful.
        from tinyagentos.knowledge_fetchers.youtube import (
            fetch,
            format_timestamp,
        )

        media_dir = self.storage_dir / "youtube"
        # On timeout wait_for cancels fetch(), whose own finally kills only
        # the subprocesses this fetch started.
        try:
            result = await asyncio.wait_for(
                fetch(source_url, media_dir=media_dir),
                timeout=self._YTDLP_TIMEOUT,
            )
        except Exception as exc:
            state, label = _classify_youtube_failure(exc, source_url)
            text = str(exc).strip()
            detail = text.splitlines()[-1][:300] if text else type(exc).__name__
            failed_meta = json.loads(item.get("meta_json", "{}"))
            failed_meta["youtube_fetch_state"] = state
            await self._record_rejection(
                {**item, "meta_json": json.dumps(failed_meta)},
                f"YouTube video {label}: {detail}",
            )
            return []

        title = result.get("title", "")
        if title and not item.get("title"):
            await self.store.update_item(item_id, title=title)

        meta = result.get("metadata", {})

        # Update item meta_json with structured video metadata
        stored_meta = json.loads(item.get("meta_json", "{}"))
        # A previous attempt's failure state must not survive this one:
        # the availability keys below are owned by the latest outcome.
        stored_meta.pop("youtube_fetch_state", None)
        stored_meta.update({
            "video_id": meta.get("video_id", ""),
            "channel": meta.get("channel", ""),
            "duration": meta.get("duration"),
            "views": meta.get("views"),
            "upload_date": meta.get("upload_date", ""),
        })
        await self.store.update_item(item_id, meta_json=stored_meta)

        # Artifact: metadata
        await self.store.add_artifact(
            item_id, kind="metadata", path=source_url, meta=meta,
        )
        artifacts.append({"kind": "metadata", "path": source_url, "meta": meta})

        # Artifact: thumbnail (if downloaded)
        thumbnail = result.get("thumbnail")
        if thumbnail and Path(thumbnail).exists():
            await self.store.add_artifact(
                item_id, kind="thumbnail", path=thumbnail,
                meta={"source": "youtube"},
            )
            artifacts.append({
                "kind": "thumbnail", "path": thumbnail,
                "meta": {"source": "youtube"},
            })

        # Artifact: description — a text artifact in its own right, so the
        # collections handoff indexes it (library_collections lists
        # "description" among its text kinds). fetch() used to drop the
        # description entirely (#2059).
        from tinyagentos.atomic_io import atomic_write_text

        description = result.get("description", "") or meta.get("description", "")
        if description:
            desc_dir = self.storage_dir / "descriptions"
            desc_dir.mkdir(parents=True, exist_ok=True)
            desc_path = desc_dir / f"{item_id}_description.txt"
            await asyncio.to_thread(atomic_write_text, desc_path, description)
            desc_meta = {"char_count": len(description), "source": "youtube"}
            await self.store.add_artifact(
                item_id, kind="description", path=str(desc_path), meta=desc_meta,
            )
            artifacts.append({
                "kind": "description", "path": str(desc_path), "meta": desc_meta,
            })

        # Artifacts: one transcript per caption language (#2059 — the spec
        # asks for subtitles/transcript in all available languages).
        # fetch() returns them under "transcripts"; older fetch results
        # only carry the single "content" string, treated as English.
        transcripts = result.get("transcripts") or []
        if not transcripts and result.get("content"):
            transcripts = [{"language": "en", "content": result["content"]}]

        languages: list[str] = []
        preview_text = ""
        for idx, entry in enumerate(transcripts):
            text = entry.get("content", "")
            if not text:
                continue
            language = entry.get("language", "unknown")
            languages.append(language)
            if not preview_text:
                preview_text = text
            transcript_dir = self.storage_dir / "transcripts"
            transcript_dir.mkdir(parents=True, exist_ok=True)
            if idx == 0:
                fname = f"{item_id}_transcript.txt"
            else:
                fname = f"{item_id}_transcript_{language}.txt"
            transcript_path = transcript_dir / fname
            await asyncio.to_thread(atomic_write_text, transcript_path, text)
            transcript_meta = {"char_count": len(text), "language": language}
            await self.store.add_artifact(
                item_id, kind="transcript", path=str(transcript_path),
                meta=transcript_meta,
            )
            artifacts.append({
                "kind": "transcript", "path": str(transcript_path),
                "meta": transcript_meta,
            })

        # Transcript state belongs on the item card data (#2059
        # deliverable 3): a video without captions must say so, not
        # silently land with metadata only.
        if languages:
            stored_meta["transcript_status"] = "available"
            stored_meta["transcript_languages"] = languages
            stored_meta.pop("transcript_note", None)
        else:
            stored_meta["transcript_status"] = "unavailable"
            stored_meta.pop("transcript_languages", None)
            stored_meta["transcript_note"] = (
                "No subtitles or captions were available for this video."
            )

        # Store preview for item card (transcript first, then description)
        preview_source = result.get("content") or preview_text or description
        if preview_source:
            stored_meta["preview"] = preview_source[:200]
        await self.store.update_item(item_id, meta_json=stored_meta)

        # Artifact: chapters (if available)
        chapters = meta.get("chapters", [])
        if chapters:
            chapters_lines: list[str] = []
            for ch in chapters:
                ts = format_timestamp(ch.get("start_time", 0))
                ch_title = ch.get("title", "")
                chapters_lines.append(f"[{ts}] {ch_title}")

            chapters_text = "\n".join(chapters_lines)
            chapters_dir = self.storage_dir / "chapters"
            chapters_dir.mkdir(parents=True, exist_ok=True)
            chapters_path = chapters_dir / f"{item_id}_chapters.txt"
            chapters_path.write_text(chapters_text, encoding="utf-8")

            await self.store.add_artifact(
                item_id, kind="chapters", path=str(chapters_path),
                meta={"count": len(chapters)},
            )
            artifacts.append({
                "kind": "chapters", "path": str(chapters_path),
                "meta": {"count": len(chapters)},
            })

        return artifacts


class WebProcessor(Processor):
    """Generic web-page URL processor — extracts readable text from HTML.

    Fetches the URL (SSRF-guarded against loopback/link-local/private hosts),
    then extracts the main content using readability-lxml. Falls back to a
    simple tag-stripping approach when readability-lxml is not installed.

    Produces a text artifact suitable for taosmd collection indexing so that
    agents granted the collection can query the page content.
    """

    _MAX_WEB_REDIRECTS = 5
    _MAX_WEB_BYTES = 10 * 1024 * 1024  # 10 MB
    _TOTAL_TIMEOUT = 60  # wall-clock deadline

    async def _record_text_state(self, item: dict) -> None:
        """Record "fetched, but no readable text" on the item card data.

        Without this, a page whose extraction comes back empty looks like
        a successful ingest that simply has nothing to index (#2059 — no
        silent empty results).
        """
        stored_meta = json.loads(item.get("meta_json", "{}"))
        stored_meta["text_status"] = "no_text_extracted"
        stored_meta["text_note"] = (
            "The page was fetched, but no readable text could be "
            "extracted from it."
        )
        await self.store.update_item(item["id"], meta_json=stored_meta)

    async def process(self, item: dict) -> list[dict]:
        item_id = item["id"]
        source_url = item.get("source_url", "")
        artifacts: list[dict] = []

        if not source_url:
            return artifacts

        from urllib.parse import urljoin

        import httpx

        from tinyagentos.routes.desktop_browser.ssrf import (
            SsrfBlockedError,
            guarded_async_client,
            validate_url_or_raise,
        )

        # Fetch the page (SSRF-guarded, redirect-safe, size-capped, content-type gated).
        # Uses client.stream() so the body is never fully buffered before the cap runs
        # — a hostile server streaming a multi-GB text/html body is OOM-safe.
        async def _fetch() -> tuple[str, str, bytes]:
            current_url = source_url
            # One client (one pool, one SSL context, one pinned backend) serves
            # every hop of the redirect chain — the inner backend re-resolves
            # and re-validates per connection anyway (see ssrf.py), so reuse
            # across hops is exactly what it was designed for.
            async with guarded_async_client(
                timeout=httpx.Timeout(30),
                follow_redirects=False,
            ) as client:
                for _hop in range(self._MAX_WEB_REDIRECTS + 1):
                    validate_url_or_raise(current_url)

                    async with client.stream("GET", current_url) as resp:
                        status_code = resp.status_code

                        if status_code >= 400:
                            resp.raise_for_status()

                        # Redirect: grab Location, update URL, continue loop.
                        if status_code in (301, 302, 303, 307, 308) and resp.headers.get("location"):
                            current_url = urljoin(current_url, resp.headers["location"])
                            # fall through → exit with → _hop advances
                        else:
                            from tinyagentos.web_fetch import stream_text_response
                            content_type, encoding, body = await stream_text_response(
                                resp, max_bytes=self._MAX_WEB_BYTES,
                            )
                            return content_type, encoding, body
                else:
                    raise SsrfBlockedError(
                        f"too many redirects fetching {source_url!r}"
                    )

        try:
            content_type, encoding, body = await asyncio.wait_for(
                _fetch(), timeout=self._TOTAL_TIMEOUT,
            )
        except asyncio.TimeoutError:
            raise ValueError(
                f"Timed out after {self._TOTAL_TIMEOUT}s fetching {source_url!r}"
            )

        html = body.decode(encoding, errors="replace")

        if not html:
            await self._record_text_state(item)
            return artifacts

        # Extract readable text
        content = _extract_readable_text(html, source_url)

        # Extract title from <title> tag if item has no title
        import html as _html_mod
        title = item.get("title", "")
        if not title or title == source_url:
            import re
            m = re.search(
                r"<title[^>]*>([^<]+)</title>", html, re.IGNORECASE,
            )
            if m:
                title = _html_mod.unescape(m.group(1)).strip()[:200]
                await self.store.update_item(item_id, title=title)

        # Artifact: metadata
        page_meta = {
            "char_count": len(content),
            "content_type": content_type,
        }
        await self.store.add_artifact(
            item_id, kind="metadata", path=source_url, meta=page_meta,
        )
        artifacts.append({
            "kind": "metadata", "path": source_url, "meta": page_meta,
        })

        # Artifact: extracted text
        if content:
            text_dir = self.storage_dir / "text"
            text_dir.mkdir(parents=True, exist_ok=True)
            text_path = text_dir / f"{item_id}_web.txt"
            text_path.write_text(content, encoding="utf-8")

            text_meta = {
                "char_count": len(content),
                "source": "readability",
            }
            await self.store.add_artifact(
                item_id, kind="text", path=str(text_path), meta=text_meta,
            )
            artifacts.append({
                "kind": "text", "path": str(text_path), "meta": text_meta,
            })

            # Store preview
            preview = content[:200]
            stored_meta = json.loads(item.get("meta_json", "{}"))
            stored_meta["preview"] = preview
            await self.store.update_item(item_id, meta_json=stored_meta)
        else:
            await self._record_text_state(item)

        return artifacts


def _read_lora_proxy_url(config_path: Path) -> str:
    """Read ``lora_ingest_proxy_url`` from config.yaml without side effects.

    Deliberately not ``load_config()``: that function persists a legacy
    litellm_port pin when one is missing, which would make a background
    Library ingest rewrite the user's configuration file.
    """
    if not config_path.exists():
        return ""
    try:
        import yaml

        data = yaml.safe_load(config_path.read_text()) or {}
    except Exception:
        logger.warning("Could not read %s for the LoRA ingest proxy", config_path, exc_info=True)
        return ""
    if not isinstance(data, dict):
        return ""
    return str(data.get("lora_ingest_proxy_url", "") or "")


class CivitaiProcessor(Processor):
    """Civitai model-page URL processor -- delegates to the LoRA Studio ingest job.

    A url:civitai library item never gets its own file storage; the LoRA row
    (and its safetensors + previews) lives under models_root()/loras/, owned
    by LoRA Studio. This processor creates that row, runs the same ingest
    job POST /api/loras/ingest uses, and links the resulting lora_id back
    onto the library item.

    Unlike WebProcessor, the 10 MB cap does not apply here -- LoRA
    safetensors files are routinely hundreds of MB.
    """

    async def process(self, item: dict) -> list[dict]:
        item_id = item["id"]
        source_url = item.get("source_url", "")
        artifacts: list[dict] = []
        if not source_url:
            return artifacts

        from tinyagentos.lora_store import LoraStore
        from tinyagentos.routes.lora_studio import (
            CivitaiUrlError,
            lora_slug,
            parse_civitai_url,
            run_civitai_ingest,
        )

        try:
            model_id, url_slug, version_id = parse_civitai_url(source_url)
        except CivitaiUrlError as e:
            raise ValueError(str(e)) from e

        lora_id = f"lora-{lora_slug(url_slug, model_id)}"
        data_dir = self.storage_dir.parent
        lora_store = LoraStore(data_dir / "loras.db")
        await lora_store.init()
        try:
            await lora_store.create_pending(
                lora_id, source_url=source_url,
                civitai_model_id=model_id, civitai_version_id=version_id,
            )

            # Read the single key directly rather than via load_config():
            # load_config persists a legacy litellm_port pin as a side effect,
            # so calling it here would let a background ingest rewrite the
            # user's config.yaml.
            proxy_url = _read_lora_proxy_url(data_dir / "config.yaml")

            # Any failure raises -- let it propagate so run_pipeline marks
            # this library item as "error", same as YouTubeProcessor.
            await run_civitai_ingest(lora_store, lora_id, proxy_url)
            row = await lora_store.get(lora_id)
        finally:
            await lora_store.close()

        if row and not item.get("title") and row.get("name"):
            await self.store.update_item(item_id, title=row["name"])

        meta = {"lora_id": lora_id, "status": (row or {}).get("status", "")}
        await self.store.add_artifact(item_id, kind="lora", path="", meta=meta)
        artifacts.append({"kind": "lora", "path": "", "meta": meta})

        stored_meta = json.loads(item.get("meta_json", "{}"))
        stored_meta["lora_id"] = lora_id
        await self.store.update_item(item_id, meta_json=stored_meta)

        return artifacts


def _extract_readable_text(html: str, source_url: str = "") -> str:
    """Extract the main readable content from an HTML page.

    Uses readability-lxml when available; falls back to simple tag-stripping.
    """
    try:
        from readability import Document
        doc = Document(html)
        content = doc.summary()
        # Strip remaining HTML from readability output
        import re
        text = re.sub(r"<[^>]+>", " ", content)
        text = re.sub(r"\s+", " ", text).strip()
        # Always return the text, don't filter by length
        import html as _html_mod
        return _html_mod.unescape(text)
    except ImportError:
        logger.debug("readability-lxml not installed — using simple extractor")
    except Exception:
        logger.warning("readability extraction failed for %s", source_url,
                       exc_info=True)

    # Fallback: simple tag-stripping (from knowledge_ingest._extract_text_readability)
    import re
    cleaned = re.sub(
        r"<(script|style)[^>]*>.*?</(script|style)>", "", html,
        flags=re.DOTALL | re.IGNORECASE,
    )
    text = re.sub(r"<[^>]+>", " ", cleaned)
    text = re.sub(r"\s+", " ", text).strip()
    return text


# ---------------------------------------------------------------------------
# Processor registry
# ---------------------------------------------------------------------------

_PROCESSORS: dict[str, type[Processor]] = {
    "file": FileProcessor,
    "text": TextProcessor,
    "pdf": PdfProcessor,
    "image": ImageProcessor,
    "url:youtube": YouTubeProcessor,
    "url:web": WebProcessor,
    "url:civitai": CivitaiProcessor,
    "docx": DocxProcessor,
    "pptx": PptxProcessor,
    "xlsx": XlsxProcessor,
    "epub": EpubProcessor,
}


def get_processor(kind: str, store: LibraryStore,
                  storage_dir: Path) -> Processor:
    """Return a processor for the given kind, falling back to FileProcessor."""
    cls = _PROCESSORS.get(kind, FileProcessor)
    return cls(store, storage_dir)


# ---------------------------------------------------------------------------
# Heavy tier — opt-in media download
# ---------------------------------------------------------------------------


class HeavyDownloadProcessor(Processor):
    """Downloads media for items that have opted into the heavy tier.

    Currently supports url:youtube items via yt-dlp download_video.
    Respects per-item quality preference and per-source rules.
    """

    _VALID_QUALITIES = frozenset({"360", "480", "720", "1080", "best"})

    async def process(self, item: dict) -> list[dict]:
        item_id = item["id"]
        source_url = item.get("source_url", "")
        artifacts: list[dict] = []

        if not source_url:
            return artifacts

        kind = item.get("kind", "")
        if kind != "url:youtube":
            return artifacts

        quality = item.get("quality", "") or "720"
        if quality not in self._VALID_QUALITIES:
            quality = "720"

        try:
            from tinyagentos.knowledge_fetchers.youtube import download_video
        except ImportError:
            logger.warning("yt-dlp not available for heavy download")
            return artifacts

        download_dir = self.storage_dir / "downloads"
        download_dir.mkdir(parents=True, exist_ok=True)

        path = await download_video(source_url, quality=quality, output_dir=download_dir)

        if not path:
            msg = f"Heavy download failed for {source_url!r}: yt-dlp returned no output path"
            logger.warning(msg)
            await self.store.update_item(
                item_id,
                meta_json={
                    **json.loads(item.get("meta_json", "{}")),
                    "download_error": msg,
                },
            )
            return artifacts

        p = Path(path)
        if not p.exists():
            # yt-dlp skips printing a Destination line when the file already
            # exists, so fall back to locating it on disk.  Scope the search to
            # THIS item's video id so concurrent downloads of different videos
            # cannot cross-attribute each other's files.
            stored_meta = json.loads(item.get("meta_json", "{}"))
            video_id = stored_meta.get("video_id", "")
            candidates: list[Path] = []
            if video_id:
                candidates = sorted(
                    (c for c in download_dir.glob(f"{video_id}*") if c.is_file()),
                    key=lambda x: x.stat().st_mtime,
                    reverse=True,
                )
            if candidates:
                p = candidates[0]
            else:
                await self.store.update_item(
                    item_id,
                    meta_json={
                        **json.loads(item.get("meta_json", "{}")),
                        "download_error": "Downloaded file not found on disk",
                    },
                )
                return artifacts

        size_bytes = p.stat().st_size
        await self.store.update_item(
            item_id,
            download_path=str(p),
            download_bytes=size_bytes,
            bytes=size_bytes,
            downloaded_at=time.time(),
        )

        download_meta: dict = {
            "path": str(p),
            "bytes": size_bytes,
            "quality": quality,
            "format": p.suffix.lstrip("."),
        }
        await self.store.add_artifact(
            item_id, kind="download", path=str(p), meta=download_meta,
        )
        artifacts.append({
            "kind": "download", "path": str(p), "meta": download_meta,
        })

        return artifacts


async def run_heavy_pipeline(
    store: LibraryStore,
    item_id: str,
    storage_dir: Path,
    quality: str = "",
) -> dict | None:
    """Run the heavy-tier download pipeline for one item.

    Checks per-source rules for auto_download settings, respects per-item
    quality override, and downloads the media via yt-dlp.

    Returns download metadata dict on success, None if skipped or failed.
    """
    item = await store.get_item(item_id)
    if not item:
        return None

    kind = item.get("kind", "")
    source_url = item.get("source_url", "")

    # Only YouTube items are supported for heavy download currently
    if kind != "url:youtube" or not source_url:
        return None

    # Check for matching rules (apply first matching rule's quality if
    # no explicit quality was provided)
    if not quality:
        rules = await store.match_rules(source_url)
        if rules:
            quality = rules[0].get("quality", "") or "720"

    # Fallback to item's quality field, then the persisted preferred
    # quality from the library settings (#2060), which itself defaults
    # to 720.
    if not quality:
        quality = item.get("quality", "") or (
            await store.get_settings()
        )["preferred_quality"]

    # Storage cap (#2060): when the library is at its configured cap,
    # pause instead of downloading. The pause is surfaced on the
    # heavy_download job and in the return value - never silent.
    cap_status = await store.storage_cap_status()
    if cap_status["paused_at_cap"]:
        job_id = await store.create_job(item_id, "heavy_download")
        await store.update_job(
            job_id,
            state="paused",
            error=(
                f"Storage cap reached: {cap_status['total_bytes']} of "
                f"{cap_status['cap_bytes']} bytes used; download paused."
            ),
        )
        return {
            "status": "paused",
            "reason": "storage_cap",
            "cap_bytes": cap_status["cap_bytes"],
            "total_bytes": cap_status["total_bytes"],
        }

    # Create a job entry. Keep its ID: every outcome below updates THIS
    # job, never "the latest job for the item" - a second trigger (or a
    # cap pause) can create a newer job while this download runs.
    job_id = await store.create_job(item_id, "heavy_download")

    try:
        proc = HeavyDownloadProcessor(store, storage_dir)
        # Override the item's quality for this run
        item_with_quality = dict(item, quality=quality)
        artifacts = await proc.process(item_with_quality)

        if artifacts:
            await store.update_job(job_id, state="done")
            return artifacts[0].get("meta", {})
        else:
            await store.update_job(
                job_id,
                state="error",
                error="Download produced no artifacts",
            )
            return None
    except Exception:
        logger.exception("Heavy pipeline failed for item %s", item_id)
        # Heavy download is OPTIONAL — the item is already 'ready' from the
        # cheap-tier ingest.  Do not flip it to 'error'; surface the failure on
        # the heavy_download job instead (queryable via /download/status).
        try:
            await store.update_job(
                job_id, state="error", error="Heavy download failed"
            )
        except Exception:
            logger.exception("Failed to record heavy download error for %s", item_id)
        return None


# ---------------------------------------------------------------------------
# Pipeline runner
# ---------------------------------------------------------------------------


async def run_pipeline(
    store: LibraryStore,
    item_id: str,
    storage_dir: Path,
) -> None:
    """Run the ingest pipeline for one item.

    Steps:
    1. Mark item as 'processing'
    2. Determine processor from item kind
    3. Run file + kind-specific processors
    4. Collect artifacts
    5. Mark item as 'ready' (or 'error')
    """
    item = await store.get_item(item_id)
    if not item:
        return

    kind = item["kind"]

    # If item has a storage_path that points to a missing file, fail early
    # (dropped/moved/corrupt source must not silently look successful).
    storage_path = item.get("storage_path", "")
    source_url = item.get("source_url", "")
    if storage_path and not source_url:
        sp = Path(storage_path)
        if not sp.exists():
            logger.warning(
                "Library pipeline: source file missing for item %s: %s",
                item_id, storage_path,
            )
            await store.update_item_status(item_id, "error")
            await store.update_item(
                item_id,
                meta_json={
                    **json.loads(item.get("meta_json", "{}")),
                    "error": f"Source file not found: {storage_path}",
                },
            )
            return

    try:
        await store.update_item_status(item_id, "processing")

        # Stage 1: basic file metadata (always)
        file_proc = FileProcessor(store, storage_dir)
        await file_proc.process(item)

        # Stage 2: kind-specific processor
        proc = get_processor(kind, store, storage_dir)
        if not isinstance(proc, FileProcessor):
            await proc.process(item)

        # A processor that rejected the document has already marked the
        # item "error" (Processor._record_rejection); do not stamp
        # "ready" over a rejection.
        current = await store.get_item(item_id)
        if not current or current.get("status") != "error":
            await store.update_item_status(item_id, "ready")
    except Exception:
        logger.exception("Library pipeline failed for item %s (kind=%s)",
                         item_id, kind)
        await store.update_item_status(item_id, "error")
        await store.update_item(
            item_id,
            meta_json={
                **json.loads(item.get("meta_json", "{}")),
                "error": f"Pipeline failed for kind={kind}",
            },
        )
