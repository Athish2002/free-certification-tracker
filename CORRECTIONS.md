# Corrections

A record of things this repository got wrong and what was changed. Newest first. To report an error, open an issue with the "Report a wrong or closed offer" template.

## 2027-01-01: Monthly re-reads dropped, and offers now recover on their own

**What was wrong.** Every open entry had to be re-read within 30 days or it was taken down, which one person cannot keep up with. Separately, an offer was taken down the first time its page loaded only in part, and it then stayed down until a person re-read it, even when the next check was fine.

**What changed.** An offer stays open while the twice-daily check keeps finding every recorded sentence on the vendor's page. It is taken down after two misses in a row, or when nothing was found for 3 days, and comes back when the page passes again. A new condition added elsewhere on a page would not be noticed, and the README says so. Scheduled runs now refresh the data without running the full test suite, which still runs on every code change.

## 2027-01-01: Waiting offers re-read, and several had wrong titles or steps

**What was wrong.** Eleven offers were waiting for a re-read. Some made claims their vendor pages do not support. "GitLab Certified Associate" was described as a free certification, but GitLab's exam pages show a price. The Red Hat, Fortinet and Splunk entries promised badges or certificates that the pages do not mention. Several entries carried dollar values and exam codes with no source. Five free Oracle exams were not listed at all.

**What changed.** An AI agent (Claude Opus 5.6) read the pages. Six of the eleven are now open, with titles that say what is free and what is not. Five more Oracle exams were added from Oracle's own exam cards. Cisco Rev Up to Recert is closed, because its latest round ended on December 10, 2026. Four stay under Needs re-check: Microsoft Applied Skills (no price stated on the pages read), Splunk (no free offer stated), Red Hat (a free self-check with no certificate) and Salesforce (a prize draw, not a free exam). The unsourced values and codes were removed from these entries.

## 2027-01-01: A free Oracle exam was missing, and the README said no exam was free to anyone

**What was wrong.** Oracle's MyLearn page marks the OCI Architect Associate exam (1Z0-1072-26) as Free. The tracker did not list it, and the README counted no open exam as free to anyone. The maintainer spotted it. Oracle's page fills in more than 10 seconds after it loads, which is longer than the checks waited. It also reloads itself once, which the page check recorded as an empty page, and a keyword rule read its "Free" label as free training only.

**What changed.** The exam was added with the vendor's wording, read by an AI agent (Claude Opus 5.6). The checks now wait for slow and reloading pages, and accept a bare "Free" label only when the recorded wording that names the exam is on the page. Exams are listed as exams also when the vendor gives no end date, so "Time-Limited Free Exam Offers" is now "Free Exam Offers". The other 9 Active offers were confirmed by a person on this date and say "Verified by 1 person".

## 2027-01-01: Figures, labels and values with no recorded source

**What was wrong.**
1. **Figures had no recorded sentence behind them.** Only one sentence per offer was stored and re-checked. Other figures we printed, such as "$200", "50% off" and "30-day window" on offers and amounts on 14 freebies, were not tied to any stored sentence. The stored limit sentences of freebies were never re-checked.
2. **The site data carried invented details for open offers.** Examples: a "$100" value and "Monthly Innovators Challenges" for Google Skills, and "Previous Promotion Wave" for an open Databricks badge. They were in the page source, not on the visible cards.
3. **Difficulty labels ("Foundational", "Associate") and application flow names ("Training Milestone Token") were shown but were ours, not the vendor's.** Some offers also said "Global", which their pages do not state.
4. **Records were labelled `VERIFIED_AUTHENTIC`** when only the domain and page text had been checked by a script. Records that had not been checked got the same label by default.

**What changed.**
- Every figure printed about an open offer or freebie now has to appear in a stored vendor sentence, and all stored sentences are looked for in each automated check.
- `scripts/check_publish.py` compares the data, README and site with the recorded sources and stops a publish when they disagree.
- The unsourced values and labels are no longer published. The record label is now `VENDOR_DOMAIN_MATCHED`, or `NOT_CHECKED`.
- The 9 Active offers were read again on this date by an AI agent (Claude Opus 5.6), not by a person. The collapsed terms and FAQ sections of the HPE (Juniper) page were not read.

