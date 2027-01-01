"""
Regression & Invariant Tests for Inspector Security Flow & Resource Management.
Verifies:
1. Insecure URL schemes (non-HTTPS) are properly demoted to 'Review Needed' and persisted.
2. Deceptive scam domains are properly demoted to 'Review Needed' and persisted without early exit bypass.
3. Playwright launcher cleans up driver manager if chromium launch raises an exception.
"""

import json
from datetime import UTC, datetime
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from src.inspector import run_inspection_async


@pytest.mark.asyncio
async def test_insecure_http_scheme_is_demoted_to_review_needed(tmp_path):
    """
    RCA Regression Test:
    Offers with http:// (insecure scheme) must be demoted from Active to Review Needed,
    and must not be bypassed by early returns before status persistence.
    """
    today_iso = datetime.now(UTC).strftime("%Y-%m-%d")
    fake_data = {
        "$schema": "./schema.json",
        "offers": [
            {
                "id": "test-insecure-offer",
                "title": "Insecure Scheme Exam Voucher",
                "platform": "Unknown Provider",
                "category": "Cloud Architecture",
                "certification_name": "Insecure Cert",
                "credential_tier": "proctored_exam",
                "url": "http://insecure-example.org/free-exam",
                "status": "Active",
                "verification_date": today_iso,
                "is_authentic_vendor": True,
                "authenticity_score": 90,
                "authenticity_details": {"verdict": "VENDOR_DOMAIN_MATCHED"},
                "expiry_date": None,
                "cart_balance_verified": "$0.00 (100% Free / Waiver Confirmed)",
            }
        ],
    }

    data_file = tmp_path / "offers.json"
    data_file.write_text(json.dumps(fake_data), encoding="utf-8")

    with patch("src.inspector.DATA_FILE", data_file):
        mock_browser = MagicMock()
        mock_context = AsyncMock()
        mock_page = AsyncMock()
        mock_browser.new_context = AsyncMock(return_value=mock_context)
        mock_context.new_page = AsyncMock(return_value=mock_page)

        mock_pw_mgr = AsyncMock()
        mock_pw_mgr.chromium.launch = AsyncMock(return_value=mock_browser)

        mock_pw = MagicMock()
        mock_pw.return_value.start = AsyncMock(return_value=mock_pw_mgr)

        with patch("src.inspector.async_playwright", mock_pw):
            await run_inspection_async(use_headless=True, concurrency=1)

    saved_data = json.loads(data_file.read_text(encoding="utf-8"))
    saved_offer = saved_data["offers"][0]

    assert saved_offer["status"] == "Review Needed", (
        f"Expected 'Review Needed' due to insecure scheme, got '{saved_offer['status']}'"
    )
    assert "Insecure or forbidden URL scheme" in saved_offer["inspection_notes"]
    assert saved_offer["is_authentic_vendor"] is False


@pytest.mark.asyncio
async def test_deceptive_scam_domain_is_demoted_to_review_needed(tmp_path):
    """
    RCA Regression Test:
    Offers pointing to deceptive phishing/dumps domains must be demoted to Review Needed,
    and must not be bypassed before database persistence.
    """
    today_iso = datetime.now(UTC).strftime("%Y-%m-%d")
    fake_data = {
        "$schema": "./schema.json",
        "offers": [
            {
                "id": "test-scam-offer",
                "title": "Braindump Scam Voucher",
                "platform": "Microsoft Azure",
                "category": "Cloud Architecture",
                "certification_name": "AZ-900 Exam",
                "credential_tier": "proctored_exam",
                "url": "https://free-exam-dumps-and-vouchers.scam/az900",
                "status": "Active",
                "verification_date": today_iso,
                "is_authentic_vendor": True,
                "authenticity_score": 90,
                "authenticity_details": {"verdict": "VENDOR_DOMAIN_MATCHED"},
                "expiry_date": None,
                "cart_balance_verified": "$0.00 (100% Free / Waiver Confirmed)",
            }
        ],
    }

    data_file = tmp_path / "offers.json"
    data_file.write_text(json.dumps(fake_data), encoding="utf-8")

    with patch("src.inspector.DATA_FILE", data_file):
        mock_browser = MagicMock()
        mock_context = AsyncMock()
        mock_page = AsyncMock()
        mock_browser.new_context = AsyncMock(return_value=mock_context)
        mock_context.new_page = AsyncMock(return_value=mock_page)

        mock_pw_mgr = AsyncMock()
        mock_pw_mgr.chromium.launch = AsyncMock(return_value=mock_browser)

        mock_pw = MagicMock()
        mock_pw.return_value.start = AsyncMock(return_value=mock_pw_mgr)

        with patch("src.inspector.async_playwright", mock_pw):
            await run_inspection_async(use_headless=True, concurrency=1)

    saved_data = json.loads(data_file.read_text(encoding="utf-8"))
    saved_offer = saved_data["offers"][0]

    assert saved_offer["status"] == "Review Needed", (
        f"Expected 'Review Needed' for scam domain, got '{saved_offer['status']}'"
    )
    assert "Domain authenticity failed" in saved_offer["inspection_notes"]
    assert saved_offer["is_authentic_vendor"] is False


