"""
Quote check: is the sentence recorded as evidence still on the vendor page?

Each Active policy note in data/curated_policies.json records `evidence_url` and `evidence_quote`,
the sentence a reader copied from the vendor page. This module loads that page in headless
Chromium (including open Shadow DOM roots) and looks for the sentence in the visible text or title.

What a result means:
- found: the page returned readable text (>= MIN_READABLE_CHARS) with HTTP < 400 and the sentence appears on it.
  This confirms the vendor has not removed the sentence; it does not prove open eligibility for any individual.
- not_found: the page loaded with HTTP < 400 and readable text (>= MIN_READABLE_CHARS) and the sentence is absent.
  After MISSES_BEFORE_DEMOTION consecutive misses, the offer stops being shown as Active.
- unreadable: the page failed, returned HTTP >= 400 (including 403/429 challenges), or showed fewer than
  MIN_READABLE_CHARS characters. After MISSES_BEFORE_DEMOTION consecutive unreadable runs, the offer degrades
  to Review Needed, and sustained failures retire cleanly instead of lingering indefinitely.
"""

from __future__ import annotations

import hashlib
import logging
import re
import unicodedata
from datetime import UTC, datetime, timedelta
from typing import Any

from src.constants import DEGRADE_AFTER_CONSECUTIVE_FAILURES, MIN_READABLE_CHARS

logger = logging.getLogger("certpulse.evidence_check")

MISSES_BEFORE_DEMOTION = DEGRADE_AFTER_CONSECUTIVE_FAILURES
# Offers are checked twice a day. If the checks stop, an offer stops being shown as open after this many days.
MAX_DAYS_SINCE_FOUND = 3

FOUND = "found"
NOT_FOUND = "not_found"
UNREADABLE = "unreadable"

STILL_LOADING = re.compile(r"^\s*loading(?:\.{3}|…)\s*$", re.IGNORECASE | re.MULTILINE)

# Extract visible innerText plus text from open Shadow DOM roots (e.g. Web Components on netacad.com).
SHADOW_DOM_TEXT_JS = """() => {
    const root = document.body || document.documentElement;
    const base = root ? (root.innerText || '') : '';
    const extra = [];
    function walkShadow(node) {
        if (!node || !node.querySelectorAll) return;
        for (const el of node.querySelectorAll('*')) {
            if (el.shadowRoot) {
                const t = (el.shadowRoot.innerText || el.shadowRoot.textContent || '').trim();
                if (t) extra.push(t);
                walkShadow(el.shadowRoot);
            }
        }
    }
    walkShadow(document);
    return extra.length ? base + '\\n' + extra.join('\\n') : base;
}"""

# Curly quotes, dashes and non-breaking spaces mapped to their plain forms (by code point).
_PUNCT_MAP = {
    0x2018: "'",
    0x2019: "'",
    0x201C: '"',
    0x201D: '"',
    0x2013: "-",
    0x2014: "-",
    0x2212: "-",
    0x00A0: " ",
}


def normalize_text(text: str) -> str:
    """Lower-cases, unifies quote and dash characters, and collapses whitespace."""
    text = unicodedata.normalize("NFKC", text or "").translate(_PUNCT_MAP)
    return re.sub(r"\s+", " ", text).strip().lower()


def quote_on_page(quote: str, page_text: str, page_title: str = "") -> bool:
    """True when the whole quote appears in the page title or visible text after normalization."""
    needle = normalize_text(quote)
    if not needle:
        return False
    return needle in normalize_text(page_title) or needle in normalize_text(page_text)


def extract_quote_context(
    quote: str,
    page_text: str,
    page_title: str = "",
    scope_heading: str | None = None,
) -> dict[str, Any] | None:
    """
    Locates the paragraph/block containing `quote` and its nearest preceding heading (<= 80 chars).
    Returns {"matched_heading": str | None, "block_sha256": str, "snippet": str}, or None if absent
    (or if `scope_heading` is provided and does not match the matched heading).
    """
    needle = normalize_text(quote)
    if not needle:
        return None
    raw_lines = [line.strip() for line in (page_text or "").splitlines() if line.strip()]
    matched_idx = -1
    for i, line in enumerate(raw_lines):
        if needle in normalize_text(line):
            matched_idx = i
            break
    if matched_idx < 0:
        # Fallback for quotes split across adjacent lines or appearing only in page title
        norm_full = normalize_text(page_text)
        if needle in norm_full or needle in normalize_text(page_title):
            if scope_heading and normalize_text(scope_heading) not in normalize_text(page_title):
                return None
            digest = hashlib.sha256(needle.encode("utf-8")).hexdigest()
            return {
                "matched_heading": page_title.strip()[:80] or None,
                "block_sha256": digest,
                "snippet": quote.strip()[:200],
                "matched_block": quote.strip(),
            }
        return None

    matched_line = raw_lines[matched_idx]
    heading: str | None = None
    for j in range(matched_idx - 1, max(-1, matched_idx - 5), -1):
        cand = raw_lines[j].strip()
        if 3 <= len(cand) <= 80 and not cand.endswith((".", "!", "?", ";")):
            heading = cand
            break

    if scope_heading:
        want = normalize_text(scope_heading)
        if not heading or want not in normalize_text(heading):
            return None

    block_norm = normalize_text(matched_line)
    digest = hashlib.sha256(block_norm.encode("utf-8")).hexdigest()
    return {
        "matched_heading": heading,
        "block_sha256": digest,
        "snippet": matched_line[:240],
        "matched_block": matched_line,
    }


