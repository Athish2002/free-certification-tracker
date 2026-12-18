"""
Public vendor credential catalog corroboration for CertPulse.

Checks whether tracked certification names or exam codes appear as active or retired
in unauthenticated official public JSON catalogs:
- Microsoft Learn Catalog API (certifications & appliedSkills)
- Credly public organization badge templates (AWS, IBM, Cisco, MongoDB, Linux Foundation)

What this proves:
- listed_active: the credential name appears in the vendor's public catalog and is not marked retired.
- retired_in_catalog: the vendor's public catalog explicitly marks the credential retired.
- unlisted / unsupported_vendor / unreachable: no negative or positive claim; never demotes an offer.

This check corroborates credential existence and retirement status only. It never checks promotional pricing.
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime
from typing import Any

import httpx

from src.constants import BROWSER_HEADERS
from src.evidence_check import normalize_text

logger = logging.getLogger("certpulse.catalog_check")

LISTED_ACTIVE = "listed_active"
RETIRED_IN_CATALOG = "retired_in_catalog"
UNLISTED = "unlisted"
UNSUPPORTED_VENDOR = "unsupported_vendor"
UNREACHABLE = "unreachable"

MS_CERTS_URL = "https://learn.microsoft.com/api/catalog/?type=certifications&locale=en-us"
MS_APPLIED_URL = "https://learn.microsoft.com/api/catalog/?type=appliedSkills&locale=en-us"

CREDLY_ORGS: dict[str, tuple[str, str]] = {
    "amazon web services": ("amazon-web-services", "Credly Organization Catalog (amazon-web-services)"),
    "aws": ("amazon-web-services", "Credly Organization Catalog (amazon-web-services)"),
    "ibm": ("ibm", "Credly Organization Catalog (ibm)"),
    "cisco": ("cisco", "Credly Organization Catalog (cisco)"),
    "mongodb": ("mongodb", "Credly Organization Catalog (mongodb)"),
    "linux foundation": ("the-linux-foundation", "Credly Organization Catalog (the-linux-foundation)"),
    "linux foundation / cncf": ("the-linux-foundation", "Credly Organization Catalog (the-linux-foundation)"),
}


def _match_offer_to_items(offer: dict[str, Any], items: list[tuple[str, bool]]) -> tuple[str, str | None]:
    """Matches offer title/certification_name against normalized (title, retired) catalog pairs."""
    candidates = [
        normalize_text(str(offer.get("certification_name") or "")),
        normalize_text(str(offer.get("title") or "")),
    ]
    candidates = [c for c in candidates if len(c) >= 6]
    if not candidates:
        return UNLISTED, None

    # Prefer exact match first, then strong containment
    for cand in candidates:
        for raw_title, is_retired in items:
            nt = normalize_text(raw_title)
            if nt and nt == cand:
                return (RETIRED_IN_CATALOG if is_retired else LISTED_ACTIVE), raw_title
    for cand in candidates:
        for raw_title, is_retired in items:
            nt = normalize_text(raw_title)
            if len(nt) >= 10 and (nt in cand or cand in nt):
                return (RETIRED_IN_CATALOG if is_retired else LISTED_ACTIVE), raw_title
    return UNLISTED, None


def _load_ms_items(client: httpx.Client, cache: dict[str, list[tuple[str, bool]] | None]) -> tuple[list[tuple[str, bool]] | None, str]:
    items: list[tuple[str, bool]] = []
    any_ok = False
    for url in (MS_CERTS_URL, MS_APPLIED_URL):
        if url not in cache:
            try:
                resp = client.get(url)
                if resp.status_code != 200:
                    cache[url] = None
                else:
                    payload = resp.json()
                    parsed: list[tuple[str, bool]] = []
                    for key in ("certifications", "appliedSkills"):
                        for row in payload.get(key, []) if isinstance(payload, dict) else []:
                            if not isinstance(row, dict) or not row.get("title"):
                                continue
                            subtitle_low = str(row.get("subtitle") or "").lower()
                            if "retired" in row:
                                is_retired = bool(row["retired"])
                            elif "retired" in subtitle_low or "retiring" in subtitle_low:
                                is_retired = True
                            else:
                                # Unknown retirement state: do not assert active corroboration
                                continue
                            parsed.append((str(row["title"]), is_retired))
                    cache[url] = parsed
            except Exception as err:
                logger.warning("Microsoft Learn catalog check failed for %s: %s", url, err)
                cache[url] = None
        if cache[url] is not None:
            any_ok = True
            items.extend(cache[url] or [])
    return (items if any_ok else None), MS_CERTS_URL


def _load_credly_items(
    client: httpx.Client, slug: str, cache: dict[str, list[tuple[str, bool]] | None]
) -> tuple[list[tuple[str, bool]] | None, str]:
    url = f"https://www.credly.com/organizations/{slug}/badges.json"
    if url not in cache:
        try:
            resp = client.get(url)
            if resp.status_code != 200:
                cache[url] = None
            else:
                payload = resp.json()
                parsed: list[tuple[str, bool]] = []
                for row in payload.get("data", []) if isinstance(payload, dict) else []:
                    if isinstance(row, dict) and row.get("name"):
                        state = str(row.get("state") or "active").lower()
                        parsed.append((str(row["name"]), state in ("archived", "retired", "inactive")))
                cache[url] = parsed
        except Exception as err:
            logger.warning("Credly catalog check failed for %s: %s", slug, err)
            cache[url] = None
    return cache[url], url


def run_catalog_checks(
    offers: list[dict[str, Any]], client: httpx.Client | None = None
) -> dict[str, int]:
    """
    Corroborates non-historical offers against supported public vendor JSON catalogs.
    Mutates each offer's `catalog_check` field in place and returns status counts.
    """
    counts = {
        LISTED_ACTIVE: 0,
        RETIRED_IN_CATALOG: 0,
        UNLISTED: 0,
        UNSUPPORTED_VENDOR: 0,
        UNREACHABLE: 0,
    }
    cache: dict[str, list[tuple[str, bool]] | None] = {}
    stamp = datetime.now(UTC).isoformat()

    def _run(http_client: httpx.Client) -> None:
        for offer in offers:
            if offer.get("is_historical_archive"):
                continue
            plat = str(offer.get("platform") or "").strip().lower()
            items: list[tuple[str, bool]] | None = None
            source_name = ""
            catalog_url = ""

            if "microsoft" in plat:
                source_name = "Microsoft Learn Catalog API"
                items, catalog_url = _load_ms_items(http_client, cache)
            elif plat in CREDLY_ORGS:
                slug, source_name = CREDLY_ORGS[plat]
                items, catalog_url = _load_credly_items(http_client, slug, cache)
            else:
                counts[UNSUPPORTED_VENDOR] += 1
                continue

            if items is None:
                status = UNREACHABLE
                matched_title = None
            else:
                status, matched_title = _match_offer_to_items(offer, items)

            offer["catalog_check"] = {
                "status": status,
                "catalog_source": source_name,
                "catalog_url": catalog_url,
                "matched_title": matched_title,
                "checked_at": stamp,
            }
            counts[status] += 1

    if client is not None:
        _run(client)
    else:
        with httpx.Client(headers=BROWSER_HEADERS, timeout=10.0, follow_redirects=True) as owned_client:
            _run(owned_client)

    return counts