@pytest.mark.asyncio
async def test_playwright_mgr_stopped_if_chromium_launch_fails(tmp_path):
    """
    RCA Regression Test:
    If playwright.start() succeeds but chromium.launch fails, playwright_mgr.stop()
    must be called in the except block to prevent orphan driver process leaks.
    """
    fake_data = {"$schema": "./schema.json", "offers": []}
    data_file = tmp_path / "offers.json"
    data_file.write_text(json.dumps(fake_data), encoding="utf-8")

    mock_pw_mgr = AsyncMock()
    mock_pw_mgr.chromium.launch = AsyncMock(side_effect=RuntimeError("Browser binary missing"))

    mock_pw = MagicMock()
    mock_pw.return_value.start = AsyncMock(return_value=mock_pw_mgr)

    with patch("src.inspector.DATA_FILE", data_file), patch("src.inspector.async_playwright", mock_pw):
        await run_inspection_async(use_headless=True, concurrency=1)

    mock_pw_mgr.stop.assert_awaited_once()


def test_proctored_exam_rejects_training_only_and_paid_fee_bait():
    """Proctored exam offers require exam-level waiver/discount terms, not generic free-training text."""
    from src.authenticity import audit_offer_authenticity
    from src.dom_inspector import inspect_rendered_dom

    training_only = (
        "Build your cloud skills at your own pace, on your own time, and completely for free. "
        "Earn digital training badges and prepare for industry certifications."
    )
    res_train = inspect_rendered_dom(
        training_only,
        rendered_title="Free Cloud Training",
        credential_tier="proctored_exam",
    )
    assert res_train["status"] == "Review Needed"
    assert res_train["category"] == "training_only_no_exam_waiver"
    assert res_train["zero_dollar_confirmed"] is False

    free_prep_paid_exam = (
        "Start free self-paced training today! Certification exam registration fee: $200 USD at Pearson VUE checkout."
    )
    res_paid = inspect_rendered_dom(
        free_prep_paid_exam,
        rendered_title="Certification Training",
        credential_tier="proctored_exam",
    )
    assert res_paid["status"] == "Review Needed"
    assert res_paid["paid_catalog_detected"] is True
    assert res_paid["zero_dollar_confirmed"] is False

    auth_train = audit_offer_authenticity(
        {"platform": "Amazon Web Services", "url": "https://aws.amazon.com/education/awseducate/"},
        body_text=training_only + (" Cloud skills labs and modules." * 8),
    )
    assert auth_train["offer_authenticity_class"] == "free_training_or_badge"

    real_waiver = (
        "Complete the challenge to receive a 100% discount exam voucher for your proctored Pearson VUE certification exam ($0.00)."
    )
    res_waiver = inspect_rendered_dom(real_waiver, credential_tier="proctored_exam")
    assert res_waiver["status"] == "Active"
    assert res_waiver["zero_dollar_confirmed"] is True


