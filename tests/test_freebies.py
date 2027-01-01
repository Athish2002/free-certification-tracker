"""Rules for data/freebies.json: every entry is sourced, and an entry stops being listed as open when its evidence lapses."""

import json
from datetime import UTC, datetime, timedelta

import pytest

from src.freebies import FREEBIES_FILE, KINDS, group_open, recheck_reason

ENTRIES = json.loads(FREEBIES_FILE.read_text(encoding="utf-8"))["freebies"]


@pytest.mark.parametrize("entry", ENTRIES, ids=lambda e: e["id"])
def test_entry_is_sourced(entry):
    read_on = datetime.fromisoformat(entry["reviewed_on"]).replace(tzinfo=UTC)
    assert recheck_reason(entry, now=read_on) is None
    assert entry["kind"] in {k for k, _, _ in KINDS}
    assert entry["benefit"] and entry["who"]
    assert "voucher_code" not in entry


def test_ids_are_unique():
    assert len({e["id"] for e in ENTRIES}) == len(ENTRIES)


def test_lapsed_evidence_moves_entry_to_recheck():
    entry = dict(ENTRIES[0])
    read_on = datetime.fromisoformat(entry["reviewed_on"]).replace(tzinfo=UTC)
    later = read_on + timedelta(days=60)
    assert "last found" in recheck_reason(entry, now=later)
    still_there = {"consecutive_misses": 0, "last_found_at": (later - timedelta(days=1)).isoformat()}
    assert recheck_reason({**entry, "evidence_check": still_there}, now=later) is None
    assert "missing" in recheck_reason({**entry, "evidence_quote": ""}, now=read_on)
    assert recheck_reason({**entry, "evidence_check": {"consecutive_misses": 1}}, now=read_on) is None
    gone = {**entry, "evidence_check": {"consecutive_misses": 2}}
    gone["recheck_reason"] = recheck_reason(gone, now=read_on)
    assert "no longer" in gone["recheck_reason"]
    assert group_open([gone]) == []


def test_scan_reports_new_wording_and_lost_quotes_without_editing_entries(tmp_path, monkeypatch):
    import src.freebies as fb

    filler = "Plain text that fills the page so that it counts as readable. " * 5
    entry = {**ENTRIES[0], "evidence_url": "https://a.example/", "evidence_quote": "Get $10k in credits today.", "limit_quotes": [], "supporting_quotes": []}
    files = {"FREEBIES_FILE": {"freebies": [entry]}, "WATCH_FILE": {"pages": [{"name": "B", "url": "https://b.example/"}]}}
    for name in ("FREEBIES_FILE", "WATCH_FILE", "CHECKS_FILE", "SCAN_FILE"):
        monkeypatch.setattr(fb, name, tmp_path / f"{name}.json")
        if name in files:
            (tmp_path / f"{name}.json").write_text(json.dumps(files[name]), encoding="utf-8")
    before = fb.FREEBIES_FILE.read_bytes()

    def scan(a, b):
        return fb.run_scan(lambda urls: {"https://a.example/": (a, ""), "https://b.example/": (b, "")})

    good = f"{filler}\nGet $10k in credits today."
    first = scan(good, filler)
    assert first["changes"] == [] and first["quotes_not_found"] == []

    second = scan(filler, f"{filler}\nNew: free credits for students")
    assert [c["new_wording"] for c in second["changes"]] == [["new: free credits for students"]]
    assert second["quotes_not_found"][0]["times_in_a_row"] == 1
    assert fb.load_freebies()[0]["evidence_check"]["consecutive_misses"] == 1

    third = scan(good, None)
    assert third["changes"] == [] and [p["name"] for p in third["unreadable"]] == ["B"]
    assert scan(good, f"{filler}\nNew: free credits for students")["changes"] == []
    assert fb.FREEBIES_FILE.read_bytes() == before


def test_lines_about_codes_are_not_stored():
    from src.freebies import offer_lines

    assert offer_lines("Get started for free with TRYIT promo code\nFree plan for students") == ["free plan for students"]
