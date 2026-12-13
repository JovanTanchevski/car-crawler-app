from __future__ import annotations

import re
from typing import Any, Dict, List, Optional
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from ..models import DetailData, Listing
from .base import (
    Source,
    clean,
    collect_strings,
    find_object_by_id,
    load_json_script,
    parse_km,
    parse_number,
    parse_year,
    visible_text,
    walk,
)

BASE_URL = "https://www.autoscout24.ch"
_DETAIL_HREF = re.compile(r"/de/d/(?:[^/?#]*-)?(\d+)")
_AWD_VALUES = {"all", "awd", "4wd", "four_wheel", "fourwheel", "allwheel", "all_wheel"}
_EQUIPMENT_KEYS = ("equipment", "features", "options", "standardEquipment", "optionalEquipment", "equipmentItems")
_DESCRIPTION_KEYS = ("description", "teaser", "sellerComment", "comment")
_SPEC_KEYS = ("bodyType", "fuelType", "transmissionType", "transmission", "driveType", "drive",
              "horsePower", "kiloWatts", "cubicCapacity", "conditionType", "type")


def _name(value: Any) -> str:
    if isinstance(value, dict):
        return str(value.get("name") or value.get("label") or value.get("key") or "")
    return str(value or "")


def _looks_like_listing(node: Any) -> bool:
    return (
        isinstance(node, dict)
        and "id" in node
        and str(node.get("id", "")).isdigit()
        and "price" in node
        and ("mileage" in node or "make" in node or "versionFullName" in node)
    )


class AutoScout24ChSource(Source):
    name = "autoscout24_ch"
    currency = "CHF"
    search_wait_selector = "script#__NEXT_DATA__"
    detail_wait_selector = "script#__NEXT_DATA__"

    def parse_search(self, html: str, search_url: str) -> List[Listing]:
        soup = BeautifulSoup(html, "lxml")
        data = load_json_script(soup, "__NEXT_DATA__")
        listings: Dict[str, Listing] = {}
        if data is not None:
            for node in walk(data):
                if _looks_like_listing(node):
                    listing = self._from_json(node)
                    if listing and listing.listing_id not in listings:
                        listings[listing.listing_id] = listing
        if not listings:
            for listing in self._from_anchors(soup):
                listings.setdefault(listing.listing_id, listing)
        return list(listings.values())

    def _from_json(self, node: Dict[str, Any]) -> Optional[Listing]:
        listing_id = str(node["id"])
        make = _name(node.get("make"))
        model = _name(node.get("model"))
        version = str(node.get("versionFullName") or node.get("version") or node.get("title") or "")
        if model and version.lower().startswith(model.lower()):
            model = ""
        title = clean(" ".join(filter(None, [make, model, version])))
        price_raw = node.get("price")
        if isinstance(price_raw, dict):
            price_raw = price_raw.get("amount") or price_raw.get("value") or price_raw.get("price")
        year = parse_year(node.get("firstRegistrationYear")) or parse_year(node.get("firstRegistrationDate"))
        seller = node.get("seller") if isinstance(node.get("seller"), dict) else {}
        location = clean(" ".join(filter(None, [
            str(seller.get("zipCode") or node.get("zipCode") or ""),
            str(seller.get("city") or node.get("city") or ""),
        ])))
        return Listing(
            source=self.name,
            listing_id=listing_id,
            url=self._listing_url(node, listing_id),
            title=title or f"Listing {listing_id}",
            price=parse_number(price_raw),
            currency=str(node.get("currency") or self.currency).upper(),
            mileage_km=parse_km(node.get("mileage")),
            year=year,
            location=location,
            specs=self._specs(node),
            description=clean(str(node.get("teaser") or "")),
        )

    @staticmethod
    def _specs(node: Dict[str, Any]) -> List[str]:
        specs: List[str] = []
        for key in _SPEC_KEYS:
            value = node.get(key)
            if value in (None, "", []):
                continue
            text = _name(value)
            specs.append(f"{key}: {text}")
            if key in ("driveType", "drive") and text.lower().replace("-", "_") in _AWD_VALUES:
                specs.append("Allrad")
        return specs

    @staticmethod
    def _listing_url(node: Dict[str, Any], listing_id: str) -> str:
        for key in ("url", "detailUrl", "href", "link"):
            value = node.get(key)
            if isinstance(value, str) and listing_id in value:
                return urljoin(BASE_URL, value)
        return f"{BASE_URL}/de/d/{listing_id}"

    def _from_anchors(self, soup: BeautifulSoup) -> List[Listing]:
        out: List[Listing] = []
        for anchor in soup.find_all("a", href=_DETAIL_HREF):
            match = _DETAIL_HREF.search(anchor["href"])
            text = clean(anchor.get_text(" "))
            if not match or not text:
                continue
            price_match = re.search(r"CHF\s*([\d'’.]+)", text)
            out.append(Listing(
                source=self.name,
                listing_id=match.group(1),
                url=urljoin(BASE_URL, anchor["href"]),
                title=text[:140],
                price=parse_number(price_match.group(1).replace(".", "")) if price_match else None,
                currency=self.currency,
                mileage_km=parse_km(text),
                year=parse_year(text),
                specs=[text],
            ))
        return out

    def parse_detail(self, html: str, listing: Listing) -> DetailData:
        soup = BeautifulSoup(html, "lxml")
        data = load_json_script(soup, "__NEXT_DATA__")
        node = find_object_by_id(data, listing.listing_id) if data is not None else None
        if node is None:
            return DetailData(description=visible_text(soup))

        equipment: List[str] = []
        for key in _EQUIPMENT_KEYS:
            if key in node:
                equipment.extend(collect_strings(node[key]))
        description = " ".join(clean(str(node.get(k))) for k in _DESCRIPTION_KEYS if node.get(k))
        if not equipment:
            equipment = collect_strings(node)
        return DetailData(
            description=description,
            equipment=list(dict.fromkeys(e for e in equipment if e)),
            specs=self._specs(node),
        )
