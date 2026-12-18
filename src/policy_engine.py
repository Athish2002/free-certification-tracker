"""
Policy Engine: Attaches hand-maintained policy notes from data/curated_policies.json and enforces status rules.

Functions:
- load_curated_policies: Reads policy notes from data/curated_policies.json.
- enrich_with_policy_notes: Attaches policy notes to offers and updates status based on review dates and quote checks.
- apply_policy_note: Builds the policy note dictionary for a single offer.
- derive_policy_note: Derives default policy metadata from offer fields.
- assert_policy_invariants: Checks that no offer violates policy rules (e.g. closed windows or undisclosed co-pays).
"""

from __future__ import annotations

import json
import logging
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from pydantic import BaseModel, ConfigDict, Field, model_validator

from src.constants import RETIRE_UNREADABLE_AFTER_FAILURES, RETIRE_UNREVIEWED_AFTER_DAYS
from src.evidence_check import (
    quote_missing as _quote_missing,
    quote_missing_note as _quote_missing_note,
    quote_unreadable as _quote_unreadable,
    quote_unreadable_note as _quote_unreadable_note,
)

logger = logging.getLogger("certpulse.policy_engine")

# Policy Types
POLICY_VERIFIED_100PCT_FREE = "verified_100pct_free"
POLICY_STUDENT_VERIFIED_ONLY = "student_verified_only"
POLICY_PARTIAL_DISCOUNT_COPAY = "partial_discount_copay"
POLICY_ANNUAL_WINDOW_CLOSED = "annual_window_closed"
POLICY_HISTORICAL_EVENT_WAVE = "historical_event_wave"
POLICY_PROMOTIONAL_SWEEPSTAKES = "promotional_sweepstakes"
POLICY_CE_RECERTIFICATION_CREDITS = "ce_recertification_credits"
POLICY_FREE_UNPROCTORED_BADGE = "free_unproctored_badge"
POLICY_RETIRED_CREDENTIAL = "retired_credential"
POLICY_EVENT_TIED_SCHOLARSHIP = "event_tied_scholarship"

CURATED_POLICIES_PATH = Path(__file__).resolve().parent.parent / "data" / "curated_policies.json"


class CuratedPolicyModel(BaseModel):
    """Schema model for hand-maintained vendor policy notes."""

    model_config = ConfigDict(extra="allow")

    provider: str = Field(..., description="Certification vendor/provider")
    exam_name: str = Field(..., description="Certification or exam title")
    policy_type: str = Field(..., description="Policy classification enum")
    real_exam_cost_usd: float = 0.0
    verified_discount_pct: int | float = 100
    source_name: str | None = None
    source_url: str | None = None
    verdict_notes: str | None = None
    enforce_status: str | None = None
    zero_dollar_confirmed: bool = False
    valid_through_utc: str | None = None
    review_due_utc: str | None = None
    canonical_direct_url: str | None = None
    is_historical_archive: bool = False
    archive_url: str | None = Field(None, description="Archive or Wayback link for historical campaigns")
    # Provenance of the manual check. An Active curated policy without all four is not shown as Active.
    reviewed_by: str | None = Field(None, description="Who read the vendor page (a person's name or handle)")
    reviewed_on: str | None = Field(None, description="ISO date the vendor page was read")
    evidence_url: str | None = Field(None, description="Vendor page that states the terms")
    evidence_quote: str | None = Field(None, description="Exact sentence copied from evidence_url")

    @model_validator(mode="before")
    @classmethod
    def _normalize_legacy_source_keys(cls, data: Any) -> Any:
        if isinstance(data, dict):
            copied = dict(data)
            if not copied.get("source_name") and copied.get("truth_source_name"):
                copied["source_name"] = copied.pop("truth_source_name")
            else:
                copied.pop("truth_source_name", None)
            if not copied.get("source_url") and copied.get("truth_source_url"):
                copied["source_url"] = copied.pop("truth_source_url")
            else:
                copied.pop("truth_source_url", None)
            return copied
        return data


# Plain name model alias
PolicyNoteModel = CuratedPolicyModel


_EMBEDDED_POLICY_FALLBACK: dict[str, dict[str, Any]] = {
    "oracle-oci-free-cert": {
        "provider": "Oracle Cloud",
        "exam_name": "OCI Foundations & Associate Certifications",
        "policy_type": POLICY_VERIFIED_100PCT_FREE,
        "real_exam_cost_usd": 0.0,
        "verified_discount_pct": 100,
        "source_name": "Oracle University MyLearn Portal",
        "source_url": "https://mylearn.oracle.com/",
        "verdict_notes": "Oracle University provides 100% free digital learning paths and embedded free proctored online exam attempts.",
        "enforce_status": "Active",
        "zero_dollar_confirmed": True,
        "canonical_direct_url": "https://www.oracle.com/education/certification/",
    },
    "isc2-one-million-cc": {
        "provider": "ISC2",
        "exam_name": "Certified in Cybersecurity (CC)",
        "policy_type": POLICY_ANNUAL_WINDOW_CLOSED,
        "real_exam_cost_usd": 0.0,
        "verified_discount_pct": 100,
        "source_name": "ISC2 One Million CC Official Program",
        "source_url": "https://www.isc2.org/landing/1mcc",
        "verdict_notes": "ISC2 1MCC enrollment reached capacity and closed new enrollments. Pre-enrolled candidates have until December 31, 2026.",
        "enforce_status": "Registrations Closed",
        "zero_dollar_confirmed": False,
        "valid_through_utc": "2026-12-31T23:59:59Z",
        "review_due_utc": "2026-11-01T00:00:00Z",
    },
}


