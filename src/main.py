"""
Main entry point for CertPulse automation.
Coordinates collector leads discovery, autonomous candidate vetting gate,
deep site inspection with self-healing recovery proof engine, and compiles
the README and Web Dashboard.
"""

from __future__ import annotations

import argparse
import copy
import json
import logging
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from src.builder import build_all
from src.collector import vet_candidates
from src.inspector import apply_degrade_and_retire, run_inspection
from src.io_utils import atomic_write_json

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("certpulse.main")

ROOT_DIR = Path(__file__).resolve().parent.parent
DATA_FILE = ROOT_DIR / "data" / "offers.json"
SCHEMA_FILE = ROOT_DIR / "data" / "schema.json"
CANDIDATES_FILE = ROOT_DIR / "data" / "candidates.json"
SCREENSHOTS_DIR = ROOT_DIR / "docs" / "screenshots"


def apply_self_healing(
    offer: dict[str, Any], inspection_res: dict[str, Any], proof_path: str | None = None
) -> dict[str, Any]:
    """
    Hysteresis & Monotonic Status Transition Handler:
    Delegates Degrade & Retire rules to src.inspector.apply_degrade_and_retire so scheduled runs
    cannot drift from direct unit/integration calls.
    """
    updated = dict(offer)
    new_status = str(inspection_res.get("status") or updated.get("status") or "Review Needed")
    insp_vp = inspection_res.get("visual_proof") if isinstance(inspection_res.get("visual_proof"), dict) else {}
    zero_dollar = bool(
        inspection_res.get("zero_dollar_confirmed", insp_vp.get("zero_dollar_confirmed", new_status == "Active"))
    )
    maintenance = bool(inspection_res.get("maintenance_detected", insp_vp.get("maintenance_detected", False)))
    paid_catalog = bool(inspection_res.get("paid_catalog_detected", insp_vp.get("paid_catalog_detected", False)))
    reason = str(inspection_res.get("reason") or "")
    http_status = inspection_res.get("http_status", 200)
    is_unreadable = "unreadable" in reason.lower() or "empty rendered dom" in reason.lower()
    today = datetime.now(UTC).strftime("%Y-%m-%d")

    final_status, final_reason, final_zero_dollar = apply_degrade_and_retire(
        updated,
        new_status=new_status,
        reason=reason,
        http_status=http_status if isinstance(http_status, int) else 200,
        maintenance_detected=maintenance,
        paid_catalog_detected=paid_catalog,
        zero_dollar_confirmed=zero_dollar,
        is_unreadable=is_unreadable,
        screenshots_dir=SCREENSHOTS_DIR,
    )
    if final_status in ("Active", "Registrations Closed", "Broken Link", "Expired", "Review Needed", "Server Error"):
        updated["status"] = final_status
        if final_reason:
            updated["inspection_notes"] = final_reason
        if final_status == "Active" and final_zero_dollar:
            updated["last_zero_dollar_confirmed_date"] = today
    updated["verification_date"] = today
    return updated


def normalize_url(url: str) -> str:
    """Normalizes URL for duplicate detection and idempotent matching."""
    if not url:
        return ""
    try:
        from urllib.parse import urlparse

        p = urlparse(url.strip())
        netloc = p.netloc.lower()
        netloc = netloc.removeprefix("www.")
        path = p.path.rstrip("/")
        norm = f"{p.scheme.lower()}://{netloc}{path}"
        if p.query:
            norm += f"?{p.query}"
        return norm
    except Exception:
        return url.strip().rstrip("/")


