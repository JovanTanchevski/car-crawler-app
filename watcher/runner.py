from __future__ import annotations

import logging
from typing import Dict, List, Optional, Set, Tuple

from .browser import PageFetcher, is_blocked
from .config import AppConfig, Profile, Search
from .formatter import to_plain_text
from .matcher import evaluate, price_within_limit, to_eur
from .models import Alert, DetailData, Listing
from .notifiers import build_notifiers
from .sources import Source, get_source
from .storage import STATUS_MATCHED, STATUS_REJECTED, SeenRecord, SeenStore

log = logging.getLogger(__name__)


def _merge_detail(listing: Listing, detail: DetailData) -> None:
    listing.description = " \n ".join(p for p in (listing.description, detail.description) if p)
    listing.equipment = list(dict.fromkeys(listing.equipment + detail.equipment))
    listing.specs = list(dict.fromkeys(listing.specs + detail.specs))
    if not listing.location and detail.location:
        listing.location = detail.location
    listing.detail_loaded = True


class Watcher:
    def __init__(
        self,
        config: AppConfig,
        dry_run: bool = False,
        profile_ids: Optional[List[str]] = None,
        source_names: Optional[List[str]] = None,
    ) -> None:
        self.config = config
        self.dry_run = dry_run
        self.profiles = [p for p in config.profiles if not profile_ids or p.id in profile_ids]
        self.source_names = set(source_names or [])
        self.store: Optional[SeenStore] = None
        self.detail_fetches = 0
        self.processed: Set[Tuple[str, str, str]] = set()
        self.blocked: Set[str] = set()

    def run(self) -> List[Alert]:
        with PageFetcher(self.config.browser) as fetcher:
            return self.run_with(fetcher)

    def run_with(self, fetcher: PageFetcher) -> List[Alert]:
        self.store = None if self.dry_run else SeenStore(self.config.database_path)
        alerts: List[Alert] = []
        try:
            for profile in self.profiles:
                for search in profile.searches:
                    if self.source_names and search.source not in self.source_names:
                        continue
                    if not fetcher.is_connected():
                        raise ConnectionError("Lost connection to Chrome")
                    try:
                        alerts.extend(self._run_search(fetcher, profile, search))
                    except Exception:
                        log.exception("[%s] %s search failed", profile.id, search.source)
        finally:
            if self.store:
                self.store.close()
            self._finish(alerts)
        return alerts

    def _run_search(self, fetcher: PageFetcher, profile: Profile, search: Search) -> List[Alert]:
        source = get_source(search.source)
        if source.name in self.blocked:
            log.info("[%s] Skipping %s (blocked earlier this run)", profile.id, source.name)
            return []
        log.info("[%s] Fetching %s search", profile.id, source.name)
        html = fetcher.fetch(search.url, source.search_wait_selector)
        if not html:
            return []
        if is_blocked(html):
            self.blocked.add(source.name)
            log.warning("[%s] %s blocked the request. Open the site in your Chrome tab and pass the check once.",
                        profile.id, source.name)
            return []
        listings = source.parse_search(html, search.url)
        log.info("[%s] %s: %d listings parsed", profile.id, source.name, len(listings))
        alerts: List[Alert] = []
        for listing in listings:
            key = (profile.id, listing.source, listing.listing_id)
            if key in self.processed:
                continue
            self.processed.add(key)
            alert = self._process(fetcher, profile, source, listing)
            if alert:
                alerts.append(alert)
        return alerts

    def _process(self, fetcher: PageFetcher, profile: Profile, source: Source, listing: Listing) -> Optional[Alert]:
        record = self.store.get(profile.id, listing) if self.store else None
        if record and record.status == STATUS_REJECTED:
            return None
        if record and record.status == STATUS_MATCHED:
            return self._check_price_drop(profile, listing, record)

        result = evaluate(profile, listing, self.config.chf_to_eur)
        if result.needs_detail:
            if not self._load_detail(fetcher, source, listing):
                return None
            result = evaluate(profile, listing, self.config.chf_to_eur)
        elif not result.matched:
            log.debug("[%s] Skipped (%s): %s", profile.id, result.reason, listing.title)
            return None

        if not result.matched:
            detail = result.reason if result.reason.startswith("score") else f"{result.reason}, score {result.score}"
            log.info("[%s] Rejected [%s]: %s", profile.id, detail, listing.title)
            if self.store:
                self.store.upsert(profile.id, listing, STATUS_REJECTED, result.score, result.tags, result.reasons)
            return None

        log.info("[%s] Match [score %d]: %s", profile.id, result.score, listing.title)
        if self.store:
            self.store.upsert(profile.id, listing, STATUS_MATCHED, result.score, result.tags, result.reasons)
        return self._alert("dry_run" if self.dry_run else "new", profile, listing,
                           result.score, result.tags, result.reasons)

    def _check_price_drop(self, profile: Profile, listing: Listing, record: SeenRecord) -> Optional[Alert]:
        if listing.price is None:
            return None
        previous_eur = to_eur(record.price, listing.currency, self.config.chf_to_eur)
        current_eur = to_eur(listing.price, listing.currency, self.config.chf_to_eur)
        if previous_eur is None or current_eur >= previous_eur:
            self.store.upsert(profile.id, listing, STATUS_MATCHED)
            return None
        if previous_eur - current_eur < self.config.price_drop_min_eur:
            log.info("[%s] Small price drop ignored (%s -> %s): %s", profile.id, record.price, listing.price, listing.title)
            return None
        self.store.upsert(profile.id, listing, STATUS_MATCHED)
        if not price_within_limit(listing, profile, self.config.chf_to_eur):
            return None
        log.info("[%s] Price drop %s -> %s: %s", profile.id, record.price, listing.price, listing.title)
        return self._alert("price_drop", profile, listing, record.score, record.tags, record.reasons, record.price)

    def _load_detail(self, fetcher: PageFetcher, source: Source, listing: Listing) -> bool:
        if self.detail_fetches >= self.config.browser.max_detail_fetches_per_run:
            log.info("Detail fetch budget reached, deferring %s to next run", listing.url)
            return False
        self.detail_fetches += 1
        html = fetcher.fetch(source.detail_url(listing), source.detail_wait_selector)
        if not html or is_blocked(html):
            log.warning("Could not load detail page for %s", listing.url)
            return False
        _merge_detail(listing, source.parse_detail(html, listing))
        return True

    def _alert(
        self,
        kind: str,
        profile: Profile,
        listing: Listing,
        score: int,
        tags: Optional[Dict[str, List[str]]],
        reasons: List[str],
        previous: Optional[float] = None,
    ) -> Alert:
        return Alert(
            kind=kind,
            profile_name=profile.name,
            listing=listing,
            tags=tags or {},
            price_eur=to_eur(listing.price, listing.currency, self.config.chf_to_eur),
            score=score,
            reasons=reasons,
            previous_price=previous,
        )

    def _finish(self, alerts: List[Alert]) -> None:
        alerts.sort(key=lambda a: a.score, reverse=True)
        if self.dry_run:
            print(f"\n{len(alerts)} matching listing(s)\n")
            for alert in alerts:
                print(to_plain_text(alert))
                print()
            return
        log.info("%d alert(s) to send", len(alerts))
        if not alerts:
            return
        for notifier in build_notifiers(self.config):
            try:
                notifier.send(alerts)
            except Exception:
                log.exception("%s failed", type(notifier).__name__)