def test_redirect_chain_extracts_intermediate_playwright_hops():
    """extract_playwright_redirect_chain preserves intermediate hops so cloaked bounces cannot hide."""
    from src.authenticity import audit_offer_authenticity
    from src.dom_inspector import extract_playwright_redirect_chain

    hop1 = MagicMock(url="https://learn.microsoft.com/en-us/promo", redirected_from=None)
    hop2 = MagicMock(url="https://bit.ly/cloaked-hop", redirected_from=hop1)
    hop3 = MagicMock(url="https://learn.microsoft.com/en-us/credentials", redirected_from=hop2)
    resp = MagicMock(request=hop3)

    chain = extract_playwright_redirect_chain(
        resp,
        initial_url="https://learn.microsoft.com/en-us/promo",
        final_url="https://learn.microsoft.com/en-us/credentials",
    )
    assert chain == [
        "https://learn.microsoft.com/en-us/promo",
        "https://bit.ly/cloaked-hop",
        "https://learn.microsoft.com/en-us/credentials",
    ]
    auth = audit_offer_authenticity(
        {"platform": "Microsoft Azure", "url": "https://learn.microsoft.com/en-us/promo"},
        redirect_chain=chain,
    )
    assert auth["is_authentic_vendor"] is False
    assert "REDIRECT_THROUGH_SHORTENER" in auth["warning_flags"]


def test_playwright_quote_anchor_tab_preservation_and_shadow_hydration(tmp_path):
    """HeadlessDOMInspector waits for Shadow DOM hydration, preserves matching tab, hides cookie overlays, and anchors to evidence_quote."""
    from src.dom_inspector import HeadlessDOMInspector, is_blank_or_invalid_png

    quote = "Badges are free, unproctored assessments that show what you learned."
    html = f"""<!DOCTYPE html>
    <html><head><title>Vendor Certs</title></head>
    <body style="margin:0;font-family:sans-serif;">
      <header style="position:sticky;top:0;height:60px;background:#111;color:#fff;z-index:100;">Vendor Nav</header>
      <div id="cookie-banner" role="dialog" style="position:fixed;bottom:0;left:0;right:0;height:140px;background:#222;color:#fff;z-index:200;">
        Cookie Privacy Notice <button id="onetrust-reject-all-handler">Reject All</button>
      </div>
      <div style="height:900px;padding:24px;">Hero section</div>
      <div role="tablist">
        <button role="tab" aria-selected="true" id="tab-acc">Accreditations</button>
        <button role="tab" aria-selected="false" id="tab-ren">Renewals and Certifications</button>
      </div>
      <div id="panel-acc" style="padding:24px;border:1px solid #ccc;max-width:600px;">
        <h2>Free Badges</h2>
        <p id="target-quote">{quote}</p>
      </div>
      <div id="panel-ren" hidden style="padding:24px;">Renewal exams cost $200.</div>
      <div id="shadow-host"></div>
      <div class="spinner" role="progressbar" style="width:40px;height:40px;">Loading...</div>
      <footer><a href="/contact">Contact us about training</a></footer>
      <script>
        document.getElementById('tab-ren').addEventListener('click', () => {{
          document.getElementById('panel-acc').hidden = true;
          document.getElementById('panel-ren').hidden = false;
        }});
        setTimeout(() => {{
          document.querySelector('.spinner').style.display = 'none';
          const root = document.getElementById('shadow-host').attachShadow({{mode: 'open'}});
          const p = document.createElement('p');
          p.textContent = 'Shadow DOM loaded cleanly after hydration delay. '.repeat(6);
          root.appendChild(p);
        }}, 120);
      </script>
    </body></html>"""

    test_url = "https://www.databricks.com/learn/training/certification-test"
    offer_id = "test-quote-anchor-capture"

    from pathlib import Path

    repo_shot = Path(__file__).resolve().parent.parent / "docs" / "screenshots" / f"{offer_id}.png"
    repo_shot.unlink(missing_ok=True)
    try:
        offer = {
            "id": offer_id,
            "title": "Databricks Badges",
            "platform": "Databricks",
            "credential_tier": "skill_badge_lab",
            "url": test_url,
            "status": "Active",
            "policy_note": {
                "policy_type": "free_unproctored_badge",
                "evidence_url": test_url,
                "evidence_quote": quote,
            },
        }
        with HeadlessDOMInspector(headless=True, timeout_ms=8000) as inspector:
            inspector.route(test_url, lambda r: r.fulfill(status=200, content_type="text/html", body=html))
            status, reason, _final_url, _auth = inspector.inspect_url(test_url, offer=offer)
        assert status == "Active", f"Expected Active, got {status}: {reason}"
        assert repo_shot.is_file() and not is_blank_or_invalid_png(repo_shot)
        assert offer["visual_proof"]["captured_url"] == test_url
    finally:
        repo_shot.unlink(missing_ok=True)


