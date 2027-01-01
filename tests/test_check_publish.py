"""The publish check must fail on each kind of wrong page it claims to catch, and pass on the real files."""

import copy
import json
from datetime import UTC, datetime, timedelta

import pytest

from scripts import check_publish as cp, report_run
from src.evidence_check import FOUND, NOT_FOUND, UNREADABLE, classify_quotes
from src.freebies import MAX_DAYS_SINCE_FOUND, recheck_reason

NOW = datetime(2030, 1, 10, tzinfo=UTC)


def offer(**changes):
    base = {
        "id": "x", "title": "Example exam: 75% off", "platform": "Amazon Web Services", "status": "Active",
        "url": "https://aws.amazon.com/x", "eligibility": "Anyone", "claim_steps": "Pay the other $50.",
        "evidence_check": {"last_found_at": "2030-01-09T00:00:00+00:00", "checked_at": "2030-01-09T00:00:00+00:00"},
        "policy_note": {
            "evidence_url": "https://aws.amazon.com/x", "evidence_quote": "Pass the course test and get 75% off your exam.",
            "supporting_quotes": ["You pay just $50."], "reviewed_on": "2030-01-01", "reviewed_by": "agent:Test",
            "review_due_utc": "2030-01-31T00:00:00Z", "verdict_notes": "A discount, not a free exam.",
        },
    }
    policy = changes.pop("policy", {})
    base.update(changes)
    base["policy_note"].update(policy)
    return base


def test_a_sourced_offer_passes():
    assert cp.check_offers([offer()], NOW) == []


@pytest.mark.parametrize(
    ("changes", "expected"),
    [
        ({"claim_steps": "Pay the other $40."}, "figure $40"),
        ({"title": "Example exam: 100% off"}, "figure 100%"),
        ({"eligibility": "Guaranteed for everyone"}, "Guaranteed"),
        ({"policy": {"supporting_quotes": []}}, "figure $50"),
        ({"policy": {"evidence_quote": ""}}, "open without evidence_quote"),
        ({"policy": {"evidence_quote": "75% off $50"}}, "too short"),
        ({"policy": {"review_due_utc": "2030-01-05T00:00:00Z"}}, "after its review date"),
        ({"policy": {"review_due_utc": "2030-03-01T00:00:00Z"}}, "more than 30 days"),
        ({"policy": {"reviewed_on": "2030-01-20"}}, "in the future"),
        ({"policy": {"evidence_url": "https://coupons.example/aws"}}, "known vendor domain"),
        ({"evidence_check": {"last_found_at": "2030-01-02T00:00:00+00:00"}}, "not found on the vendor page"),
        ({"evidence_check": None}, "not found on the vendor page"),
        ({"status": "Expired"}, "still shows claim_steps, eligibility"),
    ],
)
def test_each_fault_is_caught(changes, expected):
    assert any(expected in p for p in cp.check_offers([offer(**changes)], NOW)), cp.check_offers([offer(**changes)], NOW)


def test_figures_compare_by_value_and_kind():
    assert cp.figures("$10k") == cp.figures("US$10,000") == {("$", 10000.0)}
    assert cp.figures("1M calls") == cp.figures("First 1,000,000")
    assert cp.figures("50%") != cp.figures("$50")
    assert cp.figures("LFS101 and JN0-104, read 2027-01-01, $0.00") == set()


def real_files():
    page = (cp.ROOT / "docs/index.html").read_text(encoding="utf-8")
    data = json.loads((cp.ROOT / "data/offers.json").read_text(encoding="utf-8"))["offers"]
    summary = json.loads((cp.ROOT / "data/summary.json").read_text(encoding="utf-8"))
    return data, cp.load_freebies(), page, (cp.ROOT / "README.md").read_text(encoding="utf-8"), summary


def test_the_repository_passes():
    assert cp.check_files(skip_dates=True) == []