def classify_page(
    quote: str,
    page_text: str | None,
    page_title: str = "",
    http_status: int | None = None,
) -> str:
    """Returns FOUND, NOT_FOUND or UNREADABLE for one loaded page."""
    if page_text is None:
        return UNREADABLE
    if http_status is not None and http_status >= 400:
        return UNREADABLE
    if len(page_text.strip()) < MIN_READABLE_CHARS:
        return UNREADABLE
    if quote_on_page(quote, page_text, page_title):
        return FOUND
    return NOT_FOUND


def recorded_quotes(entry: dict[str, Any]) -> list[str]:
    """Every sentence an entry records: the one that states the terms, plus those behind its figures and limits."""
    return [q for q in (entry.get("evidence_quote"), *(entry.get("supporting_quotes") or []), *(entry.get("limit_quotes") or [])) if q]


def classify_quotes(
    quotes: list[str], page_text: str | None, page_title: str = "", http_status: int | None = None
) -> tuple[str, list[str]]:
    """FOUND only when every quote is on the page. Returns the result and the quotes that are missing."""
    results = {q: classify_page(q, page_text, page_title, http_status) for q in quotes}
    if UNREADABLE in results.values():
        return UNREADABLE, []
    missing = [q for q, r in results.items() if r == NOT_FOUND]
    return (NOT_FOUND if missing else FOUND), missing


def update_record(previous: dict[str, Any] | None, result: str, now: datetime | None = None) -> dict[str, Any]:
    """
    Folds one check result into the stored record for an offer.
    consecutive_misses counts NOT_FOUND results in a row; consecutive_unreadable counts UNREADABLE runs
    (e.g. blocked or empty spinner pages). FOUND resets both counters.
    """
    prev = previous if isinstance(previous, dict) else {}
    stamp = (now or datetime.now(UTC)).isoformat()
    misses = int(prev.get("consecutive_misses") or 0)
    unreadable_cnt = int(prev.get("consecutive_unreadable") or 0)
    record = {
        "result": result,
        "checked_at": stamp,
        "consecutive_misses": misses,
        "consecutive_unreadable": unreadable_cnt,
        "last_found_at": prev.get("last_found_at"),
    }
    if result == FOUND:
        record["consecutive_misses"] = 0
        record["consecutive_unreadable"] = 0
        record["last_found_at"] = stamp
    elif result == NOT_FOUND:
        record["consecutive_misses"] = misses + 1
        record["consecutive_unreadable"] = 0
    elif result == UNREADABLE:
        record["consecutive_unreadable"] = unreadable_cnt + 1
    return record


def quote_missing(record: dict[str, Any] | None) -> bool:
    """True when the quote has been absent for enough consecutive runs to stop showing the offer as Active."""
    return isinstance(record, dict) and int(record.get("consecutive_misses") or 0) >= MISSES_BEFORE_DEMOTION


def quote_unreadable(record: dict[str, Any] | None) -> bool:
    """True when the quoted evidence page stayed unreadable for enough consecutive runs to degrade."""
    return isinstance(record, dict) and int(record.get("consecutive_unreadable") or 0) >= MISSES_BEFORE_DEMOTION


def wording_lapsed_since(
    entry: dict[str, Any] | None, record: dict[str, Any] | None, max_days: int = MAX_DAYS_SINCE_FOUND, now: datetime | None = None
) -> str | None:
    """
    The last day the recorded sentences were seen on the vendor page, when that is more than `max_days` ago, else None.
    Seen means found by the automated check, or read on the day the entry was written.
    """
    stamps = []
    for raw in ((record or {}).get("last_found_at"), (entry or {}).get("reviewed_on")):
        try:
            seen = datetime.fromisoformat(str(raw).replace("Z", "+00:00"))
        except ValueError:
            continue
        stamps.append(seen if seen.tzinfo else seen.replace(tzinfo=UTC))
    if not stamps or (now or datetime.now(UTC)) - max(stamps) <= timedelta(days=max_days):
        return None
    return max(stamps).date().isoformat()


def wording_lapsed_note(last_seen: str) -> str:
    return (
        f"Wording Not Seen Lately: the recorded sentences were last seen on the vendor page on {last_seen}. "
        "Not shown as Active until the automated check finds them again."
    )


def quote_missing_note(evidence_url: str) -> str:
    return (
        "Quoted Source Gone: the sentence recorded as evidence was not found on "
        f"{evidence_url} in {MISSES_BEFORE_DEMOTION} consecutive checks. "
        "Not shown as Active until the vendor page is read again."
    )