def test_skill_badge_contrast_faq_preserves_active_badge_offer():
    """Skill-badge FAQ text mentioning proctored exam cost without checkout barrier stays Active."""
    from src.dom_inspector import inspect_rendered_dom

    faq_body = (
        "Databricks Generative AI Fundamentals Accreditation. "
        "Earn a free digital badge by passing the short unproctored quiz at no cost. "
        "FAQ: What is the difference between a badge and a certification? "
        "Certifications are proctored exams that cost $200, whereas Accreditation badges are free and never expire."
    )
    res = inspect_rendered_dom(
        rendered_text=faq_body,
        rendered_title="Generative AI Fundamentals Accreditation",
        final_url="https://www.databricks.com/learn/training/generative-ai-fundamentals",
        original_url="https://www.databricks.com/learn/training/generative-ai-fundamentals",
        credential_tier="skill_badge_lab",
        policy_type="free_unproctored_badge",
    )
    assert res["status"] == "Active", f"Expected Active for free badge FAQ contrast, got {res['status']}: {res['reason']}"
    assert res["is_paid_catalog"] is False
    assert res["paid_catalog_detected"] is False
    assert res["zero_dollar_confirmed"] is True


def test_fixed_spa_shell_preserved_during_overlay_suppression():
    """Full-viewport position:fixed SPA shells must not be hidden during screenshot capture."""
    from pathlib import Path

    from src.dom_inspector import HeadlessDOMInspector, is_blank_or_invalid_png

    quote = "Complete this self-paced cybersecurity course to earn a free digital badge at no cost."
    html = f"""<!doctype html><html><head><style>
      body {{ margin: 0; font-family: sans-serif; }}
      .app-shell {{ position: fixed; inset: 0; background: #0b1b34; color: #f8fafc; padding: 36px; }}
    </style></head><body>
      <div class="app-shell">
        <header><h1>Networking Academy Catalog</h1></header>
        <main>
          <h2>Network Defense Essentials</h2>
          <p>{quote}</p>
          <p>{"Self-paced cybersecurity curriculum with hands-on virtual labs and assessment. " * 6}</p>
        </main>
      </div>
      <div id="cookie-banner" role="dialog" style="position:fixed;bottom:0;left:0;right:0;height:120px;background:#111;color:#fff;z-index:999;">
        Cookie notice <button type="button">Close</button>
      </div>
    </body></html>"""

    test_url = "https://www.netacad.com/courses/network-defense-test"
    offer_id = "test-fixed-spa-shell"
    repo_shot = Path(__file__).resolve().parent.parent / "docs" / "screenshots" / f"{offer_id}.png"
    repo_shot.unlink(missing_ok=True)
    try:
        offer = {
            "id": offer_id,
            "title": "Cisco NetAcad Test",
            "platform": "Cisco",
            "credential_tier": "skill_badge_lab",
            "url": test_url,
            "status": "Active",
            "policy_note": {
                "policy_type": "free_unproctored_badge",
                "evidence_url": test_url,
                "evidence_quote": quote,
            },
        }
        with HeadlessDOMInspector(headless=True, timeout_ms=8000) as inspector:
            inspector.route(test_url, lambda r: r.fulfill(status=200, content_type="text/html", body=html))
            status, reason, _final_url, _auth = inspector.inspect_url(test_url, offer=offer)
        assert status == "Active", f"Expected Active, got {status}: {reason}"
        assert repo_shot.is_file() and not is_blank_or_invalid_png(repo_shot)
    finally:
        repo_shot.unlink(missing_ok=True)


