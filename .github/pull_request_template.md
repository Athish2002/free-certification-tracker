## Pull Request Description

### Summary of Changes
- Briefly describe the offer, policy update, or bug fix.

### Evidence Checklist
- [ ] For new or modified offers, the official vendor URL is on an authentic vendor domain (HTTPS).
- [ ] A verbatim sentence stating the offer terms is quoted directly in `data/curated_policies.json`.
- [ ] The `reviewed_on` date is set to today and `reviewed_by` contains your handle.
- [ ] `review_due_utc` is set to within 30 days of `reviewed_on`.
- [ ] Derived files were regenerated using `python -m src.builders` (no manual edits to README.md or docs/index.html).
- [ ] Invariant tests pass cleanly (`pytest tests/test_invariants.py -q`).
