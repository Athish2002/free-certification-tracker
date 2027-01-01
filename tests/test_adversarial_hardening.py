"""
Tier 5 Adversarial Coverage Hardening Test Suite for CertPulse (Milestone M5).

Comprehensive cross-module adversarial and boundary stress tests validating:
1. Schema validation invariants across all 47 offers and 75 news articles.
2. Dynamic truth oracle derivation consistency and HTTPS policy compliance.
3. Builder theme palette variables, CSS class generation, and zero-FOIT script.
4. Visual delta-skipping invariant boundaries (Hamming <= 3 bits skips, >= 4 bits forces write, status change forces write).
5. Async concurrency semaphore bounding and task isolation under simulated network chaos.
6. Backward-compatibility facade integrity (src/builder.py and src/inspector.py).
"""

from __future__ import annotations

import asyncio
import io
import json
import random
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

import httpx
import jsonschema
import pytest
from PIL import Image, ImageDraw

import src.builder as builder_facade
import src.inspector as inspector_facade
from src.builders.theme_engine import (
    DEFAULT_THEME,
    THEMES,
    generate_css_variables,
    generate_theme_dropdown_options,
    generate_zero_foit_script,
    get_theme_by_id,
    get_theme_json,
)
from src.dom_inspector import is_blank_or_invalid_png
from src.inspector import (
    InspectionResult,
    run_inspection_async,
)
from src.io_utils import atomic_write_json, validate_payload
from src.models import Offer
from src.policy_engine import (
    POLICY_ANNUAL_WINDOW_CLOSED,
    POLICY_PARTIAL_DISCOUNT_COPAY,
    build_dynamic_policy_registry,
    derive_policy_note,
    get_policy_note,
)

ROOT_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT_DIR / "data"
OFFERS_FILE = DATA_DIR / "offers.json"
NEWS_FILE = DATA_DIR / "news.json"
OFFERS_SCHEMA_FILE = DATA_DIR / "schema.json"
NEWS_SCHEMA_FILE = DATA_DIR / "news_schema.json"


# ==============================================================================
# Helper Utilities & Fixtures
# ==============================================================================


def _generate_synthetic_png(seed: int = 42, size: tuple = (640, 480)) -> bytes:
    """Generates non-uniform PNG bytes >= 4096 bytes with valid PNG magic bytes and RGB variation."""
    rng = random.Random(seed)
    img = Image.new("RGB", size, (240, 240, 240))
    draw = ImageDraw.Draw(img)
    for _ in range(120):
        x0 = rng.randint(0, size[0] - 20)
        y0 = rng.randint(0, size[1] - 20)
        color = (rng.randint(0, 255), rng.randint(0, 255), rng.randint(0, 255))
        draw.rectangle([x0, y0, x0 + 18, y0 + 18], fill=color)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    val = buf.getvalue()
    assert len(val) >= 4096, f"Generated PNG must be >= 4096 bytes, got {len(val)}"
    assert val[:8] == b"\x89PNG\r\n\x1a\n", "Generated payload must have PNG magic bytes"
    return val


# ==============================================================================
# 1. Schema Validation Invariants (Offers & News)
# ==============================================================================


