import logging
from typing import Callable

from backend.app.config import settings
from backend.app.crawler.downloader import DocumentDownloader, DownloadError
from backend.app.crawler.fetcher import PortalFetcher
from backend.app.crawler.frontier import Frontier
from backend.app.crawler.models import CrawlSummary, DiscoveredDocument, DownloadedDocument
from backend.app.crawler.parser import extract_documents, extract_navigation_links

logger = logging.getLogger(__name__)

OnDownloaded = Callable[[DiscoveredDocument, DownloadedDocument], None]
OnProgress = Callable[[CrawlSummary], None]


async def run_crawl(
    known_urls: set[str] | None = None,
    on_downloaded: OnDownloaded | None = None,
    on_progress: OnProgress | None = None,
) -> CrawlSummary:
    """Log into the portal and pull (discover + download) documents.

    Read-only: the only portal interaction is login, nothing else is
    submitted/clicked/mutated, and nothing is persisted to the database
    directly — this module has no DB dependency. Cross-run idempotency is
    the caller's responsibility: pass in `known_urls` (already-downloaded
    document URLs, e.g. loaded from the DB) to skip re-fetching them, and
    `on_downloaded` to be notified as each new file lands on disk so the
    caller can persist it immediately rather than batching at the end.
    `on_progress` is called after each page visit and each document outcome
    with the (mutable, still-in-progress) `summary`, purely so a caller can
    mirror live counts somewhere pollable (e.g. an API status endpoint) —
    it has no effect on crawl behavior. Bounded by crawler_max_pages/max_depth
    so a misconfigured seed can't run away.
    """
    summary = CrawlSummary()
    known_urls = known_urls or set()

    if not (settings.portal_base_url and settings.portal_username and settings.portal_password):
        message = "Missing PORTAL_BASE_URL/PORTAL_USERNAME/PORTAL_PASSWORD — set them in .env"
        logger.error(message)
        summary.errors.append(message)
        return summary

    logger.info(
        "Starting crawl: seed=%s max_depth=%d max_pages=%d",
        settings.portal_base_url,
        settings.crawler_max_depth,
        settings.crawler_max_pages,
    )

    frontier = Frontier(
        seed_url=settings.portal_base_url,
        max_depth=settings.crawler_max_depth,
        request_delay_seconds=settings.crawler_request_delay_seconds,
    )
    downloader = DocumentDownloader(settings.downloads_dir)

    async with PortalFetcher(
        base_url=settings.portal_base_url,
        username=settings.portal_username,
        password=settings.portal_password,
        headless=settings.crawler_headless,
    ) as fetcher:
        if not await fetcher.login():
            message = "Login failed — check PORTAL_USERNAME/PORTAL_PASSWORD"
            logger.error(message)
            summary.errors.append(message)
            return summary

        while frontier.has_next() and summary.pages_visited < settings.crawler_max_pages:
            target = frontier.pop()
            await frontier.wait_for_turn()

            try:
                await fetcher.goto(target.url)
            except Exception as exc:
                logger.warning("Failed to load %s: %s", target.url, exc)
                summary.errors.append(f"Failed to load {target.url}: {exc}")
                continue

            summary.pages_visited += 1
            logger.info(
                "Visited page %d/%d (depth=%d): %s",
                summary.pages_visited,
                settings.crawler_max_pages,
                target.depth,
                target.url,
            )
            if on_progress is not None:
                on_progress(summary)

            nav_links = await extract_navigation_links(fetcher.page)
            added = frontier.add_links(nav_links, source_url=target.url, depth=target.depth + 1)
            logger.debug("Found %d nav link(s), %d new, on %s", len(nav_links), added, target.url)

            documents = await extract_documents(fetcher.page, source_page_url=target.url)
            summary.documents_discovered += len(documents)
            if documents:
                logger.info("Found %d document(s) on %s", len(documents), target.url)

            for doc in documents:
                try:
                    if doc.url in known_urls:
                        summary.documents_skipped_known += 1
                        logger.debug("Already in DB, skipping fetch: %s", doc.url)
                        continue

                    try:
                        downloaded = await downloader.download(fetcher.request_context, doc)
                    except DownloadError as exc:
                        # Counted apart from documents_skipped_duplicate: a fetch
                        # failure (e.g. portal session expiring mid-crawl) means
                        # documents silently stop being collected, which must not
                        # read the same as the benign "already have this one" case.
                        summary.documents_failed += 1
                        summary.errors.append(str(exc))
                        continue

                    if downloaded is None:
                        summary.documents_skipped_duplicate += 1
                        continue

                    summary.documents_downloaded += 1
                    known_urls.add(doc.url)

                    if on_downloaded is None:
                        continue

                    try:
                        on_downloaded(doc, downloaded)
                    except Exception as exc:
                        # A persist/classify failure on one file must not abort
                        # the rest of a long crawl, and must not be silent either.
                        logger.error("on_downloaded failed for %s: %s", doc.url, exc)
                        summary.errors.append(f"Failed to persist/classify {doc.url}: {exc}")
                finally:
                    # Fires exactly once per document regardless of which
                    # branch above ran, so a polling status endpoint sees
                    # live counts tick up as the crawl progresses.
                    if on_progress is not None:
                        on_progress(summary)

    logger.info(
        "Crawl finished: pages_visited=%d documents_discovered=%d "
        "documents_downloaded=%d documents_skipped_duplicate=%d "
        "documents_skipped_known=%d documents_failed=%d errors=%d",
        summary.pages_visited,
        summary.documents_discovered,
        summary.documents_downloaded,
        summary.documents_skipped_duplicate,
        summary.documents_skipped_known,
        summary.documents_failed,
        len(summary.errors),
    )
    return summary