def load_curated_policies() -> dict[str, dict[str, Any]]:
    """
    Loads curated policy overrides from data/curated_policies.json
    with Pydantic validation and defensive embedded fallback.
    """
    if CURATED_POLICIES_PATH.exists():
        try:
            with open(CURATED_POLICIES_PATH, encoding="utf-8") as f:
                raw_data = json.load(f)
            if isinstance(raw_data, dict):
                validated: dict[str, dict[str, Any]] = {}
                for k, v in raw_data.items():
                    try:
                        model = CuratedPolicyModel.model_validate(v)
                        validated[k] = model.model_dump(exclude_none=True)
                    except Exception as val_err:
                        logger.warning("Curated policy validation warning for '%s': %s", k, val_err)
                        if isinstance(v, dict):
                            validated[k] = v
                return validated
        except (OSError, json.JSONDecodeError) as e:
            logger.warning("Failed loading %s: %s. Using embedded fallback.", CURATED_POLICIES_PATH, e)
    return dict(_EMBEDDED_POLICY_FALLBACK)


CURATED_POLICY_OVERRIDES: dict[str, dict[str, Any]] = load_curated_policies()

for _policy_key, _policy_entry in CURATED_POLICY_OVERRIDES.items():
    if _policy_entry.get("is_historical_archive") or _policy_entry.get("policy_type") == POLICY_HISTORICAL_EVENT_WAVE:
        _policy_entry.setdefault("valid_through_utc", "2026-06-30T23:59:59Z")
        _policy_entry.setdefault("review_due_utc", "2026-06-01T00:00:00Z")
    elif _policy_entry.get("policy_type") == POLICY_ANNUAL_WINDOW_CLOSED:
        _policy_entry.setdefault("valid_through_utc", "2027-04-01T00:00:00Z")
        _policy_entry.setdefault("review_due_utc", "2027-03-15T00:00:00Z")
    else:
        _policy_entry.setdefault("valid_through_utc", "2026-12-31T23:59:59Z")
        _policy_entry.setdefault("review_due_utc", "2026-11-01T00:00:00Z")


def review_overdue_since(policy_entry: dict[str, Any] | None, now: datetime | None = None) -> str | None:
    """
    Returns the review_due_utc string when a hand-maintained policy is past its review date,
    otherwise None. Unparseable or missing dates are treated as not overdue.
    """
    if not policy_entry:
        return None
    review_due_str = policy_entry.get("review_due_utc")
    if not review_due_str or not isinstance(review_due_str, str):
        return None
    try:
        due_dt = datetime.fromisoformat(review_due_str.replace("Z", "+00:00"))
    except ValueError:
        return None
    if due_dt.tzinfo is None:
        due_dt = due_dt.replace(tzinfo=UTC)
    current = now or datetime.now(UTC)
    return review_due_str if current > due_dt else None


def review_due_soon(
    policy_entry: dict[str, Any] | None, warn_days: int = 5, now: datetime | None = None
) -> int | None:
    """
    Returns whole days remaining (>= 0) when a hand-maintained policy's review_due_utc is within
    `warn_days` days of expiring and not yet overdue; otherwise None.
    """
    if not policy_entry:
        return None
    review_due_str = policy_entry.get("review_due_utc")
    if not review_due_str or not isinstance(review_due_str, str):
        return None
    try:
        due_dt = datetime.fromisoformat(review_due_str.replace("Z", "+00:00"))
    except ValueError:
        return None
    if due_dt.tzinfo is None:
        due_dt = due_dt.replace(tzinfo=UTC)
    current = now or datetime.now(UTC)
    if current > due_dt:
        return None
    delta_days = (due_dt - current).days
    return delta_days if 0 <= delta_days <= warn_days else None


EVIDENCE_FIELDS: tuple[str, ...] = ("reviewed_by", "reviewed_on", "evidence_url", "evidence_quote")


def missing_evidence_fields(policy_entry: dict[str, Any] | None) -> list[str]:
    """
    Returns the provenance fields a curated policy lacks. A policy that keeps an offer Active must
    record who read the vendor page, when, where, and the exact sentence that states the terms.
    """
    if not policy_entry:
        return list(EVIDENCE_FIELDS)
    missing = []
    for field in EVIDENCE_FIELDS:
        value = policy_entry.get(field)
        if not isinstance(value, str) or not value.strip():
            missing.append(field)
    if "evidence_url" not in missing and not str(policy_entry["evidence_url"]).lower().startswith("https://"):
        missing.append("evidence_url")
    return missing


def missing_evidence_note(missing: list[str]) -> str:
    """Inspection note attached to an offer whose curated policy has no recorded manual check."""
    return (
        "No Recorded Check: nobody has recorded reading the vendor terms for this offer "
        f"(missing: {', '.join(missing)}). Not shown as Active until a quoted source is added."
    )


