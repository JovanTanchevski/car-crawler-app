from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional

from dotenv import load_dotenv

DEFAULT_NOTIFY_EMAIL = "jovantancevski60@gmail.com"
ALL_FIELDS = ["title", "specs", "description", "equipment"]


@dataclass
class Rule:
    name: str
    keywords: List[str]
    fields: List[str] = field(default_factory=lambda: list(ALL_FIELDS))
    required: bool = True


@dataclass
class ScoreGroup:
    name: str
    label: str
    keywords: List[str]
    points: int
    mode: str = "once"
    max_points: Optional[int] = None
    fields: List[str] = field(default_factory=lambda: list(ALL_FIELDS))
    negations: List[str] = field(default_factory=list)
    warning: Optional[str] = None


@dataclass
class Search:
    source: str
    url: str


@dataclass
class Profile:
    id: str
    name: str
    max_price: Dict[str, float]
    max_mileage_km: Optional[int]
    min_year: Optional[int]
    min_score: int
    rules: List[Rule]
    scoring: List[ScoreGroup]
    searches: List[Search]


@dataclass
class BrowserSettings:
    cdp_url: Optional[str] = "http://127.0.0.1:9222"
    use_devtools_active_port: bool = True
    devtools_active_port_file: Optional[str] = None
    minimize_worker_window: bool = True
    min_delay_seconds: float = 4.0
    max_delay_seconds: float = 8.0
    navigation_timeout_seconds: float = 45.0
    challenge_wait_seconds: float = 25.0
    max_detail_fetches_per_run: int = 60


@dataclass
class TelegramSettings:
    enabled: bool
    bot_token: str
    chat_id: str


@dataclass
class EmailSettings:
    enabled: bool
    user: str
    app_password: str
    recipient: str
    smtp_host: str = "smtp.gmail.com"
    smtp_port: int = 465


@dataclass
class AppConfig:
    chf_to_eur: float
    database_path: Path
    browser: BrowserSettings
    telegram: TelegramSettings
    email: EmailSettings
    profiles: List[Profile]
    interval_minutes: float = 60.0
    quiet_hours: Optional[Dict[str, str]] = None
    price_drop_min_eur: float = 0.0


def _build_profile(raw: Dict[str, Any], default_min_score: int) -> Profile:
    return Profile(
        id=raw["id"],
        name=raw["name"],
        max_price={k.upper(): float(v) for k, v in raw.get("max_price", {}).items()},
        max_mileage_km=raw.get("max_mileage_km"),
        min_year=raw.get("min_year"),
        min_score=int(raw.get("min_score", default_min_score)),
        rules=[Rule(**r) for r in raw.get("rules", [])],
        scoring=[ScoreGroup(**g) for g in raw.get("scoring", [])],
        searches=[Search(**s) for s in raw.get("searches", [])],
    )


def load_config(config_path: Path, env_path: Optional[Path] = None) -> AppConfig:
    load_dotenv(env_path or config_path.parent / ".env")
    raw = json.loads(config_path.read_text(encoding="utf-8"))
    notifications = raw.get("notifications", {})
    browser = BrowserSettings(**raw.get("browser", {}))
    default_min_score = int(raw.get("min_score", 55))
    return AppConfig(
        chf_to_eur=float(raw["chf_to_eur"]),
        database_path=(config_path.parent / raw.get("database_path", "seen_listings.db")).resolve(),
        browser=browser,
        telegram=TelegramSettings(
            enabled=bool(notifications.get("telegram", {}).get("enabled", True)),
            bot_token=os.getenv("TELEGRAM_BOT_TOKEN", ""),
            chat_id=os.getenv("TELEGRAM_CHAT_ID", ""),
        ),
        email=EmailSettings(
            enabled=bool(notifications.get("email", {}).get("enabled", True)),
            user=os.getenv("SMTP_USER", ""),
            app_password=os.getenv("SMTP_APP_PASSWORD", "").replace(" ", ""),
            recipient=os.getenv("NOTIFY_EMAIL", "") or DEFAULT_NOTIFY_EMAIL,
        ),
        profiles=[_build_profile(p, default_min_score) for p in raw["profiles"]],
        interval_minutes=float(raw.get("interval_minutes", 60)),
        quiet_hours=raw.get("quiet_hours"),
        price_drop_min_eur=float(raw.get("price_drop_min_eur", 0)),
    )
