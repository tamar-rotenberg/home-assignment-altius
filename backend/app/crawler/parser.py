"""Generic link/document extraction from a rendered Playwright page.

The portal is an authenticated Material-UI SPA whose internal page structure
is unknown ahead of time, so extraction deliberately avoids any app-specific
selectors: it just reads every `<a href>` the DOM resolves and classifies
each one as a navigation link, a document link, or neither.
"""

from __future__ import annotations

import re
from urllib.parse import urlparse

from backend.app.crawler.models import DiscoveredDocument

DOCUMENT_EXTENSIONS = {".pdf", ".xlsx", ".xls", ".csv", ".doc", ".docx", ".zip", ".ppt", ".pptx"}

_SKIP_SCHEMES = ("javascript:", "mailto:", "tel:")
_UNSAFE_FILENAME_CHARS = re.compile(r'[^A-Za-z0-9._-]+')


async def _read_anchors(page) -> list[dict]:
    """Pull href/download/text off every `<a href>` in one DOM round-trip.

    `el.href` (rather than `getAttribute("href")`) is used inside the
    browser so relative URLs come back already resolved to absolute ones.
    """
    return await page.eval_on_selector_all(
        "a[href]",
        "els => els.map(el => ({href: el.href, download: el.getAttribute('download'), "
        "text: el.textContent}))",
    )


def _is_skippable(href: str) -> bool:
    if not href or href == "#" or href.startswith("#"):
        return True
    return href.lower().startswith(_SKIP_SCHEMES)


async def extract_navigation_links(page) -> list[str]:
    anchors = await _read_anchors(page)
    links: list[str] = []
    seen: set[str] = set()
    for anchor in anchors:
        href = anchor.get("href") or ""
        if _is_skippable(href):
            continue
        if href not in seen:
            seen.add(href)
            links.append(href)
    return links


def _sanitize_filename(name: str) -> str:
    name = name.strip()
    name = _UNSAFE_FILENAME_CHARS.sub("_", name)
    name = name.strip("._") or "document"
    return name[:200]


def _looks_like_document(href: str) -> bool:
    path = urlparse(href).path
    suffix = path[path.rfind("."):] if "." in path.rsplit("/", 1)[-1] else ""
    return suffix.lower() in DOCUMENT_EXTENSIONS


def _suggest_filename(href: str, download_attr: str | None, text: str | None) -> str:
    if download_attr:
        return _sanitize_filename(download_attr)

    path = urlparse(href).path
    last_segment = path.rsplit("/", 1)[-1]
    if last_segment:
        return _sanitize_filename(last_segment)

    if text and text.strip():
        return _sanitize_filename(text.strip())

    return "document"


async def extract_documents(page, source_page_url: str) -> list[DiscoveredDocument]:
    anchors = await _read_anchors(page)
    documents: list[DiscoveredDocument] = []
    seen_urls: set[str] = set()

    for anchor in anchors:
        href = anchor.get("href") or ""
        if _is_skippable(href):
            continue

        download_attr = anchor.get("download")
        has_download_attr = download_attr is not None
        if not (_looks_like_document(href) or has_download_attr):
            continue

        if href in seen_urls:
            continue
        seen_urls.add(href)

        documents.append(
            DiscoveredDocument(
                url=href,
                source_page_url=source_page_url,
                suggested_filename=_suggest_filename(href, download_attr, anchor.get("text")),
            )
        )

    return documents