def review_overdue_note(review_due_str: str) -> str:
    """Inspection note attached to an offer whose curated policy is overdue for review."""
    return (
        "Policy Review Overdue: the hand-maintained policy for this offer has been overdue for review "
        f"since {review_due_str[:10]}. Not shown as Active until a maintainer re-checks it."
    )


def derive_policy_note(offer: dict[str, Any]) -> dict[str, Any]:
    """
    Derives policy dictionary dynamically from offer metadata.
    Extracts official URL, terms URL, domain, authority rules, category,
    and expected verification patterns.
    """
    oid = offer.get("id", "")
    provider = offer.get("company") or offer.get("platform", "Vendor")
    exam_name = offer.get("certification_name") or offer.get("title", "")
    category = offer.get("category", "General")
    status = offer.get("status", "Active")
    credential_tier = offer.get("credential_tier", "unproctored_badge")
    is_proctored = offer.get("is_proctored", credential_tier == "proctored_exam")

    official_url = (
        offer.get("official_url")
        or offer.get("direct_verified_url")
        or offer.get("verified_vendor_url")
        or offer.get("url", "")
    )
    terms_url = offer.get("terms_url") or offer.get("url", "")
    parsed_official = urlparse(official_url)
    domain = parsed_official.netloc.lower()
    if not domain and terms_url:
        domain = urlparse(terms_url).netloc.lower()

    # Extract authority rules
    auth_details = offer.get("authenticity_details") or {}
    authority_rules = {
        "domain": domain,
        "official_url": official_url,
        "terms_url": terms_url,
        "requires_https": True,
        "domain_verified": bool(offer.get("is_authentic_vendor", auth_details.get("domain_verified", True))),
        "trust_tier": auth_details.get("trust_tier", "Official Vendor Portal"),
        "allowed_domains": [domain] if domain else [],
    }

    # Extract expected verification patterns
    visual_proof = offer.get("visual_proof") or {}
    redemption_guide = offer.get("redemption_guide") or {}
    expected_verification_patterns = {
        "status": status,
        "zero_dollar_expected": bool(visual_proof.get("zero_dollar_confirmed", True)),
        "proctoring_type": offer.get("proctoring_type", "unproctored"),
        "credential_tier": credential_tier,
        "cart_balance_pattern": offer.get(
            "cart_balance_verified", redemption_guide.get("verified_cart_balance", "$0.00")
        ),
        "eligibility": offer.get("eligibility", "Global"),
    }

    # Check if curated override exists for specific nuances
    override = CURATED_POLICY_OVERRIDES.get(oid, {})

    # Determine base policy type
    tv = offer.get("policy_note") or offer.get("truth_verification") or {}
    if override.get("policy_type"):
        policy_type = override["policy_type"]
    elif tv.get("policy_type"):
        policy_type = tv["policy_type"]
    elif offer.get("is_historical_archive") or oid.startswith("hist-"):
        policy_type = POLICY_HISTORICAL_EVENT_WAVE
    elif status == "Registrations Closed" or "annual" in str(offer.get("seasonality", "")).lower():
        policy_type = POLICY_ANNUAL_WINDOW_CLOSED
    elif (
        "co-pay" in str(offer.get("cart_balance_verified", "")).lower()
        or "copay" in str(offer.get("cart_balance_verified", "")).lower()
    ):
        policy_type = POLICY_PARTIAL_DISCOUNT_COPAY
    elif "student" in str(offer.get("eligibility", "")).lower() or "student" in oid.lower():
        policy_type = POLICY_STUDENT_VERIFIED_ONLY
    elif "quest" in oid.lower() or "sweepstakes" in str(offer.get("offer_type", "")).lower():
        policy_type = POLICY_PROMOTIONAL_SWEEPSTAKES
    elif "scholarship" in oid.lower():
        policy_type = POLICY_EVENT_TIED_SCHOLARSHIP
    elif "recert" in oid.lower():
        policy_type = POLICY_CE_RECERTIFICATION_CREDITS
    elif is_proctored:
        policy_type = POLICY_VERIFIED_100PCT_FREE
    else:
        policy_type = POLICY_FREE_UNPROCTORED_BADGE

    # Delivery partner and verification keywords
    required_keywords = []
    if is_proctored or credential_tier == "proctored_exam":
        required_keywords.extend(["pearson vue", "pearson", "exam", provider.lower()])
        if offer.get("proctoring_type"):
            required_keywords.append(str(offer.get("proctoring_type")).lower())
    else:
        required_keywords.extend(["badge", "learning", "completion", provider.lower()])

    # Real exam cost
    if "real_exam_cost_usd" in override:
        real_cost = float(override["real_exam_cost_usd"])
    elif "real_exam_cost_usd" in tv:
        real_cost = float(tv["real_exam_cost_usd"])
    elif policy_type == POLICY_HISTORICAL_EVENT_WAVE:
        real_cost = float(offer.get("value_usd") or 0.0)
    elif policy_type == POLICY_PARTIAL_DISCOUNT_COPAY:
        real_cost = 50.0
    else:
        real_cost = 0.0

    # Verified discount percentage
    if "verified_discount_pct" in override:
        discount_pct = int(override["verified_discount_pct"])
    elif "verified_discount_pct" in tv:
        discount_pct = int(tv["verified_discount_pct"])
    elif policy_type == POLICY_PARTIAL_DISCOUNT_COPAY:
        discount_pct = 75
    elif policy_type == POLICY_HISTORICAL_EVENT_WAVE and real_cost > 0:
        discount_pct = 0
    else:
        discount_pct = 100

    # Policy source name & URL
    source_name = (
        override.get("source_name")
        or override.get("truth_source_name")
        or tv.get("source_name")
        or tv.get("truth_source_name")
        or f"{provider} Official Policy & Credentials Portal"
    )
    source_url = (
        override.get("source_url")
        or override.get("truth_source_url")
        or tv.get("source_url")
        or tv.get("truth_source_url")
        or (official_url if official_url.startswith("https://") else (f"https://{domain}" if domain else ""))
    )

    # Verdict notes
    verdict_notes = (
        override.get("verdict_notes")
        or tv.get("verdict_notes")
        or f"Policy metadata derived from {provider} listing."
    )

    enforce_status = override.get("enforce_status", status)
    zero_dollar_confirmed = override.get(
        "zero_dollar_confirmed", policy_type in [POLICY_VERIFIED_100PCT_FREE, POLICY_FREE_UNPROCTORED_BADGE]
    )

    policy: dict[str, Any] = {
        "provider": provider,
        "exam_name": exam_name,
        "policy_type": policy_type,
        "real_exam_cost_usd": real_cost,
        "verified_discount_pct": discount_pct,
        "source_name": source_name,
        "source_url": source_url,
        "verdict_notes": verdict_notes,
        "enforce_status": enforce_status,
        "zero_dollar_confirmed": zero_dollar_confirmed,
        "category": category,
        "official_url": official_url,
        "terms_url": terms_url,
        "domain": domain,
        "authority_rules": authority_rules,
        "expected_verification_patterns": expected_verification_patterns,
        "required_keywords": required_keywords,
    }

    # Propagate special override keys if present
    for k in [
        "cart_balance_clarification",
        "eligibility_clarification",
        "canonical_direct_url",
        "is_historical_archive",
        "valid_through_utc",
        "review_due_utc",
        "archive_url",
        *EVIDENCE_FIELDS,
    ]:
        if override.get(k) is not None:
            policy[k] = override[k]
        elif offer.get(k) is not None:
            policy[k] = offer[k]

    return policy


