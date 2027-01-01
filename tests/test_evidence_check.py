"""Unit and browser checks for src/evidence_check.py."""

from datetime import UTC, datetime

import pytest

from src.evidence_check import (
    FOUND,
    MIN_READABLE_CHARS,
    MISSES_BEFORE_DEMOTION,
    NOT_FOUND,
    SHADOW_DOM_TEXT_JS,
    UNREADABLE,
    classify_page,
    normalize_text,
    quote_on_page,
)


def test_classify_page_checks_http_status_before_quote():
    """HTTP >= 400 error pages must classify as unreadable even if the quote appears on the page."""
    quote = "This exam voucher is free for learners."
    padding = "Additional body content. " * 20
    res = classify_page(quote, padding + quote, http_status=503)
    assert res == UNREADABLE


def test_classify_page_checks_minimum_readable_chars_before_quote():
    """Very short / JS-shell pages below MIN_READABLE_CHARS classify as unreadable even if substring matches."""
    quote = "Free exam offer"
    assert len(quote) < MIN_READABLE_CHARS
    res = classify_page(quote, quote, http_status=200)
    assert res == UNREADABLE


def test_classify_page_found_and_not_found_on_substantive_pages():
    """Substantive HTTP 200 pages return found when quote matches (case/whitespace normalized) and not_found otherwise."""
    quote = "Students receive free access to MongoDB Associate Certification."
    filler = "Learn database engineering skills across clusters, indexes, and aggregation pipelines. " * 4

    res_found = classify_page(
        quote,
        filler + "\n  STUDENTS   receive free access to\u00a0MongoDB Associate Certification.\n",
        http_status=200,
    )
    assert res_found == FOUND

    res_missing = classify_page(
        quote,
        filler + "Paid certification vouchers start at $150 USD.",
        http_status=200,
    )
    assert res_missing == NOT_FOUND


def test_misses_before_demotion_threshold_is_2():
    """Two-run degrade threshold aligns with README quote check documentation."""
    assert MISSES_BEFORE_DEMOTION == 2
    assert normalize_text("  Hello\u00a0  WORLD ") == "hello world"
    assert quote_on_page("hello world", "Say HELLO   world today") is True


@pytest.mark.browser
def test_shadow_dom_text_js_extracts_open_shadow_roots():
    """SHADOW_DOM_TEXT_JS must traverse both regular DOM and open Shadow DOM roots."""
    from playwright.sync_api import sync_playwright

    html = """
    <html><body>
      <div id="host"></div>
      <p>Light DOM paragraph with sufficient length to render cleanly.</p>
      <script>
        const host = document.getElementById('host');
        const root = host.attachShadow({ mode: 'open' });
        const p = document.createElement('p');
        p.textContent = 'Shadow DOM quoted pricing sentence inside web component.';
        root.appendChild(p);
      </script>
    </body></html>
    """
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page()
        page.set_content(html)
        text = page.evaluate(SHADOW_DOM_TEXT_JS)
        browser.close()

    assert "Light DOM paragraph" in text
    assert "Shadow DOM quoted pricing sentence inside web component." in text


def test_extract_quote_context_captures_heading_hash_and_scope():
    """extract_quote_context extracts nearest heading, deterministic SHA-256, and respects optional scope_heading."""
    from src.evidence_check import extract_quote_context

    page = (
        "Navigation Menu\n\n"
        "Enterprise Pricing\n"
        "Standard exams cost $200 USD.\n\n"
        "Student Program\n"
        "Students receive a free certification exam after completing the path.\n"
    )
    quote = "Students receive a free certification exam after completing the path."
    ctx = extract_quote_context(quote, page)
    assert ctx is not None
    assert ctx["matched_heading"] == "Student Program"
    assert len(ctx["block_sha256"]) == 64

    # Same input yields same hash
    ctx2 = extract_quote_context(quote, page)
    assert ctx2["block_sha256"] == ctx["block_sha256"]

    # Matching scope_heading succeeds; mismatched scope_heading returns None
    assert extract_quote_context(quote, page, scope_heading="Student Program") is not None
    assert extract_quote_context(quote, page, scope_heading="Enterprise Pricing") is None


