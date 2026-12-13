from __future__ import annotations

import re
from typing import Any, Dict, List, Optional
from urllib.parse import parse_qs, urljoin, urlparse

from bs4 import BeautifulSoup

from ..models import DetailData, Listing
from .base import (
    Source,
    clean,
    collect_strings,
    find_object_by_id,
    load_assigned_json,
    parse_km,
    parse_number,
    parse_year,
    visible_text,
    walk,
)

BASE_URL = "https://suchen.mobile.de"
_DETAIL_HREF = re.compile(r"details\.html\?(?:[^\"'#]*&)?id=(\d+)")
_EZ = re.compile(r"(?:EZ\s*)?(\d{2})/(\d{4})")
_EQUIPMENT_KEYS = ("features", "equipment", "featureList", "options")
_DESCRIPTION_KEYS = ("htmlDescription", "description", "plainDescription")


def _looks_like_listing(node: Any) -> bool:
    if not isinstance(node, dict) or not str(node.get("id", "")).isdigit():
        return False
    has_link = isinstance(node.get("relativeUrl"), str) or isinstance(node.get("url"), str)
    return has_link and "price" in node and ("title" in node or "make" in node)


def _price(value: Any) -> Optional[float]:
    if isinstance(value, dict):
        for key in ("grossAmount", "amount", "value", "gross"):
            if value.get(key) is not None:
                return parse_number(value[key])
        return None
    return parse_number(value)


def _detail_id(url: str) -> Optional[str]:
    ids = parse_qs(urlparse(url).query).get("id")
    if ids:
        return ids[0]
    match = _DETAIL_HREF.search(url)
    return match.group(1) if match else None


class MobileDeSource(Source):
    name = "mobile_de"
    currency = "EUR"
    search_wait_selector = "a[href*='details.html']"
    detail_wait_selector = "h1"

    def parse_search(self, html: str, search_url: str) -> List[Listing]:
        data = load_assigned_json(html, "__INITIAL_STATE__")
        listings: Dict[str, Listing] = {}
        if data is not None:
            for node in walk(data):
                if _looks_like_listing(node):
                    listing = self._from_json(node)
                    listings.setdefault(listing.listing_id, listing)
        if not listings:
            for listing in self._from_anchors(BeautifulSoup(html, "lxml")):
                listings.setdefault(listing.listing_id, listing)
        return list(listings.values())

    def _from_json(self, node: Dict[str, Any]) -> Listing:
        listing_id = str(node["id"])
        attributes = node.get("attr") if isinstance(node.get("attr"), dict) else {}
        attribute_strings = collect_strings(attributes) + collect_strings(node.get("attributes", []))
        title = clean(" ".join(filter(None, [str(node.get("title") or ""), str(node.get("subTitle") or node.get("shortTitle") or "")])))
        mileage = parse_km(attributes.get("ml")) if attributes.get("ml") else None
        year = parse_year(attributes.get("fr")) if attributes.get("fr") else None
        for text in attribute_strings:
            if mileage is None and "km" in text.lower():
                mileage = parse_km(text)
            if year is None and _EZ.search(text):
                year = int(_EZ.search(text).group(2))
        location = node.get("sellerLocation") or node.get("location") or attributes.get("loc") or ""
        if isinstance(location, dict):
            location = " ".join(str(v) for v in location.values() if isinstance(v, str))
        url = node.get("relativeUrl") or node.get("url") or f"/fahrzeuge/details.html?id={listing_id}"
        return Listing(
            source=self.name,
            listing_id=listing_id,
            url=urljoin(BASE_URL, url),
            title=title or f"Listing {listing_id}",
            price=_price(node.get("price")),
            currency=self.currency,
            mileage_km=mileage,
            year=year,
            location=clean(str(location)),
            specs=[clean(s) for s in attribute_strings],
        )

    def _from_anchors(self, soup: BeautifulSoup) -> List[Listing]:
        out: List[Listing] = []
        for anchor in soup.find_all("a", href=_DETAIL_HREF):
            listing_id = _detail_id(anchor["href"])
            text = clean(anchor.get_text(" "))
            if not listing_id or not text:
                continue
            price_match = re.search(r"([\d.]+)\s*€", text)
            ez = _EZ.search(text)
            out.append(Listing(
                source=self.name,
                listing_id=listing_id,
                url=urljoin(BASE_URL, anchor["href"]),
                title=text[:140],
                price=parse_number(price_match.group(1)) if price_match else None,
                currency=self.currency,
                mileage_km=parse_km(text),
                year=int(ez.group(2)) if ez else None,
                specs=[text],
            ))
        return out

    def detail_url(self, listing: Listing) -> str:
        return f"{BASE_URL}/fahrzeuge/details.html?id={listing.listing_id}"

    def parse_detail(self, html: str, listing: Listing) -> DetailData:
        soup = BeautifulSoup(html, "lxml")
        data = load_assigned_json(html, "__INITIAL_STATE__")
        node = find_object_by_id(data, listing.listing_id) if data is not None else None
        if node is None:
            features = soup.select("[data-testid*='feature'] li, [data-testid*='equipment'] li, #features li")
            description = soup.select_one("[data-testid*='description'], .description")
            return DetailData(
                equipment=[clean(f.get_text(" ")) for f in features],
                description=clean(description.get_text(" ")) if description else visible_text(soup),
            )
        equipment: List[str] = []
        for key in _EQUIPMENT_KEYS:
            if key in node:
                equipment.extend(collect_strings(node[key]))
        description = " ".join(clean(str(node.get(k))) for k in _DESCRIPTION_KEYS if node.get(k))
        return DetailData(
            description=description,
            equipment=list(dict.fromkeys(e for e in equipment if e)),
            specs=collect_strings(node.get("attributes", [])),
        )