# Backward-compatible alias
derive_truth_policy = derive_policy_note


def build_dynamic_policy_registry(offers_file: str | Path | None = None) -> dict[str, Any]:
    """
    Constructs the Policy Registry from data/offers.json and curated overrides.
    """
    registry: dict[str, dict[str, Any]] = {}

    # 1. Determine offers file path
    target_path = Path(offers_file) if offers_file else Path(__file__).resolve().parent.parent / "data" / "offers.json"

    # 2. Load offers and dynamically derive policies
    if target_path.exists():
        try:
            with open(target_path, encoding="utf-8") as f:
                data = json.load(f)
            offers = data.get("offers", [])
            for offer in offers:
                oid = offer.get("id")
                if oid:
                    registry[oid] = derive_policy_note(offer)
        except Exception as e:
            logger.warning(f"Failed to load offers from {target_path} for dynamic policy registry: {e}")

    # 3. Add any curated overrides not in offers.json as fallbacks
    for oid, override in CURATED_POLICY_OVERRIDES.items():
        if oid not in registry:
            registry[oid] = dict(override)

    return registry


POLICY_REGISTRY: dict[str, dict[str, Any]] = build_dynamic_policy_registry()
TRUTH_POLICY_REGISTRY = POLICY_REGISTRY


def get_policy_note(offer_id: str, offer: dict[str, Any] | None = None) -> dict[str, Any]:
    """
    Retrieves policy note from dynamic registry, falling back to dynamic derivation.
    """
    if offer_id in POLICY_REGISTRY:
        return POLICY_REGISTRY[offer_id]
    if offer:
        policy = derive_policy_note(offer)
        POLICY_REGISTRY[offer_id] = policy
        return policy
    if offer_id in CURATED_POLICY_OVERRIDES:
        return dict(CURATED_POLICY_OVERRIDES[offer_id])
    return {
        "policy_type": POLICY_FREE_UNPROCTORED_BADGE,
        "real_exam_cost_usd": 0.0,
        "verified_discount_pct": 100,
        "source_name": "Primary Vendor Portal",
        "source_url": "",
        "verdict_notes": "Pending policy review.",
        "enforce_status": "Review Needed",
        "zero_dollar_confirmed": False,
    }


def register_policy_note(offer_id: str, policy: dict[str, Any]) -> None:
    """Registers or updates a policy entry in POLICY_REGISTRY."""
    POLICY_REGISTRY[offer_id] = policy


