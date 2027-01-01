# CertPulse — Architecture & Project Layout

> Honest tracking of free certification offers, partial discounts, and no-cost courses/badges from vendor domains.

## Repository Layout

- `src/models.py`: Pydantic V2 schemas for offers, visual proof metadata, candidate leads, and the offers database container.
- `src/policy_engine.py`: Loads hand-maintained rules from `data/curated_policies.json`, requires the evidence fields (`reviewed_by`, `reviewed_on`, `evidence_url`, `evidence_quote`), keeps an offer open only while its quotes are still found, detects closed windows and co-pays, and checks collection invariants.
- `src/evidence_check.py`: Headless Chromium quote checker (including open Shadow DOM text, section heading extraction, and paragraph SHA-256 hashing) verifying whether recorded vendor quotes remain present on `evidence_url` (`MISSES_BEFORE_DEMOTION = 2`; HTTP errors and unhydrated pages marked `unreadable`).
- `src/catalog_check.py`: Unauthenticated public vendor JSON catalog corroboration (Microsoft Learn Catalog API and Credly public org catalogs) checking credential existence and retirement status only (never pricing).
- `src/dom_inspector.py`: Single-context Playwright inspection engine, cookie overlay dismissal, Pillow anti-blank screenshot checks (`is_blank_or_invalid_png`), and weekly capture age caching (`docs/screenshots/<id>.png`).
- `src/inspector.py`: Concurrent Playwright runner enforcing unidirectional state transitions (live checks can confirm active offers or demote on closure/404/quote loss, never auto-promote non-active records), 2-strike transient error hysteresis, and in-memory DOM text sharing with `evidence_check`.
- `src/collector.py`: Candidate lead collection from curated vendor RSS/Atom feeds and domain-allow-listed candidate triage (vetted leads always enter as `Review Needed`).
- `src/authenticity.py`: HTTPS enforcement, vendor domain allow-listing, shortener/redirect checks.
- `src/watchlist.py`: Watches high-interest vendor pages for visible wording changes across runs (`data/watchlist.json`, `data/watchlist_state.json`, `data/watchlist_changes.json`).
- `src/freebies.py` + `scripts/scan_freebies.py`: Non-certification freebies (`data/freebies.json`, hand-maintained) and their separate daily scan (`.github/workflows/freebies-scan.yml`), which checks the quotes and reports new offer wording.
- `src/news_collector.py`: Vendor engineering blog & feed ingestion (`data/news.json`).
- `src/builders/`:
  - `html_builder.py` + `templates/index.html.j2` + `static/styles.css` + `static/app.js`: Jinja2 static dashboard compiler (zero external CSS CDNs) with a split catalog + persistent Evidence Inspector drawer.
  - `readme_builder.py`: Generates `README.md` with timezone timestamps, quoted sources, and top 10 latest engineering news items.
  - `theme_engine.py` & `client_bundle.py`: GitHub Dark/Light design tokens and frontend asset loaders.
- `scripts/open_watch_issues.py`: Opens or updates `[WATCH]` issues for watchlist page diffs and `[RE-READ]` alerts for offers whose quoted wording is gone.
- `src/main.py`: CLI orchestrator running candidate triage, single-pass Playwright inspection, quote verification, public catalog corroboration, policy enforcement, watchlist checks, `data/run_telemetry.json`, news sync, and `build_all`.

## Data Files

- `data/offers.json` & `data/schema.json`: Tracked catalog validated on write via `atomic_write_json`.
- `data/curated_policies.json`: Hand-maintained terms, co-pay flags, canonical links, and verbatim vendor quotes.
- `data/summary.json` & `data/run_telemetry.json`: Computed build counts and latest pipeline telemetry snapshot.
- `docs/index.html` & `README.md`: Build outputs regenerated solely via `python -m src.builders`.

## Commands

```bash
# Rebuild README.md, docs/index.html, and data/summary.json
python -m src.builders

# Run full pipeline (inspection + quote check + policy enforcement + news + build)
python -m src.main

# Run pipeline offline without browser checks
python -m src.main --skip-inspection --skip-leads

# Validate CI workflow YAML & run full test suite
python scripts/validate_ci_workflow.py
python -m pytest tests -q
```
