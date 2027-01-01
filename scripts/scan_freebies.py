"""
Daily freebies scan. Separate from the certification pipeline (python -m src.main).

Loads every page behind data/freebies.json and data/freebies_watch.json, checks that each quoted sentence is still
there, and reports offer wording that is new since earlier scans. A person decides what to do with the report: the
scan never adds or edits an entry.

Usage:
  python scripts/scan_freebies.py            scan, save the results, print the report
  python scripts/scan_freebies.py --issue    also open or update a GitHub issue when something needs reading
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from scripts.open_watch_issues import _upsert_issue  # noqa: E402
from src.freebies import load_freebies, run_scan  # noqa: E402

ISSUE_TITLE = "[FREEBIES] Vendor pages to read"
MAX_LINES = 15


def format_report(result: dict[str, Any], recheck: list[dict[str, Any]]) -> str:
    """Markdown report. Empty when nothing needs a person."""
    parts: list[str] = []
    if result["quotes_not_found"]:
        parts.append("**Quoted sentence not found.** After two scans in a row the entry stops being listed as open.")
        parts += [
            f"- `{q['id']}` ({q['times_in_a_row']} in a row): {q['url']}\n" + "\n".join(f'  - "{m}"' for m in q["missing"])
            for q in result["quotes_not_found"]
        ]
    if recheck:
        parts += ["", "**Not listed as open until re-read.** Update `data/freebies.json` after reading the page."]
        parts += [f"- `{e['id']}`: {e['recheck_reason']} {e['evidence_url']}" for e in recheck]
    for change in result["changes"]:
        lines = change["new_wording"]
        parts += ["", f"**New wording on {change['name']}** ({change['url']})"]
        parts += [f"- {line}" for line in lines[:MAX_LINES]]
        if len(lines) > MAX_LINES:
            parts.append(f"- (and {len(lines) - MAX_LINES} more)")
    if not parts:
        return ""
    return "\n".join([*parts, "", "New wording does not mean an offer is open. Read the page before adding anything."])


def main() -> int:
    result = run_scan()
    print(f"Read {result['pages_read']} pages. Could not read {len(result['unreadable'])}.")
    for page in result["unreadable"]:
        print(f"  not readable: {page['name']} {page['url']}")
    report = format_report(result, [e for e in load_freebies() if e["recheck_reason"]])
    print(report or "Nothing needs reading.")
    if report and "--issue" in sys.argv:
        return _upsert_issue(ISSUE_TITLE, report, dry_run=False)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
