import asyncio
import time
from collections import deque
from urllib.parse import urldefrag, urljoin, urlparse

from backend.app.crawler.models import CrawlTarget


def normalize_url(url: str) -> str:
    """Strip fragments and trailing slashes so equivalent URLs dedupe."""
    url, _ = urldefrag(url)
    if url.endswith("/") and url.count("/") > 2:
        url = url.rstrip("/")
    return url


class Frontier:
    """BFS URL queue with same-domain scoping, dedup, and a per-host politeness delay.

    Scoped to a single host/process: this crawls one authenticated portal
    rather than the open web, so the distributed-queue/priority-frontier
    concerns from a general web crawler don't apply here.
    """

    def __init__(self, seed_url: str, max_depth: int, request_delay_seconds: float):
        self._allowed_host = urlparse(seed_url).netloc
        self._max_depth = max_depth
        self._request_delay_seconds = request_delay_seconds
        self._queue: deque[CrawlTarget] = deque()
        self._seen: set[str] = set()
        self._last_request_at: float = 0.0

        self.add(seed_url, depth=0)

    def is_in_scope(self, url: str) -> bool:
        return urlparse(url).netloc == self._allowed_host

    def add(self, url: str, depth: int) -> bool:
        if depth > self._max_depth or not self.is_in_scope(url):
            return False
        normalized = normalize_url(url)
        if normalized in self._seen:
            return False
        self._seen.add(normalized)
        self._queue.append(CrawlTarget(url=normalized, depth=depth))
        return True

    def add_links(self, links: list[str], source_url: str, depth: int) -> int:
        added = 0
        for link in links:
            absolute = urljoin(source_url, link)
            if self.add(absolute, depth):
                added += 1
        return added

    def has_next(self) -> bool:
        return bool(self._queue)

    def pop(self) -> CrawlTarget:
        return self._queue.popleft()

    async def wait_for_turn(self) -> None:
        """Politeness delay: space out requests to the portal host."""
        elapsed = time.monotonic() - self._last_request_at
        remaining = self._request_delay_seconds - elapsed
        if remaining > 0:
            await asyncio.sleep(remaining)
        self._last_request_at = time.monotonic()

    @property
    def visited_count(self) -> int:
        return len(self._seen)