## 2027-01-01: A redirected page was shown as "Registrations Closed"

**What was wrong.** When a vendor page redirected to the site's front page, the offer was marked "Registrations Closed". Red Hat Skills Assessments carried that label from 2026-12-30 to 2027-01-01, although its quoted sentence was still found on the vendor page. A redirect shows that a page moved, not that an offer ended.

**What changed.** A redirect to a front page now gives "Needs re-check" (`src/dom_inspector.py`, `src/inspector.py`, `src/policy_engine.py`), and the Red Hat entry was moved back.

## 2026-12-30: Open offers marked Expired, unsupported titles and steps, and past campaigns with no source

**What was wrong.**
1. **"Expired" often meant "nobody re-read it".** Offers left unreviewed for 7 days, or whose page could not be read in 6 checks, were moved to Expired. On 2026-12-30 there were 12 of them, and for 9 the quoted sentence was still on the vendor's page. Nothing showed that those offers had ended.
2. **Titles claimed things the vendor page did not say.** Examples: "AWS Educate & Emerging Talent - Free Credentials & Practice Vouchers" (the page text mentions neither badges nor vouchers) and "Juniper Open Learning - JNCIA Associate Certification Vouchers" (a 75% discount that leaves about $50 to pay). Titles of closed offers still said "100% Free".
3. **Claiming steps for open offers were not taken from the vendor pages.** They gave pass marks, question counts, badge issuers and prices with no source, such as "80%+ score immediately issues verifiable Credly badge" and "drop $150 registration fee to $0.00".
4. **Closed offers still showed how to claim them.** ISC2 showed "$0.00 expected" and told readers to paste a voucher, months after enrollment closed.
5. **Past campaigns had no support.** All 13 were described as free exam vouchers or similar, with recurrence patterns such as "Annual". The archive links were checked: several led to general pages such as splunk.com, one could not be loaded, and none of the text that could be read stated the free offer.
6. **The dashboard filed a free Linux course under "Time-Limited Free Exam Offers"**, because the page used its own rule instead of the one the README uses.

**What changed.**
- Being unread or unreadable never makes an offer Expired. It is shown as "Needs re-check" with the date the terms were last read. Expired is kept for a closure or retirement notice, a passed end date, or a page missing in 4 checks in a row. The 12 offers were moved back.
- All 42 titles were rewritten to drop claims the source does not make. The steps for the 9 Active offers were rewritten from the vendor pages loaded on 2026-12-30.
- Offers that are not Active no longer publish steps, prices or eligibility.
- Past campaigns are labelled "unconfirmed" and no longer show a recurrence pattern, a price or "100% Free". Three keep a link to an archived page, with a note saying what that page does and does not show.
- The README says who the open exam offers are for. On this date: none free to anyone, one for students and educators, one discount with a co-pay.

These pages were read by an AI agent (Claude Opus 5.6), not by a person.

## 2026-12-30: "Page checked" showed the date the terms were read, not the date of the page check

**What was wrong.** The README status cell said "Page checked: 2026-12-18" and the dashboard badge said "Checked 2026-12-18", with a tooltip calling it the date of the last automated load. The value is `reviewed_on`: the date an AI agent recorded reading the terms. The automated check had run on a later date.

**What changed.** The README now says "Terms read:" and the badge says "Terms read", with a matching tooltip (`src/builders/readme_builder.py`, `src/builders/static/app.js`). The automated check date is still shown beside the quote.

## 2026-12-18: False maintenance retirement, co-pay voucher mislabeling, broken feeds, and scoped quote checks

