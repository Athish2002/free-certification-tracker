"""
Playwright End-to-End Browser Interaction & UI Verification Test Suite.
Verifies:
1. Binary Theme Toggle (GitHub Dark for dark mode, GitHub Light for light mode, Zero-FOIT, localStorage persistence).
2. Clean Separation of Exam Waves, Active Discounts, and Digital Skill Badges in both navigation and views.
3. Proof Button Clickability across all cards, views, and modal lightbox content integrity.
4. Navigation, Tab Switching, and Keyboard Hotkeys.
"""

import os

import pytest
from playwright.sync_api import Page, sync_playwright


def _require_active_offers() -> None:
    """
    These tests click through cards for Active offers in the published dashboard. The data may
    honestly contain none (an offer is Active only with a quoted, in-date source). In that case
    there is nothing to click, so the test is skipped and reported as skipped, not passed.
    """
    import json
    from pathlib import Path

    data = json.loads((Path(__file__).resolve().parent.parent / "data" / "offers.json").read_text(encoding="utf-8"))
    if not any(o.get("status") == "Active" for o in data.get("offers", [])):
        pytest.skip("data/offers.json has no Active offers; card interactions cannot be exercised")


pytestmark = pytest.mark.browser


@pytest.fixture(scope="module")
def html_dashboard_url():
    """Returns local file:// URL pointing to compiled docs/index.html."""
    path = os.path.abspath("docs/index.html").replace("\\", "/")
    return f"file:///{path}"


@pytest.fixture(scope="module")
def browser_page(html_dashboard_url):
    """Launches headless Chromium and navigates to the compiled dashboard."""
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(viewport={"width": 1440, "height": 900})
        page = context.new_page()
        page.goto(html_dashboard_url, wait_until="networkidle")
        page.wait_for_timeout(500)
        yield page
        browser.close()


class TestThemeModeSwitching:
    """Verifies binary theme toggle: GitHub Light for light mode and GitHub Dark for dark mode."""

    def test_default_theme_is_github_dark(self, browser_page: Page):
        """Page must initialize with github-dark by default."""
        theme = browser_page.evaluate("document.documentElement.getAttribute('data-theme')")
        assert theme == "github-dark", f"Expected default theme 'github-dark', got '{theme}'"

        meta = browser_page.evaluate("document.querySelector('meta[name=\"theme-color\"]').getAttribute('content')")
        assert meta == "#0d1117", f"Expected dark meta theme color #0d1117, got '{meta}'"

    def test_theme_toggle_button_switches_to_github_light(self, browser_page: Page):
        """Clicking the toggle button must switch directly to github-light."""
        toggle_btn = browser_page.query_selector("#themeToggleBtn")
        assert toggle_btn is not None, "Theme toggle button '#themeToggleBtn' must exist"

        toggle_btn.click()
        browser_page.wait_for_timeout(200)

        theme = browser_page.evaluate("document.documentElement.getAttribute('data-theme')")
        assert theme == "github-light", f"Expected theme 'github-light', got '{theme}'"

        meta = browser_page.evaluate("document.querySelector('meta[name=\"theme-color\"]').getAttribute('content')")
        assert meta == "#ffffff", f"Expected light meta theme color #ffffff, got '{meta}'"

    def test_theme_toggle_button_switches_back_to_github_dark(self, browser_page: Page):
        """Clicking toggle button again must switch back to github-dark."""
        toggle_btn = browser_page.query_selector("#themeToggleBtn")
        toggle_btn.click()
        browser_page.wait_for_timeout(200)

        theme = browser_page.evaluate("document.documentElement.getAttribute('data-theme')")
        assert theme == "github-dark", f"Expected theme 'github-dark', got '{theme}'"

    def test_theme_hotkey_t_toggles_mode(self, browser_page: Page):
        """Pressing 'T' key must toggle between github-dark and github-light."""
        # Ensure focus is not on input
        browser_page.keyboard.press("Escape")
        browser_page.wait_for_timeout(100)

        # Press T to switch to light
        browser_page.keyboard.press("t")
        browser_page.wait_for_timeout(200)
        assert browser_page.evaluate("document.documentElement.getAttribute('data-theme')") == "github-light"

        # Press T to switch back to dark
        browser_page.keyboard.press("t")
        browser_page.wait_for_timeout(200)
        assert browser_page.evaluate("document.documentElement.getAttribute('data-theme')") == "github-dark"

    def test_no_lingering_theme_dropdown(self, browser_page: Page):
        """The 10-theme dropdown button must be eliminated from the interface."""
        dropdown_btn = browser_page.query_selector("#themeDropdownToggleBtn")
        assert dropdown_btn is None, "The old theme dropdown button should no longer exist in the DOM"


