from __future__ import annotations

import logging
import signal
import time
from datetime import datetime, time as clock, timedelta
from typing import List, Optional, Tuple

from .browser import ChromeNotAvailable, PageFetcher
from .config import AppConfig
from .runner import Watcher

log = logging.getLogger(__name__)


class Daemon:
    def __init__(
        self,
        config: AppConfig,
        dry_run: bool = False,
        profile_ids: Optional[List[str]] = None,
        source_names: Optional[List[str]] = None,
    ) -> None:
        self.config = config
        self.dry_run = dry_run
        self.profile_ids = profile_ids
        self.source_names = source_names
        self.interval = timedelta(minutes=max(1.0, float(config.interval_minutes)))
        self._stopping = False

    def _quiet_window(self) -> Optional[Tuple[clock, clock]]:
        quiet = self.config.quiet_hours or {}
        if not quiet.get("start") or not quiet.get("end"):
            return None
        return (datetime.strptime(quiet["start"], "%H:%M").time(),
                datetime.strptime(quiet["end"], "%H:%M").time())

    def _quiet_until(self, moment: datetime) -> Optional[datetime]:
        window = self._quiet_window()
        if not window:
            return None
        start, end = window
        now = moment.time()
        inside = start <= now < end if start < end else now >= start or now < end
        if not inside:
            return None
        resume = datetime.combine(moment.date(), end)
        return resume if resume > moment else resume + timedelta(days=1)

    def _request_stop(self, *_) -> None:
        log.info("Stop requested, finishing after the current step")
        self._stopping = True

    def _sleep_until(self, moment: datetime) -> None:
        while not self._stopping and datetime.now() < moment:
            time.sleep(min(5.0, max(0.0, (moment - datetime.now()).total_seconds())))

    def _cycle(self, fetcher: PageFetcher) -> None:
        log.info("Crawl started")
        watcher = Watcher(self.config, dry_run=self.dry_run,
                          profile_ids=self.profile_ids, source_names=self.source_names)
        try:
            alerts = watcher.run_with(fetcher)
        finally:
            fetcher.close_tabs()
        log.info("Crawl finished: %d alert(s); Chrome connection kept open", len(alerts))

    def run(self) -> None:
        signal.signal(signal.SIGINT, self._request_stop)
        signal.signal(signal.SIGTERM, self._request_stop)
        warned = False
        while not self._stopping:
            try:
                with PageFetcher(self.config.browser) as fetcher:
                    warned = False
                    log.info("Daemon connected to Chrome; crawling every %s", self.interval)
                    self._loop(fetcher)
            except ChromeNotAvailable as exc:
                if not warned:
                    log.error("%s", exc)
                    warned = True
                log.warning("Chrome not reachable, retrying in 60 s")
                self._sleep_until(datetime.now() + timedelta(seconds=60))
        log.info("Daemon stopped")

    def _loop(self, fetcher: PageFetcher) -> None:
        while not self._stopping:
            resume = self._quiet_until(datetime.now())
            if resume:
                log.info("Quiet hours, next crawl at %s", resume.strftime("%a %H:%M"))
                self._sleep_until(resume)
                if self._stopping or not fetcher.is_connected():
                    return
            started = datetime.now()
            try:
                self._cycle(fetcher)
            except ConnectionError as exc:
                log.error("%s. Reconnecting; Chrome may ask to allow remote debugging again.", exc)
                return
            except Exception:
                log.exception("Crawl failed, will retry next interval")
            if not fetcher.is_connected():
                log.error("Chrome connection dropped. Reconnecting.")
                return
            next_run = started + self.interval
            log.info("Next crawl at %s", next_run.strftime("%H:%M"))
            self._sleep_until(next_run)