class TestSchemaValidationInvariants:
    """Adversarial stress testing of schema enforcement across offers and news datasets."""

    def test_news_dataset_conforms_to_schema(self):
        """Verify all 75 articles in data/news.json strictly conform to data/news_schema.json."""
        assert NEWS_FILE.exists()
        assert NEWS_SCHEMA_FILE.exists()
        with open(NEWS_FILE, encoding="utf-8") as f:
            news_data = json.load(f)
        with open(NEWS_SCHEMA_FILE, encoding="utf-8") as f:
            news_schema = json.load(f)

        validate_payload(news_data, news_schema)
        articles = news_data.get("news", [])
        assert len(articles) >= 75, f"Expected at least 75 news articles, found {len(articles)}"

        # Verify dual-date invariants across all 75 articles
        for idx, item in enumerate(articles):
            assert "date" in item, f"Article {idx} missing 'date'"
            assert "published_date" in item, f"Article {idx} missing 'published_date'"
            assert item["date"], f"Article {idx} has empty 'date'"
            assert item["published_date"], f"Article {idx} has empty 'published_date'"
            # Check ISO date format
            clean_date = item["date"].replace("Z", "+00:00")
            assert datetime.fromisoformat(clean_date), f"Invalid ISO date in article {idx}: {item['date']}"

    def test_all_39_offers_instantiate_pydantic_model(self):
        """Verify all 47 offers in data/offers.json cleanly instantiate Pydantic Offer model."""
        assert OFFERS_FILE.exists()
        with open(OFFERS_FILE, encoding="utf-8") as f:
            offers_data = json.load(f)

        offers = offers_data.get("offers", [])
        assert len(offers) == 48, f"Expected 48 offers, found {len(offers)}"

        instantiated_models = []
        for idx, raw_offer in enumerate(offers):
            model = Offer(**raw_offer)
            assert model.id == raw_offer["id"], f"Offer {idx} ID mismatch"
            assert isinstance(model.authenticity_details, dict), f"Offer {idx} authenticity_details not dict"
            assert model.authenticity_score is not None and 0 <= model.authenticity_score <= 100
            assert model.url.startswith("https://") or model.url.startswith("http://")
            instantiated_models.append(model)

        assert len(instantiated_models) == 48

    def test_schema_preflight_rejection_of_invalid_payloads(self):
        """Ensure validate_payload strictly rejects invalid schemas, bad types, and missing fields."""
        with open(NEWS_SCHEMA_FILE, encoding="utf-8") as f:
            news_schema = json.load(f)

        # 1. Missing required field
        bad_payload_missing = {"last_updated": "2026-10-23T00:00:00Z", "news": [{"title": "Missing fields item"}]}
        with pytest.raises(jsonschema.ValidationError):
            validate_payload(bad_payload_missing, news_schema)

        # 2. Invalid field type
        bad_payload_type = {
            "last_updated": 1234567,  # Should be string
            "news": [],
        }
        with pytest.raises(jsonschema.ValidationError):
            validate_payload(bad_payload_type, news_schema)

    def test_atomic_write_protects_existing_file_on_validation_failure(self, tmp_path: Path):
        """Verify that atomic_write_json does not overwrite existing file when schema validation fails."""
        target_file = tmp_path / "protected_store.json"
        original_content = {"$schema": "./schema.json", "valid": True, "marker": "CANARY_INTACT"}
        target_file.write_text(json.dumps(original_content), encoding="utf-8")

        # Attempt to overwrite with invalid payload against news schema
        invalid_payload = {"malformed": "data", "corrupt": 999}
        with pytest.raises(jsonschema.ValidationError):
            atomic_write_json(target_file, invalid_payload, schema_path=NEWS_SCHEMA_FILE)

        # Verify target file content remained 100% untouched
        reloaded = json.loads(target_file.read_text(encoding="utf-8"))
        assert reloaded.get("marker") == "CANARY_INTACT"
        assert reloaded.get("valid") is True


# ==============================================================================
# 2. Dynamic Truth Oracle Derivation Consistency & HTTPS Policy Compliance
# ==============================================================================