def test_spinner_dom_with_free_title_marks_unreadable_and_degrades_in_2_strikes(tmp_path):
    """Unreadable spinner DOMs (<200 body chars) degrade in 2 strikes and retire cleanly after 6 failures."""
    from src.dom_inspector import inspect_rendered_dom
    from src.inspector import apply_degrade_and_retire

    spinner_eval = inspect_rendered_dom(
        rendered_text="Explore Search Login Sign up",
        rendered_title="Free Network Defense Course by Cisco",
        final_url="https://www.netacad.com/courses/network-defense",
    )
    assert spinner_eval["status"] == "Review Needed"
    assert spinner_eval["category"] == "unreadable_dom"
    assert spinner_eval["zero_dollar_confirmed"] is False

    stale_shot = tmp_path / "test-unreadable-offer.png"
    stale_shot.write_bytes(b"fake-png" * 600)
    offer = {"id": "test-unreadable-offer", "title": "Spinner Offer", "status": "Active"}

    # Strike 1 preserves Active with grace warning
    st1, reason1, zd1 = apply_degrade_and_retire(
        offer,
        new_status=spinner_eval["status"],
        reason=spinner_eval["reason"],
        zero_dollar_confirmed=False,
        is_unreadable=True,
        screenshots_dir=tmp_path,
    )
    offer["status"] = st1
    assert st1 == "Active" and "Strike 1" in reason1 and zd1 is False
    assert offer["consecutive_failures"] == 1

    # Strike 2 degrades to Review Needed and retains failure counter (not reset to 0)
    st2, reason2, _ = apply_degrade_and_retire(
        offer,
        new_status=spinner_eval["status"],
        reason=spinner_eval["reason"],
        zero_dollar_confirmed=False,
        is_unreadable=True,
        screenshots_dir=tmp_path,
    )
    offer["status"] = st2
    assert st2 == "Review Needed" and "unreadable" in reason2.lower()
    assert offer["consecutive_failures"] == 2

    # An unreadable page says nothing about the offer: it stays Review Needed however long it lasts
    for _ in range(8):
        st_n, _, _ = apply_degrade_and_retire(
            offer,
            new_status="Review Needed",
            reason=spinner_eval["reason"],
            zero_dollar_confirmed=False,
            is_unreadable=True,
            screenshots_dir=tmp_path,
        )
        offer["status"] = st_n
        assert st_n == "Review Needed"
    assert stale_shot.exists()


def test_broken_link_retires_after_4_failures_and_clears_visual_proof(tmp_path):
    """Persistent 404 Broken Link clears screenshot metadata and retires to Expired on Strike 4."""
    from src.inspector import apply_degrade_and_retire

    stale_shot = tmp_path / "test-404-offer.png"
    stale_shot.write_bytes(b"fake-png" * 600)
    offer = {
        "id": "test-404-offer",
        "title": "Broken Path",
        "status": "Active",
        "screenshot_path": "docs/screenshots/test-404-offer.png",
        "visual_proof": {"status": "verified", "screenshot_path": "docs/screenshots/test-404-offer.png"},
    }

    for expected_failures in (1, 2, 3):
        st, _, _ = apply_degrade_and_retire(
            offer,
            new_status="Broken Link",
            reason="HTTP 404 Page Not Found",
            http_status=404,
            zero_dollar_confirmed=False,
            screenshots_dir=tmp_path,
        )
        offer["status"] = st
        assert st == "Broken Link"
        assert offer["consecutive_failures"] == expected_failures
        assert offer["screenshot_path"] is None
        assert offer["visual_proof"]["status"] == "missing"

    st4, reason4, _ = apply_degrade_and_retire(
        offer,
        new_status="Broken Link",
        reason="HTTP 404 Page Not Found",
        http_status=404,
        zero_dollar_confirmed=False,
        screenshots_dir=tmp_path,
    )
    assert st4 == "Expired" and "Retired (Broken Link x4)" in reason4
    assert not stale_shot.exists()