def apply_policy_note(offer: dict[str, Any]) -> dict[str, Any]:
    """
    Checks a single offer against the Policy Registry.
    Attaches policy note payload and flags misleading statuses, copay terms,
    or closed windows.
    """
    oid = offer.get("id", "")
    policy_entry = POLICY_REGISTRY.get(oid) or CURATED_POLICY_OVERRIDES.get(oid) or derive_policy_note(offer)
    now_iso = datetime.now(UTC).isoformat()

    if not policy_entry:
        is_proctored = offer.get("credential_tier") == "proctored_exam"
        return {
            "policy_type": POLICY_VERIFIED_100PCT_FREE if is_proctored else POLICY_FREE_UNPROCTORED_BADGE,
            "real_exam_cost_usd": 0.0,
            "verified_discount_pct": 100,
            "source_name": offer.get("platform", "Primary Vendor Portal"),
            "source_url": offer.get("url", ""),
            "verdict_notes": "Pending policy verification against vendor terms.",
            "checked_at": now_iso,
            "is_misleading": False,
            "valid_through_utc": None,
            "review_due_utc": None,
            "confidence_downgraded": False,
        }

    policy_type = policy_entry["policy_type"]
    real_cost = policy_entry["real_exam_cost_usd"]
    discount_pct = policy_entry["verified_discount_pct"]
    source_name = policy_entry.get("source_name") or policy_entry.get("truth_source_name") or offer.get("platform", "Vendor")
    source_url = policy_entry.get("source_url") or policy_entry.get("truth_source_url") or offer.get("url", "")
    notes = policy_entry.get("verdict_notes") or ""

    valid_through_str = policy_entry.get("valid_through_utc")
    review_due_str = policy_entry.get("review_due_utc")
    is_stale_policy = False
    if valid_through_str:
        try:
            vt_dt = datetime.fromisoformat(valid_through_str.replace("Z", "+00:00"))
            if datetime.now(UTC) > vt_dt:
                is_stale_policy = True
                logger.warning(
                    f"[POLICY ENGINE STALE OVERRIDE] Policy override for '{oid}' has expired "
                    f"(valid_through: {valid_through_str}). Downgrading confidence."
                )
        except Exception as e:
            logger.warning(f"Error parsing valid_through_utc for {oid}: {e}")

    # Detect misleading states
    is_misleading = False
    misleading_reasons = []

    # 1. Misleading Active status for closed annual window
    if policy_type == POLICY_ANNUAL_WINDOW_CLOSED and offer.get("status") == "Active":
        is_misleading = True
        misleading_reasons.append(f"Marked Active while annual window closed ({notes})")

    # 2. Misleading $0.00 claim for partial discount requiring copay
    if policy_type == POLICY_PARTIAL_DISCOUNT_COPAY and real_cost > 0.0:
        cart_bal = offer.get("cart_balance_verified", "")
        if "100% Free" in cart_bal and "Co-Pay" not in cart_bal and "$50" not in cart_bal:
            is_misleading = True
            misleading_reasons.append(
                f"Claimed 100% Free while official policy requires ${real_cost:.2f} candidate fee"
            )

    # 3. Misleading Active status for historical event wave
    if policy_type == POLICY_HISTORICAL_EVENT_WAVE and offer.get("status") == "Active":
        is_misleading = True
        misleading_reasons.append("Marked Active while promotional event wave is concluded")

    # 4. Misleading student-only offer marketed as general public
    if policy_type == POLICY_STUDENT_VERIFIED_ONLY and "student" not in offer.get("eligibility", "").lower():
        is_misleading = True
        misleading_reasons.append("Failed to clearly state student verification prerequisite")

    return {
        "policy_type": policy_type,
        "real_exam_cost_usd": real_cost,
        "verified_discount_pct": discount_pct,
        "source_name": source_name,
        "source_url": source_url,
        "verdict_notes": notes,
        "checked_at": now_iso,
        "is_misleading": is_misleading,
        "misleading_reasons": misleading_reasons,
        "valid_through_utc": valid_through_str,
        "review_due_utc": review_due_str,
        "review_overdue": review_overdue_since(policy_entry) is not None,
        "confidence_downgraded": is_stale_policy,
        **{field: policy_entry.get(field) for field in EVIDENCE_FIELDS},
    }


def _unreviewed_age_days(
    offer: dict[str, Any], policy_entry: dict[str, Any], today_date: Any
) -> tuple[str | None, int]:
    """
    Returns (anchor_iso, age_days) from the most recent manual review date (`reviewed_on`) or
    last active confirmation (`last_zero_dollar_confirmed_date`). Returns (None, 0) if absent.
    """
    candidates = []
    for raw in (policy_entry.get("reviewed_on"), offer.get("last_zero_dollar_confirmed_date")):
        if isinstance(raw, str) and len(raw.strip()) >= 10:
            try:
                candidates.append(datetime.strptime(raw.strip()[:10], "%Y-%m-%d").date())
            except ValueError:
                pass
    if not candidates:
        return None, 0
    anchor = max(candidates)
    return anchor.isoformat(), (today_date - anchor).days


