"""Read the text of a PDF for the Library."""
from __future__ import annotations

import logging
from pathlib import Path

logger = logging.getLogger(__name__)


class UnreadablePdfError(Exception):
    """The PDF cannot be read; the text says why, for the person who added it."""


def read_pdf(path: Path) -> tuple[int, list[str]]:
    """Return the number of pages and the text of every page that has text."""
    from pypdf import PdfReader
    from pypdf.errors import DeprecationError

    reader = PdfReader(str(path))
    try:
        texts = [page.extract_text() for page in reader.pages]
    except DeprecationError as exc:
        # pypdf 7 refuses short filter names (/A85, /Fl) on a page stream. The
        # PDF standard allows them only for images inside a page.
        logger.error("PDF rejected: %s: %s", path, exc)
        raise UnreadablePdfError(
            "This PDF is not built to the PDF standard and cannot be read. "
            "Open it, save it as a new PDF and add that one."
        ) from exc
    return len(reader.pages), [text for text in texts if text]
