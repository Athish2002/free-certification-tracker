"""Unit and browser checks for src/evidence_check.py."""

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
