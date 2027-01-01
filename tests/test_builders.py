"""
Unit and integration tests for modular src.builders package and src.builder facade.
Consolidated Logical Invariant Suite:
Tests theme engine, client bundle, readme builder, html builder, and orchestrator.
"""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from pathlib import Path

import src.builder as legacy_builder
import src.builders as builders_pkg
from src.builders.client_bundle import generate_client_bundle
from src.builders.html_builder import generate_web_dashboard
from src.builders.readme_builder import (
    format_4_timezones,
    generate_readme,
)
from src.builders.theme_engine import (
    DEFAULT_THEME,
    THEMES,
    generate_css_variables,
    generate_theme_dropdown_options,
    generate_zero_foit_script,
    get_theme_by_id,
    get_theme_json,
)

# ==============================================================================
# 1. Theme Engine Tests
# ==============================================================================


class TestThemeEngine:
    def test_theme_engine_palettes_and_composition_invariants(self):
        """Theme engine must export exactly 2 canonical themes: GitHub Dark (default) and GitHub Light."""
        assert len(THEMES) == 2
        assert DEFAULT_THEME == "github-dark"
        theme_ids = [t["id"] for t in THEMES]
        assert set(theme_ids) == {"github-dark", "github-light"}, "Theme IDs must be github-dark and github-light"
        assert DEFAULT_THEME in theme_ids

        light_themes = [t for t in THEMES if t["type"] == "light"]
        dark_themes = [t for t in THEMES if t["type"] == "dark"]
        assert len(light_themes) == 1, "Must have exactly 1 light theme"
        assert len(dark_themes) == 1, "Must have exactly 1 dark theme"

        required_keys = {"id", "name", "type", "dot", "meta", "vars"}
        required_css_tokens = {
            "--canvas-default",
            "--canvas-subtle",
            "--fg-default",
            "--fg-muted",
            "--border-default",
            "--accent-fg",
            "--accent-subtle",
        }
        for theme in THEMES:
            assert required_keys.issubset(theme.keys()), f"Missing keys in theme {theme['id']}"
            assert theme["type"] in ("light", "dark")
            assert theme["dot"].startswith("#") or theme["dot"].startswith("rgb")
            css_keys = set(theme["vars"].keys())
            assert required_css_tokens.issubset(css_keys), f"Missing CSS tokens in theme {theme['id']}"

        # get_theme_by_id and fallback
        assert get_theme_by_id("github-dark")["type"] == "dark"
        assert get_theme_by_id("github-light")["type"] == "light"
        assert get_theme_by_id("non-existent-theme-xyz")["id"] == DEFAULT_THEME

    def test_theme_engine_code_generation_invariants(self):
        """CSS variables, zero-FOIT script, dropdown HTML, and theme tokens must be valid."""
        css = generate_css_variables()
        assert ":root" in css
        assert f"[data-theme='{DEFAULT_THEME}']" in css
        for theme in THEMES:
            assert f"[data-theme='{theme['id']}']" in css
            assert "--canvas-default" in css

        script = generate_zero_foit_script()
        assert "<script>" in script and "</script>" in script and "certpulse_theme" in script
        assert "document.documentElement.setAttribute('data-theme'" in script

        dropdown_html = generate_theme_dropdown_options()
        assert '<option value="github-dark" selected>' in dropdown_html
        for theme in THEMES:
            assert f'value="{theme["id"]}"' in dropdown_html

    def test_theme_engine_clean_enterprise_tokens_and_no_theatrics(self):
        """Theme CSS must provide clean GitHub tokens without cyber-cursor theatrics."""
        css = generate_css_variables()
        assert "--btn-primary-bg" in css
        assert "--btn-default-bg" in css
        assert ".cyber-cursor-dot" not in css
        assert ".cyber-cursor-ring" not in css


# ==============================================================================
# 2. Client Bundle Tests
# ==============================================================================


