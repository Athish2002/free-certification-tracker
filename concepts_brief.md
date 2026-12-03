# CertPulse: Enterprise Legitimacy & Architecture Specification

* **Author:** Athish R S / Antigravity
* **Date:** 2026-11-26
* **Status:** Synthesized Working Hypothesis (EGM Swarm Reviewed)

---

## 1. Core Hypothesis & Problem Statement

### 1.1 Summary
CertPulse tracks free and discounted certification exams, professional credentials, and cloud skill badges across enterprise technology vendors (AWS, Microsoft, Google Cloud, Cisco, Oracle, Linux Foundation, Databricks, Snowflake).

Following the formal audit and remediation of earlier synthetic proof cards and fabricated voucher codes documented in [CORRECTIONS.md](file:///d:/Antigravity/Certification%20tracker%20github/CORRECTIONS.md), CertPulse operates on an uncompromising empirical standard: an offer is classified as **Active** if and only if an authoritative vendor portal has been loaded, an exact quoted sentence has been verified, and human review provenance has been recorded within the past 30 days.

This initiative establishes the technical and design roadmap to transform CertPulse into an enterprise-grade open-source project and web portal:
1. **Unidirectional Data Integrity**: Eliminating split-brain status promotion bugs and ensuring offers can only become `Active` through explicit human provenance.
2. **Deslopped, Modular Web Architecture**: Decoupling the procedural Python string builders in [src/builders/](file:///d:/Antigravity/Certification%20tracker%20github/src/builders/) into modular Jinja2 templates (leveraging the existing `jinja2` dependency in [requirements.txt](file:///d:/Antigravity/Certification%20tracker%20github/requirements.txt)) and stripping cosmetic bloat (CRT scanlines, 4-timezone world clocks, redundant view matrix engines) in favor of a fast, accessible, single-view responsive dashboard.
3. **Optimized, Deterministic CI/CD**: Unifying duplicate Playwright browser crawling passes into a single inspection pass, eliminating Git object bloat by halting automated tracking of `audit_log.jsonl`, and providing structured operational telemetry for pipeline diagnostics.
4. **Standardized Open-Source Governance**: Committing formal repository licensing ([LICENSE](file:///d:/Antigravity/Certification%20tracker%20github/LICENSE)), structured pull request and issue templates, and verified component architecture diagrams.

### 1.2 Problem Statement
While the repository's underlying verification checks are rigorous, the project currently suffers from:
* **Fragile In-House Procedural Builders**: [src/builders/html_builder.py](file:///d:/Antigravity/Certification%20tracker%20github/src/builders/html_builder.py) (967 lines) and [src/builders/client_bundle.py](file:///d:/Antigravity/Certification%20tracker%20github/src/builders/client_bundle.py) (2,312 lines) procedurally concatenate raw HTML and JavaScript strings instead of utilizing the installed Jinja2 template engine.
* **Frontend Slop and Gimmicks**: The web dashboard incorporates multiple competing view engines (Grid, Table, Timeline, Matrix, Redemption), CRT scanline simulations, and world clocks that distract from the core user need: quickly finding verified, redeemable certification vouchers.
* **Autonomous Status Promotion Hazards**: In [src/main.py](file:///d:/Antigravity/Certification%20tracker%20github/src/main.py#L38-L110), `apply_self_healing()` unilaterally promotes offers from `Review Needed` back to `Active` on generic HTTP 200 keyword matches, creating a split-brain with [src/policy_engine.py](file:///d:/Antigravity/Certification%20tracker%20github/src/policy_engine.py).
* **Double Browser Crawl Penalty**: Scheduled CI runs launch two separate, sequential Playwright Chromium instances—one in [src/dom_inspector.py](file:///d:/Antigravity/Certification%20tracker%20github/src/dom_inspector.py) and another in [src/evidence_check.py](file:///d:/Antigravity/Certification%20tracker%20github/src/evidence_check.py)—doubling run times and risking GitHub Actions timeouts.
* **Storage Churn**: Appending cryptographic receipts into [data/audit_log.jsonl](file:///d:/Antigravity/Certification%20tracker%20github/data/audit_log.jsonl) and committing losslessly compressed PNG screenshots on every run causes Git packfile bloat.
* **Missing Repository Governance**: Absence of a top-level `LICENSE` file, standardized contribution guidelines, and component documentation.

### 1.3 Target Outcomes & Verifiable Invariants
* **Zero Autonomous Active Promotion**: The `Active` status can never be assigned by an automated crawler; only an unexpired entry in [data/curated_policies.json](file:///d:/Antigravity/Certification%20tracker%20github/data/curated_policies.json) with verified human provenance can mark an offer `Active`.
* **Single Playwright Crawl Pass**: Inspection, DOM screenshot capture, and verbatim quote verification execute in a single browser visit per URL, reducing CI execution duration by over 40%.
* **Zero-Bloat Git Tree**: `data/audit_log.jsonl` removed from git tracking; commits restricted strictly to state-changing offer diffs.
* **Modular Template Architecture**: 100% of HTML rendering migrated from procedural string scripts to maintainable Jinja2 templates.
* **Full Invariant Compliance**: 100% pass rate across the full test suite (`python -m pytest tests -q`).

---

## 2. Architecture & Data Flow

### 2.1 The 5-State Offer Lifecycle State Machine
Every tracked offer in [data/offers.json](file:///d:/Antigravity/Certification%20tracker%20github/data/offers.json) occupies exactly one of five deterministic states:

| Status | Definition | Entry Criteria | Automated Transition Trigger |
| :--- | :--- | :--- | :--- |
| **`Active`** | Verified zero-dollar or discounted voucher/badge currently open for candidate registration. | 1. HTTPS URL on official vendor domain whitelist.<br>2. Exact verbatim quote found on live DOM.<br>3. `reviewed_by` set to human maintainer.<br>4. `reviewed_on` within past 30 days. | Demoted to `Review Needed` after 6 consecutive quote misses (72h) or 1 immediate hard failure (HTTP 404/410/closure keyword). |
| **`Review Needed`** | Offer requiring human verification (e.g., sweepstakes, CE credits, changed DOM quote, or expired review window). | 1. `review_due_utc` expired (> 30 days), OR<br>2. Verbatim quote missing on live page, OR<br>3. Partial discount / prerequisite required. | None. May only transition to `Active` via manual entry in [curated_policies.json](file:///d:/Antigravity/Certification%20tracker%20github/data/curated_policies.json). |
| **`Registrations Closed`** | Vendor campaign reached participant capacity or closed registration window. | Explicit closure notice detected on vendor portal (e.g., "Registration Full", "Applications Closed"). | Demoted automatically if Playwright matches closure keywords on vendor DOM. |
| **`Expired`** | Time-limited campaign has passed its stated deadline. | Expiration timestamp in policy has elapsed. | Demoted automatically when system clock exceeds campaign end date. |
| **`Historical Archive`** | Concluded past campaign preserved solely for historical recurrence benchmarking. | Campaign concluded in a prior calendar year; must link to a valid Wayback Machine snapshot. | Permanent state; excluded from active dashboard views. |

### 2.2 Data Flow Pipeline
```
[Official Vendor Portals]
          │
          │ (Single Playwright Visit: DOM text + Screenshot + Quote Check)
          ▼
 [src/dom_inspector.py]
          │
          ▼
   (Raw Inspection Data: HTTP status, matched quote, viewport)
          │
          ▼
 [src/policy_engine.py] ◄── [data/curated_policies.json] (Human Provenance Source of Truth)
          │
          ▼ (Strict Invariant Gates & State Transitions)
   [data/offers.json] ──► [data/summary.json]
          │
          ├───────────────────────────────┐
          ▼                               ▼
[src/builders/readme_builder.py]  [src/builders/html_builder.py] (Jinja2 Templates)
          │                               │
          ▼                               ▼
     [README.md]                  [docs/index.html] (Single-Page App)
```

---

## 3. Goals vs. Non-Goals

### 3.1 In-Scope Goals
* **Monotonic Status Enforcement**: Completely delete `apply_self_healing()` in [src/main.py](file:///d:/Antigravity/Certification tracker github/src/main.py) and remove mock assertions from [src/cart_emulator.py](file:///d:/Antigravity/Certification tracker github/src/cart_emulator.py). Automated scrapers may only confirm or demote, never promote.
* **Unified Playwright Browser Pass**: Merge [src/dom_inspector.py](file:///d:/Antigravity/Certification tracker github/src/dom_inspector.py) and [src/evidence_check.py](file:///d:/Antigravity/Certification tracker github/src/evidence_check.py) into a single browser context visit per URL.
* **Jinja2 Template Migration**: Migrate [src/builders/html_builder.py](file:///d:/Antigravity/Certification tracker github/src/builders/html_builder.py) to clean Jinja2 templates under `templates/`, reusing the existing dependency.
* **Frontend Deslopping**: Strip CRT scanlines, 4-timezone world clocks, and 4 redundant view rendering engines from [src/builders/client_bundle.py](file:///d:/Antigravity/Certification tracker github/src/builders/client_bundle.py). Retain a single responsive, accessible, high-contrast dashboard with instant text/tag filtering.
* **Pydantic Model Realignment**: Correct the `zero_dollar_confirmed` default from `True` to `False` in [src/models.py](file:///d:/Antigravity/Certification tracker github/src/models.py) and enforce typed validation across builders.
* **Operational Telemetry**: Generate `data/run_telemetry.json` and a GitHub Actions Step Summary on each pipeline run.
* **Repository Governance**: Commit a standard [LICENSE](file:///d:/Antigravity/Certification%20tracker%20github/LICENSE) (MIT), [CONTRIBUTING.md](file:///d:/Antigravity/Certification%20tracker%20github/CONTRIBUTING.md), and `.github/pull_request_template.md`.

### 3.2 Out-of-Scope Non-Goals
* **No Database Migration**: Flat Git-backed JSON ([data/offers.json](file:///d:/Antigravity/Certification tracker github/data/offers.json)) remains the single canonical data format. No Postgres, SQLite, or Supabase.
* **No Node.js / React Runtime**: No Next.js or node-based frameworks. The frontend remains zero-runtime static HTML/Tailwind served via GitHub Pages.
* **No Autonomous Offer Discovery to Active**: Automated discovery scripts must never insert or promote records directly into `Active`. Discovered candidates must route strictly to an isolated triage file (`data/candidates.json`) for manual maintainer review.
* **No Commercialization or Paywalls**: Zero ads, zero affiliate link masking, zero user tracking.
* **No Curriculum / Learning Pathway Expansion**: CertPulse will not attempt to catalog general training courseware or compete with learning platforms. Scope remains strictly locked to verified certification vouchers and free skill badges.

---

## 4. Goldfish Swarm Stress-Test Feedback (Multi-Lens Findings)

Six specialized Goldfish review lenses evaluated the initial working hypothesis:

### 4.1 Hostile Design Critic (`egm-design`)
* **Finding**: Identified a split-brain architecture where `src/main.py#apply_self_healing` autonomously promoted triage offers back to `Active` on simple HTTP 200 keyword matches, undermining the 30-day human review invariant.
* **Finding**: Flagged monotonic Git repository bloat caused by committing `data/audit_log.jsonl` and duplicate PNG screenshots twice daily.
* **Finding**: Flagged excessive CI resource consumption from duplicate Playwright browser invocations in `dom_inspector.py` and `evidence_check.py`.
* **Action**: Mandated removal of autonomous promotion, unification of the Playwright crawl pass, and halting Git tracking of `audit_log.jsonl`.

### 4.2 Pedantic Technical Quality Auditor (`egm-codebase-details`)
* **Finding**: Identified that the 13 triage offers are already sourced with live quotes in [data/curated_policies.json](file:///d:/Antigravity/Certification tracker github/data/curated_policies.json) and are held in `Review Needed` intentionally due to policy gates (sweepstakes, CE credits), rather than missing discovery.
* **Finding**: Uncovered unexploited library reuse: `jinja2>=3.1.5` is already installed in [requirements.txt](file:///d:/Antigravity/Certification tracker github/requirements.txt), yet the codebase maintains 3,200+ lines of procedural string builders in `html_builder.py` and `client_bundle.py`.
* **Finding**: Discovered that [src/models.py#zero_dollar_confirmed](file:///d:/Antigravity/Certification tracker github/src/models.py#L84) defaults to `True`, violating repository honesty invariants.
* **Action**: Invert `zero_dollar_confirmed` default to `False`, migrate HTML building to Jinja2, and add structured run telemetry (`data/run_telemetry.json`).

### 4.3 Skeptical Architect (`egm-zoom-out`)
* **Finding**: Warned against an "enterprise legitimacy" trap: wrapping a 10-offer static tracker in unnecessary bureaucracy (C4 diagrams, enterprise supply-chain auditing, complex telemetry systems).
* **Finding**: Identified severe frontend over-engineering in [src/builders/client_bundle.py](file:///d:/Antigravity/Certification tracker github/src/builders/client_bundle.py) (5 view engines, CRT scanlines, 4-timezone world clocks).
* **Finding**: Rejected expanding into "structured learning pathways" as mission creep that creates massive maintenance toil.
* **Action**: Deslop the frontend down to a single clean responsive table/card layout, drop cosmetic shader gimmicks, and keep the scope strictly focused on verified vouchers and badges.

### 4.4 Naive Reader (`egm-comprehension`)
* **Finding**: Flagged that an external developer cannot understand the lifecycle of an offer or the difference between `Active`, `Review Needed`, `Registrations Closed`, and `Historical Archive`.
* **Finding**: Pointed out confusion between `data/curated_policies.json` (human policy terms) and `data/offers.json` (compiled build output).
* **Finding**: Noted conflation between high-stakes proctored exam vouchers (Pearson VUE) and perpetual unproctored cloud badges.
* **Action**: Documented the 5-state offer FSM, clarified data flow, and established clear credential tier definitions.

### 4.5 Pragmatic Tech Lead (`egm-implementation-readiness`)
* **Finding**: Highlighted that abstract goals cannot be executed by an engineer without explicit file change lists and schema migration specifications.
* **Finding**: Warned that modifying `data/schema.json` without backward-compatible defaults will break over 400 invariant tests.
* **Finding**: Noted that a 2-strike / 24-hour demotion window causes flapping due to transient vendor network glitches and cookie consent modals.
* **Action**: Expanded demotion threshold to 6 consecutive misses (72 hours) for copy mismatches, while keeping immediate 1-strike demotion for HTTP 404/410/closure.

### 4.6 Structural Layout Validator (`egm-structural`)
* **Finding**: Flagged non-compliance with the EGM concept brief layout: missing multi-agent feedback section and conflation of settled decisions with open questions.
* **Finding**: Flagged inflated promotional vocabulary ("bulletproof", "zero UI slop", "flawless credibility").
* **Action**: Restructured sections into distinct EGM headings, separated decisions from open questions, and normalized language to objective engineering terms.

---

## 5. Key Decisions & Agreed Direction

1. **Strict Monotonic State Enforcement**:
   - Delete `apply_self_healing()` in [src/main.py](file:///d:/Antigravity/Certification tracker github/src/main.py).
   - Automated crawler results may only confirm an existing `Active` offer or demote it to `Review Needed`.
   - Only human review documented in [data/curated_policies.json](file:///d:/Antigravity/Certification tracker github/data/curated_policies.json) with `reviewed_by` and valid `reviewed_on` can transition an offer to `Active`.
2. **Unified Browser Inspection Pass**:
   - Merge quote checking into the primary Playwright crawl pass in [src/dom_inspector.py](file:///d:/Antigravity/Certification tracker github/src/dom_inspector.py), eliminating the redundant second browser pass in [src/evidence_check.py](file:///d:/Antigravity/Certification tracker github/src/evidence_check.py).
3. **Frontend Deslopping & Jinja2 Template Migration**:
   - Migrate [src/builders/html_builder.py](file:///d:/Antigravity/Certification tracker github/src/builders/html_builder.py) to modular Jinja2 templates (`templates/index.html.j2`).
   - Remove CRT scanlines, 4-timezone world clocks, and redundant view engines (Matrix, Redemption, Timeline) from [src/builders/client_bundle.py](file:///d:/Antigravity/Certification tracker github/src/builders/client_bundle.py).
   - Retain a single responsive, accessible layout with instant search, category filtering, and accessible modal inspection.
4. **Git Storage Hygiene**:
   - Halt Git tracking of [data/audit_log.jsonl](file:///d:/Antigravity/Certification tracker github/data/audit_log.jsonl) in [.github/workflows/tracker.yml](file:///d:/Antigravity/Certification tracker github/.github/workflows/tracker.yml) to prevent repository bloat.
5. **Schema Model Realignment**:
   - Change `zero_dollar_confirmed` default to `False` in [src/models.py](file:///d:/Antigravity/Certification tracker github/src/models.py) and [src/policy_engine.py](file:///d:/Antigravity/Certification tracker github/src/policy_engine.py).
6. **Repository Asset Standardization**:
   - Commit [LICENSE](file:///d:/Antigravity/Certification%20tracker%20github/LICENSE) (MIT), [CONTRIBUTING.md](file:///d:/Antigravity/Certification%20tracker%20github/CONTRIBUTING.md), and `.github/pull_request_template.md`.

---

## 6. Open Questions & Deferred Scope

1. **Screenshot Lifecycle**:
   - *Question*: Should binary PNG viewports remain in `docs/screenshots/` tracked via Git LFS / standard Git, or be archived to GitHub Releases binary assets to prevent clone bloat?
   - *Status*: Deferred; current repository size is manageable, but requires monitoring.
2. **Community Lead Ingestion**:
   - *Question*: When external contributors submit offers via PR, should an automated GitHub Action perform a pre-flight Playwright check and comment on the PR with the exact quoted sentence?
   - *Status*: Recommended for phase 2.
3. **Landing Viewport Default**:
   - *Decision*: The landing viewport will lead with verified proctored exam vouchers (highest user urgency and financial value), followed by verified perpetual skill badge pathways.