**What was wrong.**
1. `salesforce-trailhead-quests` was retired to `Expired` (`Retired (Unreadable/Failed x6): Maintenance Invariant ... ('scheduled maintenance')`) even though the page returned HTTP `200` and its verbatim `evidence_quote` was still found on `2026-12-18`.
2. `redhat-skills-assessment-rhel` and `fortinet-cybersecurity-fundamentals` tracked marketing/login URLs (`consecutive_failures: 17`) while their `evidence_url` quotes passed.
3. `src/watchlist.py` classified bare `"exam voucher"` mentions (including co-pay discounts like `"50% off"`) as `free_voucher`, and opened `[WATCH]` issues on quote-only punctuation diffs and generic cloud-trial credit banners.
4. `src/main.py` overwrote `data/candidates.json` with `[]` when vendor blog feeds failed, discarding pending leads awaiting retry.
5. `README.md` / `src/builders/readme_builder.py` stated automated checks never auto-promote degraded offers, omitting the `Quoted Page Unreadable:` recovery branch in `src/policy_engine.py`, and `PROJECT.md` still listed `MISSES_BEFORE_DEMOTION = 4`.
6. Two unreferenced orphan screenshots (`aws-50-discount-voucher.png`, `microsoft-azure-free-microsoft-exam-voucher-wave.png`) remained in `docs/screenshots/`, and Microsoft/Google Cloud RSS feed URLs returned `favicon.ico` / HTML.

**What changed.**
- Fixed candidate preservation and non-XML guards in `src/collector.py`, `src/main.py`, and `src/news_collector.py`, replacing the dead Azure `favicon.ico` feed with `https://devblogs.microsoft.com/feed/` and Google Cloud's HTML URL with `https://cloudblog.withgoogle.com/rss/`.
- Fixed co-pay voucher classification and quote/cloud-trial noise filtering in `src/watchlist.py`.
- Added section heading extraction and paragraph SHA-256 hashing (`extract_quote_context`) in `src/evidence_check.py`, prevented page-wide maintenance banners from retiring offers whose exact quote block is live and open (`src/dom_inspector.py`), aligned `redhat`/`fortinet` URLs to their readable `evidence_url`, and restored `salesforce-trailhead-quests` to `Review Needed`.
- Added 5-day pre-expiry `[REVIEW DUE]` alerts (`review_due_soon` in `src/policy_engine.py`, `expiring_reviews` in `data/run_telemetry.json`, `scripts/open_watch_issues.py`), re-checked all 9 `Active` vendor pages live on `2026-12-18` (9/9 `found`, next review due `2027-01-17`), and added public vendor catalog corroboration (`src/catalog_check.py`: Microsoft Learn Catalog API and Credly org catalogs).
- Removed the 2 orphan PNGs, isolated `tests/e2e/test_tier2_boundaries.py` `build_all()` calls to `tmp_path`, updated `readme_builder.py`, `PROJECT.md`, and `scripts/audit_authenticity.py`.

## 2026-11-27: Degrade-and-retire lifecycle and cleanup of NetAcad / broken Databricks entries

**What was wrong.**
1. `cisco-netacad-cyberops` remained `Active` even though its tracked course URL (`https://www.netacad.com/courses/introduction-to-cybersecurity`) failed to hydrate beyond the spinner shell in automated headless checks (`unreadable_or_empty`), relying instead on a generic sentence from `https://www.netacad.com/`. `cisco-netacad-network-defense` similarly rendered only a header and spinner while `<title>` caused `"Page check passed..."` to be logged in `inspection_notes`.
2. `databricks-genai-engineer-path` had returned HTTP `404` since `2026-11-16`, yet `policy_engine.py` re-marked its pre-404 screenshot (`docs/screenshots/databricks-genai-engineer-path.png`) as `visual_proof.status = "verified"`.
3. `src/evidence_check.py` left `UNREADABLE` runs neutral forever and used `MISSES_BEFORE_DEMOTION = 4` (while the README documented `2`), and degraded/broken offers had no automatic retirement after sitting unreviewed.

**What changed.**
- Standardized Degrade & Retire rules in `src/constants.py`, `src/dom_inspector.py`, `src/inspector.py`, `src/evidence_check.py`, `src/main.py`, and `src/policy_engine.py`:
  - Pages rendering `< 200` readable body characters without affirmative body text now count as unreadable rather than `"Page check passed"`.
  - Two consecutive missing quotes, unreadable quote pages, or transient/unreadable DOM loads degrade `Active` entries to `Review Needed` (`MISSES_BEFORE_DEMOTION = 2`).
  - Persistently broken links (`4+` failures), sustained unreadable pages (`6+` failures), or degraded/broken entries left unreviewed past `7` days retire cleanly to `Expired`, and stale failure screenshots are cleared rather than marked `"verified"`.