class TestClientBundle:
    def test_client_bundle_rendering_and_injection_invariants(self):
        """Bundle must define grid/table/news/guide/modal routines and XSS sanitizers."""
        js = generate_client_bundle()
        assert isinstance(js, str) and len(js) > 1000

        required_functions = [
            "function escapeHtml",
            "function escapeJs",
            "function sanitizeUrl",
            "function renderGridView",
            "function renderTableView",
            "function renderRedemptionMatrix",
            "function renderNews",
            "function openProofModal",
            "function closeProofModal",
        ]
        for fn in required_functions:
            assert fn in js, f"Missing routine: {fn}"

        for dom_id in ["proofModal", "proofModalTitle", "proofModalPolicyCard", "proofModalImage", "closeProofModalBtn"]:
            assert dom_id in js, f"Missing modal DOM ID reference: {dom_id}"

        # Self-contained bundle uses embedded JSON <script id="certpulse-data"> in HTML template
        assert 'document.getElementById("certpulse-data")' in js
        assert 'document.getElementById("certpulse-news-data")' in js

    def test_client_bundle_uses_policy_note_without_theatrical_effects(self):
        """Client bundle must prefer policy_note over legacy keys and omit cyber-cursor or fake audio/ping code."""
        js = generate_client_bundle()
        assert "offer.policy_note" in js
        assert "initCyberCursor" not in js
        assert "cyber-cursor-dot" not in js
        assert "AudioContext" not in js
        assert "manualPingOracle" not in js


# ==============================================================================
# 3. Readme Builder Tests
# ==============================================================================


class TestReadmeBuilder:
    def test_readme_timezone_formatting_invariants(self):
        """format_4_timezones must format UTC, EST/EDT, IST, and CET/CEST gracefully."""
        res = format_4_timezones("2026-10-23T12:00:00Z")
        assert "UTC" in res["utc"] and "IST" in res["ist"] and "ticker" in res

        for invalid in ["", None, "not-a-valid-iso-date"]:
            fallback = format_4_timezones(invalid)
            assert isinstance(fallback, dict) and "utc" in fallback

    def test_readme_timezone_fallback_when_zoneinfo_missing(self, monkeypatch):
        """format_4_timezones must use fallback offsets if ZoneInfo raises on bare OS."""
        from zoneinfo import ZoneInfoNotFoundError

        def mock_zoneinfo_fail(key):
            raise ZoneInfoNotFoundError(f"Mocked missing timezone: {key}")

        monkeypatch.setattr("src.builders.readme_builder.ZoneInfo", mock_zoneinfo_fail)

        res = format_4_timezones("2026-10-23T12:00:00Z")
        assert "UTC" in res["utc"]
        assert "IST" in res["ist"]
        assert "EST" in res["et"]
        assert "CET" in res["cet"]
        assert "ticker" in res
        assert "banner" in res

    def test_readme_builder_generation_and_escaping_invariants(self):
        """generate_readme must produce valid Markdown, handle empty datasets, and escape pipes."""
        offers = [
            {
                "id": "ms-ai-900",
                "title": "Microsoft AI-900 Free Voucher",
                "provider": "Microsoft",
                "credential_tier": "proctored_exam",
                "offer_type": "free_voucher",
                "value_usd": 99.0,
                "verified": True,
                "status": "Active",
                "valid_until": "2026-12-31T23:59:59Z",
                "proctoring_type": "pearson_vue",
                "exam_code": "AI-900",
                "url": "https://learn.microsoft.com",
                "proof_url": "docs/screenshots/ms-ai-900.png",
                "requirements": "Complete Cloud Skills Challenge",
                "tags": ["AI", "Cloud"],
                "steps_to_claim": ["Sign up", "Complete challenge"],
            }
        ]
        news = [
            {
                "id": "news-1",
                "title": "Microsoft launches new AI challenge",
                "date": "2026-10-23",
                "source": "Microsoft Learn",
                "summary": "Free vouchers",
                "url": "https://learn.microsoft.com",
            }
        ]
        md = generate_readme(offers, news, "2026-10-23T12:00:00Z")
        assert "CertPulse" in md and "Microsoft AI-900 Free Voucher" in md

        # No aggregate "value saved" figure and no invented voucher codes are rendered
        assert "Total Value Saved" not in md and "Total Financial Value" not in md
        assert "Voucher / Promo Code" not in md and "AUTO_APPLIED" not in md

        # Empty datasets still render the summary table
        assert "| **Active Offers** | **0** |" in generate_readme([], [], "")

        # Pipe escaping
        pipe_offer = [
            {
                "id": "sparse-offer",
                "title": "Sparse Offer | With Pipes",
                "provider": "Unknown",
                "credential_tier": "skill_badge_lab",
                "offer_type": "free_tier",
                "value_usd": None,
                "verified": False,
                "status": "Expired",
                "valid_until": None,
                "proctoring_type": "unproctored_assessment",
                "exam_code": None,
                "url": "https://example.com",
                "proof_url": None,
                "requirements": None,
                "tags": None,
                "steps_to_claim": None,
            }
        ]
        pipe_md = generate_readme(pipe_offer, [], "2026-10-23T12:00:00Z")
        assert "Sparse Offer &#124; With Pipes" in pipe_md or "Sparse Offer \\| With Pipes" in pipe_md