def test_partial_discount_and_waf_block_lifecycle(tmp_path):
    """Documented partial_discount_copay stays Active cleanly; WAF 403 does not auto-retire on failure count."""
    from src.inspector import apply_degrade_and_retire

    juniper = {"id": "juniper-open-learning", "title": "Juniper JNCIA", "status": "Active"}
    st_j, _, zd_j = apply_degrade_and_retire(
        juniper,
        new_status="Active",
        reason="Page check passed",
        zero_dollar_confirmed=False,
        allow_partial_discount=True,
        screenshots_dir=tmp_path,
    )
    assert st_j == "Active" and zd_j is False and juniper["consecutive_failures"] == 0

    waf_offer = {"id": "gitlab-test", "title": "GitLab", "status": "Review Needed", "consecutive_failures": 10}
    st_w, _, _ = apply_degrade_and_retire(
        waf_offer,
        new_status="Review Needed",
        reason="Restricted Gateway: HTTP 403 Bot Protected",
        http_status=403,
        zero_dollar_confirmed=False,
        screenshots_dir=tmp_path,
    )
    assert st_w == "Review Needed"


def test_evidence_check_2_misses_and_2_unreadable_degrade():
    """Quote checks use a 2-run threshold for both missing quotes and persistent unreadable loads."""
    from src.evidence_check import (
        FOUND,
        MISSES_BEFORE_DEMOTION,
        NOT_FOUND,
        UNREADABLE,
        quote_missing,
        quote_unreadable,
        update_record,
    )

    assert MISSES_BEFORE_DEMOTION == 2
    rec = update_record(None, UNREADABLE)
    assert rec["consecutive_unreadable"] == 1 and quote_unreadable(rec) is False
    rec = update_record(rec, UNREADABLE)
    assert rec["consecutive_unreadable"] == 2 and quote_unreadable(rec) is True

    rec = update_record(rec, FOUND)
    assert rec["consecutive_unreadable"] == 0 and rec["consecutive_misses"] == 0

    rec = update_record(rec, NOT_FOUND)
    rec = update_record(rec, NOT_FOUND)
    assert rec["consecutive_misses"] == 2 and quote_missing(rec) is True


def test_policy_engine_unreviewed_offer_never_becomes_expired():
    """An offer nobody has re-read stays Review Needed; a retired one is Expired and keeps no screenshot."""
    from datetime import timedelta

    from src.policy_engine import POLICY_REGISTRY, enrich_with_policy_notes

    today = datetime.now(UTC).date()
    old_date = (today - timedelta(days=10)).isoformat()
    recent_date = (today - timedelta(days=3)).isoformat()

    old_oid = "test-unreviewed-old"
    recent_oid = "test-unreviewed-recent"
    broken_oid = "databricks-genai-engineer-path"
    backup = {k: POLICY_REGISTRY.get(k) for k in (old_oid, recent_oid)}
    try:
        POLICY_REGISTRY[old_oid] = {
            "provider": "Test",
            "exam_name": "Old Review",
            "policy_type": "free_unproctored_badge",
            "real_exam_cost_usd": 0.0,
            "verified_discount_pct": 100,
            "enforce_status": "Review Needed",
            "zero_dollar_confirmed": False,
            "reviewed_on": old_date,
        }
        POLICY_REGISTRY[recent_oid] = {
            "provider": "Test",
            "exam_name": "Recent Review",
            "policy_type": "free_unproctored_badge",
            "real_exam_cost_usd": 0.0,
            "verified_discount_pct": 100,
            "enforce_status": "Review Needed",
            "zero_dollar_confirmed": False,
            "reviewed_on": recent_date,
        }
        offers = [
            {
                "id": old_oid,
                "title": "Old Review",
                "platform": "Test",
                "status": "Review Needed",
                "url": "https://example.com/a",
            },
            {
                "id": recent_oid,
                "title": "Recent Review",
                "platform": "Test",
                "status": "Review Needed",
                "url": "https://example.com/b",
            },
            {
                "id": broken_oid,
                "title": "Broken",
                "platform": "Databricks",
                "status": "Broken Link",
                "url": "https://www.databricks.com/learn/training/generative-ai-engineer",
                "visual_proof": {"status": "verified", "screenshot_path": "docs/screenshots/databricks-genai-engineer-path.png"},
                "screenshot_path": "docs/screenshots/databricks-genai-engineer-path.png",
            },
        ]
        enriched, _ = enrich_with_policy_notes(offers, strict_enforcement=True)
        by_id = {o["id"]: o for o in enriched}
        assert by_id[old_oid]["status"] == "Review Needed"
        assert by_id[recent_oid]["status"] == "Review Needed"
        assert by_id[broken_oid]["status"] == "Expired"
        assert by_id[broken_oid]["visual_proof"]["status"] == "missing"
        assert by_id[broken_oid]["screenshot_path"] is None
    finally:
        for k, v in backup.items():
            if v is None:
                POLICY_REGISTRY.pop(k, None)
            else:
                POLICY_REGISTRY[k] = v