- Downgraded `cisco-netacad-cyberops` to `Review Needed` in `data/curated_policies.json`, retired `databricks-genai-engineer-path` to `Expired`, and deleted its stale pre-404 screenshot (`docs/screenshots/databricks-genai-engineer-path.png`). Entries unreviewed past 7 days (`cisco-rev-up-recert`, `postman-api-expert`) retire to `Expired` automatically on rebuild.

## 2026-11-21: Re-read of active quotes, resolution of 13 unconfirmed offers, and historical campaign sourcing

- **AWS Educate quote update and re-read:** The AWS Educate quote had changed on the vendor landing page and accumulated headless load misses. It was updated to the current live vendor sentence ('Build your cloud skills at your own pace, on your own time, and completely for free'), tested, and restored to 0 consecutive misses. All 10 active quotes were re-read and verified for review due date 2026-12-16.
- **13 Unconfirmed offers sourced:** Located current vendor pages and recorded verbatim quotes for the 13 triage offers previously lacking source quotes, with automated sentence checks confirming 13/13 matches on live vendor domains.
- **13 Historical archive rows sourced:** Verified Wayback Machine archive links resolving to actual vendor snapshots for each historical campaign row.
- **Dashboard section titles synchronized:** Renamed navigation and section headers to match the README ('Vendor Engineering News' and 'Where and How Vouchers Are Applied (Checkout Guide)').
- **Grandiose internals renamed:** Renamed 'truth oracle' and 'truth verification' to plain names ('policy engine' and 'policy note'), test-guarded across codebase.

## 2026-11-16: Verification claims were overstated and some proofs were not real

A review of the repository found that it claimed more checking than it performed. Much of the earlier content was produced by AI coding agents and was not checked by a person before publication. The following was wrong and has been changed.

**Proof images that were not screenshots.** Eight offers added on 2026-11-14 had "proof" images that were generated cards with typed text, not captures of the vendor page. They were presented as screenshot proof and the offers were described as "Playwright DOM Verified". The images have been deleted and the offers are marked as having no screenshot. The offers concerned are `aws-cloud-quest-practitioner`, `aws-educate-machine-learning`, `cisco-netacad-network-defense`, `databricks-genai-engineer-path`, `gcp-cloud-digital-leader-genai`, `linux-foundation-intro-linux`, `ms-applied-skills-azure-openai` and `oracle-oci-security-cert-prep`.

**Historical "proofs".** The archive of past campaigns linked screenshots that showed today's generic vendor pages or error pages, not the original campaigns. Those images have been deleted. The archive entries were written by hand and are now labelled as not independently verified.

**Invented voucher codes.** Every offer carried a `voucher_code` value such as `CC-FREE-1M`. None of these were real codes. The field has been removed from the data, the schema and the output. If you tried to use one of them, it was never valid.

**"$0 Confirmed" and "100% Verified".** The automated check only loads the page and looks for closure wording and for words such as "free" or "badge". It never confirmed a price. The labels now say "Page checked". Badges and summary rows claiming "100% verified", "zero scam domains" and "policy corroborated" have been removed.

**"Total value saved".** The dollar total summed list prices, including made-up values for courses and badges that are free to everyone. It has been removed.

**Juniper Open Learning listed as free.** It was shown as a free voucher with a confirmed $0 balance while its own note said the voucher is a 75% discount with about $50 still payable. It is now described as a partial discount.

**Offers listed as Active without anyone having read the terms.** Policy notes are written by hand in `data/curated_policies.json`. Their review dates had passed without effect, and no note recorded who had read the vendor page or what it said. Two rules now apply: a note past its review date cannot keep an offer Active, and a note without a quoted source (who read it, when, the page, and the sentence) cannot keep an offer Active.

**Re-check of all 28 open offers on 2026-11-16.** Each tracked vendor page was loaded and read by an AI agent (Claude), not by a person; each entry says so in `reviewed_by`. Results:

