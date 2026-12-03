"""
Regression guards enforcing plain internal module/field names across CertPulse.
Verifies removed modules/fields (truth_oracle, truth_verification, truth_source_*, vlm) stay dead
and plain equivalents (policy_engine, policy_note, source_name, source_url) are wired cleanly.
"""

from pathlib import Path

from src.models import Offer
from src.policy_engine import (
    POLICY_REGISTRY,
    PolicyNoteModel,
    apply_policy_note,
    assert_policy_invariants,
    derive_policy_note,
    enrich_with_policy_notes,
    get_policy_note,
)


def test_plain_names_imports_and_types():
    """Assert plain names are directly importable from policy_engine and correctly typed."""
    assert PolicyNoteModel is not None
    assert isinstance(POLICY_REGISTRY, dict)
    assert callable(derive_policy_note)
    assert callable(get_policy_note)
    assert callable(apply_policy_note)
    assert callable(enrich_with_policy_notes)
    assert callable(assert_policy_invariants)


def test_removed_grandiose_modules_stay_absent():
    """Verify purged modules do not re-appear in src/."""
    src_dir = Path(__file__).resolve().parent.parent / "src"
    for removed in (
        "truth_oracle.py",
        "vlm_engine.py",
        "network_verifier.py",
        "visual_hasher.py",
        "cart_emulator.py",
        "temporal_analyzer.py",
        "adaptive_verifier.py",
        "accessibility_scanner.py",
        "audit_ledger.py",
    ):
        assert not (src_dir / removed).exists(), f"Purged module reintroduced: {removed}"


def test_enrich_with_policy_notes_sets_only_policy_note():
    """Assert enrich_with_policy_notes attaches plain 'policy_note' without duplicating 'truth_verification'."""
    offer = {
        "id": "test-plain-offer",
        "title": "Test Title",
        "platform": "Test Vendor",
        "category": "Cloud",
        "certification_name": "Test Cert",
        "credential_tier": "skill_badge_lab",
        "url": "https://example.com/test",
        "original_cost": "$100",
        "current_cost": "$0",
        "is_historical_archive": False,
        "truth_verification": {"legacy": True},
    }
    enriched_list, _summary = enrich_with_policy_notes([offer], strict_enforcement=False)
    assert len(enriched_list) == 1
    enriched = enriched_list[0]
    assert "policy_note" in enriched
    assert "truth_verification" not in enriched
    assert "source_name" in enriched["policy_note"]
    assert "source_url" in enriched["policy_note"]


def test_offer_model_accepts_policy_note():
    """Assert Pydantic Offer model validates policy_note and archive_url fields."""
    offer_dict = {
        "id": "model-offer",
        "title": "Model Certification",
        "platform": "Model Platform",
        "category": "Cloud",
        "certification_name": "Model Cert",
        "credential_tier": "skill_badge_lab",
        "url": "https://example.com/cert",
        "original_cost": "$200",
        "current_cost": "Free",
        "policy_note": {
            "policy_type": "free_unproctored_badge",
            "real_exam_cost_usd": 0.0,
            "zero_dollar_confirmed": True,
            "verdict_notes": "Test policy note",
        },
        "archive_url": "https://web.archive.org/web/20240101000000/https://example.com/cert",
    }
    model = Offer(**offer_dict)
    assert model.policy_note is not None
    assert model.policy_note["real_exam_cost_usd"] == 0.0
    assert model.archive_url == "https://web.archive.org/web/20240101000000/https://example.com/cert"


def test_html_builder_minifies_policy_note():
    """Assert html_builder.minify_offer_for_client includes policy_note and omits truth_verification."""
    from src.builders.html_builder import minify_offer_for_client

    test_offer = {
        "id": "minify-test",
        "title": "Minify Test",
        "platform": "Test Vendor",
        "category": "Cloud",
        "status": "Active",
        "credential_tier": "skill_badge_lab",
        "url": "https://example.com",
        "policy_note": {"policy_type": "free_unproctored_badge", "real_exam_cost_usd": 0.0},
    }
    minified = minify_offer_for_client(test_offer)
    assert "policy_note" in minified
    assert "truth_verification" not in minified
    assert minified["policy_note"]["policy_type"] == "free_unproctored_badge"


def test_client_bundle_and_main_use_plain_names():
    """Assert static frontend app and main pipeline wire policy_note and policy_engine."""
    root = Path(__file__).resolve().parent.parent
    bundle_code = (root / "src" / "builders" / "static" / "app.js").read_text(encoding="utf-8")
    assert "policy_note" in bundle_code

    main_code = (root / "src" / "main.py").read_text(encoding="utf-8")
    assert "from src.policy_engine import" in main_code
    assert "enrich_with_policy_notes" in main_code
