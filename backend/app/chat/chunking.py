"""Turns report `Document` rows into retrievable, citable text chunks.

Chunked per-page rather than by a fixed sliding window: reports are
narrative but page-bounded, page number doubles as a free, verifiable
citation detail, and it avoids an extra tuning knob (overlap size) for a
corpus this small. A page is only split further if it's unusually long.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path

from backend.app.classifier import ExtractionError, extract_pdf_pages
from backend.app.chat.period import guess_reporting_period
from backend.app.models import Document

logger = logging.getLogger(__name__)

MAX_CHUNK_CHARS = 2000
CHUNK_OVERLAP_CHARS = 200


@dataclass(frozen=True)
class Chunk:
    id: str
    document_id: int
    filename: str
    source_page_url: str
    reporting_period: str | None
    page_number: int
    text: str


def _split_long_page(text: str) -> list[str]:
    if len(text) <= MAX_CHUNK_CHARS:
        return [text]
    pieces = []
    start = 0
    while start < len(text):
        end = start + MAX_CHUNK_CHARS
        pieces.append(text[start:end])
        start = end - CHUNK_OVERLAP_CHARS
    return pieces


def build_chunks(documents: list[Document]) -> list[Chunk]:
    chunks: list[Chunk] = []

    for document in documents:
        try:
            pages = extract_pdf_pages(document.local_path)
        except ExtractionError as exc:
            logger.warning(
                "Skipping %s in chat index — extraction failed: %s", document.local_path, exc
            )
            continue

        filename = Path(document.local_path).name
        first_page_text = pages[0] if pages else ""
        reporting_period = guess_reporting_period(filename, first_page_text)

        for page_number, page_text in enumerate(pages, start=1):
            stripped = page_text.strip()
            if not stripped:
                continue
            for piece_index, piece in enumerate(_split_long_page(stripped)):
                chunk_id = f"{document.id}-p{page_number}-{piece_index}"
                chunks.append(
                    Chunk(
                        id=chunk_id,
                        document_id=document.id,
                        filename=filename,
                        source_page_url=document.source_page_url,
                        reporting_period=reporting_period,
                        page_number=page_number,
                        text=piece,
                    )
                )

    return chunks
