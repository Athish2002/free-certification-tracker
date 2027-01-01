"""
Last check before anything is published. Compares what the README and the site say with the recorded sources, and
fails (exit 1) when they disagree, so a bad build is not committed or deployed.

What a pass means: every open entry has a dated, quoted source; every figure we print about it appears in a quoted
vendor sentence; and the README, the site and the data agree. It does not mean the vendor will honour an offer.

Usage:
  python scripts/check_publish.py                 check the files in this checkout
  python scripts/check_publish.py --skip-dates    same, without the "checked recently" rules (for code changes)
  python scripts/check_publish.py --live URL      check that the deployed site matches this checkout and is recent
"""

from __future__ import annotations

import argparse
import html
import json
import re
import sys
import time
import urllib.request
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from src.authenticity import is_domain_authorized  # noqa: E402
from src.evidence_check import recorded_quotes  # noqa: E402
from src.freebies import load_freebies  # noqa: E402
from src.policy_engine import missing_evidence_fields, review_overdue_since  # noqa: E402

MAX_REVIEW_DAYS = 30
MAX_DAYS_SINCE_FOUND = 3
MIN_QUOTE_CHARS = 20

OFFER_TEXT = ("title", "certification_name", "eligibility", "claim_steps", "checkout_field", "cart_balance_verified", "copay_terms")
FREEBIE_TEXT = ("title", "benefit", "who", "note")
TERMS_OF_OPEN_OFFERS = ("claim_steps", "redemption_guide", "cart_balance_verified", "checkout_field", "eligibility", "copay_terms")

# Words that claim more than a page check can show. Vendor quotes are not searched.
OVERCLAIM = re.compile(r"\b(verified|guarantee[ds]?|authentic|genuine|confirmed|legit(?:imate)?|100% free)\b", re.IGNORECASE)
ISO_DATE = re.compile(r"\b\d{4}-\d{2}-\d{2}\b")
EXAM_CODE = re.compile(r"\b[A-Z]{2,}\d*-\d+\b")
# A number that is not part of a name such as LFS101, with its currency sign, unit and percent sign.
FIGURE = re.compile(r"(?<![\w.])([$€£]?)(\d[\d,]*(?:\.\d+)?)(?:\s?(%)|\s?(k|m|million)\b)?", re.IGNORECASE)
VOUCHER_CODE = re.compile(r"voucher_code|\bcode:?\s+[\"'`]?(?=[A-Z0-9-]*\d)(?=[A-Z0-9-]*[A-Z])[A-Z0-9-]{6,}\b")


def figures(text: str) -> set[tuple[str, float]]:
    """Figures in a text as (kind, value), so that $10k equals $10,000. Zero, ISO dates and exam codes are left out."""
    found = set()
    for currency, number, percent, scale in FIGURE.findall(EXAM_CODE.sub(" ", ISO_DATE.sub(" ", text or "")).replace("US$", "$")):
        value = float(number.replace(",", "")) * {"k": 1e3, "m": 1e6, "million": 1e6}.get(scale.lower(), 1)
        if value:
            found.add((currency or percent, value))
    return found


def _parse(stamp: Any) -> datetime | None:
    try:
        parsed = datetime.fromisoformat(str(stamp).replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)


