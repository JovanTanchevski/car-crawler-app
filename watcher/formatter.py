from __future__ import annotations

import html
from typing import List, Optional, Tuple

from .models import Alert

_HEADERS = {
    "new": "🚗 New deal",
    "price_drop": "📉 Price drop",
    "dry_run": "🔎 Match",
}

_SOURCE_LABELS = {
    "autoscout24_ch": "AutoScout24.ch",
    "mobile_de": "mobile.de",
    "kleinanzeigen": "Kleinanzeigen",
}


def _money(amount: Optional[float], currency: str) -> str:
    if amount is None:
        return "n/a"
    grouped = f"{amount:,.0f}".replace(",", "'" if currency == "CHF" else ".")
    return f"€{grouped}" if currency == "EUR" else f"{currency} {grouped}"


def price_line(alert: Alert) -> str:
    listing = alert.listing
    if listing.currency.upper() == "EUR":
        text = _money(listing.price, "EUR")
    else:
        text = f"{_money(alert.price_eur, 'EUR')} ({_money(listing.price, listing.currency)})"
    if alert.previous_price is not None:
        text += f", was {_money(alert.previous_price, listing.currency)}"
    return text


def score_label(alert: Alert) -> str:
    return f"{alert.score}/100"


def score_color(score: int) -> str:
    if score >= 80:
        return "#1a7f37"
    if score >= 65:
        return "#9a6700"
    return "#57606a"


def warnings(alert: Alert) -> List[str]:
    return list(alert.tags.get("warning", []))


def tag_list(alert: Alert) -> List[str]:
    seen: List[str] = []
    for name, values in alert.tags.items():
        if name == "warning":
            continue
        for value in values:
            if value not in seen:
                seen.append(value)
    return seen


def facts(alert: Alert) -> List[Tuple[str, str]]:
    listing = alert.listing
    return [
        ("Score", score_label(alert)),
        ("Price", price_line(alert)),
        ("Mileage", f"{listing.mileage_km:,} km".replace(",", ".") if listing.mileage_km is not None else "n/a"),
        ("Year", str(listing.year) if listing.year else "n/a"),
        ("Location", listing.location or "n/a"),
        ("Source", _SOURCE_LABELS.get(listing.source, listing.source)),
    ]


def header(alert: Alert) -> str:
    return _HEADERS.get(alert.kind, alert.kind)


def subject(alerts: List[Alert]) -> str:
    if len(alerts) == 1:
        alert = alerts[0]
        return f"{header(alert)} {score_label(alert)}: {alert.listing.title}"
    best = max(a.score for a in alerts)
    return f"Car deals: {len(alerts)} new alerts (top score {best}/100)"


def to_plain_text(alert: Alert) -> str:
    rows = [f"{header(alert)} · {alert.profile_name}", alert.listing.title]
    rows += [f"  ⚠️ {w}" for w in warnings(alert)]
    rows += [f"  {label}: {value}" for label, value in facts(alert)]
    if alert.reasons:
        rows.append(f"  Why: {' | '.join(alert.reasons)}")
    rows.append(f"  {alert.listing.url}")
    return "\n".join(rows)


def to_telegram_html(alert: Alert) -> str:
    esc = html.escape
    rows = [
        f"<b>{esc(header(alert))} · {esc(alert.profile_name)} · {esc(score_label(alert))}</b>",
        f"<b>{esc(alert.listing.title)}</b>",
    ]
    rows += [f"⚠️ <b>{esc(w)}</b>" for w in warnings(alert)]
    rows += [""]
    rows += [f"{esc(label)}: {esc(value)}" for label, value in facts(alert)[1:]]
    if alert.reasons:
        rows.append("")
        rows += [f"• {esc(reason)}" for reason in alert.reasons]
    rows += ["", f'<a href="{esc(alert.listing.url, quote=True)}">Open listing</a>']
    return "\n".join(rows)


def _email_card(alert: Alert) -> str:
    esc = html.escape
    color = score_color(alert.score)
    rows = "".join(
        f"<tr><td style='padding:2px 12px 2px 0;color:#57606a'>{esc(label)}</td>"
        f"<td style='padding:2px 0'>{esc(value)}</td></tr>"
        for label, value in facts(alert)[1:]
    )
    chips = "".join(
        f"<span style='display:inline-block;margin:2px 4px 2px 0;padding:2px 8px;border-radius:10px;"
        f"background:#eef2f6;font-size:12px'>{esc(tag)}</span>"
        for tag in tag_list(alert)
    )
    reasons = "".join(f"<li>{esc(r)}</li>" for r in alert.reasons)
    warning_html = "".join(
        f"<div style='margin:0 0 8px;padding:6px 10px;border-radius:6px;background:#fff8c5;"
        f"color:#7d4e00;font-size:13px;font-weight:600'>⚠️ {esc(w)}</div>"
        for w in warnings(alert)
    )
    return (
        "<div style='border:1px solid #d0d7de;border-radius:8px;padding:16px;margin:0 0 16px'>"
        f"<div style='font-size:12px;color:#57606a'>{esc(header(alert))} · {esc(alert.profile_name)}</div>"
        "<div style='display:flex;justify-content:space-between;align-items:center;margin:6px 0 10px'>"
        f"<div style='font-size:16px;font-weight:600'>{esc(alert.listing.title)}</div>"
        f"<div style='font-size:20px;font-weight:700;color:{color};margin-left:12px;white-space:nowrap'>"
        f"{esc(score_label(alert))}</div></div>"
        f"{warning_html}"
        f"<table style='font-size:14px;border-collapse:collapse'>{rows}</table>"
        f"<div style='margin:10px 0 4px'>{chips}</div>"
        f"<ul style='font-size:13px;color:#24292f;margin:6px 0 12px;padding-left:18px'>{reasons}</ul>"
        f"<a href='{esc(alert.listing.url, quote=True)}' style='display:inline-block;padding:6px 14px;"
        "background:#0969da;color:#fff;border-radius:6px;text-decoration:none;font-size:14px'>Open listing</a>"
        "</div>"
    )


def to_email_html(alerts: List[Alert]) -> str:
    cards = "".join(_email_card(a) for a in alerts)
    return (
        "<html><body style='margin:0;padding:16px;background:#f6f8fa;"
        "font-family:-apple-system,Segoe UI,Helvetica,Arial,sans-serif;color:#24292f'>"
        "<div style='max-width:640px;margin:0 auto'>"
        f"<h2 style='margin:0 0 16px;font-size:18px'>Car deal watcher · {len(alerts)} alert(s)</h2>"
        f"{cards}</div></body></html>"
    )


def to_email_text(alerts: List[Alert]) -> str:
    return "\n\n".join(to_plain_text(a) for a in alerts)
