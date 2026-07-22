"""Fetches discovered document bytes and saves them to disk with dedup.

This step is disk-only: no database or manifest is written here, so dedup
by content hash only needs to cover documents seen within the current
`DocumentDownloader` instance/run. Cross-run idempotency is handled one
layer up (backend/app/sync.py, via `known_urls`/DB), not here.
"""

from __future__ import annotations

import hashlib
import logging
from datetime import datetime, timezone
from pathlib import Path

from backend.app.crawler.models import DiscoveredDocument, DownloadedDocument

logger = logging.getLogger(__name__)


class DownloadError(Exception):
    """Raised when fetching a document fails (e.g. non-2xx status).

    Kept distinct from the `None` "duplicate, already downloaded" return so
    callers can tell an actual failure (session expired mid-crawl, doc
    removed, etc.) apart from a benign dedup skip instead of both silently
    landing in the same "skipped" bucket.
    """


class DocumentDownloader:
    def __init__(self, downloads_dir: str) -> None:
        self._downloads_dir = Path(downloads_dir)
        self._seen_hashes: set[str] = set()

    async def download(self, request_context, doc: DiscoveredDocument) -> DownloadedDocument | None:
        response = await request_context.get(doc.url)
        if not response.ok:
            logger.warning("Download failed (status=%s): %s", response.status, doc.url)
            raise DownloadError(f"{doc.url} returned status {response.status}")

        body = await response.body()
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