def test_policy_engine_undoes_unreviewed_expiry_but_keeps_real_closures():
    """Offers expired only for being unread go back to Review Needed; closures the inspector saw stay closed."""
    from datetime import timedelta

    from src.policy_engine import POLICY_REGISTRY, enrich_with_policy_notes

    today = datetime.now(UTC).date()
    old_date = (today - timedelta(days=12)).isoformat()

    churn_oid = "test-retired-churn"
    rec_oid = "test-quote-recovered"
    backup = {k: POLICY_REGISTRY.get(k) for k in (churn_oid, rec_oid)}
    try:
        POLICY_REGISTRY[churn_oid] = {
            "provider": "Test",
            "exam_name": "Retired Entry",
            "policy_type": "ce_recertification_credits",
            "real_exam_cost_usd": 0.0,
            "verified_discount_pct": 100,
            "enforce_status": "Review Needed",
            "zero_dollar_confirmed": False,
            "reviewed_on": old_date,
            "verdict_notes": "Periodic sprints.",
        }
        POLICY_REGISTRY[rec_oid] = {
            "provider": "Test",
            "exam_name": "Recovered Quote Entry",
            "policy_type": "student_verified_only",
            "real_exam_cost_usd": 0.0,
            "verified_discount_pct": 100,
            "enforce_status": "Active",
            "zero_dollar_confirmed": False,
            "reviewed_on": old_date,
            "reviewed_by": "agent:Test",
            "evidence_url": "https://example.com/cert",
            "evidence_quote": "Free exam for students.",
            "verdict_notes": "Free for students.",
        }
        offers = [
            {
                "id": churn_oid,
                "title": "Retired Entry",
                "platform": "Test",
                "status": "Expired",
                "eligibility": "Students",
                "inspection_notes": f"Retired (Unreviewed 12d > 7d since {old_date}): Moved from Review Needed to Expired archive until manually re-read.",
                "url": "https://example.com/retired",
            },
            {
                "id": rec_oid,
                "title": "Recovered Quote Entry",
                "platform": "Test",
                "status": "Review Needed",
                "eligibility": "Students",
                "inspection_notes": "Quoted Page Unreadable: failed in 2 checks.",
                "evidence_check": {"result": "found", "consecutive_misses": 0, "consecutive_unreadable": 0, "last_found_at": today.isoformat()},
                "url": "https://example.com/cert",
            },
        ]
        enriched, summary = enrich_with_policy_notes(offers, strict_enforcement=True)
        by_id = {o["id"]: o for o in enriched}
        assert by_id[churn_oid]["status"] == "Review Needed"
        assert summary["corrections_applied"] == 2
        assert by_id[rec_oid]["status"] == "Active"

        moved = {**offers[0], "status": "Registrations Closed", "inspection_notes": "Silent Reroute: Navigated to root"}
        result, _ = enrich_with_policy_notes([moved], strict_enforcement=True)
        assert result[0]["status"] == "Review Needed", "a redirect does not show that an offer closed"

        for status, notes in (
            ("Registrations Closed", "Closure Invariant: registrations closed"),
            ("Expired", "Retired (Broken Link x4): HTTP 404"),
        ):
            closed = {**offers[0], "status": status, "inspection_notes": notes}
            result, _ = enrich_with_policy_notes([closed], strict_enforcement=True)
            assert result[0]["status"] == status
    finally:
        for k, v in backup.items():
            if v is None:
                POLICY_REGISTRY.pop(k, None)
            else:
                POLICY_REGISTRY[k] = v


