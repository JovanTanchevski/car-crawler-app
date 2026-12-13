from __future__ import annotations

import logging
import random
import re
import time
from typing import Any, Dict, List, Optional

from patchright.sync_api import BrowserContext, Page, Playwright, sync_playwright
from patchright.sync_api import TimeoutError as PlaywrightTimeout

from .config import BrowserSettings

log = logging.getLogger(__name__)

_CONSENT_SELECTORS = [
    "#gdpr-banner-accept",
    "button[data-testid='gdpr-banner-accept']",
    "button.mde-consent-accept-btn",
    "#onetrust-accept-btn-handler",
    "button:has-text('Alle akzeptieren')",
    "button:has-text('Einverstanden')",
    "button:has-text('Akzeptieren')",
    "button:has-text('Accept all')",
]

_BLOCK_MARKERS = re.compile(
    r"<title>[^<]*(Access denied|Zugriff verweigert|Nur einen Moment|Just a moment|Attention Required|captcha)",
    re.I,
)


_BLOCK_IDS = ("sec-if-cpt-container", "sec-cpt-if", "cf-chl-widget", "challenge-form")


def is_blocked(html: str) -> bool:
    head = html[:30000]
    return bool(_BLOCK_MARKERS.search(head)) or any(f'id="{marker}"' in head for marker in _BLOCK_IDS)


class PageFetcher:
    def __init__(self, settings: BrowserSettings) -> None:
        self.settings = settings
        self._playwright: Optional[Playwright] = None
        self._context: Optional[BrowserContext] = None
        self._browser = None
        self._last_request_at = 0.0

    def _context_options(self, channel: Optional[str]) -> Dict[str, Any]:
        options: Dict[str, Any] = {
            "locale": self.settings.locale,
            "timezone_id": self.settings.timezone_id,
        }
        if channel:
            options["no_viewport"] = True
        else:
            options["viewport"] = self.settings.viewport
            if self.settings.user_agent:
                options["user_agent"] = self.settings.user_agent
        return options

    def _launch(self, channel: Optional[str]) -> None:
        options = self._context_options(channel)
        launch_args: Dict[str, Any] = {"headless": self.settings.headless}
        if channel:
            launch_args["channel"] = channel
        if self.settings.user_data_dir:
            self._context = self._playwright.chromium.launch_persistent_context(
                self.settings.user_data_dir, **launch_args, **options
            )
        else:
            self._browser = self._playwright.chromium.launch(**launch_args)
            self._context = self._browser.new_context(**options)

    def __enter__(self) -> "PageFetcher":
        self._playwright = sync_playwright().start()
        channel = self.settings.channel or None
        try:
            self._launch(channel)
            log.info("Browser started (%s%s)", channel or "bundled chromium",
                     ", persistent profile" if self.settings.user_data_dir else "")
        except Exception as exc:
            if not channel:
                raise
            log.warning("Could not start channel '%s' (%s). Falling back to bundled Chromium.", channel, exc)
            self._launch(None)
        self._context.set_default_navigation_timeout(self.settings.navigation_timeout_seconds * 1000)
        return self

    def __exit__(self, *exc) -> None:
        for closer in (self._context, self._browser):
            try:
                if closer:
                    closer.close()
            except Exception:
                pass
        if self._playwright:
            self._playwright.stop()

    def _throttle(self) -> None:
        delay = random.uniform(self.settings.min_delay_seconds, self.settings.max_delay_seconds)
        wait = self._last_request_at + delay - time.monotonic()
        if wait > 0:
            time.sleep(wait)

    def _dismiss_consent(self, page: Page) -> None:
        for selector in _CONSENT_SELECTORS:
            try:
                button = page.locator(selector).first
                if button.is_visible(timeout=500):
                    button.click(timeout=2000)
                    page.wait_for_timeout(800)
                    return
            except Exception:
                continue

    def _await_challenge(self, page: Page) -> None:
        deadline = time.monotonic() + self.settings.challenge_wait_seconds
        while time.monotonic() < deadline and is_blocked(page.content()):
            page.wait_for_timeout(1000)

    def _scroll(self, page: Page) -> None:
        for _ in range(random.randint(2, 4)):
            page.mouse.wheel(0, random.randint(600, 1400))
            page.wait_for_timeout(random.randint(300, 900))

    def fetch(self, url: str, wait_selector: Optional[str] = None) -> Optional[str]:
        self._throttle()
        page = self._context.new_page()
        try:
            response = page.goto(url, wait_until="domcontentloaded")
            if response and response.status >= 400:
                log.debug("HTTP %s for %s", response.status, url)
            self._await_challenge(page)
            self._dismiss_consent(page)
            if wait_selector:
                try:
                    page.wait_for_selector(wait_selector, timeout=15000, state="attached")
                except PlaywrightTimeout:
                    log.debug("Selector %s not found on %s", wait_selector, url)
            self._scroll(page)
            return page.content()
        except Exception as exc:
            log.error("Failed to fetch %s: %s", url, exc)
            return None
        finally:
            self._last_request_at = time.monotonic()
            try:
                page.close()
            except Exception:
                pass

    def warm_up(self, urls: List[str]) -> None:
        pages = []
        for url in urls:
            page = self._context.new_page()
            try:
                page.goto(url, wait_until="domcontentloaded")
            except Exception as exc:
                log.warning("Could not open %s: %s", url, exc)
            pages.append(page)
        input("\nAccept cookie banners and solve any checks in the opened tabs, then press Enter to save the profile... ")
        for page in pages:
            try:
                page.close()
            except Exception:
                pass