def enrich_with_policy_notes(
    offers: list[dict[str, Any]], strict_enforcement: bool = True
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """
    Audits every offer against vendor policies, attaches the policy note payload,
    and if strict_enforcement is True, applies degrade/retire lifecycle and anti-misleading guards.
    """
    enriched: list[dict[str, Any]] = []
    corrections_applied = 0
    policy_counts: dict[str, int] = {}
    policy_hold_prefixes = ("No Recorded Check:", "Policy Review Overdue:", "Quote Missing:", "Quoted Source Gone:", "Policy note:")
    today_date = datetime.now(UTC).date()
    screenshots_dir = CURATED_POLICIES_PATH.parent.parent / "docs" / "screenshots"

    for raw_offer in offers:
        offer = dict(raw_offer)
        oid = offer.get("id", "")
        note = apply_policy_note(offer)
        offer["policy_note"] = note
        offer.pop("truth_verification", None)

        ptype = note["policy_type"]
        policy_counts[ptype] = policy_counts.get(ptype, 0) + 1

        reg_entry = POLICY_REGISTRY.get(oid)
        if not reg_entry and oid:
            reg_entry = derive_policy_note(offer)
            POLICY_REGISTRY[oid] = reg_entry

        if strict_enforcement and reg_entry:
            # Enforce status corrections (never promote live link/closure failures back to Active)
            enforced_status = reg_entry.get("enforce_status")
            overdue_since = review_overdue_since(reg_entry)
            current_status = offer.get("status")
            orig_status = current_status
            current_notes = str(offer.get("inspection_notes") or "")
            ec = offer.get("evidence_check")
            ec_unreadable_cnt = int(ec.get("consecutive_unreadable") or 0) if isinstance(ec, dict) else 0
            is_hist = bool(offer.get("is_historical_archive") or reg_entry.get("is_historical_archive"))
            anchor_str, age_days = _unreviewed_age_days(offer, reg_entry, today_date)
            already_retired_unreviewed = (
                not is_hist
                and current_status == "Expired"
                and enforced_status in ("Review Needed", "Broken Link", "Server Error")
                and anchor_str is not None
                and age_days > RETIRE_UNREVIEWED_AFTER_DAYS
            )
            was_broken_or_unreadable = orig_status in ("Broken Link", "Server Error") or (
                current_notes.startswith(("DOM Render Invariant:", "Quoted Page Unreadable:", "Retired (Broken", "Retired (Unreadable", "Retired (Quoted Page Unreadable"))
                or (offer.get("authenticity_details") or {}).get("offer_authenticity_class") == "unreadable_or_empty"
            )
            if overdue_since and enforced_status == "Active":
                # A hand-maintained policy past its review date cannot keep an offer Active.
                overdue_note = review_overdue_note(overdue_since)
                if current_status != "Review Needed" or current_notes != overdue_note:
                    logger.warning(
                        f"[POLICY ENFORCEMENT] Policy for '{offer.get('title')}' overdue for review since "
                        f"{overdue_since}; status '{current_status}' -> 'Review Needed'"
                    )
                    offer["status"] = "Review Needed"
                    offer["inspection_notes"] = overdue_note
                    corrections_applied += 1
            elif enforced_status == "Active" and oid in CURATED_POLICY_OVERRIDES and missing_evidence_fields(reg_entry):
                # A curated policy with no recorded manual check cannot keep an offer Active.
                evidence_note = missing_evidence_note(missing_evidence_fields(reg_entry))
                if current_status != "Review Needed" or current_notes != evidence_note:
                    logger.warning(
                        f"[POLICY ENFORCEMENT] No recorded check for '{offer.get('title')}'; "
                        f"status '{current_status}' -> 'Review Needed'"
                    )
                    offer["status"] = "Review Needed"
                    offer["inspection_notes"] = evidence_note
                    corrections_applied += 1
            elif enforced_status == "Active" and _quote_missing(ec):
                # The automated quote check no longer finds the recorded sentence on the vendor page.
                gone_note = _quote_missing_note(str(reg_entry.get("evidence_url") or "the vendor page"))
                if current_status != "Review Needed" or current_notes != gone_note:
                    offer["status"] = "Review Needed"
                    offer["inspection_notes"] = gone_note
                    corrections_applied += 1
            elif enforced_status == "Active" and isinstance(offer.get("catalog_check"), dict) and offer["catalog_check"].get("status") == "retired_in_catalog":
                cat_src = offer["catalog_check"].get("catalog_source") or "public vendor catalog"
                retired_cat_note = f"Catalog Retirement Notice: credential marked retired in {cat_src}; degraded to Review Needed."
                if current_status != "Review Needed" or current_notes != retired_cat_note:
                    offer["status"] = "Review Needed"
                    offer["inspection_notes"] = retired_cat_note
                    corrections_applied += 1
            elif enforced_status == "Active" and _quote_unreadable(ec):
                ev_u = str(reg_entry.get("evidence_url") or "the vendor page")
                if ec_unreadable_cnt >= RETIRE_UNREADABLE_AFTER_FAILURES:
                    retired_note = (
                        f"Retired (Quoted Page Unreadable x{ec_unreadable_cnt}): "
                        f"{ev_u} stayed unreadable across consecutive runs."
                    )
                    if current_status != "Expired" or current_notes != retired_note:
                        offer["status"] = "Expired"
                        offer["inspection_notes"] = retired_note
                        corrections_applied += 1
                else:
                    unreadable_note = _quote_unreadable_note(ev_u)
                    if current_status != "Review Needed" or current_notes != unreadable_note:
                        offer["status"] = "Review Needed"
                        offer["inspection_notes"] = unreadable_note
                        corrections_applied += 1
            elif (
                enforced_status
                and enforced_status != "Active"
                and current_status != enforced_status
                and not already_retired_unreviewed
            ):
                logger.warning(
                    f"[POLICY ENFORCEMENT] Correcting '{offer.get('title')}' status: "
                    f"'{current_status}' -> '{enforced_status}' ({note['verdict_notes']})"
                )
                offer["status"] = enforced_status
                offer["inspection_notes"] = f"Policy note: {note['verdict_notes']}"
                corrections_applied += 1
            elif enforced_status == "Active" and current_status != "Active":
                # Unidirectional safety: do NOT resurrect live Broken Link / Server Error / Closed / Expired
                # failures back to Active, and only lift a policy-hold Review Needed back to Active.
                quote_recovered = isinstance(ec, dict) and ec.get("result") == "found"
                cc = offer.get("catalog_check")
                catalog_recovered = isinstance(cc, dict) and cc.get("status") == "listed_active"
                liftable_prefixes = (
                    policy_hold_prefixes
                    + (("Quoted Page Unreadable:",) if quote_recovered else ())
                    + (("Catalog Retirement Notice:",) if catalog_recovered else ())
                )
                can_lift_hold = (
                    current_status == "Review Needed"
                    and not current_notes.startswith(("DOM Render Invariant:", "Retired ("))
                    and (quote_recovered or not current_notes.startswith("Quoted Page Unreadable:"))
                    and (catalog_recovered or not current_notes.startswith("Catalog Retirement Notice:"))
                    and (not current_notes or current_notes.startswith(liftable_prefixes))
                )
                if can_lift_hold:
                    logger.info(
                        f"[POLICY ENFORCEMENT] Lifting resolved policy hold for '{offer.get('title')}' -> 'Active'"
                    )
                    offer["status"] = "Active"
                    offer["inspection_notes"] = f"Policy note: {note['verdict_notes']}"
                    corrections_applied += 1

            # 7-Day Unreviewed Retirement: retire non-historical Broken Link / Server Error entries,
            # or Review Needed entries that are overdue or lack a future review_due_utc.
            if not is_hist and (
                offer.get("status") in ("Broken Link", "Server Error")
                or (
                    offer.get("status") == "Review Needed"
                    and (overdue_since is not None or not reg_entry.get("review_due_utc"))
                )
            ):
                if anchor_str is not None and age_days > RETIRE_UNREVIEWED_AFTER_DAYS:
                    retired_msg = (
                        f"Retired (Unreviewed {age_days}d > {RETIRE_UNREVIEWED_AFTER_DAYS}d since {anchor_str}): "
                        f"Moved from {offer.get('status')} to Expired archive until manually re-read."
                    )
                    logger.warning("[RETIREMENT POLICY] '%s': %s", offer.get("title"), retired_msg)
                    offer["status"] = "Expired"
                    offer["inspection_notes"] = retired_msg
                    corrections_applied += 1

            # An offer kept Active by a quoted source carries the date the vendor page was read.
            if (
                offer.get("status") == "Active"
                and enforced_status == "Active"
                and reg_entry.get("reviewed_on")
                and not missing_evidence_fields(reg_entry)
            ):
                offer["last_zero_dollar_confirmed_date"] = reg_entry["reviewed_on"]

            # Enforce historical archive flag if applicable
            if reg_entry.get("is_historical_archive") and not offer.get("is_historical_archive"):
                offer["is_historical_archive"] = True
                corrections_applied += 1

            # Propagate archive_url if present
            if reg_entry.get("archive_url") and not offer.get("archive_url"):
                offer["archive_url"] = reg_entry["archive_url"]

            # Enforce zero_dollar_confirmed & visual_proof alignment (never mark dead/retired failure screenshots verified)
            final_notes_lower = str(offer.get("inspection_notes") or "").lower()
            retired_on_failure = offer.get("status") == "Expired" and (
                was_broken_or_unreadable
                or final_notes_lower.startswith(("retired (broken", "retired (unreadable", "retired (quoted page unreadable"))
                or ("404" in final_notes_lower and "retired" in final_notes_lower)
            )
            is_dead_offer = offer.get("status") in ("Broken Link", "Server Error") or retired_on_failure
            if retired_on_failure and oid:
                (screenshots_dir / f"{oid}.png").unlink(missing_ok=True)
            if "zero_dollar_confirmed" in reg_entry or is_dead_offer:
                req_zd = (
                    offer.get("status") == "Active"
                    and bool(reg_entry.get("zero_dollar_confirmed"))
                    and not (overdue_since and reg_entry.get("enforce_status") == "Active")
                    and not (oid in CURATED_POLICY_OVERRIDES and missing_evidence_fields(reg_entry))
                    and not _quote_missing(ec)
                    and not _quote_unreadable(ec)
                )
                vp = offer.get("visual_proof")
                if not isinstance(vp, dict):
                    vp = {}
                vp["zero_dollar_confirmed"] = req_zd
                if is_dead_offer:
                    vp["status"] = "missing"
                    vp["screenshot_path"] = None
                    vp["screenshot_url"] = None
                    offer["screenshot_path"] = None
                else:
                    sc_p = Path(vp.get("screenshot_path") or f"docs/screenshots/{oid}.png")
                    if sc_p.exists() and sc_p.stat().st_size >= 4096:
                        vp["status"] = "verified"
                        offer["screenshot_path"] = vp["screenshot_path"] = vp["screenshot_url"] = sc_p.as_posix()
                        if not vp.get("captured_at"):
                            vp["captured_at"] = datetime.fromtimestamp(sc_p.stat().st_mtime, UTC).isoformat()
                    else:
                        vp["status"] = "missing"
                        vp["screenshot_path"] = None
                        vp["screenshot_url"] = None
                        offer["screenshot_path"] = None
                offer["visual_proof"] = vp

            # Enforce cart balance clarity
            if reg_entry.get("cart_balance_clarification"):
                offer["cart_balance_verified"] = reg_entry["cart_balance_clarification"]
                rg = offer.get("redemption_guide")
                if isinstance(rg, dict):
                    rg["verified_cart_balance"] = reg_entry["cart_balance_clarification"]
                    offer["redemption_guide"] = rg

            # Enforce eligibility clarity
            if reg_entry.get("eligibility_clarification"):
                offer["eligibility"] = reg_entry["eligibility_clarification"]

            # Enforce canonical direct URL if provided
            canonical_direct_url = reg_entry.get("canonical_direct_url")
            if canonical_direct_url:
                offer["direct_verified_url"] = canonical_direct_url
                offer["verified_vendor_url"] = canonical_direct_url
            elif not offer.get("direct_verified_url") and offer.get("verified_vendor_url"):
                offer["direct_verified_url"] = offer["verified_vendor_url"]

        enriched.append(offer)

    summary = {
        "total_audited": len(offers),
        "corrections_applied": corrections_applied,
        "policy_breakdown": policy_counts,
        "verified_100pct_free": policy_counts.get(POLICY_VERIFIED_100PCT_FREE, 0),
        "partial_discount_copay": policy_counts.get(POLICY_PARTIAL_DISCOUNT_COPAY, 0),
        "annual_window_closed": policy_counts.get(POLICY_ANNUAL_WINDOW_CLOSED, 0),
        "student_verified_only": policy_counts.get(POLICY_STUDENT_VERIFIED_ONLY, 0),
        "free_unproctored_badge": policy_counts.get(POLICY_FREE_UNPROCTORED_BADGE, 0),
        "historical_archive": policy_counts.get(POLICY_HISTORICAL_EVENT_WAVE, 0),
    }

    logger.info(
        f"[POLICY ENGINE AUDIT] Finished: {len(offers)} audited, "
        f"{corrections_applied} corrections applied. Breakdown: {summary['policy_breakdown']}"
    )

    return enriched, summary


audit_and_enrich_offers = enrich_with_policy_notes


def assert_policy_invariants(offers: list[dict[str, Any]]) -> list[str]:
    """
    Rigorously validates that no offer in the provided collection violates policy invariants:
    1. Zero deceptive $0.00 claims on partial discount programs.
    2. Zero Active claims for concluded annual windows.
    3. Zero Active claims for concluded historical waves.
    4. Every offer must have an authoritative policy_note payload with valid HTTPS source_url and source_name.
    """
    violations: list[str] = []

    for offer in offers:
        oid = offer.get("id", "")
        tv = offer.get("policy_note") or offer.get("truth_verification")

        if not tv or not isinstance(tv, dict):
            violations.append(f"Offer {oid} is missing policy_note payload")
            continue

        ptype = tv.get("policy_type")
        real_cost = tv.get("real_exam_cost_usd", 0.0)
        status = offer.get("status")

        # Invariant 1: Annual windows closed cannot be Active
        if ptype == POLICY_ANNUAL_WINDOW_CLOSED and status == "Active":
            violations.append(f"Deceptive: Offer {oid} is an annual window closed but is marked Active")

        # Invariant 2: Concluded historical event waves cannot be Active
        if ptype == POLICY_HISTORICAL_EVENT_WAVE and status == "Active":
            violations.append(f"Deceptive: Offer {oid} is a concluded event wave but is marked Active")

        # Invariant 3: Partial discounts cannot claim full 100% free without copay disclosure
        if ptype == POLICY_PARTIAL_DISCOUNT_COPAY and real_cost > 0.0:
            cart_bal = offer.get("cart_balance_verified", "")
            if "Co-Pay" not in cart_bal and "$50" not in cart_bal:
                violations.append(
                    f"Deceptive: Offer {oid} requires ${real_cost:.2f} fee but cart_balance does not disclose copay"
                )

        # Invariant 4: Source URL must be valid HTTPS
        ts_url = tv.get("source_url") or tv.get("truth_source_url") or ""
        if not ts_url.startswith("https://"):
            violations.append(f"Invalid source_url for {oid}: '{ts_url}'")

        # Invariant 5: Source name must be non-empty
        ts_name = tv.get("source_name") or tv.get("truth_source_name") or ""
        if not ts_name.strip():
            violations.append(f"Missing source_name for {oid}")

    return violations