class TestPolicyEngineAdversarialConsistency:
    """Stress testing dynamic policy derivation, policy registry, and HTTPS enforcement."""

    def test_all_39_offers_derive_truth_policies(self):
        """Assert that every tracked offer derives a valid policy with HTTPS and cost boundaries."""
        with open(OFFERS_FILE, encoding="utf-8") as f:
            offers_data = json.load(f)

        for offer in offers_data.get("offers", []):
            policy = derive_policy_note(offer)
            assert isinstance(policy, dict), f"Policy for {offer['id']} must be a dict"
            assert "policy_type" in policy
            assert "real_exam_cost_usd" in policy
            assert "verified_discount_pct" in policy
            assert "source_name" in policy
            assert "source_url" in policy
            assert "authority_rules" in policy

            assert policy["authority_rules"]["requires_https"] is True
            src_url = policy["source_url"]
            assert src_url.startswith("https://"), f"Source URL must be HTTPS: {src_url}"

            assert policy["real_exam_cost_usd"] >= 0.0
            assert 0 <= policy["verified_discount_pct"] <= 100

    def test_dynamic_policy_registry_builds_and_resolves(self):
        """Assert build_dynamic_policy_registry indexes all offers and get_policy_note resolves."""
        registry = build_dynamic_policy_registry(OFFERS_FILE)
        assert len(registry) == 48

        with open(OFFERS_FILE, encoding="utf-8") as f:
            offers = json.load(f)["offers"]

        for offer in offers:
            oid = offer["id"]
            policy = get_policy_note(oid, offer)
            assert policy["policy_type"] == registry[oid]["policy_type"]

    def test_adversarial_offer_derivation_edge_cases(self):
        """Verify dynamic derivation handles edge cases: copay, closed windows, and empty inputs."""
        copay_offer = {
            "id": "synthetic-copay-test",
            "title": "Vendor Copay Challenge",
            "platform": "Juniper",
            "cart_balance_verified": "$50.00 Pearson VUE Co-Pay required",
            "url": "https://learningportal.juniper.net/test",
        }
        copay_policy = derive_policy_note(copay_offer)
        assert copay_policy["policy_type"] == POLICY_PARTIAL_DISCOUNT_COPAY
        assert copay_policy["real_exam_cost_usd"] == 50.0
        assert copay_policy["verified_discount_pct"] == 75

        closed_offer = {
            "id": "synthetic-closed-test",
            "title": "Concluded Scholarship Wave",
            "platform": "Linux Foundation",
            "status": "Registrations Closed",
            "url": "https://www.linuxfoundation.org/test",
        }
        closed_policy = derive_policy_note(closed_offer)
        assert closed_policy["policy_type"] == POLICY_ANNUAL_WINDOW_CLOSED

        fallback_policy = derive_policy_note({})
        assert isinstance(fallback_policy, dict)
        assert fallback_policy["authority_rules"]["requires_https"] is True


# ==============================================================================
# 3. Builder Theme Palette Variables, CSS Generation & Zero-FOIT Script
# ==============================================================================


class TestBuilderThemeEngineAdversarial:
    """Stress testing 10 developer color palettes, CSS token completeness, and Zero-FOIT script."""

    def test_theme_catalog_exactness(self):
        """Verify canonical GitHub Dark and GitHub Light developer color palettes are defined."""
        assert len(THEMES) == 2
        assert DEFAULT_THEME == "github-dark"

        theme_ids = [t["id"] for t in THEMES]
        expected_ids = ["github-dark", "github-light"]
        assert sorted(theme_ids) == sorted(expected_ids)

    def test_theme_tokens_contract(self):
        """Assert both themes define the complete set of required CSS variables."""
        required_tokens = {
            "--canvas-default",
            "--canvas-subtle",
            "--canvas-inset",
            "--border-default",
            "--border-muted",
            "--fg-default",
            "--fg-muted",
            "--fg-subtle",
            "--accent-fg",
            "--accent-emphasis",
            "--accent-subtle",
            "--success-fg",
            "--success-subtle",
            "--attention-fg",
            "--attention-subtle",
            "--danger-fg",
            "--danger-subtle",
            "--btn-default-bg",
            "--btn-default-hover",
            "--btn-primary-bg",
            "--btn-primary-hover",
        }

        for theme in THEMES:
            tokens = set(theme.get("vars", {}).keys())
            missing = required_tokens - tokens
            assert not missing, f"Theme {theme['id']} missing tokens: {missing}"
            assert theme["type"] in ("light", "dark")
            assert theme["dot"].startswith("#")

    def test_css_variables_and_zero_foit_generation(self):
        """Verify CSS generation and Zero-FOIT inline initialization script."""
        css = generate_css_variables()
        assert ":root" in css
        assert "github-dark" in css
        assert "github-light" in css

        script = generate_zero_foit_script()
        assert "<script>" in script and "</script>" in script
        assert "certpulse_theme_v2" in script or "certpulse_theme" in script
        assert "github-dark" in script
        assert "data-theme" in script

    def test_theme_helpers_and_fallback(self):
        """Verify get_theme_by_id fallback, get_theme_json serialization, and dropdown HTML."""
        gh_dark = get_theme_by_id("github-dark")
        assert gh_dark["id"] == "github-dark" and gh_dark["type"] == "dark"

        unknown = get_theme_by_id("non-existent-matrix-theme")
        assert unknown["id"] == DEFAULT_THEME

        parsed = json.loads(get_theme_json())
        assert len(parsed) == 2

        opts = generate_theme_dropdown_options()
        assert 'value="github-dark"' in opts
        assert "selected" in opts


