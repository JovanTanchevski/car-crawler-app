from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional


@dataclass
class Listing:
    source: str
    listing_id: str
    url: str
    title: str
    price: Optional[float] = None
    currency: str = "EUR"
    mileage_km: Optional[int] = None
    year: Optional[int] = None
    location: str = ""
    specs: List[str] = field(default_factory=list)
    description: str = ""
    equipment: List[str] = field(default_factory=list)
    detail_loaded: bool = False

    def text_for(self, fields: List[str]) -> str:
        parts: List[str] = []
        for name in fields:
            if name == "title":
                parts.append(self.title)
            elif name == "specs":
                parts.extend(self.specs)
            elif name == "description":
                parts.append(self.description)
            elif name == "equipment":
                parts.extend(self.equipment)
        return " \n ".join(p for p in parts if p)


@dataclass
class DetailData:
    description: str = ""
    equipment: List[str] = field(default_factory=list)
    specs: List[str] = field(default_factory=list)
    location: str = ""


@dataclass
class MatchResult:
    matched: bool
    tags: Dict[str, List[str]] = field(default_factory=dict)
    reason: str = ""
    needs_detail: bool = False
    score: int = 0
    reasons: List[str] = field(default_factory=list)


@dataclass
class Alert:
    kind: str
    profile_name: str
    listing: Listing
    tags: Dict[str, List[str]]
    price_eur: Optional[float]
    score: int = 0
    reasons: List[str] = field(default_factory=list)
    previous_price: Optional[float] = None