def ingest_and_vet_candidates(candidates_file: Path | None = None, offers_file: Path | None = None) -> tuple[int, int]:
    """
    Autonomous Candidate Vetting Loop:
    1. Loads discovered community leads from data/candidates.json.
    2. Runs each lead through the dual visual verification gate (vet_candidates / inspect_offer).
    3. If affirmative zero-dollar terms and screenshot are confirmed, promotes the candidate lead
       to an Offer in data/offers.json with appropriate credential_tier (proctored_exam vs skill_badge_lab).
    4. If lead fails verification (maintenance page, paid catalog, soft-404, or unverified),
       rejects it and logs the audit reason directly in data/candidates.json.

    Returns: (promoted_count, rejected_count)
    """
    c_file = candidates_file or CANDIDATES_FILE
    o_file = offers_file or DATA_FILE

    if not c_file.exists() or c_file.stat().st_size == 0:
        logger.info(f"Empty or missing candidates file at {c_file}. Skipping candidate vetting.")
        return 0, 0

    try:
        with open(c_file, encoding="utf-8") as f:
            cand_data = json.load(f)
    except (json.JSONDecodeError, ValueError) as err:
        logger.error(f"Corrupted candidates file at {c_file}: {err}")
        return 0, 0

    if not isinstance(cand_data, dict):
        logger.warning(f"Invalid format in candidates file {c_file}: expected JSON object.")
        return 0, 0

    leads = cand_data.get("leads", [])
    if not leads or not isinstance(leads, list):
        logger.info("No candidate leads present to vet.")
        return 0, 0

    offers_data = {"offers": []}
    if o_file.exists():
        with open(o_file, encoding="utf-8") as f:
            offers_data = json.load(f)

    existing_urls = set()
    for o in offers_data.get("offers", []):
        for u in [o.get("url"), o.get("verified_vendor_url"), o.get("direct_verified_url")]:
            if u:
                existing_urls.add(u.rstrip("/"))
                existing_urls.add(normalize_url(u))

    logger.info(f"Running autonomous candidate vetting loop on {len(leads)} community leads...")
    promoted_offers, audit_log = vet_candidates(leads, existing_urls)

    promoted_count = len(promoted_offers)
    rejected_count = len(audit_log) - promoted_count

    # Ingest promoted offers into offers database with idempotency check
    if promoted_count > 0:
        logger.info(f"Promoting {promoted_count} verified zero-dollar certification offers to {o_file.name}...")
        existing_offer_ids = {o.get("id") for o in offers_data.get("offers", [])}
        seen_promoted = set()
        actually_promoted = 0
        for new_offer in promoted_offers:
            # A lead that passes the automated page check is not yet a confirmed offer: measured against
            # hand-read pages, the keyword check was right about half the time (scripts/evaluate_checker.py).
            # It enters as Review Needed until a reader records a quoted source in curated_policies.json.
            new_offer["status"] = "Review Needed"
            new_offer["inspection_notes"] = (
                "New lead: the page passed the automated keyword check. "
                "Nobody has yet recorded reading the vendor terms."
            )
            new_offer.pop("last_zero_dollar_confirmed_date", None)
            if isinstance(new_offer.get("visual_proof"), dict):
                new_offer["visual_proof"]["zero_dollar_confirmed"] = False
            cand_u = new_offer.get("verified_vendor_url") or new_offer.get("url", "")
            norm_u = normalize_url(cand_u)
            if new_offer.get("id") in existing_offer_ids or norm_u in seen_promoted:
                logger.info(f"[DUPLICATE] Candidate lead already tracked: '{cand_u}'")
                continue
            offers_data["offers"].append(new_offer)
            existing_offer_ids.add(new_offer.get("id"))
            seen_promoted.add(norm_u)
            actually_promoted += 1

        now_iso = datetime.now(UTC).isoformat()
        if "last_updated" not in offers_data:
            offers_data["last_updated"] = now_iso
        if "$schema" not in offers_data:
            offers_data["$schema"] = "./schema.json"
        offers_data["total_offers"] = len(offers_data.get("offers", []))

        schema_to_validate = SCHEMA_FILE if SCHEMA_FILE.exists() else None
        atomic_write_json(o_file, offers_data, schema_path=schema_to_validate)

    # Persist updated vetting status and audit records to candidates.json
    cand_data["total_candidates"] = len(leads)
    cand_data["last_vetted"] = datetime.now(UTC).isoformat()
    cand_data["vetted_promoted_count"] = promoted_count
    cand_data["vetted_rejected_count"] = rejected_count

    atomic_write_json(c_file, cand_data, schema_path=None)

    logger.info(
        f"Candidate vetting finished: {promoted_count} promoted to Active, "
        f"{rejected_count} rejected with logged audit reasons."
    )
    return promoted_count, rejected_count