def test_maintenance_banner_ignored_when_live_evidence_quote_open():
    """A page-wide scheduled maintenance banner must not retire an offer whose exact quote is open, while closure in the block still demotes."""
    from src.dom_inspector import inspect_rendered_dom

    quote = "No purchase necessary. Void where prohibited."
    page_with_banner = (
        "Notice: Scheduled maintenance this Saturday from 02:00 to 04:00 UTC.\n\n"
        "Trailhead Quests\n"
        f"{quote} Free hands-on learning and certification quests are open for learners.\n"
    )
    res_open = inspect_rendered_dom(
        rendered_text=page_with_banner,
        rendered_title="Trailhead Quests",
        expected_quote=quote,
    )
    assert res_open["is_maintenance"] is False
    assert res_open["maintenance_detected"] is False

    page_closed_in_block = (
        "Trailhead Quests\n"
        f"This promotion has ended. {quote}\n"
    )
    res_closed = inspect_rendered_dom(
        rendered_text=page_closed_in_block,
        rendered_title="Trailhead Quests",
        expected_quote=quote,
    )
    assert res_closed["status"] in ("Registrations Closed", "Expired")


def test_offer_stays_active_only_while_its_wording_is_found():
    """An old reading keeps an offer Active while the sentence is still found, and not once the checks stop finding it."""
    from datetime import timedelta

    from scripts.open_watch_issues import format_lost_wording_body
    from src.policy_engine import POLICY_REGISTRY, enrich_with_policy_notes

    now = datetime.now(UTC)
    oid = "test-wording-window"
    POLICY_REGISTRY[oid] = {
        "provider": "Test",
        "exam_name": "Wording Window",
        "policy_type": "free_unproctored_badge",
        "real_exam_cost_usd": 0.0,
        "verified_discount_pct": 100,
        "enforce_status": "Active",
        "reviewed_on": (now - timedelta(days=90)).date().isoformat(),
        "reviewed_by": "agent:Test",
        "evidence_url": "https://example.com/cert",
        "evidence_quote": "Free for everyone.",
        "verdict_notes": "Free.",
    }

    def status_after(days, status="Active", notes=""):
        check = {"result": "found", "last_found_at": (now - timedelta(days=days)).isoformat()} if days is not None else None
        offer = {"id": oid, "title": "T", "platform": "Test", "status": status, "url": "https://example.com/cert", "evidence_check": check, "inspection_notes": notes}
        return enrich_with_policy_notes([offer])[0][0]

    try:
        assert status_after(1)["status"] == "Active"
        lapsed = status_after(5)
        assert lapsed["status"] == "Review Needed"
        assert lapsed["inspection_notes"].startswith("Wording Not Seen Lately:")
        assert status_after(None)["status"] == "Review Needed"
        assert status_after(0, "Review Needed", lapsed["inspection_notes"])["status"] == "Active"

        # A page that loaded only in part once does not take the offer down, and a good page brings it back.
        assert status_after(0, "Review Needed", "DOM Catalog Check: No active free voucher")["status"] == "Active"
        assert status_after(0, "Review Needed", "Page check passed; awaiting human quote review")["status"] == "Active"
        # Prices on the page, and closures, still need a person.
        assert status_after(0, "Review Needed", "Catalog Pricing Invariant: paid exam")["status"] == "Review Needed"
        assert status_after(0, "Registrations Closed", "Closure Invariant: closed")["status"] == "Registrations Closed"
    finally:
        POLICY_REGISTRY.pop(oid, None)

    body = format_lost_wording_body([{"id": "x", "title": "T", "evidence_url": "https://example.com/cert", "reason": "Quoted Source Gone"}])
    assert "**x**" in body and "https://example.com/cert" in body and "Quoted Source Gone" in body