# ==============================================================================
# 4. HTML Builder Tests
# ==============================================================================


class TestHtmlBuilder:
    def test_html_builder_structure_and_xss_protection_invariants(self):
        """generate_web_dashboard must render required containers and neutralize XSS payloads."""
        html = generate_web_dashboard([], [], "2026-10-23T12:00:00Z")
        assert "<!DOCTYPE html>" in html and '<html lang="en"' in html
        assert 'id="proofModal"' in html
        for container in [
            "vouchersSection",
            "newsSection",
            "redemptionSection",
            "offersGrid",
            "offersTableContainer",
        ]:
            assert f'id="{container}"' in html

        # XSS protection
        malicious = [
            {
                "id": "xss-test",
                "title": "<script>alert('XSS')</script>",
                "provider": "Hacker",
                "credential_tier": "proctored_exam",
                "offer_type": "free_voucher",
                "value_usd": 100.0,
                "verified": True,
                "status": "active",
                "valid_until": "2026-12-31T23:59:59Z",
                "proctoring_type": "pearson_vue",
                "url": "https://example.com",
            }
        ]
        xss_html = generate_web_dashboard(malicious, [], "2026-10-23T12:00:00Z")
        assert "<script>alert('XSS')</script>" not in xss_html

    def test_html_builder_no_cdn_no_theatrics(self):
        """Self-contained dashboard must omit external Tailwind CDN, cyber-cursor, and removed bloat containers."""
        html = generate_web_dashboard([], [], "2026-10-23T12:00:00Z")
        assert "cdn.tailwindcss.com" not in html
        assert "cyber-cursor-dot" not in html
        assert "cyber-cursor-ring" not in html
        assert "ANIMATED SVG MICRO-INTERACTIONS LABORATORY" not in html
        assert "SYNERGY QUEST PATHWAY" not in html
        assert "SHA-256 Fingerprint:" not in html
        assert "curl -sI" not in html
        assert "TRUTH ORACLE SPEC SHEET" not in html
        assert 'id="certpulse-data"' in html
        assert 'id="certpulse-news-data"' in html
        assert 'id="proofModalEligibility"' in html
        assert 'id="proofModalFullResLink"' in html
        assert 'id="proofModalPolicyCard"' in html

    def test_client_bundle_saved_offers_and_no_stubs(self):
        """Client bundle must implement localStorage saved list, quoted policy display, and zero stubs."""
        js = generate_client_bundle()
        assert "certpulse_checked_offers" in js
        assert "function isOfferTracked(id)" in js
        assert "window.toggleOfferChecked = function toggleOfferChecked(id)" in js
        assert "Policy Note" in js or "policy_note" in js
        assert "VERIFIED CLAIM" not in js
        assert "proofModalFullResLink" in js
        assert "SHA-256 Fingerprint:" not in js
        assert "curl -sI" not in js
        assert "TRUTH ORACLE SPEC SHEET" not in js
        assert "function toggleOfferChecked() {}" not in js
        assert "toggleLockState" not in js


# ==============================================================================
# 5. Package and Facade Backward-Compatibility Tests
# ==============================================================================


