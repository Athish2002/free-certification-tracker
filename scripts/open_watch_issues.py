"""
Opens a GitHub issue for each watched page whose offer wording changed in the latest run.

Reads the `latest` list in data/watchlist_changes.json (written by src/watchlist.py) and uses the
`gh` CLI. If an open issue for the same page already exists, the change is added as a comment
instead of opening a second issue. Needs GH_TOKEN with permission to write issues.

Usage: python scripts/open_watch_issues.py [--dry-run]
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from src.watchlist import CHANGES_FILE, issue_body  # noqa: E402

LABEL = "watchlist"
REVIEW_DUE_TITLE = "[REVIEW DUE] Curated offer policies expiring within 5 days"
TELEMETRY_FILE = ROOT / "data" / "run_telemetry.json"


def format_review_due_body(expiring: list[dict]) -> str:
    lines = [
        "The following `Active` offers have `review_due_utc` expiring within **5 days**.",
        "Re-read each vendor page live and update `data/curated_policies.json` or `data/freebies.json` (`reviewed_on`, `reviewed_by`, `evidence_quote`, `review_due_utc`) to prevent automatic downgrade to `Review Needed`.",
        "",
    ]
    for item in expiring:
        due = str(item.get("review_due_utc") or "")[:10]
        lines.append(
            f"- **{item.get('id')}** ({item.get('title')}): due `{due}` ({item.get('days_remaining')}d left) — {item.get('evidence_url')}"
        )
    return "\n".join(lines) + "\n"


def _upsert_issue(title: str, body: str, dry_run: bool) -> int:
    if dry_run:
        print(f"--- would open/update: {title}\n{body}\n")
        return 0
    found = _gh(["issue", "list", "--state", "open", "--search", f'"{title}" in:title', "--json", "number"])
    numbers = [i["number"] for i in json.loads(found.stdout or "[]")] if found.returncode == 0 else []
    if numbers:
        res = _gh(["issue", "comment", str(numbers[0]), "--body-file", "-"], body)
    else:
        res = _gh(["issue", "create", "--title", title, "--label", LABEL, "--body-file", "-"], body)
        if res.returncode != 0 and "label" in (res.stderr or "").lower():
            res = _gh(["issue", "create", "--title", title, "--body-file", "-"], body)
    if res.returncode != 0:
        print(f"FAILED for {title}: {(res.stderr or '').strip()[:300]}")
        return 1
    print(f"OK {title}: {(res.stdout or '').strip()}")
    return 0


def issue_title(change: dict) -> str:
    return f"[WATCH] {change.get('vendor')}: {change.get('name')} changed"


def _gh(args: list[str], body: str | None = None) -> subprocess.CompletedProcess:
    return subprocess.run(["gh", *args], input=body, capture_output=True, text=True, encoding="utf-8", check=False)


def main() -> int:
    dry_run = "--dry-run" in sys.argv
    try:
        latest = json.loads(CHANGES_FILE.read_text(encoding="utf-8")).get("latest", [])
    except (OSError, ValueError):
        latest = []
    if not latest:
        print("No watchlist changes in the latest run.")

    failures = 0
    for change in latest:
        title = issue_title(change)
        body = issue_body(change)
        failures += _upsert_issue(title, body, dry_run)

    try:
        expiring = json.loads(TELEMETRY_FILE.read_text(encoding="utf-8")).get("expiring_reviews", [])
    except (OSError, ValueError):
        expiring = []
    if expiring:
        failures += _upsert_issue(REVIEW_DUE_TITLE, format_review_due_body(expiring), dry_run)
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
