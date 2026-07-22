"""Playwright-backed authenticated browsing helper for the read-only crawler.

`PortalFetcher` owns a single Chromium browser/context/page for the lifetime
of a crawl session and exposes just enough surface for a parser module (reads
links/DOM off `.page`) and a downloader module (fetches file bytes off
`.request_context`) to do their jobs without re-implementing login.

Only `goto()` the seed URL. Confirmed by hand against the live portal: a hard
navigation straight to a deep route (e.g. `/main/deal/<id>/workspace/...`)
bounces to `/login` even mid-session, while the app's own client-side router
(triggered by clicking a real element) reaches the same route reliably. So
everywhere past the seed, callers must locate and `.click()` an element
instead of calling `goto()`. This portal also enforces one active session per
account — a concurrent login (e.g. another user of a shared test account)
can silently drop the current session, surfaced either as a "logged in from
another device" dialog or as the login form reappearing — `ensure_logged_in`
recovers from both.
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
        """Hard-navigate. Only safe for the seed URL — see module docstring."""
        page = self.page
        logger.debug("Navigating to %s", url)
        await page.goto(url)
        try:
            await page.wait_for_load_state("networkidle")
        except Exception:
            pass
        await self.wait_for_spinner_to_clear()

    async def wait_for_spinner_to_clear(self, timeout_ms: int = 15_000) -> None:
        """Wait out the app's loading spinner after a navigation or click.

        `networkidle` alone isn't enough: observed the "My Deals" list and
        workspace/folder tables render several seconds *after* the network
        goes idle, still showing a MUI spinner in the meantime.
        """
        try:
            await self.page.locator(".MuiCircularProgress-root").first.wait_for(
                state="hidden", timeout=timeout_ms
            )
        except Exception:
            pass

    async def is_on_login_page(self) -> bool:
        return await self.page.locator('input[name="password"]').count() > 0

    async def dismiss_session_conflict_dialog(self) -> bool:
        """Close the "logged in from another device" dialog if present.

        Observed while testing: this fires when the shared test account is
        used concurrently by another session, and blocks interaction with
        the underlying table until dismissed.
        """
        dialog = self.page.get_by_text("logged in from another device")
        if await dialog.count() == 0:
            return False
        okay_button = self.page.get_by_role("button", name="Okay")
        if await okay_button.count() > 0:
            await okay_button.click()
            await self.page.wait_for_timeout(300)
        return True

    async def ensure_logged_in(self) -> bool:
        """Recover from a mid-crawl session drop (see module docstring).

        Both failure modes this portal exhibits — the "logged in from
        another device" dialog and a silent bounce back to /login — surface
        as either the dialog or the login form reappearing, so one check
        covers both.
        """
        await self.dismiss_session_conflict_dialog()
        if await self.is_on_login_page():
            logger.warning("Session dropped mid-crawl — re-authenticating")
            return await self.login()
        return True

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
