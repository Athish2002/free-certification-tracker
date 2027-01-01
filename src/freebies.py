"""
Freebies: vendor credits, student plans and always-free tiers that are not certifications.

data/freebies.json is maintained by hand, under the same evidence rules as an Active certification offer:
the vendor page, the exact sentence on it, who read it, when, and a review date.
data/freebies_checks.json and data/freebies_scan.json are written by scripts/scan_freebies.py.

An entry is listed as open only while its evidence is complete, inside its review date, and the quote check has
not failed twice in a row. Otherwise it moves to "needs re-check". It is never called expired here, because a
missed review says nothing about whether the vendor ended the offer.
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from pathlib import Path
from queue import Empty, SimpleQueue
from typing import Any

from src.constants import BROWSER_HEADERS, MIN_READABLE_CHARS, PLAYWRIGHT_LAUNCH_ARGS
from src.evidence_check import (
    NOT_FOUND,
    classify_quotes,
    fetch_page,
    normalize_text,
    quote_missing,
    quote_unreadable,
    recorded_quotes,
    update_record,
)
from src.io_utils import atomic_write_json
from src.policy_engine import missing_evidence_fields, review_overdue_since

DATA_DIR = Path(__file__).resolve().parent.parent / "data"
FREEBIES_FILE = DATA_DIR / "freebies.json"
CHECKS_FILE = DATA_DIR / "freebies_checks.json"
WATCH_FILE = DATA_DIR / "freebies_watch.json"
SCAN_FILE = DATA_DIR / "freebies_scan.json"
SCAN_WORKERS = 6
# If the daily scan itself stops running, entries stop being listed as open after this many days.
MAX_DAYS_SINCE_FOUND = 7

OFFER_WORDING = re.compile(r"\bfree\b|\bcredits?\b|no[- ]cost|at no charge|no charge|[$€]\s?\d|\bwaive", re.IGNORECASE)
# Voucher codes are never published here (AGENTS.md, rule 4), so lines that may carry one are not stored.
CODE_WORDING = re.compile(r"\bcodes?\b", re.IGNORECASE)

KINDS: tuple[tuple[str, str, str], ...] = (
    ("startup_credits", "Startup credits", "You apply and the vendor decides. The amounts are maximums unless the row says otherwise."),
    ("student", "Student and educator plans", "You must prove your student or educator status to the vendor."),
    ("new_account_credits", "Credits for new accounts", "One-time credits that run out. Check what happens to your account afterwards."),
    ("free_tier", "Always-free tiers", "Free up to a usage limit, with no end date stated on the vendor page."),
)


def _read(path: Path, key: str, default: Any) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8")).get(key, default)
    except FileNotFoundError:
        return default


def recheck_reason(entry: dict[str, Any], now: datetime | None = None) -> str | None:
    """Why an entry cannot be listed as open right now, or None when it can."""
    missing = missing_evidence_fields(entry)
    if not entry.get("review_due_utc"):
        missing.append("review_due_utc")
    if missing:
        return f"The entry is missing: {', '.join(missing)}."
    if overdue := review_overdue_since(entry, now):
        return f"The vendor page has not been re-read since the review date of {overdue[:10]}."
    if quote_missing(entry.get("evidence_check")):
        return "A quoted sentence is no longer on the vendor page."
    if quote_unreadable(entry.get("evidence_check")):
        return "The vendor page could not be read in the last automated checks."
    last_found = (entry.get("evidence_check") or {}).get("last_found_at")
    if last_found and (now or datetime.now(UTC)) - datetime.fromisoformat(last_found) > timedelta(days=MAX_DAYS_SINCE_FOUND):
        return f"The automated check last found the quoted sentences on {last_found[:10]}."
    return None


def load_freebies(now: datetime | None = None) -> list[dict[str, Any]]:
    """Entries with their latest quote check and `recheck_reason` (None means listed as open)."""
    checks = _read(CHECKS_FILE, "checks", {})
    entries = []
    for raw in _read(FREEBIES_FILE, "freebies", []):
        entry = {**raw, "evidence_check": checks.get(raw["id"])}
        entry["recheck_reason"] = recheck_reason(entry, now)
        entries.append(entry)
    return entries


def group_open(entries: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Open entries grouped by kind, in display order, without empty groups."""
    groups = [
        {
            "label": label,
            "description": description,
            "entries": [e for e in entries if e.get("kind") == kind and not e["recheck_reason"]],
        }
        for kind, label, description in KINDS
    ]
    return [g for g in groups if g["entries"]]