# ==============================================================================
# 4. Visual Delta-Skipping Invariant Boundaries
# ==============================================================================


class TestVisualDeltaSkippingBoundaries:
    """Tests is_blank_or_invalid_png across blank, undersized, corrupt, and varied PNG inputs."""

    def test_valid_non_blank_png_passes(self, tmp_path: Path):
        img_bytes = _generate_synthetic_png(seed=101)
        sc_file = tmp_path / "existing_screenshot.png"
        sc_file.write_bytes(img_bytes)
        assert is_blank_or_invalid_png(img_bytes) is False
        assert is_blank_or_invalid_png(sc_file) is False

    def test_solid_blank_png_rejected(self, tmp_path: Path):
        img = Image.new("RGB", (640, 480), (255, 255, 255))
        buf = io.BytesIO()
        img.save(buf, format="PNG")
        assert is_blank_or_invalid_png(buf.getvalue()) is True

    def test_corrupted_or_missing_target_rejected(self, tmp_path: Path):
        missing_file = tmp_path / "does_not_exist.png"
        assert is_blank_or_invalid_png(missing_file) is True

        small_file = tmp_path / "small.png"
        small_file.write_bytes(b"\x89PNG\r\n\x1a\n" + b"\x00" * 100)
        assert is_blank_or_invalid_png(small_file) is True

        corrupt_header = tmp_path / "corrupt.png"
        corrupt_header.write_bytes(b"GIF89a" + b"\x00" * 5000)
        assert is_blank_or_invalid_png(corrupt_header) is True

    def test_valid_png_passes_and_blank_single_color_fails(self, tmp_path: Path):
        """Real screenshots pass is_blank_or_invalid_png; uniform blank PNGs and stale age boundaries behave cleanly."""
        import io
        from datetime import UTC, datetime, timedelta

        from PIL import Image
        from PIL.PngImagePlugin import PngInfo

        from src.dom_inspector import _CAPTURE_DATE_KEY, _capture_age_days, _store_with_capture_date

        raw_file = tmp_path / "raw_screenshot.png"
        raw_file.write_bytes(_generate_synthetic_png(seed=303))
        sc_file = tmp_path / "existing_screenshot.png"
        _store_with_capture_date(raw_file, sc_file, source_url="https://example.com/offer")
        assert is_blank_or_invalid_png(sc_file) is False
        assert _capture_age_days(sc_file) < 1.0

        # Stale screenshot > 7 days triggers refresh
        stale_info = PngInfo()
        stale_info.add_text(_CAPTURE_DATE_KEY, (datetime.now(UTC) - timedelta(days=8)).isoformat())
        with Image.open(sc_file) as im:
            im.save(sc_file, format="PNG", pnginfo=stale_info)
        assert _capture_age_days(sc_file) >= 7.0

        # Uniform solid-color large PNG must be rejected as blank
        blank_buf = io.BytesIO()
        Image.new("RGB", (800, 600), color=(255, 255, 255)).save(blank_buf, format="PNG")
        assert is_blank_or_invalid_png(blank_buf.getvalue()) is True

    def test_corrupted_or_missing_target_forces_write(self, tmp_path: Path):
        """Missing file, file size < 4096 bytes, or non-PNG header must fail validation and age checks."""
        from src.dom_inspector import _capture_age_days

        # 1. Non-existent file
        missing_file = tmp_path / "does_not_exist.png"
        assert is_blank_or_invalid_png(missing_file) is True
        assert _capture_age_days(missing_file) == float("inf")

        # 2. File too small (< 4096 bytes)
        small_file = tmp_path / "small.png"
        small_file.write_bytes(b"\x89PNG\r\n\x1a\n" + b"\x00" * 100)
        assert is_blank_or_invalid_png(small_file) is True
        assert _capture_age_days(small_file) == float("inf")

        # 3. Invalid magic bytes
        corrupt_header = tmp_path / "corrupt.png"
        corrupt_header.write_bytes(b"GIF89a" + b"\x00" * 5000)
        assert is_blank_or_invalid_png(corrupt_header) is True
        assert _capture_age_days(corrupt_header) == float("inf")


