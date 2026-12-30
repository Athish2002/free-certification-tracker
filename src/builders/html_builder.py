"""
CertPulse HTML Dashboard Builder (Jinja2 + Self-Contained Static Assets).
Generates docs/index.html directly from src/builders/templates/index.html.j2 without external CSS CDNs.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from jinja2 import Environment, FileSystemLoader, select_autoescape

from src.builders.readme_builder import (
    classify_offer_tier as _classify,
    copay_terms,
    format_4_timezones,
    has_real_proof,
)
from src.freebies import group_open, load_freebies

_TEMPLATES_DIR = Path(__file__).resolve().parent / "templates"
_STATIC_DIR = Path(__file__).resolve().parent / "static"


def is_active_offer(o: dict[str, Any]) -> bool:
    """Returns True if an offer is strictly marked Active."""
    return str(o.get("status", "")).strip().lower() == "active"


def classify_offer_tier(o: dict[str, Any]) -> str:
    """Thin wrapper mapping offer metadata to dashboard tier: 'wave', 'discount', or 'badge'."""
    tier = _classify(o)
    if tier == "badge" and o.get("credential_tier") in ("proctored_exam", "primary"):
        return "wave"
    return tier


def minify_offer_for_client(o: dict[str, Any]) -> dict[str, Any]:
    """Prunes internal backend diagnostics while keeping all fields rendered in the UI."""
    keys = (
        "id",
        "title",
        "platform",
        "category",
        "certification_name",
        "credential_tier",
        "difficulty_tier",
        "eligibility",
        "url",
        "verified_vendor_url",
        "direct_verified_url",
        "status",
        "value_usd",
        "time_period",
        "recurrence_pattern",
        "application_flow_type",
        "cart_balance_verified",
        "checkout_field",
        "claim_steps",
        "redemption_guide",
        "screenshot_path",
        "policy_note",
        "inspection_notes",
        "evidence_check",
        "catalog_check",
        "verification_date",
        "last_zero_dollar_confirmed_date",
        "is_historical_archive",
        "archive_url",
    )
    m = {k: o[k] for k in keys if k in o and o[k] is not None}
    if "policy_note" not in m and o.get("truth_verification") is not None:
        m["policy_note"] = o["truth_verification"]
    if "visual_proof" in o and isinstance(o["visual_proof"], dict):
        m["visual_proof"] = {
            "screenshot_path": o["visual_proof"].get("screenshot_path"),
            "captured_at": o["visual_proof"].get("captured_at"),
        }
    if not is_active_offer(o):
        # Steps, prices and eligibility were written for an open offer; publishing them now would mislead.
        for field in (
            "claim_steps", "redemption_guide", "cart_balance_verified", "checkout_field",
            "application_flow_type", "eligibility", "value_usd", "recurrence_pattern",
        ):
            m.pop(field, None)
    m["category_tier"] = classify_offer_tier(o)
    m["has_proof"] = has_real_proof(o)
    copay = copay_terms(o)
    if copay:
        m["copay_terms"] = copay
    return m


def minify_news_for_client(n: dict[str, Any]) -> dict[str, Any]:
    """Prunes non-display news fields to optimize inlined client payload."""
    keys = ("id", "title", "url", "published_date", "category", "company", "source", "source_domain", "summary")
    return {k: n[k] for k in keys if k in n and n[k] is not None}


def escape_js_attr(val: Any) -> str:
    """Escapes string for safe embedding inside single-quoted JS string literal in HTML attributes."""
    s = str(val or "")
    return s.replace("\\", "\\\\").replace("'", "\\'").replace('"', "&quot;").replace("<", "&lt;").replace(">", "&gt;")


def generate_timezone_data(sync_iso: str | None = None) -> dict[str, str]:
    """Produces formatted timestamps (UTC and IST) from the inspection timestamp."""
    if not sync_iso:
        return {"utc": "Not yet run", "ist": "Awaiting first scheduled check"}
    try:
        dt = datetime.fromisoformat(sync_iso.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=UTC)
    except Exception:
        tz_fb = format_4_timezones(sync_iso)
        return {"utc": tz_fb.get("utc", str(sync_iso)), "ist": tz_fb.get("ist", "")}
    return {
        "utc": dt.astimezone(UTC).strftime("%b %d, %Y %H:%M UTC"),
        "ist": dt.astimezone(ZoneInfo("Asia/Kolkata")).strftime("%b %d, %Y %H:%M IST"),
    }


def _safe_json_for_script(obj: Any) -> str:
    """Serializes JSON with HTML-safe unicode escapes so no inline tag or script breakout is possible."""
    return json.dumps(obj, separators=(",", ":")).replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")


def generate_web_dashboard(
    data: dict[str, Any] | list[dict[str, Any]] | None = None,
    news_data: dict[str, Any] | list[dict[str, Any]] | None = None,
    last_sync: str | None = None,
    offers: list[dict[str, Any]] | None = None,
    news: list[dict[str, Any]] | None = None,
    last_sync_iso: str | None = None,
    **kwargs: Any,
) -> str:
    """Renders docs/index.html using Jinja2 and self-contained CSS/JS assets."""
    del kwargs
    if data is None and offers is not None:
        data = {"offers": offers}
    if news_data is None and news is not None:
        news_data = {"news": news}

    offers_list = data if isinstance(data, list) else (data.get("offers", []) if isinstance(data, dict) else [])
    news_items = news_data if isinstance(news_data, list) else (news_data.get("news", []) if isinstance(news_data, dict) else [])

    resolved_sync = (
        last_sync
        or last_sync_iso
        or (data.get("last_inspected") if isinstance(data, dict) else None)
        or (data.get("last_sync") if isinstance(data, dict) else None)
        or (data.get("last_updated") if isinstance(data, dict) else None)
    )

    minified_offers = [minify_offer_for_client(o) for o in offers_list]
    minified_news = [minify_news_for_client(n) for n in news_items]

    active_offers = [o for o in minified_offers if is_active_offer(o)]
    active_count = len(active_offers)
    triage_count = sum(1 for o in minified_offers if not is_active_offer(o) and not o.get("is_historical_archive"))
    proof_count = sum(1 for o in minified_offers if o.get("has_proof"))

    wave_count = sum(1 for o in active_offers if o["category_tier"] == "wave")
    discount_count = sum(1 for o in active_offers if o["category_tier"] == "discount")
    badge_count = sum(1 for o in active_offers if o["category_tier"] == "badge")

    freebies = load_freebies()
    freebies_recheck = [f for f in freebies if f["recheck_reason"]]

    news_categories = sorted({str(n.get("category")) for n in minified_news if n.get("category")})
    tz_info = generate_timezone_data(resolved_sync)

    css_content = (_STATIC_DIR / "styles.css").read_text(encoding="utf-8")
    js_content = (_STATIC_DIR / "app.js").read_text(encoding="utf-8")

    env = Environment(
        loader=FileSystemLoader(str(_TEMPLATES_DIR)),
        autoescape=select_autoescape(["html", "xml"]),
    )
    template = env.get_template("index.html.j2")
    return template.render(
        css_content=css_content,
        js_content=js_content,
        offers_json=_safe_json_for_script(minified_offers),
        news_json=_safe_json_for_script(minified_news),
        active_count=active_count,
        total_count=len(minified_offers),
        triage_count=triage_count,
        proof_count=proof_count,
        wave_count=wave_count,
        discount_count=discount_count,
        badge_count=badge_count,
        news_count=len(minified_news),
        news_categories=news_categories,
        freebie_groups=group_open(freebies),
        freebies_open_count=len(freebies) - len(freebies_recheck),
        freebies_recheck=freebies_recheck,
        last_checked_utc=tz_info["utc"],
        last_checked_ist=tz_info["ist"],
    )
