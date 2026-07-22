from backend.app.config import settings
from backend.app.crawler.downloader import DocumentDownloader
from backend.app.crawler.fetcher import PortalFetcher
from backend.app.crawler.frontier import Frontier
from backend.app.crawler.models import CrawlSummary
from backend.app.crawler.parser import extract_documents, extract_navigation_links


async def run_crawl() -> CrawlSummary:
    """Log into the portal and pull (discover + download) documents.

    Read-only: the only portal interaction is login, nothing else is
    submitted/clicked/mutated, and nothing is persisted to the database —
    documents land on disk only. Bounded by crawler_max_pages/max_depth so a
    misconfigured seed can't run away.
    """
    summary = CrawlSummary()

    if not (settings.portal_base_url and settings.portal_username and settings.portal_password):
        summary.errors.append(
            "Missing PORTAL_BASE_URL/PORTAL_USERNAME/PORTAL_PASSWORD — set them in .env"
        )
        return summary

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
            summary.errors.append("Login failed — check PORTAL_USERNAME/PORTAL_PASSWORD")
            return summary

        while frontier.has_next() and summary.pages_visited < settings.crawler_max_pages:
            target = frontier.pop()
            await frontier.wait_for_turn()

            try:
                await fetcher.goto(target.url)
            except Exception as exc:
                summary.errors.append(f"Failed to load {target.url}: {exc}")
                continue

            summary.pages_visited += 1

            nav_links = await extract_navigation_links(fetcher.page)
            frontier.add_links(nav_links, source_url=target.url, depth=target.depth + 1)

            documents = await extract_documents(fetcher.page, source_page_url=target.url)
            summary.documents_discovered += len(documents)

            for doc in documents:
                downloaded = await downloader.download(fetcher.request_context, doc)
                if downloaded is not None:
                    summary.documents_downloaded += 1
                else:
                    summary.documents_skipped_duplicate += 1

    return summary
