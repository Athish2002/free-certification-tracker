"""
Builders package for CertPulse:
- theme_engine: GitHub Dark/Light design tokens and Zero-FOIT styling
- client_bundle: Self-contained dashboard JS controller loader
- readme_builder: Markdown documentation and timezone formatting
- html_builder: Jinja2 static dashboard template renderer

summary.json signal meanings (kept deliberately literal):
- dom_inspected: offers whose inspection_method names the headless-browser check
- policy_notes_attached: offers with a policy note from data/curated_policies.json
- authentic_vendors: offers whose URL passed the vendor-domain allow-list
- zero_dollar_confirmed: Active offers where the page check set the flag and recorded a date
  (a keyword check on the page, not a purchase)
- screenshots_captured: offers with a real screenshot file on disk
- historical_archives: past campaigns stored for reference
"""

import hashlib
import json
import logging
import os
import tempfile
import time
from datetime import UTC, datetime
from pathlib import Path

from src.builders.client_bundle import generate_client_bundle as generate_client_bundle
from src.builders.html_builder import generate_web_dashboard
from src.builders.readme_builder import (
    DATA_FILE,
    DOCS_DIR,
    DOCS_HTML,
    NEWS_FILE,
    README_FILE,
    STATUS_BADGES,
    format_4_timezones,
    generate_readme,
    has_real_proof,
    load_news,
    load_offers,
)
from src.builders.theme_engine import (
    DEFAULT_THEME,
    THEMES,
    generate_css_variables,
    generate_theme_dropdown_html,
    generate_theme_dropdown_options,
    generate_zero_foit_script,
    get_theme_by_id,
    get_theme_json,
)
from src.freebies import CHECKS_FILE, FREEBIES_FILE

logger = logging.getLogger(__name__)

FINGERPRINT_FILE = DATA_FILE.parent / ".build_fingerprint"
SUMMARY_FILE = DATA_FILE.parent / "summary.json"


def compute_build_fingerprint(
    offers_path: Path | None = None,
    news_path: Path | None = None,
) -> str:
    """Computes SHA-256 fingerprint over the offers, news and freebies data files."""
    o_file = Path(offers_path) if offers_path else DATA_FILE
    n_file = Path(news_path) if news_path else NEWS_FILE
    hasher = hashlib.sha256()
    if o_file.exists():
        hasher.update(o_file.read_bytes())
    if n_file.exists():
        hasher.update(n_file.read_bytes())
    for f_file in (FREEBIES_FILE, CHECKS_FILE):
        if f_file.exists():
            hasher.update(f_file.read_bytes())
    return hasher.hexdigest()


def _atomic_write_text(path: Path, content: str) -> None:
    """Atomically writes text using NamedTemporaryFile and os.replace with Windows lock retry."""
    path = Path(path).resolve()
    path.parent.mkdir(parents=True, exist_ok=True)
    temp_path = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            delete=False,
            dir=str(path.parent),
            prefix=f".{path.name}.",
            suffix=".tmp",
            encoding="utf-8",
        ) as temp_file:
            temp_path = Path(temp_file.name)
            temp_file.write(content)
            temp_file.flush()

        # On Windows, concurrent pytest processes holding read handles can cause transient WinError 5/32
        for attempt in range(10):
            try:
                os.replace(temp_path, path)
                break
            except (PermissionError, OSError) as e:
                if attempt == 9:
                    # Fallback to direct write if target remains locked
                    try:
                        path.write_text(content, encoding="utf-8")
                        if temp_path.exists():
                            temp_path.unlink(missing_ok=True)
                        break
                    except OSError as write_err:
                        raise e from write_err
                time.sleep(0.05)
    except Exception:
        if temp_path and temp_path.exists():
            try:
                temp_path.unlink(missing_ok=True)
            except OSError as unlink_err:
                logger.debug("Temp file cleanup failed: %s", unlink_err)
        raise


