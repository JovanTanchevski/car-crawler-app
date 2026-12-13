from __future__ import annotations

import json
import logging
import os
import platform
import random
import re
import time
import urllib.request
from pathlib import Path
from typing import List, Optional

from patchright.sync_api import Browser, BrowserContext, Page, Playwright, sync_playwright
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

_CONTENT_ATTEMPTS = 3
_CONTENT_RETRY_SECONDS = 2.0
_SETTLE_TIMEOUT_MS = 5000

_BLOCK_IDS = ("sec-if-cpt-container", "sec-cpt-if", "cf-chl-widget", "challenge-form")

CONNECT_HELP = """
Could not connect to your Google Chrome.

  1. Open your normal Google Chrome.
  2. Go to chrome://inspect/#remote-debugging and enable remote debugging
     (or start Chrome with --remote-debugging-port=9222).
  3. Run main.py again and keep Chrome open while it runs.
"""


class ChromeNotAvailable(RuntimeError):
    pass


def is_blocked(html: str) -> bool:
    head = html[:30000]
    return bool(_BLOCK_MARKERS.search(head)) or any(f'id="{marker}"' in head for marker in _BLOCK_IDS)


def default_devtools_port_file() -> Optional[Path]:
    system = platform.system()
    if system == "Darwin":
        return Path.home() / "Library/Application Support/Google/Chrome/DevToolsActivePort"
    if system == "Windows":
        local = os.environ.get("LOCALAPPDATA")
        return Path(local) / "Google/Chrome/User Data/DevToolsActivePort" if local else None
    return Path.home() / ".config/google-chrome/DevToolsActivePort"


def _endpoint_from_port_file(path: Optional[Path]) -> Optional[str]:
    if not path or not path.exists():
        return None
    lines = [line.strip() for line in path.read_text(encoding="utf-8", errors="ignore").splitlines() if line.strip()]
    if not lines or not lines[0].isdigit():
        return None
    ws_path = lines[1] if len(lines) > 1 else ""
    return f"ws://127.0.0.1:{lines[0]}{ws_path}" if ws_path else f"http://127.0.0.1:{lines[0]}"


def _http_endpoint_alive(url: str) -> bool:
    try:
        with urllib.request.urlopen(f"{url.rstrip('/')}/json/version", timeout=3) as response:
            return "webSocketDebuggerUrl" in json.loads(response.read().decode("utf-8"))
    except Exception:
        return False


class PageFetcher:
    def __init__(self, settings: BrowserSettings) -> None:
        self.settings = settings
        self._playwright: Optional[Playwright] = None
        self._browser: Optional[Browser] = None
        self._context: Optional[BrowserContext] = None
        self._last_request_at = 0.0
        self._worker: Optional[Page] = None

    def _candidates(self) -> List[str]:
        out: List[str] = []
        if self.settings.use_devtools_active_port:
            port_file = Path(self.settings.devtools_active_port_file).expanduser() \
                if self.settings.devtools_active_port_file else default_devtools_port_file()
            endpoint = _endpoint_from_port_file(port_file)
            if endpoint:
                out.append(endpoint)
        if self.settings.cdp_url:
            out.append(self.settings.cdp_url)
        return list(dict.fromkeys(out))

    def __enter__(self) -> "PageFetcher":
        self._playwright = sync_playwright().start()
        errors: List[str] = []
        for endpoint in self._candidates():
            if endpoint.startswith("http") and not _http_endpoint_alive(endpoint):
                errors.append(f"{endpoint}: not reachable")
                continue
            try:
                self._browser = self._playwright.chromium.connect_over_cdp(endpoint, timeout=15000)
                break
            except Exception as exc:
                errors.append(f"{endpoint}: {exc}")
        if self._browser is None:
            self._playwright.stop()
            for error in errors:
                log.debug("CDP attempt failed: %s", error)
            raise ChromeNotAvailable(CONNECT_HELP)
        self._context = self._browser.contexts[0] if self._browser.contexts else self._browser.new_context()
        self._context.set_default_navigation_timeout(self.settings.navigation_timeout_seconds * 1000)
        log.info("Attached to your running Chrome (%d open tab(s))", len(self._context.pages))
        return self

    def is_connected(self) -> bool:
        return self._browser is not None and self._browser.is_connected()

    def _open_worker(self) -> Page:
        session = self._browser.new_browser_cdp_session()
        with self._context.expect_page(timeout=15000) as created:
            target = session.send("Target.createTarget", {
                "url": "about:blank",
                "newWindow": True,
                "background": True,
            })
        page = created.value
        if self.settings.minimize_worker_window:
            try:
                window = session.send("Browser.getWindowForTarget", {"targetId": target["targetId"]})
                session.send("Browser.setWindowBounds", {
                    "windowId": window["windowId"],
                    "bounds": {"windowState": "minimized"},
                })
            except Exception as exc:
                log.debug("Could not minimize worker window: %s", exc)
        return page

    def _page(self) -> Page:
        if self._worker is None or self._worker.is_closed():
            try:
                self._worker = self._open_worker()
            except Exception as exc:
                log.debug("Background window failed (%s), using a background tab", exc)
                self._worker = self._context.new_page()
        return self._worker

    def close_tabs(self) -> None:
        if self._worker is not None and not self._worker.is_closed():
            try:
                self._worker.close()
            except Exception:
                pass
        self._worker = None

    def __exit__(self, *exc) -> None:
        self.close_tabs()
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

    def _settle(self, page: Page) -> None:
        for state in ("load", "networkidle"):
            try:
                page.wait_for_load_state(state, timeout=_SETTLE_TIMEOUT_MS)
            except Exception:
                pass

    def _content(self, page: Page) -> str:
        for attempt in range(1, _CONTENT_ATTEMPTS + 1):
            try:
                return page.content()
            except Exception as exc:
                if "navigating" not in str(exc) or attempt == _CONTENT_ATTEMPTS:
                    raise
                log.debug("Page still navigating (attempt %d/%d), retrying", attempt, _CONTENT_ATTEMPTS)
                self._settle(page)
                time.sleep(_CONTENT_RETRY_SECONDS)
        return ""

    def _await_challenge(self, page: Page) -> None:
        deadline = time.monotonic() + self.settings.challenge_wait_seconds
        while time.monotonic() < deadline and is_blocked(self._content(page)):
            page.wait_for_timeout(1000)

    def _scroll(self, page: Page) -> None:
        for _ in range(random.randint(2, 4)):
            try:
                page.evaluate("y => window.scrollBy(0, y)", random.randint(600, 1400))
            except Exception:
                self._settle(page)
            page.wait_for_timeout(random.randint(300, 900))

    def fetch(self, url: str, wait_selector: Optional[str] = None) -> Optional[str]:
        self._throttle()
        try:
            page = self._page()
            response = page.goto(url, wait_until="domcontentloaded")
            self._settle(page)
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
            self._settle(page)
            return self._content(page)
        except Exception as exc:
            log.error("Failed to fetch %s: %s", url, exc)
            return None
        finally:
            self._last_request_at = time.monotonic()