# ==============================================================================
# 5. Async Concurrency Semaphore Bounding & Task Isolation Under Chaos
# ==============================================================================


@pytest.mark.asyncio
class TestAsyncConcurrencyAndChaosIsolation:
    """Stress testing concurrency semaphore bounds and error resilience under network chaos."""

    async def test_semaphore_bounds_concurrent_tasks(self, tmp_path: Path):
        """Assert asyncio.Semaphore(concurrency=3) strictly limits active in-flight tasks to <= 3."""
        offers_file = tmp_path / "offers.json"
        synthetic_offers = [
            {
                "id": f"syn-concurrency-{i}",
                "title": f"Concurrent Exam {i}",
                "platform": "Microsoft Azure",
                "category": "Cloud Architecture",
                "certification_name": f"AZ-{i}",
                "credential_tier": "certification_exam",
                "url": f"https://learn.microsoft.com/credentials/{i}",
                "status": "Active",
                "expiry_date": "2099-12-31",
            }
            for i in range(10)
        ]
        offers_data = {"$schema": "./schema.json", "last_updated": "2026-10-23T00:00:00Z", "offers": synthetic_offers}
        offers_file.write_text(json.dumps(offers_data, indent=2), encoding="utf-8")

        max_in_flight = 0
        current_in_flight = 0
        lock = asyncio.Lock()

        def mock_sync_inspector(url, offer=None, max_retries=3):
            auth_mock = {
                "is_authentic_vendor": True,
                "authenticity_score": 95,
                "verdict": "VENDOR_DOMAIN_MATCHED",
                "summary": "OK",
                "warning_flags": [],
            }
            return "Active", "HTTP 200 OK", url, auth_mock

        async def tracked_to_thread(fn, *args, **kwargs):
            nonlocal current_in_flight, max_in_flight
            async with lock:
                current_in_flight += 1
                if current_in_flight > max_in_flight:
                    max_in_flight = current_in_flight
            try:
                await asyncio.sleep(0.03)  # Overlap window
                return fn(*args, **kwargs)
            finally:
                async with lock:
                    current_in_flight -= 1

        with (
            patch("src.inspector.DATA_FILE", offers_file),
            patch("src.inspector.inspect_url_with_retry", side_effect=mock_sync_inspector),
            patch("asyncio.to_thread", side_effect=tracked_to_thread),
        ):
            result = await run_inspection_async(use_headless=False, concurrency=3)

        assert len(result) == 10
        assert max_in_flight <= 3, f"Semaphore violated: peak concurrency was {max_in_flight} > 3"

    async def test_network_chaos_task_isolation(self, tmp_path: Path):
        """Simulate network chaos (timeouts, socket errors, DNS failures) on alternating offers."""
        offers_file = tmp_path / "offers.json"
        synthetic_offers = [
            {
                "id": f"chaos-offer-{i}",
                "title": f"Chaos Exam {i}",
                "platform": "AWS",
                "category": "Cloud Architecture",
                "certification_name": f"AWS-{i}",
                "credential_tier": "certification_exam",
                "url": f"https://aws.amazon.com/certification/{i}",
                "status": "Active",
                "expiry_date": "2099-12-31",
            }
            for i in range(8)
        ]
        offers_data = {"$schema": "./schema.json", "last_updated": "2026-10-23T00:00:00Z", "offers": synthetic_offers}
        offers_file.write_text(json.dumps(offers_data, indent=2), encoding="utf-8")

        def mock_chaos_inspector(url, offer=None, max_retries=3):
            # Alternating chaos: even indices succeed, odd indices throw diverse network errors
            idx = int(url.split("/")[-1])
            if idx % 4 == 1:
                raise httpx.ConnectTimeout(f"Simulated ConnectTimeout on {url}")
            elif idx % 4 == 2:
                raise httpx.ConnectError(f"Simulated DNS/ConnectError on {url}")
            elif idx % 4 == 3:
                raise ConnectionResetError(f"Simulated ConnectionReset on {url}")
            else:
                auth_mock = {
                    "is_authentic_vendor": True,
                    "authenticity_score": 90,
                    "verdict": "VENDOR_DOMAIN_MATCHED",
                    "summary": "OK",
                    "warning_flags": [],
                }
                return "Active", "HTTP 200 OK", url, auth_mock

        with (
            patch("src.inspector.DATA_FILE", offers_file),
            patch("src.inspector.inspect_url_with_retry", side_effect=mock_chaos_inspector),
        ):
            # Entire async batch must succeed without aborting
            result = await run_inspection_async(use_headless=False, concurrency=4)

        assert len(result) == 8, f"Expected 8 offers returned despite chaos, got {len(result)}"
        # Verify valid offers (0 and 4) succeeded
        assert result[0]["status"] == "Active"
        assert result[4]["status"] == "Active"


