from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Optional

from .models import Listing

STATUS_MATCHED = "matched"
STATUS_REJECTED = "rejected"

_SCHEMA = """
CREATE TABLE IF NOT EXISTS seen_listings (
    listing_id TEXT NOT NULL,
    profile TEXT NOT NULL,
    source TEXT NOT NULL,
    price REAL,
    currency TEXT,
    first_seen_at TEXT NOT NULL,
    last_seen_at TEXT NOT NULL,
    status TEXT NOT NULL,
    title TEXT,
    url TEXT,
    tags TEXT,
    score INTEGER,
    reasons TEXT,
    PRIMARY KEY (listing_id, profile, source)
)
"""

_MIGRATIONS = {
    "tags": "ALTER TABLE seen_listings ADD COLUMN tags TEXT",
    "score": "ALTER TABLE seen_listings ADD COLUMN score INTEGER",
    "reasons": "ALTER TABLE seen_listings ADD COLUMN reasons TEXT",
}


@dataclass
class SeenRecord:
    price: Optional[float]
    currency: str
    status: str
    score: int = 0
    tags: Dict[str, List[str]] = field(default_factory=dict)
    reasons: List[str] = field(default_factory=list)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class SeenStore:
    def __init__(self, path: Path) -> None:
        self.conn = sqlite3.connect(str(path))
        self.conn.execute(_SCHEMA)
        columns = {row[1] for row in self.conn.execute("PRAGMA table_info(seen_listings)")}
        for column, statement in _MIGRATIONS.items():
            if column not in columns:
                self.conn.execute(statement)
        self.conn.commit()

    def get(self, profile_id: str, listing: Listing) -> Optional[SeenRecord]:
        row = self.conn.execute(
            "SELECT price, currency, status, score, tags, reasons FROM seen_listings "
            "WHERE listing_id=? AND profile=? AND source=?",
            (listing.listing_id, profile_id, listing.source),
        ).fetchone()
        if not row:
            return None
        return SeenRecord(
            price=row[0],
            currency=row[1] or "",
            status=row[2],
            score=row[3] or 0,
            tags=json.loads(row[4] or "{}"),
            reasons=json.loads(row[5] or "[]"),
        )

    def upsert(
        self,
        profile_id: str,
        listing: Listing,
        status: str,
        score: Optional[int] = None,
        tags: Optional[Dict[str, List[str]]] = None,
        reasons: Optional[List[str]] = None,
    ) -> None:
        now = _now()
        self.conn.execute(
            """
            INSERT INTO seen_listings
                (listing_id, profile, source, price, currency, first_seen_at, last_seen_at,
                 status, title, url, tags, score, reasons)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(listing_id, profile, source) DO UPDATE SET
                price=excluded.price,
                currency=excluded.currency,
                last_seen_at=excluded.last_seen_at,
                status=excluded.status,
                title=excluded.title,
                url=excluded.url,
                tags=COALESCE(excluded.tags, seen_listings.tags),
                score=COALESCE(excluded.score, seen_listings.score),
                reasons=COALESCE(excluded.reasons, seen_listings.reasons)
            """,
            (
                listing.listing_id, profile_id, listing.source, listing.price, listing.currency, now, now,
                status, listing.title, listing.url,
                json.dumps(tags, ensure_ascii=False) if tags is not None else None,
                score,
                json.dumps(reasons, ensure_ascii=False) if reasons is not None else None,
            ),
        )
        self.conn.commit()

    def close(self) -> None:
        self.conn.close()