- 10 offers have a sentence on the vendor page that states the terms and are listed as Active with that sentence quoted: Snowflake Hands-On Essentials, Qualys training, the Databricks Generative AI Fundamentals badge, the Databricks Fundamentals badge, AWS Educate, Juniper Open Learning (a 75% discount with $50 payable, not free), Linux Foundation Introduction to Linux (course only), Cisco Networking Academy Introduction to Cybersecurity, Cisco Networking Academy Network Defense, and Google Skills (a no-cost subscription limited to 35 credits a month).
- 2 are retired: Microsoft Applied Skills "Develop generative AI solutions with Azure OpenAI Service" (the page says the assessment has been retired) and the Oracle OCI Generative AI learning path (the page says the course may be retired or obsolete). Both had been listed as Active and free.
- 3 links are dead: the MongoDB certification page, the Databricks Generative AI Engineer page, and the AWS Cloud Quest course link.
- 13 could not be confirmed and stay under "Needs re-check", each with a note saying what the page did and did not state. Examples: the Postman page showed a paid promotion; the Red Hat page offers a free skills assessment but no badge; the GitLab page says the learning content is free but does not give the exam price; the Oracle pages showed no terms without signing in.

The nine free entries are free courses and unproctored badges. None is an exam voucher. **No free proctored exam offer is currently confirmed in this list.**

**The automated "Active" signal was unreliable.** The keyword page check was measured against the 28 hand-read pages with `scripts/evaluate_checker.py`. It called 19 offers Active; the reader could confirm the terms for 9 of them. It called a retired credential Active. It no longer decides whether an offer is Active: new leads enter as "Review Needed", and "has been retired" wording is now treated as closed.

**New automated check.** For offers with a quoted source, the pipeline reloads the page and looks for that exact sentence (`src/evidence_check.py`). If it is missing in two consecutive runs, the offer stops being shown as Active. On its first run it found 9 of the 10 Active sentences; the AWS Educate sentence was not found in the headless load, and that offer will be demoted if it happens again.

**Dashboard.** Cards showed a "Challenge Window / Active Sprint" progress bar that was a fixed 76% decoration, a "$0.00 Apply" button, a "Claim Free" link with a confetti effect, and a "PRO" label. A free badge was tagged "Exam Wave" with a list price. These have been removed or corrected. Cards now show the quoted vendor sentence, who read it and when, and the result of the automated sentence check. Offer-type labels were rewritten to match what the quoted sentence supports.

**Test files in the proof folder.** `docs/screenshots/test-candidate.png` and `docs/screenshots/test-spa-offer.png` were leftovers from test runs and have been deleted.

**Licence badge.** The README showed an MIT badge although the repository has no LICENSE file. The badge is now shown only when a LICENSE file exists.

**Project documentation.** `PROJECT.md` described modules and test files that were never written. It now describes what is in the repository.

### Not yet corrected

- The 10 Active entries were read by an AI agent, not by a person. A person should re-read each quoted source.
- The 13 offers in "Needs re-check" may be real offers whose terms are on a different page from the one tracked. Nobody has looked for those pages.
- The historical archive (13 entries, with dates and exam codes) has not been checked against any source. Treat it as unverified.
- The claim steps and checkout guides were written without testing the flows.
- The news section is pulled from feeds without review.

## 2026-11-17: Screenshot records were inconsistent after the first pipeline run on the new code

**What was wrong.** After the pipeline run of 2026-11-17 05:21 UTC, `data/offers.json` on `main` had nine offers marked as having a screenshot with no path or capture time recorded, and thirteen historical entries carrying a screenshot path although no image exists for them. The tests caught this on the next scheduled run (06:59 UTC), which failed, so no further data updates or deploys happened until this fix.

**Cause.** `src/truth_oracle.py` set the screenshot status when a capture existed without restoring the path, and `src/inspector.py` wrote a path onto historical entries whether or not an image existed.

**What changed.** Both rules were fixed. The nine records now point at their captures, with the capture time taken from that run's inspection time; the thirteen paths were cleared. Two of the nine captures show nothing useful: the MongoDB page is a 404 and the Oracle security page is nearly blank. They are real captures and are left as they are.

## 2026-11-17: Dashboard showed a wrong check time, unsourced prices and leftover claims

Found in a review of the dashboard in a browser.