def test_catalog_check_corroborates_active_and_retired_without_demoting_unreachable():
    """Public catalog check marks listed_active / retired_in_catalog; unreachable/unlisted never demote Active offers."""
    from unittest.mock import MagicMock

    from src.catalog_check import (
        LISTED_ACTIVE,
        RETIRED_IN_CATALOG,
        UNLISTED,
        UNREACHABLE,
        run_catalog_checks,
    )
    from src.policy_engine import POLICY_REGISTRY, enrich_with_policy_notes

    ms_payload = {
        "certifications": [
            {"uid": "certification.azure-fundamentals", "title": "Microsoft Certified: Azure Fundamentals", "retired": False},
            {"uid": "certification.old-exam", "title": "Legacy Retired Azure Exam", "retired": True},
        ],
        "appliedSkills": [],
    }
    credly_payload = {
        "data": [
            {"id": "b1", "name": "AWS Educate Introduction to Cloud 101", "state": "active"},
        ]
    }

    def fake_get(url):
        resp = MagicMock(status_code=200)
        if "learn.microsoft.com" in url:
            resp.json.return_value = ms_payload
        elif "credly.com" in url:
            resp.json.return_value = credly_payload
        else:
            resp.status_code = 503
        return resp

    fake_client = MagicMock()
    fake_client.get.side_effect = fake_get

    offers = [
        {"id": "ms-az-900", "platform": "Microsoft Azure", "title": "Microsoft Certified: Azure Fundamentals", "certification_name": "Microsoft Certified: Azure Fundamentals", "status": "Active"},
        {"id": "ms-legacy", "platform": "Microsoft Azure", "title": "Legacy Retired Azure Exam", "certification_name": "Legacy Retired Azure Exam", "status": "Active"},
        {"id": "aws-educate-test", "platform": "Amazon Web Services", "title": "AWS Educate Introduction to Cloud 101", "certification_name": "AWS Educate Introduction to Cloud 101", "status": "Active"},
        {"id": "ms-unlisted", "platform": "Microsoft Azure", "title": "Completely Unlisted Lab", "certification_name": "Completely Unlisted Lab", "status": "Active"},
    ]
    counts = run_catalog_checks(offers, client=fake_client)
    by_id = {o["id"]: o for o in offers}
    assert by_id["ms-az-900"]["catalog_check"]["status"] == LISTED_ACTIVE
    assert by_id["ms-legacy"]["catalog_check"]["status"] == RETIRED_IN_CATALOG
    assert by_id["aws-educate-test"]["catalog_check"]["status"] == LISTED_ACTIVE
    assert by_id["ms-unlisted"]["catalog_check"]["status"] == UNLISTED
    assert counts[LISTED_ACTIVE] == 2
    assert counts[RETIRED_IN_CATALOG] == 1

    # Policy engine demotes Active -> Review Needed ONLY on retired_in_catalog
    backup = {k: POLICY_REGISTRY.get(k) for k in ("ms-legacy", "ms-unlisted")}
    try:
        for oid in ("ms-legacy", "ms-unlisted"):
            POLICY_REGISTRY[oid] = {
                "provider": "Microsoft Azure",
                "exam_name": oid,
                "policy_type": "verified_100pct_free",
                "real_exam_cost_usd": 0.0,
                "verified_discount_pct": 100,
                "enforce_status": "Active",
                "zero_dollar_confirmed": True,
                "reviewed_on": datetime.now(UTC).date().isoformat(),
                "reviewed_by": "agent:Test",
                "evidence_url": "https://learn.microsoft.com/en-us/credentials/",
                "evidence_quote": "Microsoft Certified credential.",
            }
        enriched, _ = enrich_with_policy_notes([by_id["ms-legacy"], by_id["ms-unlisted"]], strict_enforcement=True)
        e_map = {o["id"]: o for o in enriched}
        assert e_map["ms-legacy"]["status"] == "Review Needed"
        assert "Catalog Retirement Notice:" in e_map["ms-legacy"]["inspection_notes"]
        assert e_map["ms-unlisted"]["status"] == "Active"
    finally:
        for k, v in backup.items():
            if v is None:
                POLICY_REGISTRY.pop(k, None)
            else:
                POLICY_REGISTRY[k] = v

    # HTTP 503 marks unreachable without demoting
    err_client = MagicMock()
    err_client.get.return_value = MagicMock(status_code=503)
    err_offers = [{"id": "ms-err", "platform": "Microsoft Azure", "title": "Microsoft Certified: Azure Fundamentals", "certification_name": "Microsoft Certified: Azure Fundamentals", "status": "Active"}]
    err_counts = run_catalog_checks(err_offers, client=err_client)
    assert err_offers[0]["catalog_check"]["status"] == UNREACHABLE
    assert err_counts[UNREACHABLE] == 1


def test_page_waits_survive_a_page_that_reloads_itself():
    """Oracle MyLearn reloads once while opening. The wait used to stop there and record the page as empty."""
    import asyncio

    from playwright.async_api import async_playwright

    from src.evidence_check import SHADOW_DOM_TEXT_JS
    from src.inspector import _wait_for_hydration_async

    quote = "You must register, attend and pass this exam. Free"

    class ReloadsOnce:
        """A real page whose first look fails the way Playwright does during a navigation."""

        def __init__(self, page):
            self.page, self.calls = page, 0

        async def evaluate(self, script, arg=None):
            self.calls += 1
            if self.calls == 1:
                raise RuntimeError("Execution context was destroyed, most likely because of a navigation")
            return await self.page.evaluate(script, arg)

        async def wait_for_timeout(self, ms):
            await self.page.wait_for_timeout(ms)

    async def run():
        async with async_playwright() as pw:
            browser = await pw.chromium.launch()
            page = await browser.new_page()
            await page.set_content(
                f"<p id='t'></p><script>setTimeout(() => {{ t.textContent = {quote!r} }}, 900)</script>"
            )
            await _wait_for_hydration_async(ReloadsOnce(page), expected_quote=quote)
            text = await page.evaluate(SHADOW_DOM_TEXT_JS)
            await browser.close()
            return text

    assert quote in asyncio.run(run())


def test_exam_marked_free_on_its_own_card_counts_only_while_the_label_is_there():
    """Oracle prints 'Free' on the exam card, not 'free exam'. Without that label the exam is not free."""
    from src.dom_inspector import inspect_rendered_dom

    quote = "Cloud Architect Associate (1Z0-0000) 1h 30m You must register and pass this exam. Free"
    page = "MyLearn\nFree training and digital badges\nCourse 27h hands-on labs. " + "Learning path text. " * 20

    def status(text, q=quote):
        return inspect_rendered_dom(
            rendered_text=text,
            final_url="https://vendor.test/path",
            original_url="https://vendor.test/path",
            credential_tier="proctored_exam",
            policy_type="verified_100pct_free",
            expected_quote=q,
        )["status"]

    assert status(page + "\n" + quote) == "Active"
    assert status(page + "\n" + quote.replace(" Free", " Buy exam")) == "Review Needed"
    assert status(page, "Free training and digital badges") == "Review Needed"