def quote_unreadable_note(evidence_url: str) -> str:
    return (
        "Quoted Page Unreadable: the evidence page "
        f"{evidence_url} failed to render readable text in {MISSES_BEFORE_DEMOTION} consecutive checks. "
        "Degraded to Review Needed until the page renders reliably or is replaced."
    )


def fetch_page(page: Any, url: str, timeout_ms: int = 30000, settle_ms: int = 6000) -> tuple[str | None, str]:
    """
    Loads `url` in an isolated Playwright page. Returns (visible text or None if failed/HTTP error, title).
    A load that raises (usually a timeout) is tried once more, so one slow response is not recorded as unreadable.
    """
    try:
        try:
            response = page.goto(url, wait_until="domcontentloaded", timeout=timeout_ms)
        except Exception as first_err:
            logger.info("Retrying %s after: %s", url, str(first_err)[:120])
            response = page.goto(url, wait_until="commit", timeout=timeout_ms)
        status = getattr(response, "status", 200) if response is not None else 200
        if isinstance(status, int) and status >= 400:
            logger.warning("Quote check HTTP %s on %s; treating as unreadable.", status, url)
            return None, ""
        page.wait_for_timeout(settle_ms)
        text = page.evaluate(SHADOW_DOM_TEXT_JS)
        # Some vendor sites (Oracle MyLearn) fill the page in more than 10 seconds after it loads.
        for _ in range(8):
            if len((text or "").strip()) >= MIN_READABLE_CHARS and not STILL_LOADING.search(text):
                break
            page.wait_for_timeout(2000)
            text = page.evaluate(SHADOW_DOM_TEXT_JS)
        return text, page.title()
    except Exception as err:
        logger.warning("Quote check could not load %s: %s", url, err)
        return None, ""


def run_quote_checks(
    offers: list[dict[str, Any]],
    policies: dict[str, dict[str, Any]],
    prefetched: dict[str, tuple[str | None, str]] | None = None,
) -> dict[str, int]:
    """
    Checks every offer whose policy records an evidence_url and evidence_quote, and stores the
    outcome on the offer under `evidence_check`. Mutates `offers` in place.
    Reuses prefetched (text, title) pairs when supplied; uses an isolated Playwright page per remaining URL.
    """
    targets = [
        (offer, policies[offer.get("id")])
        for offer in offers
        if offer.get("id") in policies
        and policies[offer["id"]].get("evidence_url")
        and policies[offer["id"]].get("evidence_quote")
    ]
    counts = {FOUND: 0, NOT_FOUND: 0, UNREADABLE: 0}
    if not targets:
        return counts

    cache: dict[str, tuple[str | None, str]] = {}
    if prefetched:
        for u, payload in prefetched.items():
            if isinstance(payload, tuple) and len(payload) == 2 and payload[0] is not None:
                cache[u.rstrip("/")] = payload

    uncached_targets = [
        (offer, policy)
        for offer, policy in targets
        if policy["evidence_url"].rstrip("/") not in cache
    ]

    if uncached_targets:
        try:
            from playwright.sync_api import sync_playwright

            from src.constants import BROWSER_HEADERS, PLAYWRIGHT_LAUNCH_ARGS

            with sync_playwright() as pw:
                browser = pw.chromium.launch(headless=True, args=PLAYWRIGHT_LAUNCH_ARGS)
                context = browser.new_context(
                    user_agent=BROWSER_HEADERS["User-Agent"], locale="en-US", viewport={"width": 1280, "height": 800}
                )
                for _offer, policy in uncached_targets:
                    url = policy["evidence_url"]
                    key = url.rstrip("/")
                    if key in cache:
                        continue
                    page = context.new_page()
                    try:
                        cache[key] = fetch_page(page, url)
                    finally:
                        try:
                            page.close()
                        except Exception:
                            pass
                browser.close()
        except ImportError:
            logger.warning("Playwright is not installed; uncached quote checks skipped.")
        except Exception as err:
            logger.warning("Quote checks stopped early: %s", err)

    for offer, policy in targets:
        key = policy["evidence_url"].rstrip("/")
        if key not in cache:
            continue
        text, title = cache[key]
        result, missing = classify_quotes(recorded_quotes(policy), text, title)
        ctx = None
        if result == FOUND and text is not None:
            ctx = extract_quote_context(
                policy["evidence_quote"],
                text,
                title,
                scope_heading=policy.get("evidence_heading"),
            )
            if ctx is None and policy.get("evidence_heading"):
                result = NOT_FOUND
        record = update_record(offer.get("evidence_check"), result)
        if missing:
            record["missing_quotes"] = missing
        if ctx is not None:
            record["matched_heading"] = ctx["matched_heading"]
            record["block_sha256"] = ctx["block_sha256"]
        offer["evidence_check"] = record
        counts[result] += 1
        logger.info("Quote check %s: %s", offer.get("id"), result)
    return counts