def run_self_healing_refresh(use_headless: bool = True) -> tuple[int, int]:
    """
    Executes the scheduled site inspection pass, monitoring for portal recovery
    and executing self-healing visual proof capture.
    """
    logger.info(
        "Running headless Playwright DOM inspection, capacity checks, and self-healing engine across tracked URLs..."
    )
    with open(DATA_FILE, encoding="utf-8") as f:
        initial_data = json.load(f)

    previous_statuses = {o.get("id"): o.get("status") for o in initial_data.get("offers", [])}

    # Run the comprehensive inspection suite
    updated_offers = run_inspection(use_headless=use_headless)

    # Audit for self-healed transitions
    healed_count = 0
    total_active = 0
    for offer in updated_offers:
        oid = offer.get("id")
        old_status = previous_statuses.get(oid, "Active")
        cur_status = offer.get("status")

        if cur_status == "Active":
            total_active += 1
            if old_status in ["Review Needed", "Registrations Closed", "Broken Link", "Expired"]:
                healed_count += 1
                logger.warning(f"Self-healed offer confirmed: {offer.get('title')} ({old_status} -> Active)")

    return healed_count, total_active


def run_pipeline(
    dry_run: bool = False, skip_leads: bool = False, skip_inspection: bool = False, vet_only: bool = False
) -> None:
    """
    Executes the complete CertPulse Autonomous Pipeline:
    1. Reddit feed scraping for voucher signals
    2. Autonomous candidate lead vetting gate
    3. Self-healing site inspection & Playwright screenshot capture
    4. News radar updates
    5. README and Web Dashboard generation
    """
    logger.info("=== Starting CertPulse Autonomous Pipeline ===")
    if dry_run:
        logger.info("[DRY RUN MODE ACTIVE] Actions will be simulated without disk mutation.")

    # 1. Fetch official vendor training/certification announcements (no Reddit/forum scraping)
    if not skip_leads and not dry_run:
        logger.info("Scanning official vendor training and certification blogs for new offers...")
        from src.collector import fetch_vendor_blog_leads_with_status

        leads: list[dict[str, Any]] = []
        any_feed_ok = False
        try:
            leads, any_feed_ok = fetch_vendor_blog_leads_with_status()
        except Exception as blog_err:
            logger.warning(f"Vendor blog leads fetching failed: {blog_err}")

        if not any_feed_ok and CANDIDATES_FILE.exists():
            logger.warning(
                "No official vendor blog feed returned valid XML; preserving existing %s for retry.",
                CANDIDATES_FILE.name,
            )
        else:
            existing_leads: list[dict[str, Any]] = []
            if CANDIDATES_FILE.exists():
                try:
                    prev = json.loads(CANDIDATES_FILE.read_text(encoding="utf-8"))
                    if isinstance(prev, dict) and isinstance(prev.get("leads"), list):
                        existing_leads = [x for x in prev["leads"] if isinstance(x, dict) and x.get("id")]
                except (OSError, ValueError):
                    existing_leads = []
            seen_ids = {x["id"] for x in existing_leads}
            merged_leads = list(existing_leads)
            for lead in leads:
                if lead.get("id") not in seen_ids:
                    merged_leads.append(lead)
                    seen_ids.add(lead.get("id"))
            logger.info(f"Saving {len(merged_leads)} official vendor candidate leads to {CANDIDATES_FILE.name}...")
            CANDIDATES_FILE.parent.mkdir(parents=True, exist_ok=True)
            atomic_write_json(
                CANDIDATES_FILE,
                {"total_candidates": len(merged_leads), "leads": merged_leads, "last_fetched": datetime.now(UTC).isoformat()},
                schema_path=None,
            )

    # 2. Autonomous Candidate Vetting Loop
    promoted_count, _rejected_count = 0, 0
    if not dry_run:
        logger.info("Evaluating candidate leads against dual visual ground-truth gate...")
        promoted_count, _rejected_count = ingest_and_vet_candidates()

    if vet_only:
        logger.info("Vet-only requested. Skipping full site inspection and build.")
        logger.info("=== CertPulse Pipeline Completed Successfully ===")
        return

    # 3. Single-pass site inspection & screenshot capture
    healed_count = 0
    prefetched_pages: dict[str, tuple[str | None, str]] = {}
    quote_counts: dict[str, int] = {}
    watch_changes: list[Any] = []
    if not skip_inspection and not dry_run:
        inspection_res = run_inspection(use_headless=True)
        prefetched_pages = getattr(inspection_res, "rendered_pages", {}) or {}
    elif dry_run:
        logger.info("[DRY RUN] Skipping Playwright DOM inspection.")

    # 3.5 Policy Engine Review & Anti-Misleading Audit Gate (with 30s circuit breaker)
    if not dry_run:
        logger.info("Executing policy engine review and anti-misleading audit...")
        import concurrent.futures

        from src.policy_engine import CURATED_POLICY_OVERRIDES, enrich_with_policy_notes

        if DATA_FILE.exists():
            with open(DATA_FILE, encoding="utf-8") as f:
                o_data = json.load(f)
            initial_offers = o_data.get("offers", [])
            corrections_applied = 0
            # Quote check: reuse prefetched rendered DOM from step 3 where possible
            if not skip_inspection:
                try:
                    from src.evidence_check import run_quote_checks

                    quote_counts = run_quote_checks(
                        initial_offers, CURATED_POLICY_OVERRIDES, prefetched=prefetched_pages
                    )
                    logger.info(f"Quote checks: {quote_counts}")
                    if any(quote_counts.values()):
                        corrections_applied += 1  # persist the updated evidence_check records
                except Exception as quote_err:
                    logger.warning(f"Quote checks failed: {quote_err}")
                try:
                    from src.catalog_check import run_catalog_checks

                    catalog_counts = run_catalog_checks(initial_offers)
                    logger.info(f"Catalog checks: {catalog_counts}")
                except Exception as cat_err:
                    logger.warning(f"Catalog checks failed: {cat_err}")
            offers_payload = copy.deepcopy(initial_offers)
            executor = concurrent.futures.ThreadPoolExecutor(max_workers=1)
            try:
                future = executor.submit(enrich_with_policy_notes, offers_payload, strict_enforcement=True)
                enriched, summary = future.result(timeout=30.0)
                o_data["offers"] = enriched
                corrections_applied += summary.get("corrections_applied", 0)
                logger.info(f"Policy engine review complete: {corrections_applied} corrections applied.")
            except (concurrent.futures.TimeoutError, TimeoutError):
                logger.error("Policy engine review timed out after 30 seconds. Marking policy_timeout on offers.")
                for off in o_data.get("offers", []):
                    off["policy_timeout"] = True
                corrections_applied = 1
            except Exception as policy_err:
                logger.error(
                    f"Policy engine review encountered unexpected error: {policy_err}. Preserving offers.",
                    exc_info=True,
                )
            finally:
                executor.shutdown(wait=False, cancel_futures=True)

            # Substantive change check: only mutate on-disk data if statuses, urls, prices, or policies changed
            def _has_substantive_changes(old_list, new_list):
                if len(old_list) != len(new_list):
                    return True
                keys = (
                    "id",
                    "status",
                    "url",
                    "direct_verified_url",
                    "verified_vendor_url",
                    "price",
                    "inspection_notes",
                )
                old_map = {o["id"]: {k: o.get(k) for k in keys} for o in old_list if "id" in o}
                new_map = {o["id"]: {k: o.get(k) for k in keys} for o in new_list if "id" in o}
                return old_map != new_map

            has_changes = (
                promoted_count > 0
                or healed_count > 0
                or corrections_applied > 0
                or _has_substantive_changes(initial_offers, o_data.get("offers", []))
            )

            if has_changes:
                now_iso = datetime.now(UTC).isoformat()
                o_data["last_policy_reviewed"] = now_iso
                o_data["last_sync"] = now_iso
                o_data["last_updated"] = now_iso
                o_data.pop("last_truth_corroborated", None)
                if "$schema" not in o_data:
                    o_data["$schema"] = "./schema.json"
                o_data["total_offers"] = len(o_data.get("offers", []))
                schema_to_validate = SCHEMA_FILE if SCHEMA_FILE.exists() else None
                atomic_write_json(DATA_FILE, o_data, schema_path=schema_to_validate)
                logger.info("Saved updated offers data to disk (substantive changes detected).")
            else:
                logger.info("No substantive offer changes detected; preserved on-disk data to eliminate git churn.")

    # 3.6 Watchlist: report vendor program pages whose offer wording changed since the last run
    if not dry_run and not skip_inspection:
        try:
            from src.watchlist import run_watchlist

            watch_changes = run_watchlist()
            logger.info(f"Watchlist: {len(watch_changes)} watched page(s) changed.")
        except Exception as watch_err:
            logger.warning(f"Watchlist check failed: {watch_err}")

    # 3.7 Write overwritten run telemetry snapshot (no append-only JSONL churn)
    if not dry_run and DATA_FILE.exists():
        try:
            with open(DATA_FILE, encoding="utf-8") as f:
                snap = json.load(f)
            snap_offers = snap.get("offers", [])
            status_counts: dict[str, int] = {}
            for off in snap_offers:
                st = str(off.get("status", "Unknown"))
                status_counts[st] = status_counts.get(st, 0) + 1
            from src.policy_engine import CURATED_POLICY_OVERRIDES, review_due_soon

            expiring_reviews: list[dict[str, Any]] = []
            for off in snap_offers:
                if str(off.get("status", "")) != "Active":
                    continue
                pol = CURATED_POLICY_OVERRIDES.get(off.get("id", ""))
                days_left = review_due_soon(pol, warn_days=5)
                if days_left is not None and pol:
                    expiring_reviews.append(
                        {
                            "id": off.get("id"),
                            "title": off.get("title"),
                            "review_due_utc": pol.get("review_due_utc"),
                            "days_remaining": days_left,
                            "evidence_url": pol.get("evidence_url") or off.get("url"),
                        }
                    )
            from src.freebies import load_freebies

            for freebie in load_freebies():
                days_left = review_due_soon(freebie, warn_days=5)
                if days_left is not None:
                    expiring_reviews.append(
                        {
                            "id": freebie["id"],
                            "title": freebie["title"],
                            "review_due_utc": freebie["review_due_utc"],
                            "days_remaining": days_left,
                            "evidence_url": freebie["evidence_url"],
                        }
                    )
            telemetry = {
                "run_at_utc": datetime.now(UTC).isoformat(),
                "offers_total": len(snap_offers),
                "status_counts": status_counts,
                "quote_checks": quote_counts,
                "watchlist_changes": len(watch_changes),
                "expiring_reviews": expiring_reviews,
                "skip_inspection": skip_inspection,
                "skip_leads": skip_leads,
            }
            atomic_write_json(ROOT_DIR / "data" / "run_telemetry.json", telemetry, schema_path=None)
        except Exception as tel_err:
            logger.debug("Telemetry write notice: %s", tel_err)

    # 4. Ingest verified engineering and cloud intelligence feeds
    if not dry_run:
        logger.info("Ingesting verified engineering and research dispatches...")
        from src.news_collector import update_news_feed

        update_news_feed()
    else:
        logger.info("[DRY RUN] Skipping news feed update.")

    # 5. Re-compile README.md and Web Dashboard with updated statuses and news
    if not dry_run:
        logger.info("Compiling README.md and GitHub Pages dashboard with inspection results...")
        build_all(skip_if_unchanged=True)
    else:
        logger.info("[DRY RUN] Skipping README and dashboard compile.")

    logger.info("=== CertPulse Pipeline Completed Successfully ===")


