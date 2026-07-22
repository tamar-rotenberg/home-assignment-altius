"""Link/document extraction from the rendered portal.

Two different UIs live in this app, confirmed by hand against the live
portal (`document.querySelectorAll('a[href]')` run in the browser console):

- The "My Deals" landing page is a normal anchor-based list — each deal card
  is a real `<a href="…/deal/<id>">`. `extract_navigation_links` covers this.
- Everything inside a deal's workspace (folders, files) is a custom MUI
  `<table>` with **zero** `<a href>` elements anywhere — rows are plain
  `<tr>`s driven by onClick/router handlers. There is no URL to fetch for a
  "document" here; the only way to get one is to click its row's download
  button and read the file off the resulting network response. `parser.py`
  only reads structure (`list_workspace_rows`); actually clicking rows and
  capturing the response lives in `service.py`, next to `fetcher.py`.
"""

from __future__ import annotations

import logging
import re

from playwright.async_api import TimeoutError as PlaywrightTimeoutError

logger = logging.getLogger(__name__)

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


def sanitize_filename(name: str) -> str:
    name = name.strip()
    name = _UNSAFE_FILENAME_CHARS.sub("_", name)
    name = name.strip("._") or "document"
    return name[:200]


WORKSPACE_ROW_SELECTOR = "table tbody tr"
_FOLDER_ICON_SELECTOR = 'svg[data-testid*="Folder"]'
ROW_NAME_SELECTOR = ".MuiTypography-root"
# A row that hasn't rendered a name in this long is a transient skeleton/
# placeholder row, not a slow-loading real one — no point eating the
# default 30s timeout on it before moving on.
_ROW_NAME_TIMEOUT_MS = 3_000


async def list_workspace_rows(page) -> list[dict]:
    """Describe each row of the workspace/folder table on the current page.

    Returns `[{"index": int, "name": str, "is_folder": bool}]` in DOM order.
    A row is identified by its position (`table tbody tr >> nth(index)`), not
    a URL — re-select it by index via that same selector to interact with
    it, since there is nothing else to address it by. To actually navigate
    into a folder row, click the name cell (`ROW_NAME_SELECTOR`), not the
    bare `<tr>` — confirmed live that clicking the row locator directly is a
    no-op: MUI renders each `<tr>` spanning the full (horizontally
    scrollable) column width, so its geometric center — where Playwright
    clicks by default — can fall well outside the visible, interactive
    area.

    Rows without a readable name within `_ROW_NAME_TIMEOUT_MS` (seen in
    practice: transient skeleton/placeholder rows the table renders before
    real data arrives) are skipped rather than raising — `i` still advances
    so `index` stays the row's true position in the table for later
    re-selection.
    """
    rows = page.locator(WORKSPACE_ROW_SELECTOR)
    count = await rows.count()
    result = []
    for i in range(count):
        row = rows.nth(i)
        try:
            name = await row.locator(ROW_NAME_SELECTOR).first.inner_text(timeout=_ROW_NAME_TIMEOUT_MS)
        except PlaywrightTimeoutError:
            logger.warning("Row %d has no readable name within %dms — skipping", i, _ROW_NAME_TIMEOUT_MS)
            continue
        is_folder = await row.locator(_FOLDER_ICON_SELECTOR).count() > 0
        result.append({"index": i, "name": name.strip(), "is_folder": is_folder})
    return result