def check_source(name: str, source: dict[str, Any], texts: list[str], now: datetime, skip_dates: bool = False) -> list[str]:
    """Problems with one open entry: its source, its review dates, and the claims in the text we print about it."""
    if missing := missing_evidence_fields(source):
        return [f"{name}: open without {', '.join(missing)}"]
    problems = []
    if len(source["evidence_quote"].strip()) < MIN_QUOTE_CHARS:
        problems.append(f"{name}: the quoted sentence is too short to state any terms")
    read_on, due = _parse(source["reviewed_on"]), _parse(source.get("review_due_utc"))
    if read_on is None or due is None:
        problems.append(f"{name}: reviewed_on or review_due_utc is not a date")
    else:
        if read_on > now + timedelta(days=1):
            problems.append(f"{name}: reviewed_on is in the future")
        if due - read_on > timedelta(days=MAX_REVIEW_DAYS):
            problems.append(f"{name}: review is due more than {MAX_REVIEW_DAYS} days after the page was read")
    if not skip_dates and review_overdue_since(source, now):
        problems.append(f"{name}: still open after its review date")
    sourced = figures(" ".join(recorded_quotes(source)))
    for text in texts:
        for kind, value in sorted(figures(text) - sourced):
            shown = f"{value:g}%" if kind == "%" else f"{kind}{value:g}"
            problems.append(f"{name}: figure {shown} is in no quoted sentence: {text[:90]!r}")
        if word := OVERCLAIM.search(text):
            problems.append(f"{name}: says {word.group(0)!r}, which no check here shows: {text[:90]!r}")
    return problems


def check_offers(offers: list[dict[str, Any]], now: datetime, skip_dates: bool = False) -> list[str]:
    """Rules for the offers as the site shows them (the JSON embedded in docs/index.html)."""
    problems = []
    for o in offers:
        name = o["id"]
        if o["status"] != "Active":
            if shown := [f for f in TERMS_OF_OPEN_OFFERS if o.get(f)]:
                problems.append(f"{name}: not open, but still shows {', '.join(shown)}")
            continue
        policy = o.get("policy_note") or {}
        guide = o.get("redemption_guide") or {}
        texts = [o.get(f) for f in OFFER_TEXT] + [policy.get("verdict_notes"), guide.get("field_location"), guide.get("verified_cart_balance")]
        texts += guide.get("instructions") or []
        problems += check_source(name, policy, [t for t in texts if t], now, skip_dates)
        for url in (policy.get("evidence_url"), o.get("direct_verified_url") or o.get("url"), guide.get("portal_url")):
            if url and not (url.startswith("https://") and is_domain_authorized(urlsplit(url).hostname or "", o.get("platform", ""))):
                problems.append(f"{name}: links to {url}, which is not an HTTPS page on a known vendor domain")
        if not skip_dates:
            found = _parse((o.get("evidence_check") or {}).get("last_found_at"))
            if found is None or now - found > timedelta(days=MAX_DAYS_SINCE_FOUND):
                problems.append(f"{name}: its quotes were not found on the vendor page in the last {MAX_DAYS_SINCE_FOUND} days")
    return problems


def embedded_offers(page: str) -> list[dict[str, Any]]:
    match = re.search(r'id="certpulse-data"[^>]*>(.*?)</script>', page, re.DOTALL)
    if not match:
        raise ValueError("the page has no embedded offers")
    return json.loads(match.group(1))


def check_outputs(
    data: list[dict[str, Any]], freebies: list[dict[str, Any]], page: str, readme: str, summary: dict[str, Any], root: Path = ROOT
) -> list[str]:
    """The data, the site, the README and the summary must say the same thing."""
    problems = []
    shown = embedded_offers(page)
    want, got = {o["id"]: o["status"] for o in data}, {o["id"]: o["status"] for o in shown}
    for oid in sorted(want.keys() | got.keys()):
        if want.get(oid) != got.get(oid):
            problems.append(f"{oid}: the data says {want.get(oid)}, the site says {got.get(oid)}")
    active = [o for o in shown if o["status"] == "Active"]
    for label, count in (("summary.json", summary.get("active")), *(("site counter", int(n)) for n in re.findall(r"data-active-count>(\d+)<", page))):
        if count != len(active):
            problems.append(f"{label} says {count} active, the site lists {len(active)}")
    guides = set(re.findall(r"^#### (.+)$", readme, re.MULTILINE))
    if guides != {o["title"] for o in active}:
        problems.append(f"README guides differ from the open offers: {sorted(guides ^ {o['title'] for o in active})}")
    plain_page, plain_readme = html.unescape(page), readme.replace("\\|", "|")
    for o in active:
        if o["policy_note"]["evidence_quote"] not in plain_readme:
            problems.append(f"{o['id']}: the README does not show its quoted sentence")
        shot = (o.get("visual_proof") or {}).get("screenshot_path")
        if o.get("has_proof") and not (root / shot).read_bytes().startswith(b"\x89PNG"):
            problems.append(f"{o['id']}: {shot} is not a PNG image")
    for f in freebies:
        if not f["recheck_reason"]:
            for where, text in (("site", plain_page), ("README", plain_readme)):
                if f["evidence_quote"] not in text:
                    problems.append(f"{f['id']}: the {where} does not show its quoted sentence")
    for where, text in (("site", plain_page), ("README", plain_readme)):
        if code := VOUCHER_CODE.search(text):
            problems.append(f"{where}: looks like a published voucher code: {code.group(0)[:12]!r}...")
    return problems