def build_all(
    readme_path: Path | None = None,
    html_path: Path | None = None,
    summary_path: Path | None = None,
    force: bool = False,
    skip_if_unchanged: bool = False,
) -> bool:
    """
    Compiles data/offers.json and data/news.json into:
    1. README.md: GitHub repository documentation
    2. docs/index.html: Single-page executive web application
    3. data/summary.json: Machine-readable status summary
    Removes legacy auxiliary HTML artifacts to maintain a single canonical Pages entry point.
    Skips rebuild if skip_if_unchanged=True and build fingerprint matches.
    """
    target_readme = Path(readme_path) if readme_path else README_FILE
    target_html = Path(html_path) if html_path else DOCS_HTML
    target_summary = Path(summary_path) if summary_path else SUMMARY_FILE

    is_default_run = readme_path is None and html_path is None and summary_path is None
    current_fp = compute_build_fingerprint()

    if (
        skip_if_unchanged
        and is_default_run
        and not force
        and target_readme.exists()
        and target_html.exists()
        and target_summary.exists()
        and FINGERPRINT_FILE.exists()
    ):
        try:
            stored_fp = FINGERPRINT_FILE.read_text(encoding="utf-8").strip()
            if stored_fp == current_fp:
                print(f"[OK] Data unchanged; build up to date (fingerprint {current_fp[:8]}). Skipping rebuild.")
                return True
        except (OSError, UnicodeDecodeError) as fp_err:
            logger.debug("Failed reading build fingerprint: %s", fp_err)

    data = load_offers()
    news = load_news()

    # 1. Write README.md atomically
    readme_content = generate_readme(data, news)
    _atomic_write_text(target_readme, readme_content)
    print(f"[OK] Successfully built {target_readme}")

    # 2. Write docs/index.html atomically
    html_content = generate_web_dashboard(data, news)
    _atomic_write_text(target_html, html_content)
    print(f"[OK] Successfully built {target_html}")

    # 3. Write data/summary.json atomically
    offers_list = data.get("offers", []) if isinstance(data, dict) else (data if isinstance(data, list) else [])
    active_count = sum(1 for o in offers_list if str(o.get("status", "")).strip().lower() == "active")
    review_count = sum(1 for o in offers_list if str(o.get("status", "")).strip().lower() == "review needed")
    expired_count = sum(1 for o in offers_list if str(o.get("status", "")).strip().lower() == "expired")
    total_count = len(offers_list)
    last_updated = data.get("last_updated") if isinstance(data, dict) else datetime.now(UTC).isoformat()

    now_iso = datetime.now(UTC).isoformat()
    dom_count = sum(
        1
        for o in offers_list
        if "dom" in str(o.get("inspection_method", "")).lower()
        or "playwright" in str(o.get("inspection_method", "")).lower()
    )
    policy_count = sum(1 for o in offers_list if o.get("policy_note") or o.get("truth_verification"))
    authentic_count = sum(1 for o in offers_list if o.get("is_authentic_vendor"))
    # Count only Active offers where an inspection actually set the flag and recorded a date.
    page_checked_count = sum(
        1
        for o in offers_list
        if str(o.get("status", "")).strip().lower() == "active"
        and (o.get("visual_proof") or {}).get("zero_dollar_confirmed") is True
        and o.get("last_zero_dollar_confirmed_date")
    )
    screenshot_count = sum(1 for o in offers_list if has_real_proof(o))
    historical_count = sum(1 for o in offers_list if o.get("is_historical_archive"))

    summary_data = {
        "active": active_count,
        "review_needed": review_count,
        "expired": expired_count,
        "total": total_count,
        "last_updated": last_updated,
        "last_successful_run": now_iso,
        "signals_breakdown": {
            "dom_inspected": dom_count,
            "policy_notes_attached": policy_count,
            "authentic_vendors": authentic_count,
            "zero_dollar_confirmed": page_checked_count,
            "screenshots_captured": screenshot_count,
            "historical_archives": historical_count,
        },
    }
    _atomic_write_text(target_summary, json.dumps(summary_data, indent=2) + "\n")
    print(f"[OK] Successfully built {target_summary}")

    # 4. Clean up legacy archetype_studio.html if present
    if not html_path:
        studio_file = DOCS_DIR / "archetype_studio.html"
        if studio_file.exists():
            try:
                studio_file.unlink()
                print(f"[OK] Cleaned up {studio_file} (maintaining single canonical docs/index.html)")
            except Exception as e:
                print(f"[WARN] Could not unlink {studio_file}: {e}")

    # 5. Save build fingerprint
    try:
        FINGERPRINT_FILE.write_text(current_fp, encoding="utf-8")
    except Exception as e:
        print(f"[WARN] Could not write build fingerprint: {e}")

    return True


__all__ = [
    "DATA_FILE",
    "DEFAULT_THEME",
    "DOCS_DIR",
    "DOCS_HTML",
    "FINGERPRINT_FILE",
    "NEWS_FILE",
    "README_FILE",
    "STATUS_BADGES",
    "SUMMARY_FILE",
    "THEMES",
    "build_all",
    "compute_build_fingerprint",
    "format_4_timezones",
    "generate_css_variables",
    "generate_readme",
    "generate_theme_dropdown_html",
    "generate_theme_dropdown_options",
    "generate_web_dashboard",
    "generate_zero_foit_script",
    "get_theme_by_id",
    "get_theme_json",
    "load_news",
    "load_offers",
]
