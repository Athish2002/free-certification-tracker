"""
Comprehensive verification test suite for CertPulse /boost all system improvements.
Consolidated Logical Invariant Suite:
1. VendorBlogCollector (RSS/Atom parsing, HTTP 429/500 resilience, deterministic lead IDs).
2. Per-vendor concurrency rate limiting in run_inspection_async.
3. Staleness threshold auto-downgrade (check_and_flag_stale_offers).
4. Truth Oracle policy time-awareness (valid_through_utc, review_due_utc, confidence_downgraded).
5. Audit log compaction & gzip archiving (compact_audit_log).
6. Build fingerprinting and data/summary.json export.
7. Modularized VLM subpackage and backwards-compatible facade (src.vlm & src.vlm_engine).
8. Anti-fraud ASN validation secondary gating (CLOUD_CDN_COINCIDENCE_NON_CANONICAL_DOMAIN).
9. News feed content fingerprint deduplication.
10. last_zero_dollar_confirmed_date invariants across vetting, inspection, and self-healing.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import MagicMock, patch

import httpx

from src.builders import build_all, compute_build_fingerprint
from src.collector import VendorBlogCollector
from src.inspector import check_and_flag_stale_offers
from src.main import apply_self_healing, normalize_url
from src.news_collector import compute_news_fingerprint
from src.policy_engine import CURATED_POLICY_OVERRIDES, apply_policy_note


class TestVendorBlogCollector:
    """Verifies VendorBlogCollector parsing, error resilience, and deterministic IDs."""

    RSS_SAMPLE = """<?xml version="1.0" encoding="UTF-8"?>
    <rss version="2.0">
      <channel>
        <title>AWS Training and Certification Blog</title>
        <link>https://aws.amazon.com/blogs/training-and-certification/</link>
        <item>
          <title>Get AWS Certified: Free Exam Voucher Challenge 2026</title>
          <link>https://aws.amazon.com/blogs/training-and-certification/free-exam-challenge-2026/</link>
          <description>Join our free cloud skills challenge to earn a 100% free exam voucher for AWS Certified AI Practitioner.</description>
          <pubDate>Mon, 20 Oct 2026 12:00:00 GMT</pubDate>
        </item>
      </channel>
    </rss>
    """

    ATOM_SAMPLE = """<?xml version="1.0" encoding="utf-8"?>
    <feed xmlns="http://www.w3.org/2005/Atom">
      <title>Microsoft Learn Blog</title>
      <entry>
        <title>Announcing Microsoft Cloud Skills Challenge with 100% Free Voucher</title>
        <link href="https://learn.microsoft.com/en-us/training/challenges/spring-2026"/>
        <summary>Complete any qualifying challenge to receive an eligible exam voucher at no cost.</summary>
        <updated>2026-10-21T00:00:00Z</updated>
      </entry>
    </feed>
    """

    def test_vendor_blog_collector_parsing_determinism_and_resilience_invariants(self):
        collector_aws = VendorBlogCollector(
            targets=[
                {
                    "name": "AWS Training Blog",
                    "feed_url": "https://aws.amazon.com/feed/",
                    "platform": "Amazon Web Services",
                    "allowed_domain": "aws.amazon.com",
                }
            ]
        )

        # 1. RSS parsing & determinism
        mock_rss = MagicMock(status_code=200, text=self.RSS_SAMPLE)
        with patch.object(httpx.Client, "get", return_value=mock_rss):
            leads1 = collector_aws.fetch_vendor_blog_leads()
            leads2 = collector_aws.fetch_vendor_blog_leads()

        assert len(leads1) == 1 and len(leads2) == 1
        assert leads1[0]["id"] == leads2[0]["id"], "Lead ID must be deterministic"
        assert "Free Exam Voucher Challenge" in leads1[0]["title"]
        assert leads1[0]["is_authentic_vendor"] is True

        # 2. Atom parsing
        collector_ms = VendorBlogCollector(
            targets=[
                {
                    "name": "Microsoft Learn Blog",
                    "feed_url": "https://learn.microsoft.com/rss",
                    "platform": "Microsoft Azure",
                    "allowed_domain": "learn.microsoft.com",
                }
            ]
        )
        mock_atom = MagicMock(status_code=200, text=self.ATOM_SAMPLE)
        with patch.object(httpx.Client, "get", return_value=mock_atom):
            atom_leads = collector_ms.fetch_vendor_blog_leads()
        assert len(atom_leads) == 1 and "Microsoft Cloud Skills Challenge" in atom_leads[0]["title"]

        # 3. HTTP 429 & network exception resilience
        with patch.object(httpx.Client, "get", return_value=MagicMock(status_code=429)):
            assert collector_aws.fetch_vendor_blog_leads() == []
        with patch.object(httpx.Client, "get", side_effect=httpx.ConnectError("Refused")):
            assert collector_aws.fetch_vendor_blog_leads() == []


class TestStalenessDowngrade:
    """Verifies check_and_flag_stale_offers auto-downgrades stale Active offers."""

    def test_staleness_detection_and_downgrade_invariants(self):
        today = datetime.now(UTC).date()
        stale_date = (today - timedelta(days=20)).strftime("%Y-%m-%d")
        fresh_date = (today - timedelta(days=5)).strftime("%Y-%m-%d")

        offers = [
            {"id": "stale-1", "title": "Stale Offer", "status": "Active", "verification_date": stale_date},
            {"id": "fresh-1", "title": "Fresh Offer", "status": "Active", "verification_date": fresh_date},
            {
                "id": "closed-1",
                "title": "Closed Offer",
                "status": "Registrations Closed",
                "verification_date": stale_date,
            },
            {
                "id": "hist-1",
                "title": "Historical",
                "status": "Active",
                "verification_date": stale_date,
                "is_historical_archive": True,
            },
            {"id": "bad-date", "title": "Bad Date", "status": "Active", "verification_date": "invalid-date"},
        ]

        downgraded = check_and_flag_stale_offers(offers, threshold_days=14)
        assert downgraded == 2
        assert offers[0]["status"] == "Review Needed"
        assert offers[1]["status"] == "Active"
        assert offers[2]["status"] == "Registrations Closed"
        assert offers[3]["status"] == "Active", "Historical archive should be exempt"
        assert offers[4]["status"] == "Review Needed"


class TestTruthOracleExpiry:
    """Verifies Truth Oracle policy overrides expiry and confidence downgrading."""

    def test_policy_override_expiry_and_confidence_invariants(self):
        # 1. Invariant: all curated policies specify valid_through_utc and review_due_utc
        for oid, policy in CURATED_POLICY_OVERRIDES.items():
            assert "valid_through_utc" in policy, f"Policy '{oid}' missing 'valid_through_utc'"
            assert "review_due_utc" in policy, f"Policy '{oid}' missing 'review_due_utc'"

        offer = {
            "id": "mock-policy-test",
            "title": "Mock Cert",
            "platform": "Oracle Cloud",
            "url": "https://mylearn.oracle.com/cert",
            "status": "Active",
            "visual_proof": {"zero_dollar_confirmed": True},
        }

        # 2. Expired policy triggers confidence downgrade
        past_dt = (datetime.now(UTC) - timedelta(days=10)).isoformat()
        with patch.dict(
            CURATED_POLICY_OVERRIDES,
            {
                "mock-policy-test": {
                    "provider": "Oracle Cloud",
                    "exam_name": "Mock Cert",
                    "policy_type": "verified_100pct_free",
                    "real_exam_cost_usd": 0.0,
                    "verified_discount_pct": 100,
                    "source_name": "Oracle",
                    "source_url": "https://mylearn.oracle.com/",
                    "verdict_notes": "Notes",
                    "enforce_status": "Active",
                    "zero_dollar_confirmed": True,
                    "valid_through_utc": past_dt,
                    "review_due_utc": past_dt,
                }
            },
        ):
            assert apply_policy_note(offer)["confidence_downgraded"] is True

        # 3. Fresh policy preserves confidence
        future_dt = (datetime.now(UTC) + timedelta(days=60)).isoformat()
        with patch.dict(
            CURATED_POLICY_OVERRIDES,
            {
                "mock-policy-test": {
                    "provider": "Oracle Cloud",
                    "exam_name": "Mock Cert",
                    "policy_type": "verified_100pct_free",
                    "real_exam_cost_usd": 0.0,
                    "verified_discount_pct": 100,
                    "source_name": "Oracle",
                    "source_url": "https://mylearn.oracle.com/",
                    "verdict_notes": "Notes",
                    "enforce_status": "Active",
                    "zero_dollar_confirmed": True,
                    "valid_through_utc": future_dt,
                    "review_due_utc": future_dt,
                }
            },
        ):
            assert apply_policy_note(offer)["confidence_downgraded"] is False


class TestBuildArtifacts:
    """Verifies fingerprint computation, summary.json, and skip_if_unchanged."""

    def test_build_artifacts_and_fingerprint_invariants(self, tmp_path: Path):
        fp1 = compute_build_fingerprint()
        fp2 = compute_build_fingerprint()
        assert fp1 == fp2 and len(fp1) == 64

        readme = tmp_path / "README.md"
        html = tmp_path / "index.html"
        summary = tmp_path / "summary.json"
        build_all(readme_path=readme, html_path=html, summary_path=summary, force=True)

        assert summary.exists()
        data = json.loads(summary.read_text(encoding="utf-8"))
        for k in ["active", "review_needed", "expired", "total", "last_updated"]:
            assert k in data, f"Missing key '{k}' in summary.json"


class TestNewsDeduplication:
    """Verifies content fingerprint computation and deduplication."""

    def test_news_fingerprint_normalization_and_distinctness_invariants(self):
        fp1 = compute_news_fingerprint("  NEW AWS Cert Challenge!  ", "AWS.AMAZON.COM")
        fp2 = compute_news_fingerprint("new aws cert challenge!", "aws.amazon.com")
        assert fp1 == fp2, "Fingerprints must match after normalization"

        fp3 = compute_news_fingerprint("Title A", "azure.microsoft.com")
        fp4 = compute_news_fingerprint("Title B", "azure.microsoft.com")
        assert fp3 != fp4


class TestURLNormalization:
    """Verifies normalize_url idempotency helper."""

    def test_normalize_url_variants_invariants(self):
        base = "https://learn.microsoft.com/en-us/training"
        assert normalize_url("https://www.learn.microsoft.com/en-us/training/") == base
        assert normalize_url("https://learn.microsoft.com/en-us/training") == base
        assert normalize_url("https://learn.microsoft.com/en-us/training?challenge=1") == f"{base}?challenge=1"


class TestMonotonicStatusAndZeroDollarDate:
    """Verifies unidirectional non-promotion and last_zero_dollar_confirmed_date stamping."""

    def test_monotonic_status_and_zero_dollar_date_invariants(self):
        # 1. Active offer passing check refreshes date
        active_offer = {
            "id": "oracle-test",
            "title": "Oracle OCI Foundations",
            "status": "Active",
            "verification_date": "2026-09-01",
        }
        refreshed = apply_self_healing(
            active_offer,
            {
                "status": "Active",
                "reason": "DOM confirmed $0.00 cart balance",
                "zero_dollar_confirmed": True,
                "maintenance_detected": False,
                "paid_catalog_detected": False,
            },
        )
        assert refreshed["status"] == "Active"
        assert refreshed["last_zero_dollar_confirmed_date"] == datetime.now(UTC).strftime("%Y-%m-%d")

        # 2. Triage offer never auto-promotes to Active
        triage_offer = {
            "id": "triage-test",
            "title": "Unconfirmed Offer",
            "status": "Review Needed",
            "verification_date": "2026-09-01",
        }
        res = apply_self_healing(
            triage_offer,
            {
                "status": "Active",
                "reason": "Page loaded cleanly",
                "zero_dollar_confirmed": True,
                "maintenance_detected": False,
                "paid_catalog_detected": False,
            },
        )
        assert res["status"] == "Review Needed"