def check_files(root: Path = ROOT, now: datetime | None = None, skip_dates: bool = False) -> list[str]:
    now = now or datetime.now(UTC)
    page = (root / "docs/index.html").read_text(encoding="utf-8")
    data = json.loads((root / "data/offers.json").read_text(encoding="utf-8"))["offers"]
    summary = json.loads((root / "data/summary.json").read_text(encoding="utf-8"))
    freebies = load_freebies(now)
    problems = check_offers(embedded_offers(page), now, skip_dates)
    for f in freebies:
        if not f["recheck_reason"]:
            problems += check_source(f["id"], f, [f[k] for k in FREEBIE_TEXT if f.get(k)], now, skip_dates)
    return problems + check_outputs(data, freebies, page, (root / "README.md").read_text(encoding="utf-8"), summary, root)


def compare_live(live: str, local: str | None, now: datetime, max_age_hours: float) -> list[str]:
    """The deployed page must be recent and, when `local` is given, list the same offers as this checkout."""
    offers = embedded_offers(live)
    problems = []
    if local is not None:
        key = lambda o: (o["id"], o["status"], (o.get("policy_note") or {}).get("evidence_quote"))  # noqa: E731
        if differ := {key(o)[0] for o in offers if key(o) not in {key(x) for x in embedded_offers(local)}} | (
            {o["id"] for o in embedded_offers(local)} - {o["id"] for o in offers}
        ):
            problems.append(f"the live site differs from this checkout for: {', '.join(sorted(differ))}")
    checks = [c for o in offers if (c := _parse((o.get("evidence_check") or {}).get("checked_at")))]
    if not checks or now - max(checks) > timedelta(hours=max_age_hours):
        problems.append(f"the live site's last automated check is older than {max_age_hours:g} hours ({max(checks, default=None)})")
    return problems


def check_live(url: str, match_checkout: bool, max_age_hours: float, tries: int = 6, wait: float = 15) -> list[str]:
    """Retries for a while, because GitHub Pages can serve the old copy just after a deploy."""
    local = (ROOT / "docs/index.html").read_text(encoding="utf-8") if match_checkout else None
    problems: list[str] = []
    for attempt in range(tries):
        if attempt:
            time.sleep(wait)
        try:
            request = urllib.request.Request(f"{url}?t={int(time.time())}", headers={"User-Agent": "certpulse-check"})
            with urllib.request.urlopen(request, timeout=20) as response:
                problems = compare_live(response.read().decode("utf-8"), local, datetime.now(UTC), max_age_hours)
        except (OSError, ValueError) as err:
            problems = [f"could not read {url}: {err}"]
        if not problems:
            break
    return problems


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--skip-dates", action="store_true")
    parser.add_argument("--live", metavar="URL")
    parser.add_argument("--max-age-hours", type=float, default=36)
    parser.add_argument("--age-only", action="store_true", help="with --live: do not compare with this checkout")
    args = parser.parse_args()
    if args.live:
        problems = check_live(args.live, not args.age_only, args.max_age_hours)
    else:
        problems = check_files(skip_dates=args.skip_dates)
    for problem in problems:
        print(f"FAIL {problem}")
    print(f"{len(problems)} problem(s) found." if problems else "OK: what is published matches the recorded sources.")
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
