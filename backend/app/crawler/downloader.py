"""Saves already-fetched document bytes to disk with dedup.

This step is disk-only: no database or manifest is written here, so dedup
by content hash only needs to cover documents seen within the current
`DocumentDownloader` instance/run. Cross-run idempotency is handled one
layer up (backend/app/sync.py, via `known_urls`/DB), not here.

Bytes are handed in already fetched rather than fetched here: the portal's
document rows have no directly-`GET`-able URL (see parser.py's module
docstring) — the only way to get a file's bytes is to click its row's
download button in the live page and read them off the Playwright response
that click triggers, which is necessarily driven from `service.py`, right
next to the click. This class stays a pure hash/dedup/write step so that
logic isn't duplicated here.
"""

from __future__ import annotations

import hashlib
import logging
from datetime import datetime, timezone
from pathlib import Path

from backend.app.crawler.models import DiscoveredDocument, DownloadedDocument

logger = logging.getLogger(__name__)


class DocumentDownloader:
    def __init__(self, downloads_dir: str) -> None:
        self._downloads_dir = Path(downloads_dir)
        self._seen_hashes: set[str] = set()

    def save(self, doc: DiscoveredDocument, body: bytes) -> DownloadedDocument | None:
        content_hash = hashlib.sha256(body).hexdigest()

        if content_hash in self._seen_hashes:
            logger.debug("Skipping duplicate content: %s", doc.url)
            return None
        self._seen_hashes.add(content_hash)

        self._downloads_dir.mkdir(parents=True, exist_ok=True)
        local_path = self._resolve_path(doc.suggested_filename, content_hash)
        local_path.write_bytes(body)
        logger.info("Downloaded %s -> %s (%d bytes)", doc.url, local_path, len(body))

        return DownloadedDocument(
            url=doc.url,
            local_path=str(local_path.resolve()),
            content_hash=content_hash,
            size_bytes=len(body),
            downloaded_at=datetime.now(timezone.utc),
        )

    def _resolve_path(self, suggested_filename: str, content_hash: str) -> Path:
        """Avoid overwriting an existing file with a different suggested_filename collision."""
        candidate = self._downloads_dir / suggested_filename
        if not candidate.exists():
            return candidate

        stem, suffix = candidate.stem, candidate.suffix
        return self._downloads_dir / f"{stem}(_{content_hash[:6]}){suffix}"
