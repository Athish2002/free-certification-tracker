# CertPulse Architecture

CertPulse is an open-source tracking pipeline for free and discounted enterprise certification offers backed by quoted vendor terms. It runs on a scheduled GitHub Actions workflow and publishes a synchronized Markdown reference (`README.md`) and static web dashboard (`docs/index.html`) hosted on GitHub Pages.

---

## 1. Component Overview

```mermaid
graph TD
    Vendors["Vendor Portals (AWS, GCP, Cisco, Oracle, etc.)"] -->|Playwright Headless Browser| Inspector["DOM Inspector (src/dom_inspector.py)"]
    Vendors -->|Section-Scoped Quote Check| EvidenceCheck["Evidence Checker (src/evidence_check.py)"]
    Catalogs["Public Catalog APIs (MS Learn, Credly)"] -->|Existence & Retirement| CatalogCheck["Catalog Checker (src/catalog_check.py)"]
    
    Curated["Hand-Maintained Policy Terms (data/curated_policies.json)"] --> PolicyEngine["Policy Engine (src/policy_engine.py)"]
    Inspector --> PolicyEngine
    EvidenceCheck --> PolicyEngine
    CatalogCheck --> PolicyEngine
    
    PolicyEngine -->|Strict Invariants & State Transitions| CanonicalData["Canonical Dataset (data/offers.json)"]
    CanonicalData --> Summary["Summary Statistics (data/summary.json)"]
    
    CanonicalData --> ReadmeBuilder["README Builder (src/builders/readme_builder.py)"]
    CanonicalData --> HTMLBuilder["HTML Dashboard Builder (src/builders/html_builder.py)"]
    
    ReadmeBuilder --> ReadmeOutput["README.md"]
    HTMLBuilder --> DocsOutput["docs/index.html (GitHub Pages)"]
```

---

## 2. Data Flow & Source of Truth

1. **Hand-Maintained Policy Source (`data/curated_policies.json`)**:
   Contains reviewed terms, exact verbatim quotes, and who read the page and when. Under repository rules, an offer cannot be marked `Active` without a quoted entry in this file.

2. **Automated Inspection (`src/dom_inspector.py`, `src/evidence_check.py`, `src/catalog_check.py`)**:
   Runs twice daily in GitHub Actions. Evaluates reachability (HTTP 200), checks whether the exact recorded quote still appears on the live page (with section heading & paragraph SHA-256 context), corroborates credential existence/retirement against public vendor catalog JSON APIs (Microsoft Learn and Credly), and captures viewport screenshots (`docs/screenshots/`).

3. **Policy Engine & Alerts (`src/policy_engine.py`, `scripts/open_watch_issues.py`)**:
   Enforces invariant rules, keeps an offer open only while its quotes are still found on the vendor page (a `[RE-READ]` GitHub issue is opened when they are not), and manages the 5-state lifecycle:
   - `Active`
   - `Review Needed` (shown as "Needs re-check"): the recorded wording is no longer found, nobody has recorded reading the terms, or the page cannot be read. It never turns into `Expired` on its own.
   - `Registrations Closed`
   - `Expired`: a closure or retirement notice, a passed end date, or a page missing in 4 checks in a row.
   - `Historical Archive`

4. **Publish Check (`scripts/check_publish.py`)**:
   Runs after the build and before anything is committed or deployed, and stops the run on any mismatch. It requires that each open entry has a dated quote, that the data files match their schemas, that each open offer's quotes were found on the vendor page in the last 3 days, that every figure we print appears in a recorded quote, and that the README, the site and the data agree. After a deploy it compares the live page with the data. A pass does not mean a vendor will honour an offer.

5. **When the automation stops**:
   `scripts/report_run.py` opens a `[FAILING]` issue when a run fails and closes it after the next good run. The freebies scan also checks that the live site is less than 36 hours old. In the browser, the page itself moves offers whose wording was last found over 7 days ago to "Needs re-check" and shows a notice when the last check is over 3 days old.

6. **Static Generation (`src/builders/`)**:
   Compiles `data/offers.json` into `README.md` and `docs/index.html` (a zero-CDN static dashboard featuring a split catalog + persistent Evidence Inspector drawer with GitHub Dark/Light themes). No hand edits are made directly to generated outputs.
