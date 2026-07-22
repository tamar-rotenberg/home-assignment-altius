"""Extracts text from a downloaded PDF for classification.

Only the first few pages are read: classifying a document means naming its
*type*, not summarizing its content, and reports can run to dozens of pages
— reading the whole thing would cost tokens for no accuracy gain (and the
grounded-chat retriever, not the classifier, is what needs full-document
text later).
"""

from __future__ import annotations

from pypdf import PdfReader

MAX_PAGES = 5
MAX_CHARS = 6000


class ExtractionError(Exception):
    """Raised when a PDF can't be opened/parsed (corrupt, encrypted, scanned image, etc.)."""


def extract_pdf_text(local_path: str) -> str:
    try:
        reader = PdfReader(local_path)
        pages = reader.pages[:MAX_PAGES]
        text = "\n".join(page.extract_text() or "" for page in pages)
    except Exception as exc:  # pypdf raises several distinct exception types for malformed PDFs
        raise ExtractionError(str(exc)) from exc
    return text.strip()[:MAX_CHARS]


def extract_pdf_pages(local_path: str) -> list[str]:
    """Full per-page text, uncapped — for the chat retriever, which needs
    the whole document (unlike classification, which only needs a hint of
    it) to answer questions grounded in its actual content."""
    try:
        reader = PdfReader(local_path)
        return [page.extract_text() or "" for page in reader.pages]
    except Exception as exc:
        raise ExtractionError(str(exc)) from exc
