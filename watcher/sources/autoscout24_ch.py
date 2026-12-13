from __future__ import annotations

import json
import re
from typing import Any, Dict, Iterator, List, Optional
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from ..models import DetailData, Listing
from .base import Source, clean, parse_km, parse_number, walk

BASE_URL = "https://www.autoscout24.ch"
_ID_IN_URL = re.compile(r"-(\d{5,})(?:[/?#]|$)")
_DETAIL_HREF = re.compile(r"/de/d/[^\"'?#]*-(\d{5,})")
_EQUIPMENT_SECTIONS = ("#expandable-equipment-optional li", "#expandable-equipment-standard li")
_SPEC_SECTIONS = (
    "#expandable-vehicle-history-and-identification",
    "#expandable-technic",
    "#expandable-warranty-and-returns",
)
_DESCRIPTION_SECTIONS = ("#expandable-description", "#expandable-remarks")


def _offers(soup: BeautifulSoup) -> Iterator[Dict[str, Any]]:
    for tag in soup.find_all("script", attrs={"type": "application/ld+json"}):
        try:
            data = json.loads(tag.string or "")
        except json.JSONDecodeError:
            continue
        for node in walk(data):
            if isinstance(node, dict) and isinstance(node.get("itemOffered"), dict):
                yield node


def _listing_id(url: str) -> Optional[str]:
    match = _ID_IN_URL.search(url)
    return match.group(1) if match else None


class AutoScout24ChSource(Source):
    name = "autoscout24_ch"
    currency = "CHF"
    search_wait_selector = "script[type='application/ld+json']"
    detail_wait_selector = "#expandable-equipment"

    def parse_search(self, html: str, search_url: str) -> List[Listing]:
        soup = BeautifulSoup(html, "lxml")
        listings: Dict[str, Listing] = {}
        for offer in _offers(soup):
            listing = self._from_offer(offer)
            if listing:
                listings.setdefault(listing.listing_id, listing)
        if not listings:
            for listing in self._from_anchors(soup):
                listings.setdefault(listing.listing_id, listing)
        return list(listings.values())

    def _from_offer(self, offer: Dict[str, Any]) -> Optional[Listing]:
        url = str(offer.get("url") or "")
        listing_id = _listing_id(url)
        if not listing_id:
            return None
        car = offer["itemOffered"]
        seller = offer.get("seller") if isinstance(offer.get("seller"), dict) else {}
        address = seller.get("address") if isinstance(seller.get("address"), dict) else {}
        mileage = car.get("mileageFromOdometer")
        engine = car.get("vehicleEngine") if isinstance(car.get("vehicleEngine"), dict) else {}
        power = engine.get("enginePower") if isinstance(engine.get("enginePower"), dict) else {}
        specs = [
            f"Getriebe: {car.get('vehicleTransmission')}" if car.get("vehicleTransmission") else "",
            f"Kraftstoff: {engine.get('fuelType')}" if engine.get("fuelType") else "",
            f"{power.get('value')} {power.get('unitText', '')}".strip() if power.get("value") else "",
        ]
        return Listing(
            source=self.name,
            listing_id=listing_id,
            url=urljoin(BASE_URL, url),
            title=clean(str(car.get("name") or "")) or f"Listing {listing_id}",
            price=parse_number(offer.get("price")),
            currency=str(offer.get("priceCurrency") or self.currency).upper(),
            mileage_km=parse_km(mileage.get("value") if isinstance(mileage, dict) else mileage),
            year=None,
            location=clean(f"{address.get('postalCode', '')} {address.get('addressLocality', '')}"),
            specs=[s for s in specs if s],
        )

    def _from_anchors(self, soup: BeautifulSoup) -> List[Listing]:
        out: List[Listing] = []
        for anchor in soup.find_all("a", href=_DETAIL_HREF):
            listing_id = _DETAIL_HREF.search(anchor["href"]).group(1)
            text = clean(anchor.get_text(" "))
            price = re.search(r"CHF\s*([\d'’.]+)", text)
            out.append(Listing(
                source=self.name,
                listing_id=listing_id,
                url=urljoin(BASE_URL, anchor["href"]),
                title=text[:140] or f"Listing {listing_id}",
                price=parse_number(price.group(1).replace(".", "")) if price else None,
                currency=self.currency,
                mileage_km=parse_km(text),
            ))
        return out

    def parse_detail(self, html: str, listing: Listing) -> DetailData:
        soup = BeautifulSoup(html, "lxml")
        equipment = [clean(li.get_text(" ")) for selector in _EQUIPMENT_SECTIONS for li in soup.select(selector)]
        specs = [clean(el.get_text(" | ")) for selector in _SPEC_SECTIONS for el in soup.select(selector)]
        description = next(
            (clean(el.get_text(" ")) for selector in _DESCRIPTION_SECTIONS for el in soup.select(selector)), ""
        )
        return DetailData(
            description=description,
            equipment=list(dict.fromkeys(e for e in equipment if e)),
            specs=[s for s in specs if s],
        )
