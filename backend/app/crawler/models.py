from dataclasses import dataclass, field
from datetime import datetime


@dataclass(frozen=True)
class DiscoveredDocument:
    url: str
    source_page_url: str
    suggested_filename: str


@dataclass(frozen=True)
class DownloadedDocument:
    url: str
    local_path: str
    content_hash: str
    size_bytes: int
    downloaded_at: datetime


@dataclass
class CrawlSummary:
    pages_visited: int = 0
    documents_discovered: int = 0
    documents_downloaded: int = 0
    documents_skipped_duplicate: int = 0
    # Already recorded in the DB from a previous sync (matched by URL before
    # ever fetching it) — distinct from documents_skipped_duplicate, which is
    # same-run/same-bytes dedup on freshly downloaded content.
    documents_skipped_known: int = 0
    # The portal shows this document row but has no file attached to it (its
    # own UI renders "No file available" instead of a preview) — distinct
    # from documents_failed, since nothing errored, there's just nothing to
    # fetch. Common in this deal's seed data: every document sampled during
    # investigation had no attached file.
    documents_no_file: int = 0
    # Tracked separately from documents_skipped_duplicate so a run where
    # documents stop being fetched (e.g. session expiry mid-crawl) doesn't
    # read as a clean "duplicates only" summary.
    documents_failed: int = 0
    errors: list[str] = field(default_factory=list)