def main() -> None:
    """CLI Entrypoint with comprehensive command-line options."""
    parser = argparse.ArgumentParser(
        prog="python -m src.main",
        description="CertPulse Autonomous Certification & Voucher Intelligence Pipeline",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  python -m src.main                    # Run full 12-hour pipeline (refresh, vet, build)
  python -m src.main --dry-run          # Dry-run pipeline without modifying data
  python -m src.main --vet-only         # Only execute autonomous candidate lead vetting
  python -m src.main --skip-leads       # Skip scraping Reddit feeds, run vetting on existing
  python -m src.main --skip-inspection  # Ingest feeds and compile without re-inspecting URLs
        """,
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Simulate execution without mutating JSON datasets, screenshots, or dashboard.",
    )
    parser.add_argument(
        "--skip-leads",
        action="store_true",
        help="Skip fetching new Reddit Atom leads; process existing candidates only.",
    )
    parser.add_argument(
        "--skip-inspection", action="store_true", help="Skip headless Playwright DOM inspection of existing offers."
    )
    parser.add_argument(
        "--vet-only",
        action="store_true",
        help="Only run autonomous candidate lead vetting loop, skipping site inspection.",
    )

    args = parser.parse_args()
    run_pipeline(
        dry_run=args.dry_run, skip_leads=args.skip_leads, skip_inspection=args.skip_inspection, vet_only=args.vet_only
    )


if __name__ == "__main__":
    main()