class TestSeparationOfWavesAndDiscounts:
    """Verifies that Exam Waves, Active Discounts, and Skill Badges are cleanly segmented."""

    def test_tier_filter_pills_exist_with_correct_labels(self, browser_page: Page):
        """Tier filter bar must provide All, time-limited exams, discounts, and courses & badges.

        The pill counts include every status, so the labels must not say "Active" (changed 2026-11-17).
        """
        all_pill = browser_page.query_selector("#tierPillAll")
        wave_pill = browser_page.query_selector("#tierPillWave")
        discount_pill = browser_page.query_selector("#tierPillDiscount")
        badges_pill = browser_page.query_selector("#tierPillBadge")

        assert all_pill is not None, "All Offers pill must exist"
        assert wave_pill is not None, "Time-Limited Free Exam Offers pill must exist"
        assert discount_pill is not None, "Discounts and Student-Only Offers pill must exist"
        assert badges_pill is not None, "Always-Free Courses and Badges pill must exist"

        assert "Time-Limited Free Exam Offers" in wave_pill.inner_text()
        assert "Discounts and Student-Only Offers" in discount_pill.inner_text()
        assert "Active" not in discount_pill.inner_text()
        assert "Always-Free Courses and Badges" in badges_pill.inner_text()

    def test_bento_grid_counters_reflect_segmented_counts(self, browser_page: Page):
        """Summary tiles must display counts for Active Offers, Needs Review / Closed, and Screenshots Captured."""
        cards = browser_page.query_selector_all(".primer-card")
        assert len(cards) >= 1, "Must have active offer cards"

        page_text = browser_page.inner_text("#vouchersSection")
        assert "Active Offers" in page_text
        assert "Needs Review / Closed" in page_text
        assert "Screenshots Captured" in page_text

    def test_all_view_renders_distinct_section_headers(self, browser_page: Page):
        """In 'all' view, the catalog must display clear section headers separating categories."""
        _require_active_offers()
        if (
            browser_page.evaluate("offersData.filter(o => o.status === 'Active' && getOfferTier(o) === 'wave').length")
            == 0
        ):
            pytest.skip("No Active time-limited exam offer in the data; the Exam Waves section has nothing to render")
        browser_page.query_selector("#tierPillAll").click()
        browser_page.wait_for_timeout(300)

        grid_text = browser_page.inner_text("#offersGrid")
        assert "Time-Limited Free Exam Offers" in grid_text
        assert "Discounts and Student-Only Offers" in grid_text
        assert "Always-Free Courses and Badges" in grid_text

    def test_filter_by_exam_waves_shows_only_waves(self, browser_page: Page):
        """Clicking Exam Waves pill filters catalog strictly to seasonal/challenge wave opportunities."""
        _require_active_offers()
        if (
            browser_page.evaluate("offersData.filter(o => o.status === 'Active' && getOfferTier(o) === 'wave').length")
            == 0
        ):
            pytest.skip("No Active time-limited exam offer in the data; the Exam Waves section has nothing to render")
        browser_page.query_selector("#tierPillWave").click()
        browser_page.wait_for_timeout(300)

        visible_cards = browser_page.query_selector_all("#offersGrid .primer-card")
        assert len(visible_cards) > 0, "Must have visible cards for Exam Waves"

        # Verify section title indicates wave-filtered state or each card is an exam offer
        card_badges = [c.inner_text() for c in visible_cards]
        for badge_text in card_badges:
            assert (
                "Time-Limited Free Exam Offer" in badge_text
                or "Wave" in badge_text
                or "Challenge" in badge_text
                or "Free Exam" in badge_text
            )

    def test_filter_by_active_discounts_shows_only_discounts(self, browser_page: Page):
        """Clicking Active Discounts pill filters catalog strictly to ongoing discounts & student vouchers."""
        _require_active_offers()
        browser_page.query_selector("#tierPillDiscount").click()
        browser_page.wait_for_timeout(300)

        visible_cards = browser_page.query_selector_all("#offersGrid .primer-card")
        assert len(visible_cards) > 0, "Must have visible cards for Active Discounts"

        card_badges = [c.inner_text() for c in visible_cards]
        for badge_text in card_badges:
            assert (
                "🏷️ Active Discount" in badge_text
                or "Discount" in badge_text
                or "Voucher" in badge_text
                or "Student" in badge_text
            )

    def test_filter_by_skill_badges_shows_only_badges(self, browser_page: Page):
        """Clicking Always-Free Courses and Badges pill filters catalog to digital badges and courses."""
        _require_active_offers()
        browser_page.query_selector("#tierPillBadge").click()
        browser_page.wait_for_timeout(300)

        visible_cards = browser_page.query_selector_all("#offersGrid .primer-card")
        assert len(visible_cards) > 0, "Must have visible cards for Always-Free Courses and Badges"

        card_badges = [c.inner_text() for c in visible_cards]
        for badge_text in card_badges:
            assert "Always-Free Course or Badge" in badge_text or "Badge" in badge_text or "Lab" in badge_text