class TestPackageAndFacade:
    def test_package_and_facade_parity_invariants(self):
        """src.builders and src.builder must export matching core symbols and calculation strings."""
        core_symbols = [
            "build_all",
            "generate_readme",
            "generate_web_dashboard",
            "THEMES",
            "DEFAULT_THEME",
            "generate_css_variables",
            "generate_zero_foit_script",
            "generate_theme_dropdown_options",
            "generate_client_bundle",
            "format_4_timezones",
            "load_offers",
            "load_news",
        ]
        for sym in core_symbols:
            assert hasattr(builders_pkg, sym), f"src.builders missing {sym}"
            assert hasattr(legacy_builder, sym), f"src.builder missing {sym}"

        content = Path("src/builder.py").read_text(encoding="utf-8")
        assert "len(active_offers)" in content or "len(offers)" in content
        assert "len(active_proctored)" in content

    def test_build_all_execution_and_custom_paths_invariants(self):
        """build_all must write valid README and index.html to specified paths."""
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp_readme = Path(tmpdir) / "README_TEST.md"
            tmp_html = Path(tmpdir) / "index_test.html"
            res = builders_pkg.build_all(readme_path=tmp_readme, html_path=tmp_html)
            assert res is True
            assert tmp_readme.exists() and tmp_html.exists()
            assert len(tmp_readme.read_text(encoding="utf-8")) > 500
            assert len(tmp_html.read_text(encoding="utf-8")) > 1000

    def test_cli_execution_parity_invariants(self):
        """CLI invocations for src.builder and src.builders must both return 0."""
        for mod in ["src.builder", "src.builders"]:
            result = subprocess.run([sys.executable, "-m", mod], capture_output=True, text=True, check=False)
            assert result.returncode == 0
            assert "[OK] Successfully built" in result.stdout


def test_readme_shows_quoted_source_and_never_duplicates_an_offer():
    """Active rows show the quoted vendor sentence, and each active offer is listed in exactly one table."""
    from src.builders.readme_builder import generate_readme

    def offer(oid, tier, evidence):
        pn = {
            "policy_type": "verified_100pct_free",
            "source_name": "Vendor",
            "source_url": "https://v.example/",
        }
        if evidence:
            pn.update(
                reviewed_by="A. Maintainer",
                reviewed_on="2026-11-16",
                evidence_url="https://v.example/terms",
                evidence_quote="The exam is free until 31 December.",
            )
        return {
            "id": oid,
            "title": f"Title {oid}",
            "platform": "Vendor",
            "certification_name": f"Cert {oid}",
            "status": "Active",
            "credential_tier": tier,
            "seasonality": "periodic_challenge_wave" if tier == "proctored_exam" else "evergreen",
            "url": f"https://v.example/{oid}",
            "policy_note": pn,
        }

    md = generate_readme(
        {"offers": [offer("exam-a", "proctored_exam", True), offer("badge-b", "skill_badge_lab", False)]},
        {"news": []},
    )
    top = md.split("<details>")[0]
    assert '"The exam is free until 31 December."' in top
    assert "Verified by A. Maintainer on 2026-11-16" in top
    assert "No quoted source recorded" in top
    assert top.count("| Cert exam-a |") == 1
    assert top.count("| Cert badge-b |") == 1


def test_readme_says_so_when_nothing_is_active():
    from src.builders.readme_builder import generate_readme

    md = generate_readme({"offers": []}, {"news": []})
    assert md.count("Nothing is listed here right now") == 3
    assert "Tier 1A" not in md


def test_closed_offers_publish_no_steps_or_prices():
    """An offer that is not Active must not show how to claim it, what it costs, or who can get it."""
    from src.builders.html_builder import minify_offer_for_client

    offer = {
        "id": "x",
        "title": "X",
        "status": "Registrations Closed",
        "claim_steps": "Paste the voucher.",
        "redemption_guide": {"instructions": ["Paste the voucher."]},
        "cart_balance_verified": "$0.00 expected",
        "eligibility": "Everyone",
    }
    assert "$0.00" not in str(minify_offer_for_client(offer))
    assert not {"claim_steps", "redemption_guide", "eligibility"} & set(minify_offer_for_client(offer))
    assert minify_offer_for_client({**offer, "status": "Active"})["claim_steps"] == "Paste the voucher."
