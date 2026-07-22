"""Fetches discovered document bytes and saves them to disk with dedup.

This step is disk-only: no database or manifest is written here, so dedup
by content hash only needs to cover documents seen within the current
`DocumentDownloader` instance/run, not across runs.
"""

from __future__ import annotations

import hashlib
from datetime import datetime, timezone
from pathlib import Path

from backend.app.crawler.models import DiscoveredDocument, DownloadedDocument


class DocumentDownloader:
    def __init__(self, downloads_dir: str) -> None:
        self._downloads_dir = Path(downloads_dir)
        self._seen_hashes: set[str] = set()

    async def download(self, request_context, doc: DiscoveredDocument) -> DownloadedDocument | None:
        response = await request_context.get(doc.url)
        if not response.ok:
            return None

        body = await response.body()
        content_hash = hashlib.sha256(body).hexdigest()

        if content_hash in self._seen_hashes:
            return None
        self._seen_hashes.add(content_hash)

        self._downloads_dir.mkdir(parents=True, exist_ok=True)
        local_path = self._resolve_path(doc.suggested_filename, content_hash)
        local_path.write_bytes(body)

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
