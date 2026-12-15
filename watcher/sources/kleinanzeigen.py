from __future__ import annotations

import json
import re
from typing import List, Optional
from urllib.parse import urljoin

from bs4 import BeautifulSoup, Tag

from ..models import DetailData, Listing
from .base import Source, clean, parse_int, parse_number, parse_year

BASE_URL = "https://www.kleinanzeigen.de"
_KM = re.compile(r"^([\d.]+)\s*km$", re.I)
_EZ = re.compile(r"EZ\s*(\d{1,2}/)?(\d{4})", re.I)
_PRICE = re.compile(r"([\d.]+)\s*€")


class KleinanzeigenSource(Source):
    name = "kleinanzeigen"
    currency = "EUR"
    search_wait_selector = "article[data-adid]"
    detail_wait_selector = "#viewad-title"

    def parse_search(self, html: str, search_url: str) -> List[Listing]:
        soup = BeautifulSoup(html, "lxml")
        listings: List[Listing] = []
        for article in soup.find_all("article", attrs={"data-adid": True}):
            listing = self._parse_card(article)
            if listing:
                listings.append(listing)
        return listings

    def _parse_card(self, article: Tag) -> Optional[Listing]:
        ad_id = article.get("data-adid", "").strip()
        href = article.get("data-href") or ""
        title_tag = article.find(["h2", "h3"])
        if not ad_id or not href or not title_tag:
            return None

        mileage = None
        year = None
        specs: List[str] = []
        for node in article.find_all(["span", "p"]):
            text = clean(node.get_text(" "))
            if not text or node.find(["span", "p"]):
                continue
            if mileage is None and _KM.match(text):
                mileage = parse_int(text)
                specs.append(text)
            elif year is None and _EZ.search(text):
                year = parse_year(_EZ.search(text).group(2))
                specs.append(text)
        price = self._price(article)

        return Listing(
            source=self.name,
            listing_id=ad_id,
            url=urljoin(BASE_URL, href),
            title=clean(title_tag.get_text(" ")),
            price=price,
            currency=self.currency,
            mileage_km=mileage,
            year=year,
            location=self._location(article),
            specs=specs,
            description=self._snippet(article),
        )

    @staticmethod
    def _price(article: Tag) -> Optional[float]:
        candidates = article.select("p.font-strong, [class*='price']") or article.find_all("p")
        for node in candidates:
            text = clean(node.get_text(" "))
            match = _PRICE.search(text)
            if match and len(text) < 30:
                return parse_number(match.group(1))
        return None

    @staticmethod
    def _location(article: Tag) -> str:
        icon = article.find("svg", attrs={"data-title": re.compile("location", re.I)})
        if icon and icon.parent:
            return clean(icon.parent.get_text(" "))
        legacy = article.select_one(".aditem-main--top--left")
        return clean(legacy.get_text(" ")) if legacy else ""

    @staticmethod
    def _snippet(article: Tag) -> str:
        ld = article.find("script", attrs={"type": "application/ld+json"})
        if ld and ld.string:
            try:
                return clean(json.loads(ld.string).get("description", ""))
            except (json.JSONDecodeError, AttributeError):
                pass
        title = article.find(["h2", "h3"])
        sibling = title.find_next("p") if title else None
        return clean(sibling.get_text(" ")) if sibling else ""

    @staticmethod
    def _detail_specs(soup: BeautifulSoup) -> List[str]:
        specs: List[str] = []
        # Current layout: <div id="viewad-details"><ul><li><span>Label</span><span>Value</span></li>...
        for row in soup.select("#viewad-details li"):
            cells = [clean(c.get_text(" ")) for c in row.find_all("span", recursive=False)]
            cells = [c for c in cells if c]
            if len(cells) >= 2:
                specs.append(f"{cells[0]}: {cells[1]}")
            elif cells:
                specs.append(cells[0])
        if specs:
            return specs
        # Legacy layout.
        for row in soup.select(".addetailslist--detail"):
            value = row.select_one(".addetailslist--detail--value")
            label = clean(row.get_text(" ") if value is None else row.get_text(" ").replace(value.get_text(" "), ""))
            specs.append(f"{label}: {clean(value.get_text(' '))}" if value else clean(row.get_text(" ")))
        return specs

    def parse_detail(self, html: str, listing: Listing) -> DetailData:
        soup = BeautifulSoup(html, "lxml")
        description = soup.select_one("#viewad-description-text")
        equipment = [clean(t.get_text(" ")) for t in soup.select("#viewad-configuration .checktag, .checktaglist .checktag")]
        specs = self._detail_specs(soup)
        # Titles like "2.0Tdi" have no word boundary before "tdi"; infer the fuel from the title.
        if "tdi" in listing.title.lower() and not any("diesel" in s.lower() for s in specs):
            specs.append("Kraftstoffart: Diesel (aus Titel: TDI)")
        locality = soup.select_one("#viewad-locality")
        return DetailData(
            description=clean(description.get_text(" ")) if description else "",
            equipment=list(dict.fromkeys(e for e in equipment if e)),
            specs=specs,
            location=clean(locality.get_text(" ")) if locality else "",
        )