class TestProofButtonClickabilityAndModalContent:
    """
    Verifies the details modal and screenshot buttons.
    Every card has a Details button (data-details-id). A Screenshot button (data-proof-id)
    exists only for offers that have a real captured screenshot.
    """

    def test_screenshot_buttons_exist_only_for_offers_with_real_screenshots(self, browser_page: Page):
        """No card may offer a screenshot for an offer whose has_proof flag is false."""
        browser_page.query_selector("#tierPillAll").click()
        browser_page.wait_for_timeout(300)

        with_proof = set(browser_page.evaluate("offersData.filter(o => o.has_proof).map(o => o.id)"))
        without_proof = set(browser_page.evaluate("offersData.filter(o => !o.has_proof).map(o => o.id)"))
        assert without_proof, "Test data must include at least one offer without a screenshot"

        proof_ids = {b.get_attribute("data-proof-id") for b in browser_page.query_selector_all("button[data-proof-id]")}
        assert proof_ids <= with_proof, f"Screenshot buttons rendered for offers without one: {proof_ids - with_proof}"
        assert not (proof_ids & without_proof)

    def test_details_modal_for_offer_without_screenshot_says_so(self, browser_page: Page):
        """Opening the modal for an offer with no screenshot must not load an image and must say none exists."""
        target_id = browser_page.evaluate("(offersData.find(o => !o.has_proof) || {}).id")
        assert target_id, "Test data must include at least one offer without a screenshot"

        browser_page.evaluate("id => openProofModal(id)", target_id)
        browser_page.wait_for_timeout(200)
        modal = browser_page.query_selector("#proofModal")
        assert modal is not None and modal.is_visible()

        img = browser_page.query_selector("#proofModalImage")
        assert not img.is_visible(), "No image may be shown for an offer without a screenshot"
        fallback_text = browser_page.inner_text("#proofModalFallback")
        assert "No screenshot has been captured" in fallback_text
        assert "No screenshot captured" in browser_page.inner_text("#proofModalCapturedAt")

        browser_page.query_selector("#closeProofModalBtn").click()
        browser_page.wait_for_timeout(200)
        assert not modal.is_visible()

    def test_proof_buttons_in_grid_open_modal_with_correct_data(self, browser_page: Page):
        """Every screenshot button in Grid view must open the lightbox with the real title and screenshot path."""
        # Reset to all
        browser_page.query_selector("#tierPillAll").click()
        browser_page.wait_for_timeout(300)

        proof_buttons = browser_page.query_selector_all("#offersGrid button[data-proof-id]")
        active_with_proof = browser_page.evaluate("offersData.filter(o => o.status === 'Active' && o.has_proof).length")
        if active_with_proof == 0:
            # Nothing currently Active has a real screenshot, so the grid must show no screenshot buttons.
            assert len(proof_buttons) == 0
            return
        assert len(proof_buttons) > 0, "Must find screenshot buttons with data-proof-id attribute"

        # Test first 5 cards thoroughly
        for i in range(min(5, len(proof_buttons))):
            btn = proof_buttons[i]
            target_id = btn.get_attribute("data-proof-id")
            assert target_id, "Button must have a non-empty data-proof-id"

            btn.scroll_into_view_if_needed()
            btn.click()
            browser_page.wait_for_timeout(200)

            modal = browser_page.query_selector("#proofModal")
            assert modal is not None and modal.is_visible(), (
                f"Modal must be visible after clicking button {i} ({target_id})"
            )

            # Verify title is populated and not empty
            title = browser_page.inner_text("#proofModalTitle")
            assert len(title) > 3, f"Modal title must be populated for {target_id}"

            # Verify image src contains target_id
            img_src = browser_page.get_attribute("#proofModalImage", "src")
            assert target_id in img_src or "screenshots" in img_src, f"Image src '{img_src}' must match {target_id}"

            # Verify tier label is populated
            tier = browser_page.inner_text("#proofModalTier")
            assert any(
                t in tier
                for t in [
                    "Time-Limited Free Exam Offer",
                    "Discounts and Student-Only Offer",
                    "Always-Free Course or Badge",
                ]
            ), f"Invalid tier label '{tier}'"

            # Verify candidate eligibility is populated
            elig = browser_page.inner_text("#proofModalEligibility")
            assert len(elig) > 0, f"Candidate eligibility must be populated for {target_id}"

            # Verify full-res link
            full_res_href = browser_page.get_attribute("#proofModalFullResLink", "href")
            assert full_res_href and ".png" in full_res_href, "Full-res link must target screenshot png"

            # Close via close button
            close_btn = browser_page.query_selector("#closeProofModalBtn")
            assert close_btn is not None and close_btn.is_visible()
            close_btn.click()
            browser_page.wait_for_timeout(200)

            assert not modal.is_visible(), "Modal must be hidden after clicking close button"

    def test_details_modal_shows_policy_note_without_fake_fingerprint(self, browser_page: Page):
        """Opening Details modal must display policy note & quoted source and no fake fingerprints or savings."""
        _require_active_offers()
        details_btn = browser_page.query_selector("#offersGrid button[data-details-id]")
        assert details_btn is not None, "Every card must provide a Details button"
        details_btn.scroll_into_view_if_needed()
        details_btn.click()
        browser_page.wait_for_timeout(200)

        modal_text = browser_page.inner_text("#proofModal")
        assert "Policy Note & Quoted Source" in modal_text
        assert "Expected checkout balance:" in modal_text
        assert "SHA-256 Fingerprint:" not in modal_text
        assert "curl -sI" not in modal_text
        assert "Tuition Saved:" not in modal_text
        assert "Waiver Status:" not in modal_text

        browser_page.query_selector("#closeProofModalBtn").click()
        browser_page.wait_for_timeout(200)

    def test_proof_modal_closes_on_escape_key(self, browser_page: Page):
        """Opening modal and pressing Escape key must close it cleanly."""
        _require_active_offers()
        btn = browser_page.query_selector("#offersGrid button[data-details-id]")
        assert btn is not None, "Every grid card must have a Details button"
        btn.scroll_into_view_if_needed()
        btn.click()
        browser_page.wait_for_timeout(200)

        modal = browser_page.query_selector("#proofModal")
        assert modal.is_visible(), "Modal must be open"

        browser_page.keyboard.press("Escape")
        browser_page.wait_for_timeout(200)
        assert not modal.is_visible(), "Modal must be closed after pressing Escape"

    def test_proof_modal_closes_on_backdrop_click(self, browser_page: Page):
        """Clicking outside the modal content (on the backdrop) must close it."""
        _require_active_offers()
        btn = browser_page.query_selector("#offersGrid button[data-details-id]")
        assert btn is not None, "Every grid card must have a Details button"
        btn.scroll_into_view_if_needed()
        btn.click()
        browser_page.wait_for_timeout(200)

        modal = browser_page.query_selector("#proofModal")
        assert modal.is_visible(), "Modal must be open"

        # Click top-left edge of the modal backdrop
        browser_page.mouse.click(10, 10)
        browser_page.wait_for_timeout(200)
        assert not modal.is_visible(), "Modal must be closed after clicking backdrop"

    def test_table_view_proof_buttons_clickable(self, browser_page: Page):
        """Screenshot buttons in Table/List view, where present, must be clickable and open the modal."""
        _require_active_offers()
        # Switch to list view
        browser_page.query_selector("#viewBtnList").click()
        browser_page.wait_for_timeout(300)

        table_proof_btns = browser_page.query_selector_all("#offersTableBody button[data-proof-id]")
        active_with_proof = browser_page.evaluate("offersData.filter(o => o.status === 'Active' && o.has_proof).length")
        if active_with_proof == 0:
            assert len(table_proof_btns) == 0, "No screenshot buttons may render without real screenshots"
            assert "No screenshot" in browser_page.inner_text("#offersTableBody")
            return
        assert len(table_proof_btns) > 0, "Must have screenshot buttons in table view"

        first_btn = table_proof_btns[0]
        first_btn.scroll_into_view_if_needed()
        first_btn.click()
        browser_page.wait_for_timeout(200)

        modal = browser_page.query_selector("#proofModal")
        assert modal.is_visible(), "Modal must open when clicking proof button in Table view"

        browser_page.keyboard.press("Escape")
        browser_page.wait_for_timeout(200)
        assert not modal.is_visible()

        # Switch back to grid view
        browser_page.query_selector("#viewBtnGrid").click()
        browser_page.wait_for_timeout(200)