def test_outputs_that_disagree_are_caught():
    data, freebies, page, readme, summary = real_files()
    changed = copy.deepcopy(data)
    changed[0]["status"] = "Broken Link"
    assert any("the site says" in p for p in cp.check_outputs(changed, freebies, page, readme, summary))
    assert any("summary.json" in p for p in cp.check_outputs(data, freebies, page, readme, {"active": 999}))
    unlisted = {"id": "new", "recheck_reason": None, "evidence_quote": "A sentence neither output shows."}
    found = cp.check_outputs(data, [*freebies, unlisted], page, readme, summary)
    assert sum("new: the" in p for p in found) == 2
    for leak in ("Use code SAVE2030X at checkout", '"voucher_code": "x"'):
        assert any("voucher code" in p for p in cp.check_outputs(data, freebies, page, readme + leak, summary))


def page_with(*offers):
    return f'<script id="certpulse-data" type="application/json">{json.dumps(offers)}</script>'


def test_live_site_must_match_and_be_recent():
    good = page_with(offer())
    assert cp.compare_live(good, good, NOW, 36) == []
    assert "differs" in cp.compare_live(page_with(offer(status="Expired")), good, NOW, 36)[0]
    assert "differs" in cp.compare_live(page_with(offer(), offer(id="extra")), good, NOW, 36)[0]
    assert "older than 36 hours" in cp.compare_live(good, good, NOW + timedelta(days=2), 36)[0]
    with pytest.raises(ValueError, match="no embedded offers"):
        cp.compare_live("<html></html>", good, NOW, 36)


def test_an_abandoned_page_stops_showing_offers_as_open():
    """Opens the built page with the browser clock set to a normal day, then to 40 days after the last review."""
    from playwright.sync_api import sync_playwright

    from src.builders.html_builder import generate_web_dashboard

    page_html = generate_web_dashboard({"offers": [offer()]}, {"news": []}, "2030-01-09T00:00:00Z")
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        for day, status, notice in (("2030-01-10", "Active", 0), ("2030-02-10", "Review Needed", 1)):
            tab = browser.new_page()
            errors = []
            tab.on("pageerror", lambda e, errors=errors: errors.append(str(e)))
            tab.clock.set_fixed_time(f"{day}T00:00:00Z")
            tab.set_content(page_html)
            assert tab.evaluate("window.offersData[0].status") == status
            assert tab.locator("#staleNotice").count() == notice
            counts = tab.locator("[data-active-count]").all_inner_texts()
            assert set(counts) == {"1" if status == "Active" else "0"}
            assert errors == []
            if notice:
                assert "2030-01-09" in tab.locator("#staleNotice").inner_text()
                assert "claim_steps" not in tab.evaluate("Object.keys(window.offersData[0])")
        browser.close()


def test_every_recorded_quote_must_be_on_the_page():
    page = "Plain filler text. " * 30 + "\nFree for students.\nUp to $50 in credits."
    assert classify_quotes(["Free for students.", "Up to $50 in credits."], page) == (FOUND, [])
    assert classify_quotes(["Free for students.", "Up to $90 in credits."], page) == (NOT_FOUND, ["Up to $90 in credits."])
    assert classify_quotes(["Free for students."], None) == (UNREADABLE, [])


def test_freebies_lapse_when_the_scan_stops():
    entry = {**offer()["policy_note"], "evidence_check": {"last_found_at": "2030-01-09T00:00:00+00:00"}}
    assert recheck_reason(entry, now=NOW) is None
    assert "last found" in recheck_reason(entry, now=NOW + timedelta(days=MAX_DAYS_SINCE_FOUND))


def test_report_opens_on_failure_and_closes_on_success(monkeypatch):
    calls = []

    class Done:
        returncode, stderr, stdout = 0, "", '[{"number": 7, "title": "[FAILING] T"}, {"number": 8, "title": "[FAILING] T2"}]'

    monkeypatch.setattr(report_run, "_gh", lambda args, body=None: calls.append(args) or Done())
    monkeypatch.setattr(report_run, "_upsert_issue", lambda title, body, dry_run: calls.append([title]) or 0)
    report_run.main("T", "success failure skipped", "url")
    assert calls == [["[FAILING] T"]]
    calls.clear()
    report_run.main("T", "success skipped", "url")
    assert [c[:3] for c in calls[1:]] == [["issue", "close", "7"]]
    calls.clear()
    report_run.main("T", "cancelled", "url")
    assert calls == []
