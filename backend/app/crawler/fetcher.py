"""Playwright-backed authenticated browsing helper for the read-only crawler.

`PortalFetcher` owns a single Chromium browser/context/page for the lifetime
of a crawl session and exposes just enough surface for a parser module (reads
links/DOM off `.page`) and a downloader module (fetches file bytes off
`.request_context`) to do their jobs without re-implementing login.
"""

from __future__ import annotations

import logging

from playwright.async_api import (
    APIRequestContext,
    Browser,
    BrowserContext,
    Page,
    async_playwright,
)

logger = logging.getLogger(__name__)

DEFAULT_TIMEOUT_MS = 30_000


class PortalFetcher:
    def __init__(
        self,
        base_url: str,
        username: str,
        password: str,
        headless: bool = True,
    ) -> None:
        self._base_url = base_url
        self._username = username
        self._password = password
        self._headless = headless

        self._playwright = None
        self._browser: Browser | None = None
        self._context: BrowserContext | None = None
        self._page: Page | None = None

    async def __aenter__(self) -> "PortalFetcher":
        self._playwright = await async_playwright().start()
        self._browser = await self._playwright.chromium.launch(headless=self._headless)
        self._context = await self._browser.new_context()
        self._context.set_default_navigation_timeout(DEFAULT_TIMEOUT_MS)
        self._context.set_default_timeout(DEFAULT_TIMEOUT_MS)
        self._page = await self._context.new_page()
        return self

    async def __aexit__(self, exc_type, exc, tb) -> None:
        if self._context is not None:
            await self._context.close()
        if self._browser is not None:
            await self._browser.close()
        if self._playwright is not None:
            await self._playwright.stop()

    async def login(self) -> bool:
        """Log in with email + password.

        Success is judged by the login form disappearing rather than by URL,
        since a Material-UI SPA can redirect to a route that still happens to
        contain "login" in the path, or stay on the same URL while swapping
        the rendered view client-side.
        """
        page = self.page
        logger.info("Logging in as %s at %s", self._username, self._base_url)
        await page.goto(self._base_url)
        await page.wait_for_selector('input[name="email"]')

        await page.fill('input[name="email"]', self._username)
        await page.fill('input[name="password"]', self._password)
        await page.click('button[type="submit"]')

        try:
            await page.wait_for_load_state("networkidle")
        except Exception:
            pass

        password_field_present = await page.locator('input[name="password"]').count()
        success = password_field_present == 0
        logger.info("Login %s", "succeeded" if success else "failed")
        return success

    async def goto(self, url: str) -> None:
        page = self.page
        logger.debug("Navigating to %s", url)
        await page.goto(url)
        await page.wait_for_load_state("networkidle")

    @property
    def page(self) -> Page:
        if self._page is None:
            raise RuntimeError(
                "PortalFetcher.page accessed before start; use 'async with PortalFetcher(...)'"
            )
        return self._page

    @property
    def request_context(self) -> APIRequestContext:
        if self._context is None:
            raise RuntimeError(
                "PortalFetcher.request_context accessed before start; use 'async with PortalFetcher(...)'"
            )
        return self._context.request
