import asyncio
import logging
from typing import Callable

from playwright.async_api import TimeoutError as PlaywrightTimeoutError

from backend.app.config import settings
from backend.app.crawler.downloader import DocumentDownloader
from backend.app.crawler.fetcher import PortalFetcher
from backend.app.crawler.models import CrawlSummary, DiscoveredDocument, DownloadedDocument
from backend.app.crawler.parser import (
    ROW_NAME_SELECTOR,
    extract_navigation_links,
    list_workspace_rows,
    sanitize_filename,
)

logger = logging.getLogger(__name__)

OnDownloaded = Callable[[DiscoveredDocument, DownloadedDocument], None]
OnProgress = Callable[[CrawlSummary], None]

# The actual REST endpoint the portal's per-row download button hits,
# confirmed by watching DevTools Network while clicking it live:
# GET https://fo1.api.altius.finance/api/v0.0.2/deals/files/<id>/save
_FILE_DOWNLOAD_URL_MARKER = "/deals/files/"

DEAL_LINK_MARKER = "/deal/"


async def _polite_delay() -> None:
    """Space out portal interactions per crawler_request_delay_seconds.

    Frontier previously owned this (per-host politeness between page
    loads); traversal is click-driven now, so each click that causes the
    portal to do work (open a deal/folder, trigger a download) waits here
    instead.
    """
    if settings.crawler_request_delay_seconds > 0:
        await asyncio.sleep(settings.crawler_request_delay_seconds)


async def _wait_for_url_change(fetcher: PortalFetcher, before_url: str, timeout_ms: int = 10_000) -> bool:
    """Poll `page.url` until it differs from `before_url`, or time out.

    Deliberately not `page.wait_for_url()`: that waits on a frame-navigation
    event with `wait_until="load"` by default, which this app's client-side
    (history.pushState) routing doesn't reliably fire — confirmed live, it
    timed out on a click that demonstrably did change the URL a moment
    later. Polling the URL directly sidesteps that mismatch entirely.
    """
    loop = asyncio.get_event_loop()
    deadline = loop.time() + timeout_ms / 1000
    while loop.time() < deadline:
        if fetcher.page.url != before_url:
            return True
        await asyncio.sleep(0.2)
    return False