class TestNavigationAndTabs:
    """Verifies tab switching and keyboard hotkeys."""

    def test_tab_switching_navigation(self, browser_page: Page):
        """Clicking tabs must switch between Vouchers, Vendor Engineering News, and Where & How Vouchers Are Applied sections."""
        # Switch to Vendor Engineering News
        browser_page.query_selector("#tabBtnNews").click()
        browser_page.wait_for_timeout(300)
        assert browser_page.is_visible("#newsSection"), "News section must be visible"
        assert not browser_page.is_visible("#vouchersSection"), "Vouchers section must be hidden"

        # Switch to Where & How Vouchers Are Applied (Checkout Guide)
        browser_page.query_selector("#tabBtnRedemption").click()
        browser_page.wait_for_timeout(300)
        assert browser_page.is_visible("#redemptionSection"), "Redemption section must be visible"
        assert not browser_page.is_visible("#newsSection"), "News section must be hidden"

        # Switch back to Vouchers
        browser_page.query_selector("#tabBtnVouchers").click()
        browser_page.wait_for_timeout(300)
        assert browser_page.is_visible("#vouchersSection"), "Vouchers section must be visible"

    def test_numeric_hotkeys_navigation(self, browser_page: Page):
        """Pressing 1, 2, 3 must switch tabs."""
        browser_page.keyboard.press("Escape")
        browser_page.wait_for_timeout(100)

        browser_page.keyboard.press("2")
        browser_page.wait_for_timeout(200)
        assert browser_page.is_visible("#newsSection")

        browser_page.keyboard.press("3")
        browser_page.wait_for_timeout(200)
        assert browser_page.is_visible("#redemptionSection")

        browser_page.keyboard.press("1")
        browser_page.wait_for_timeout(200)
        assert browser_page.is_visible("#vouchersSection")