- **"Last sync" showed the current time.** The card labelled "Time of the last automated link check" had its UTC value overwritten every second by the page clock, so it disagreed with the IST value beside it (for example "15:25 UTC • 13:20 IST"). It now shows the time of the last check in all four time zones.
- **Offers were ordered by unsourced prices.** The default sort was "Highest Value ($$$)", using `value_usd`, and the table, timeline and matrix views showed "List price $…" from the same field. No source is recorded for those prices. The sort now defaults to provider name, the value sorts are removed, and only quoted co-pay terms are shown.
- **Leftover wording.** Labels still said "vouchers" (the site holds none), "Active Discounts 18" (a count of all statuses; 1 discount was active), "verifiable Credly/Skill badges" (some entries are courses), and status messages in the screenshot dialog said "the screenshot below captures the campaign portal as audited" for past campaigns whose screenshots had been deleted, and "Official 75% Discount Voucher". These are reworded to what the data supports.
- **A test image was published again.** `docs/screenshots/test-spa-offer.png`, deleted on 2026-11-16, was re-created by a test and committed by the scheduled run. The test now removes it and `docs/screenshots/test-*.png` is ignored by git.
- **Sounds were on by default.** The page played synthesised click sounds on interactions unless turned off. They are now off unless the visitor turns them on.

## 2026-11-26: Overhaul of verification pipeline, data quotes, and dashboard

**What was wrong.**
1. Several inactive or fabricated subsystems remained in `src/` and persisted noisy or misleading fields into `data/offers.json` (`vlm_verdict`, `visual_confidence_score`, `badge_phash_matched`, duplicate `truth_verification` blocks, `self_healing_event`, `last_truth_corroborated`, `https://certpulse.org/truth` fallback URLs).
2. `src/evidence_check.py` matched quotes before enforcing `MIN_READABLE_CHARS` and reused a single Playwright page after `ERR_NAME_NOT_RESOLVED`, allowing error/empty pages to fail downstream checks.
3. Automated checks in `src/main.py` (`apply_self_healing`), `src/inspector.py`, and `src/collector.py` retained paths that could promote non-Active records or new leads to `Active` without curated quotes.
4. `cisco-netacad-cyberops` and `cisco-netacad-network-defense` relied on single-word `"evidence_quote": "FREE"`, and `cisco-netacad-network-defense` was mislabeled `verified_100pct_free` despite being an unproctored course. `mongodb-developer-cert` and `aws-cloud-quest-practitioner` still pointed at 404 URLs. `ms-applied-skills` cited an ended March 2026 challenge URL.

**What changed.**
- Removed unused heuristic/theatrical modules (`vlm/`, `network/`, `vlm_engine.py`, `network_verifier.py`, `visual_hasher.py`, `cart_emulator.py`, `temporal_analyzer.py`, `adaptive_verifier.py`, `accessibility_scanner.py`, `audit_ledger.py`, `truth_oracle.py`) and replaced blank/invalid screenshot checks with a Pillow check in `src/dom_inspector.py`.
- Enforced strict unidirectional governance: automated crawlers never promote triage/closed/candidate offers to `Active`; live failures are not overwritten back to `Active`.
- Re-read live vendor pages on `2026-11-26`:
  - `cisco-netacad-cyberops`: updated evidence to verbatim sentence on `https://www.netacad.com/`.
  - `cisco-netacad-network-defense`: recategorized to `free_unproctored_badge` and demoted to `Review Needed` (no full prose pricing sentence on course page).
  - `mongodb-developer-cert`: updated URL to `https://learn.mongodb.com/pages/certification-program` with verbatim Students/Educators FREE exam quote and 50% discount disclosure, and re-captured screenshot.
  - `aws-cloud-quest-practitioner`: updated URL to `https://aws.amazon.com/training/digital/immersive-learning/` with verbatim limited-access quote (`Review Needed`), and re-captured screenshot.
  - `ms-applied-skills`: removed ended March 2, 2026 challenge quote; retained `Review Needed` on `https://learn.microsoft.com/en-us/credentials/applied-skills/`.
  - Updated `reviewed_on` (`2026-11-26`), `reviewed_by` (`agent:Gemini (page read by an AI agent, not re-read by a person)`), and `review_due_utc` (`2026-12-26T00:00:00Z`) for all live-checked entries.
- Rebuilt `docs/index.html` from Jinja2 templates (`src/builders/templates/` & `src/builders/static/`) without external CSS CDNs or decorative animations, and capped inline README news at the 10 newest items.