async def run_crawl(
    known_urls: set[str] | None = None,
    on_downloaded: OnDownloaded | None = None,
    on_progress: OnProgress | None = None,
) -> CrawlSummary:
    """Log into the portal and pull (discover + download) documents.

    Read-only: the only portal interactions are login and clicking through
    deals/folders/download buttons that already exist in the page — nothing
    is submitted, typed, or mutated, and nothing is persisted to the
    database directly (this module has no DB dependency). Cross-run
    idempotency is the caller's responsibility: pass in `known_urls`
    (already-downloaded document URLs, e.g. loaded from the DB) to skip
    re-fetching them, and `on_downloaded` to be notified as each new file
    lands on disk so the caller can persist it immediately rather than
    batching at the end. `on_progress` is called after each page visit and
    each document outcome with the (mutable, still-in-progress) `summary`,
    purely so a caller can mirror live counts somewhere pollable (e.g. an
    API status endpoint) — it has no effect on crawl behavior.

    Traversal is click-driven, not URL-driven: confirmed against the live
    portal that only the "My Deals" landing page is real `<a href>` links —
    everything past it (deal workspace, folders, files) is a custom table
    with no hrefs at all, and a hard `goto()` straight to one of those deep
    routes bounces back to `/login` even mid-session. So the crawl logs in,
    hard-navigates once to the seed (safe — confirmed), then only ever
    `.click()`s elements on the current page from there on, recursing into
    folders and back out via browser history. Bounded by
    crawler_max_pages/max_depth so a misconfigured seed (or an unexpected
    cycle) can't run away.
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

        try:
            await fetcher.goto(settings.portal_base_url)
        except Exception as exc:
            message = f"Failed to load {settings.portal_base_url}: {exc}"
            logger.warning(message)
            summary.errors.append(message)
            return summary

        summary.pages_visited += 1
        if on_progress is not None:
            on_progress(summary)

        deal_hrefs = [
            href for href in await extract_navigation_links(fetcher.page) if DEAL_LINK_MARKER in href
        ]
        logger.info("Found %d deal(s) on landing page", len(deal_hrefs))

        for deal_index in range(len(deal_hrefs)):
            deal_anchors = fetcher.page.locator(f'a[href*="{DEAL_LINK_MARKER}"]')
            if await deal_anchors.count() <= deal_index:
                # Landing page re-rendered with fewer links than first seen.
                continue

            await _polite_delay()
            before_url = fetcher.page.url
            try:
                await deal_anchors.nth(deal_index).click()
                if not await _wait_for_url_change(fetcher, before_url):
                    raise RuntimeError("URL did not change after click")
                await fetcher.wait_for_spinner_to_clear()
            except Exception as exc:
                message = f"Failed to open deal at index {deal_index}: {exc}"
                logger.warning(message)
                summary.errors.append(message)
                continue

            await fetcher.ensure_logged_in()
            await _traverse_workspace(
                fetcher, downloader, summary, known_urls, on_downloaded, on_progress, depth=0
            )

            if deal_index < len(deal_hrefs) - 1:
                await fetcher.goto(settings.portal_base_url)
                summary.pages_visited += 1
                if on_progress is not None:
                    on_progress(summary)

    logger.info(
        "Crawl finished: pages_visited=%d documents_discovered=%d "
        "documents_downloaded=%d documents_skipped_duplicate=%d "
        "documents_skipped_known=%d documents_no_file=%d documents_failed=%d errors=%d",
        summary.pages_visited,
        summary.documents_discovered,
        summary.documents_downloaded,
        summary.documents_skipped_duplicate,
        summary.documents_skipped_known,
        summary.documents_no_file,
        summary.documents_failed,
        len(summary.errors),
    )
    return summary


async def _traverse_workspace(
    fetcher: PortalFetcher,
    downloader: DocumentDownloader,
    summary: CrawlSummary,
    known_urls: set[str],
    on_downloaded: OnDownloaded | None,
    on_progress: OnProgress | None,
    depth: int,
) -> None:
    """DFS over one workspace/folder page: recurse into subfolders, download files.

    A folder's contents only exist in the DOM while its own page is loaded —
    there's no way to fetch a subfolder's listing independently — so this
    walks the tree by clicking in, recursing, then walking back out
    (`go_back()`, which is client-side history navigation here, not a hard
    reload) rather than queuing URLs the way a generic web crawler would.
    """
    if depth > settings.crawler_max_depth or summary.pages_visited >= settings.crawler_max_pages:
        return

    await fetcher.ensure_logged_in()
    summary.pages_visited += 1
    if on_progress is not None:
        on_progress(summary)

    rows = await list_workspace_rows(fetcher.page)
    logger.info("Visited workspace page %d (depth=%d): %d row(s)", summary.pages_visited, depth, len(rows))

    for row in rows:
        row_locator = fetcher.page.locator("table tbody tr").nth(row["index"])

        if row["is_folder"]:
            await _polite_delay()
            before_url = fetcher.page.url
            try:
                await row_locator.locator(ROW_NAME_SELECTOR).first.click()
                if not await _wait_for_url_change(fetcher, before_url):
                    raise RuntimeError("URL did not change after click")
                await fetcher.wait_for_spinner_to_clear()
            except Exception as exc:
                # Includes the click landing on the wrong target and the URL
                # never changing — either way, recursing here would silently
                # re-read the *same* listing as if it were a deeper folder,
                # so bail out on this row instead.
                message = f"Failed to open folder {row['name']!r}: {exc}"
                logger.warning(message)
                summary.errors.append(message)
                continue

            await _traverse_workspace(
                fetcher, downloader, summary, known_urls, on_downloaded, on_progress, depth + 1
            )

            before_back_url = fetcher.page.url
            try:
                await fetcher.page.go_back()
                if not await _wait_for_url_change(fetcher, before_back_url):
                    raise RuntimeError("URL did not change after go_back")
                await fetcher.wait_for_spinner_to_clear()
            except Exception as exc:
                message = f"Failed to return from folder {row['name']!r}: {exc}"
                logger.warning(message)
                summary.errors.append(message)
            await fetcher.ensure_logged_in()
            continue

        summary.documents_discovered += 1
        await _download_row(fetcher, downloader, summary, known_urls, row_locator, row["name"], on_downloaded)
        if on_progress is not None:
            on_progress(summary)


async def _download_row(
    fetcher: PortalFetcher,
    downloader: DocumentDownloader,
    summary: CrawlSummary,
    known_urls: set[str],
    row_locator,
    name: str,
    on_downloaded: OnDownloaded | None,
) -> None:
    """Click a file row's download button and save whatever response it triggers.

    There's no href to fetch independently (see parser.py's module
    docstring) — the download button only exists, and only reveals the
    file's real URL, once clicked. The button is present in the DOM at all
    times but CSS-hidden until row hover, so `force=True` is required to
    click it without hovering first.
    """
    download_button = row_locator.locator('button:has(svg[data-testid*="Download"])')
    if await download_button.count() == 0:
        summary.documents_no_file += 1
        logger.info("No download control for %r — skipping", name)
        return

    def _is_file_response(response) -> bool:
        return _FILE_DOWNLOAD_URL_MARKER in response.url and response.request.method == "GET"

    await _polite_delay()
    try:
        async with fetcher.page.expect_response(_is_file_response, timeout=8_000) as response_info:
            await download_button.click(force=True)
        response = await response_info.value
    except PlaywrightTimeoutError:
        # Confirmed by hand: this portal's own preview also shows "No file
        # available" for these rows — the row exists but has no upload
        # behind it, not a network failure.
        summary.documents_no_file += 1
        logger.info("No file available for %r", name)
        return

    if response.url in known_urls:
        summary.documents_skipped_known += 1
        logger.debug("Already in DB, skipping fetch: %s", response.url)
        return

    if not response.ok:
        if response.status == 409:
            await fetcher.ensure_logged_in()
        summary.documents_failed += 1
        summary.errors.append(f"{name}: download returned status {response.status}")
        logger.warning("Download failed (status=%s): %s", response.status, name)
        return

    body = await response.body()
    doc = DiscoveredDocument(
        url=response.url,
        source_page_url=fetcher.page.url,
        suggested_filename=sanitize_filename(name),
    )

    saved = downloader.save(doc, body)
    if saved is None:
        summary.documents_skipped_duplicate += 1
        return

    summary.documents_downloaded += 1
    known_urls.add(doc.url)

    if on_downloaded is None:
        return
    try:
        on_downloaded(doc, saved)
    except Exception as exc:
        # A persist/classify failure on one file must not abort the rest of
        # a long crawl, and must not be silent either.
        logger.error("on_downloaded failed for %s: %s", doc.url, exc)
        summary.errors.append(f"Failed to persist/classify {doc.url}: {exc}")
