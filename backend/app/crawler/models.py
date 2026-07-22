from dataclasses import dataclass, field
from datetime import datetime


@dataclass(frozen=True)
class CrawlTarget:
    url: str
    depth: int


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
    errors: list[str] = field(default_factory=list)