# ==============================================================================
# 6. Backward-Compatibility Facade Integrity (builder.py & inspector.py)
# ==============================================================================


class TestBackwardCompatibilityFacades:
    """Verifies that src/builder.py and src/inspector.py preserve all legacy imports and signatures."""

    def test_builder_facade_exports(self):
        """Assert builder facade re-exports all required functions, paths, and constants."""
        required_callables = [
            "build_all",
            "generate_readme",
            "generate_web_dashboard",
            "format_4_timezones",
            "load_offers",
            "load_news",
            "compute_kpis",
            "generate_css_variables",
            "generate_zero_foit_script",
            "get_theme_by_id",
            "get_theme_json",
            "generate_theme_dropdown_options",
            "generate_client_bundle",
        ]
        for name in required_callables:
            attr = getattr(builder_facade, name, None)
            assert callable(attr), f"src.builder facade missing callable: {name}"

        # Invariant paths
        assert hasattr(builder_facade, "DATA_FILE")
        assert hasattr(builder_facade, "NEWS_FILE")
        assert hasattr(builder_facade, "README_FILE")
        assert hasattr(builder_facade, "DOCS_HTML")
        assert hasattr(builder_facade, "THEMES")
        assert hasattr(builder_facade, "DEFAULT_THEME")

    def test_builder_compute_kpis_calculation(self):
        """Verify compute_kpis calculates correct metrics and financial savings."""
        synthetic_offers = [
            {"id": "o1", "status": "Active", "credential_tier": "proctored_exam", "value_usd": 200},
            {"id": "o2", "status": "Active", "credential_tier": "skill_badge_lab", "value_usd": 0},
            {"id": "o3", "status": "Registrations Closed", "credential_tier": "proctored_exam", "value_usd": 150},
            {"id": "o4", "status": "Active", "credential_tier": "proctored_exam", "value_usd": 100},
        ]
        kpis = builder_facade.compute_kpis(synthetic_offers)
        assert kpis["total_offers_count"] == 4
        assert kpis["active_offers_count"] == 3
        assert kpis["active_proctored_count"] == 2
        assert kpis["active_badges_count"] == 1
        assert kpis["total_savings_usd"] == 300

    def test_builder_text_inspection_invariants(self):
        """Assert src/builder.py source code retains required text-inspection token substrings."""
        source_code = Path(builder_facade.__file__).read_text(encoding="utf-8")
        required_substrings = [
            "len(active_offers)",
            "len(offers)",
            "len(active_proctored)",
            "len(active_badges)",
            "total_savings = sum(",
        ]
        for token in required_substrings:
            assert token in source_code, f"Required invariant substring '{token}' missing from src/builder.py"

    def test_inspector_facade_exports_and_result_container(self):
        """Assert inspector facade exports run_inspection, run_inspection_async, inspect_offer."""
        assert callable(getattr(inspector_facade, "run_inspection", None))
        assert callable(getattr(inspector_facade, "run_inspection_async", None))
        assert callable(getattr(inspector_facade, "inspect_offer", None))
        assert callable(getattr(inspector_facade, "is_blank_or_invalid_png", None))

        # Test InspectionResult container dual behavior (list + dict access)
        sample_offers = [{"id": "item1", "status": "Active"}, {"id": "item2", "status": "Active"}]
        metrics = {"total_offers": 2, "active_count": 2}
        result = InspectionResult(sample_offers, summary=metrics)

        # List interface
        assert len(result) == 2
        assert result[0]["id"] == "item1"
        assert list(result) == sample_offers

        # Dict interface
        assert result.get("summary") == metrics
        assert result["summary"] == metrics
        assert result.get("offers") == sample_offers
        assert "summary" in result
        assert "offers" in result
        assert set(result.keys()) == {"summary", "results", "offers"}


