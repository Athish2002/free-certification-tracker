"""
Opens a GitHub issue when a scheduled workflow fails, and closes it after the next run that works, so that a tracker
that stopped updating does not go unnoticed. Needs GH_TOKEN with permission to write issues.

Usage: python scripts/report_run.py "<workflow name>" "<job results, space separated>" <run url>
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from scripts.open_watch_issues import _gh, _upsert_issue  # noqa: E402


def main(workflow: str, results: str, run_url: str) -> int:
    title = f"[FAILING] {workflow}"
    if "failure" in results.split():
        body = f"The run failed, so the site was not updated or could not be checked.\n\nRun: {run_url}\n\nThis issue closes itself after a run that works."
        return _upsert_issue(title, body, dry_run=False)
    if "cancelled" in results.split():
        print("Cancelled: nothing to report.")
        return 0
    found = _gh(["issue", "list", "--state", "open", "--search", f'"{title}" in:title', "--json", "number,title"])
    if found.returncode != 0:
        print(f"Could not list issues: {(found.stderr or '').strip()[:300]}")
        return 1
    for issue in json.loads(found.stdout or "[]"):
        if issue["title"] == title:
            _gh(["issue", "close", str(issue["number"]), "--comment", f"Working again: {run_url}"])
            print(f"Closed issue {issue['number']}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(*sys.argv[1:4]))
