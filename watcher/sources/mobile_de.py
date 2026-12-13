from __future__ import annotations

import re
from typing import Dict, List, Optional
from urllib.parse import parse_qs, urljoin, urlparse

from bs4 import BeautifulSoup, Tag

from ..models import DetailData, Listing
from .base import Source, clean, parse_km, parse_number

BASE_URL = "https://suchen.mobile.de"
_DETAIL_HREF = re.compile(r"details\.html\?(?:[^\"'#]*&)?id=(\d+)")
_EZ = re.compile(r"EZ\s*(?:\d{2}/)?(\d{4})")
_PRICE = re.compile(r"([\d.]+)\s*€")


def _detail_id(url: str) -> Optional[str]:
    ids = parse_qs(urlparse(url).query).get("id")
    if ids:
        return ids[0]
    match = _DETAIL_HREF.search(url)
    return match.group(1) if match else None


def _text(card: Tag, selector: str) -> str:
    element = card.select_one(selector)
    return clean(element.get_text(" ")) if element else ""


class MobileDeSource(Source):
    name = "mobile_de"
    currency = "EUR"
    search_wait_selector = "a[href*='details.html']"
    detail_wait_selector = "[data-testid='vip-key-features-box']"

    def parse_search(self, html: str, search_url: str) -> List[Listing]:
        soup = BeautifulSoup(html, "lxml")
        listings: Dict[str, Listing] = {}
        for anchor in soup.find_all("a", href=_DETAIL_HREF):
            listing = self._from_card(anchor)
            if listing:
                listings.setdefault(listing.listing_id, listing)
        return list(listings.values())

    def _from_card(self, card: Tag) -> Optional[Listing]:
        listing_id = _detail_id(card["href"])
        if not listing_id:
            return None
        title = clean(" ".join(filter(None, [
            _text(card, "[data-testid='listing-title-card-view'], [data-testid='listing-title']"),
            _text(card, "[class*='subTitle']"),
        ])))
        if not title:
            return None
        price_text = _text(card, "[data-testid='price-label'], [data-testid='main-price-label']")
        price = _PRICE.search(price_text)
        details = _text(card, "[data-testid='listing-details-attributes']")
        year = _EZ.search(details)
        return Listing(
            source=self.name,
            listing_id=listing_id,
            url=f"{BASE_URL}/fahrzeuge/details.html?id={listing_id}",
            title=title,
            price=parse_number(price.group(1)) if price else None,
            currency=self.currency,
            mileage_km=parse_km(details),
            year=int(year.group(1)) if year else None,
            location=_text(card, "[class*='dealerLocation'], [class*='sellerLocation'], [data-testid*='location']"),
            specs=[part.strip() for part in details.split("•") if part.strip()],
        )

    def detail_url(self, listing: Listing) -> str:
        return urljoin(BASE_URL, f"/fahrzeuge/details.html?id={listing.listing_id}")

    def parse_detail(self, html: str, listing: Listing) -> DetailData:
        soup = BeautifulSoup(html, "lxml")
        equipment = [clean(li.get_text(" ")) for li in soup.select("[data-testid='vip-features-list'] li")]
        if not equipment:
            features = soup.select_one("[data-testid='vip-features-list']")
            equipment = [clean(t) for t in features.stripped_strings] if features else []
        specs = [
            _text(soup, "[data-testid='vip-key-features-box']"),
            _text(soup, "[data-testid='vip-technical-data-box']"),
        ]
        location = _text(soup, "[data-testid='vip-dealer-box-seller-address2']") or _text(
            soup, "[data-testid*='seller-address']"
        )
        return DetailData(
            description=_text(soup, "[data-testid='vip-vehicle-description-text']"),
            equipment=list(dict.fromkeys(e for e in equipment if e)),
            specs=[s for s in specs if s],
            location=location,
        )