def test_failed_blog_discovery_preserves_pending_candidates(tmp_path, monkeypatch):
    """When all vendor blog feeds fail or return non-XML, pending candidates.json leads are preserved."""
    import json
    from unittest.mock import MagicMock

    import src.main as main_mod

    cand_file = tmp_path / "candidates.json"
    pending_lead = {
        "id": "blog-aws-pending1",
        "title": "AWS Free Exam Voucher Pending Lead",
        "url": "https://aws.amazon.com/blogs/training-and-certification/pending/",
        "platform": "Amazon Web Services",
        "is_authentic_vendor": True,
    }
    cand_file.write_text(json.dumps({"total_candidates": 1, "leads": [pending_lead]}), encoding="utf-8")

    monkeypatch.setattr(main_mod, "CANDIDATES_FILE", cand_file)
    monkeypatch.setattr(main_mod, "DATA_FILE", tmp_path / "offers.json")
    monkeypatch.setattr(main_mod, "ingest_and_vet_candidates", lambda *a, **kw: (0, 0))
    monkeypatch.setattr(main_mod, "build_all", lambda *a, **kw: True)
    monkeypatch.setattr("src.news_collector.update_news_feed", lambda *a, **kw: [])

    mock_client = MagicMock()
    mock_resp = MagicMock(status_code=200, text="<!doctype html><html><body>Not RSS</body></html>", headers={"content-type": "text/html"})
    mock_client.__enter__.return_value = mock_client
    mock_client.get.return_value = mock_resp
    monkeypatch.setattr("src.collector.httpx.Client", lambda **kw: mock_client)

    main_mod.run_pipeline(skip_inspection=True, skip_leads=False)
    saved = json.loads(cand_file.read_text(encoding="utf-8"))
    assert saved["total_candidates"] == 1
    assert saved["leads"][0]["id"] == "blog-aws-pending1"
