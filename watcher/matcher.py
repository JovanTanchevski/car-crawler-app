from __future__ import annotations

import re
from typing import Dict, List, Optional, Tuple

from .config import Profile, ScoreGroup
from .models import Listing, MatchResult

_SEPARATORS = re.compile(r"[-_/|,;:()\[\]+*•]+")
_SPACES = re.compile(r"\s+")
WARNING_TAG = "warning"


def normalize(text: str) -> str:
    return _SPACES.sub(" ", _SEPARATORS.sub(" ", text.lower())).strip()


def to_eur(price: Optional[float], currency: str, chf_to_eur: float) -> Optional[float]:
    if price is None:
        return None
    if currency.upper() == "CHF":
        return round(price * chf_to_eur, 2)
    return price


def price_within_limit(listing: Listing, profile: Profile, chf_to_eur: float) -> bool:
    if listing.price is None:
        return False
    currency = listing.currency.upper()
    if currency in profile.max_price:
        return listing.price <= profile.max_price[currency]
    price_eur = to_eur(listing.price, currency, chf_to_eur)
    if "EUR" in profile.max_price:
        return price_eur <= profile.max_price["EUR"]
    if "CHF" in profile.max_price:
        return price_eur <= profile.max_price["CHF"] * chf_to_eur
    return True


def _negated(haystack: str, start: int, end: int, negations: List[str]) -> bool:
    before = haystack[:start].split()[-3:]
    after = haystack[end:].split()[:2]
    return any(token.strip(".!?\"'") in negations for token in before + after)


def find_keywords(keywords: List[str], fields: List[str], listing: Listing,
                  negations: Optional[List[str]] = None) -> List[str]:
    haystack = f" {normalize(listing.text_for(fields))} "
    hits: Dict[str, str] = {}
    for keyword in keywords:
        needle = normalize(keyword)
        if not needle or needle in hits:
            continue
        for match in re.finditer(rf"(?<![\w]){re.escape(needle)}(?![\w])", haystack):
            if not negations or not _negated(haystack, match.start(), match.end(), negations):
                hits[needle] = keyword
                break
    return list(hits.values())


def _score_group(group: ScoreGroup, listing: Listing) -> Tuple[int, List[str]]:
    hits = find_keywords(group.keywords, group.fields, listing, group.negations)
    if not hits:
        return 0, []
    if group.mode == "each":
        points = group.points * len(hits)
        if group.max_points is not None:
            points = min(points, group.max_points) if points >= 0 else max(points, group.max_points)
        return points, hits
    return group.points, hits


def score_listing(profile: Profile, listing: Listing) -> Tuple[int, List[str], Dict[str, List[str]]]:
    total = 0
    reasons: List[str] = []
    tags: Dict[str, List[str]] = {}
    for group in profile.scoring:
        points, hits = _score_group(group, listing)
        if not hits:
            continue
        total += points
        tags[group.name] = hits
        if group.warning:
            tags.setdefault(WARNING_TAG, [])
            if group.warning not in tags[WARNING_TAG]:
                tags[WARNING_TAG].append(group.warning)
        reasons.append(f"{group.label} {points:+d} ({', '.join(hits)})")
    return max(0, min(100, total)), reasons, tags


def passes_hard_filters(profile: Profile, listing: Listing, chf_to_eur: float) -> Optional[str]:
    if not price_within_limit(listing, profile, chf_to_eur):
        return "price"
    if profile.max_mileage_km and listing.mileage_km is not None and listing.mileage_km > profile.max_mileage_km:
        return "mileage"
    if profile.min_year and listing.year is not None and listing.year < profile.min_year:
        return "year"
    return None


def evaluate(profile: Profile, listing: Listing, chf_to_eur: float) -> MatchResult:
    failure = passes_hard_filters(profile, listing, chf_to_eur)
    if failure:
        return MatchResult(matched=False, reason=failure)
    if not listing.detail_loaded:
        return MatchResult(matched=False, reason="needs_detail", needs_detail=True)

    score, reasons, tags = score_listing(profile, listing)
    for rule in profile.rules:
        hits = find_keywords(rule.keywords, rule.fields, listing)
        if hits:
            tags.setdefault(rule.name, hits)
        elif rule.required:
            return MatchResult(matched=False, tags=tags, reason=f"missing {rule.name}", score=score, reasons=reasons)
    if score < profile.min_score:
        return MatchResult(matched=False, tags=tags, reason=f"score {score} < {profile.min_score}",
                           score=score, reasons=reasons)
    return MatchResult(matched=True, tags=tags, score=score, reasons=reasons)
