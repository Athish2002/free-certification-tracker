# CertPulse Architecture

CertPulse is an open-source intelligence pipeline that tracks verified free and discounted enterprise certification offers. It runs on a scheduled GitHub Actions workflow and publishes a synchronized Markdown reference (`README.md`) and static web dashboard (`docs/index.html`) hosted on GitHub Pages.

---

## 1. Component Overview

```mermaid
graph TD
    Vendors["Vendor Portals (AWS, GCP, Cisco, Oracle, etc.)"] -->|Playwright Headless Browser| Inspector["DOM Inspector (src/dom_inspector.py)"]
    Vendors -->|Quote Substring Check| EvidenceCheck["Evidence Verifier (src/evidence_check.py)"]
    
    Curated["Human Policy Terms (data/curated_policies.json)"] --> PolicyEngine["Policy Engine (src/policy_engine.py)"]
    Inspector --> PolicyEngine
    EvidenceCheck --> PolicyEngine
    
    PolicyEngine -->|Strict Invariants & State Transitions| CanonicalData["Canonical Dataset (data/offers.json)"]
    CanonicalData --> Summary["Summary Statistics (data/summary.json)"]
    
    CanonicalData --> ReadmeBuilder["README Builder (src/builders/readme_builder.py)"]
    CanonicalData --> HTMLBuilder["HTML Dashboard Builder (src/builders/html_builder.py)"]
    
    ReadmeBuilder --> ReadmeOutput["README.md"]
    HTMLBuilder --> DocsOutput["docs/index.html (GitHub Pages)"]
```

---

## 2. Data Flow & Source of Truth

1. **Human Policy Source (`data/curated_policies.json`)**:
   Contains human-reviewed terms, exact evidence quotes, and review expiry dates. Under repository rules, an offer cannot be marked `Active` without an unexpired, quoted entry in this file.

2. **Automated Inspection (`src/dom_inspector.py` & `src/evidence_check.py`)**:
   Runs twice daily in GitHub Actions. Evaluates reachability (HTTP 200), verifies that the exact evidence quote appears on the live page, and captures full-page viewport screenshots (`docs/screenshots/`).

3. **Policy Engine (`src/policy_engine.py`)**:
   Enforces invariant rules, checks review expiration dates (30-day window), and manages the 5-state lifecycle:
   - `Active`
   - `Review Needed`
   - `Registrations Closed`
   - `Expired`
   - `Historical Archive`

4. **Static Generation (`src/builders/`)**:
   Compiles `data/offers.json` into `README.md` and `docs/index.html`. No human edits are made directly to the generated outputs.
