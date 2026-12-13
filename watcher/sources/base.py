from __future__ import annotations

import json
import re
from collections import deque
from abc import ABC, abstractmethod
from typing import Any, Dict, Iterator, List, Optional

from bs4 import BeautifulSoup

from ..models import DetailData, Listing

_YEAR = re.compile(r"\b(19[89]\d|20[0-4]\d)\b")
_KM = re.compile(r"([\d.,'’\s]+)\s*km\b", re.I)
_TAG_STRIP = re.compile(r"<[^>]+>")


def parse_number(value: Any) -> Optional[float]:
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    digits = re.sub(r"[^\d]", "", str(value).split(",")[0])
    return float(digits) if digits else None


def parse_int(value: Any) -> Optional[int]:
    number = parse_number(value)
    return int(number) if number is not None else None


def parse_year(value: Any) -> Optional[int]:
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, int) and 1980 <= value <= 2049:
        return value
    match = _YEAR.search(str(value))
    return int(match.group(1)) if match else None


def parse_km(value: Any) -> Optional[int]:
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return int(value)
    match = _KM.search(str(value or ""))
    return parse_int(match.group(1)) if match else None


def clean(text: Optional[str]) -> str:
    return re.sub(r"\s+", " ", _TAG_STRIP.sub(" ", text or "")).strip()


def load_json_script(soup: BeautifulSoup, script_id: str) -> Optional[Any]:
    tag = soup.find("script", id=script_id)
    if not tag or not tag.string:
        return None
    try:
        return json.loads(tag.string)
    except json.JSONDecodeError:
        return None


def load_assigned_json(html: str, variable: str) -> Optional[Any]:
    marker = html.find(variable)
    if marker < 0:
        return None
    start = html.find("{", marker)
    if start < 0:
        return None
    try:
        data, _ = json.JSONDecoder().raw_decode(html[start:])
        return data
    except json.JSONDecodeError:
        return None


def walk(node: Any) -> Iterator[Any]:
    queue = deque([node])
    while queue:
        current = queue.popleft()
        yield current
        if isinstance(current, dict):
            queue.extend(current.values())
        elif isinstance(current, list):
            queue.extend(current)


def collect_strings(node: Any, limit: int = 5000) -> List[str]:
    out: List[str] = []
    for item in walk(node):
        if isinstance(item, str) and 1 < len(item) < 400:
            out.append(item)
            if len(out) >= limit:
                break
    return out


def find_object_by_id(data: Any, listing_id: str) -> Optional[Dict[str, Any]]:
    best: Optional[Dict[str, Any]] = None
    for node in walk(data):
        if isinstance(node, dict) and str(node.get("id", "")) == listing_id:
            if best is None or len(node) > len(best):
                best = node
    return best


def visible_text(soup: BeautifulSoup) -> str:
    for tag in soup(["script", "style", "noscript", "header", "footer", "nav", "aside"]):
        tag.decompose()
    root = soup.find("main") or soup.body or soup
    return clean(root.get_text(" "))


class Source(ABC):
    name: str = ""
    currency: str = "EUR"
    search_wait_selector: Optional[str] = None
    detail_wait_selector: Optional[str] = None

    @abstractmethod
    def parse_search(self, html: str, search_url: str) -> List[Listing]:
        raise NotImplementedError

    def detail_url(self, listing: Listing) -> str:
        return listing.url

    @abstractmethod
    def parse_detail(self, html: str, listing: Listing) -> DetailData:
        raise NotImplementedError