def load_watch_pages() -> list[dict[str, Any]]:
    """Every page the scan reads: the page behind each entry, plus the lead pages in WATCH_FILE."""
    pages: dict[str, dict[str, Any]] = {}
    for e in _read(FREEBIES_FILE, "freebies", []):
        pages.setdefault(e["evidence_url"], {"url": e["evidence_url"], "name": f"{e['provider']}: {e['title']}"})
    for p in _read(WATCH_FILE, "pages", []):
        pages.setdefault(p["url"], {"url": p["url"], "name": p["name"]})
    return list(pages.values())


def offer_lines(text: str) -> list[str]:
    """Lines of a page that mention something free, a credit or an amount, without lines about codes."""
    lines = {normalize_text(raw) for raw in text.splitlines()}
    return sorted(line for line in lines if 12 <= len(line) <= 300 and OFFER_WORDING.search(line) and not CODE_WORDING.search(line))


def fetch_pages(urls: list[str]) -> dict[str, tuple[str | None, str]]:
    """Loads pages in headless Chromium, SCAN_WORKERS at a time. A page that fails maps to (None, "")."""

    queue: SimpleQueue[str] = SimpleQueue()
    for url in urls:
        queue.put(url)
    loaded: dict[str, tuple[str | None, str]] = {}

    def work(_worker: int) -> None:
        from playwright.sync_api import sync_playwright

        with sync_playwright() as pw:
            browser = pw.chromium.launch(headless=True, args=PLAYWRIGHT_LAUNCH_ARGS)
            context = browser.new_context(user_agent=BROWSER_HEADERS["User-Agent"], locale="en-US")
            while True:
                try:
                    url = queue.get_nowait()
                except Empty:
                    break
                tab = context.new_page()
                loaded[url] = fetch_page(tab, url)
                tab.close()
            browser.close()

    with ThreadPoolExecutor(max_workers=SCAN_WORKERS) as pool:
        list(pool.map(work, range(SCAN_WORKERS)))
    return loaded


def run_scan(fetch: Callable[[list[str]], dict[str, tuple[str | None, str]]] = fetch_pages) -> dict[str, Any]:
    """
    Loads every watched page once, then:
    1. looks for each entry's quoted sentence and records the result in CHECKS_FILE;
    2. reports offer wording that was never seen on that page before, and remembers it in SCAN_FILE.
    The first readable load of a page is its baseline and reports nothing. New wording is a reason to read the
    page. The scan never adds an entry or edits freebies.json.
    """
    pages = load_watch_pages()
    loaded = fetch([p["url"] for p in pages])
    now = datetime.now(UTC)

    entries = load_freebies()
    checks = {}
    for e in entries:
        text, title = loaded[e["evidence_url"]]
        result, missing = classify_quotes(recorded_quotes(e), text, title)
        e["evidence_check"] = checks[e["id"]] = update_record(e["evidence_check"], result, now)
        if missing:
            checks[e["id"]]["missing_quotes"] = missing
    atomic_write_json(CHECKS_FILE, {"checks": checks}, schema_path=None)

    seen = _read(SCAN_FILE, "seen", {})
    changes, unreadable = [], []
    for page in pages:
        text = loaded[page["url"]][0]
        if text is None or len(text.strip()) < MIN_READABLE_CHARS:
            unreadable.append(page)
            continue
        lines = offer_lines(text)
        known = seen.get(page["url"])
        if known is not None and (new := [line for line in lines if line not in set(known)]):
            changes.append({**page, "new_wording": new})
        seen[page["url"]] = sorted({*(known or []), *lines})
    result = {
        "last_run": now.isoformat(),
        "pages_read": len(pages) - len(unreadable),
        "unreadable": unreadable,
        "changes": changes,
        "quotes_not_found": [
            {"id": e["id"], "url": e["evidence_url"], "times_in_a_row": e["evidence_check"]["consecutive_misses"],
             "missing": e["evidence_check"]["missing_quotes"]}
            for e in entries
            if e["evidence_check"]["result"] == NOT_FOUND
        ],
    }
    urls = {p["url"] for p in pages}
    atomic_write_json(SCAN_FILE, {**result, "seen": {u: s for u, s in seen.items() if u in urls}}, schema_path=None)
    return result
