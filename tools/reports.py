"""Read the problem reports people sent (Tools > Audio Review > Report a problem, or the phone's More).

Needs the relay's REPORTS_KEY: from the RELAY_ADMIN_KEY variable, else local/reports-key.txt
(git-ignored). Each report is saved to local/reports/<number>.json and summarised here.

    python tools/reports.py                 new reports since the last run
    python tools/reports.py --all           every report the relay still keeps (30 days)
    python tools/reports.py --delete-upto N delete reports 1..N from the relay once read

RELAY_URL points it at another relay (the local one: http://127.0.0.1:8787/v1).
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parent.parent
RELAY = os.environ.get("RELAY_URL", "https://car-review-relay.ankicardreview.workers.dev/v1")
FOLDER = ROOT / "local" / "reports"
SEEN = FOLDER / "last-seen.txt"


def admin_key() -> str:
    key = os.environ.get("RELAY_ADMIN_KEY")
    if not key:
        path = ROOT / "local" / "reports-key.txt"
        if not path.exists():
            sys.exit("No key: set RELAY_ADMIN_KEY or put the key in local/reports-key.txt.")
        key = path.read_text(encoding="utf-8").strip()
    return key


def fetch(after: int, key: str) -> list[dict]:
    reports = []
    while True:
        r = requests.get(f"{RELAY}/report", params={"after": after}, headers={"X-Admin-Key": key}, timeout=30)
        if r.status_code in (403, 404):
            sys.exit(f"The relay refused ({r.status_code}): wrong key, or REPORTS_KEY isn't set on it.")
        r.raise_for_status()
        page = r.json()["reports"]
        if not page:
            return reports
        reports += page
        after = page[-1]["id"]


def summary(number: int, created: int, data: dict) -> str:
    when = time.strftime("%Y-%m-%d %H:%M", time.localtime(created / 1000))
    lines = [f"#{number}  {when}  from the {data.get('from', '?')}  pairing {data.get('phone_pairing') or '-'}"]
    if data.get("from") == "phone":
        lines.append(f"  app v{data.get('app')}  {(data.get('phone') or {}).get('platform', '')}")
    else:
        system = data.get("system") or {}
        lines.append(f"  add-on {data.get('addon')}  Anki {data.get('anki')}  {system.get('os', '')}")
    if data.get("contact"):
        lines.append(f"  contact: {data['contact']}")
    lines += ["  " + line for line in str(data.get("message", "")).splitlines()]
    return "\n".join(lines)


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--all", action="store_true", help="show every report, not just new ones")
    parser.add_argument("--delete-upto", type=int, metavar="N", help="delete reports up to number N")
    args = parser.parse_args()
    key = admin_key()

    if args.delete_upto:
        r = requests.delete(f"{RELAY}/report", params={"upto": args.delete_upto},
                            headers={"X-Admin-Key": key}, timeout=30)
        r.raise_for_status()
        print(f"Deleted {r.json().get('deleted', 0)} report(s) from the relay.")
        return

    FOLDER.mkdir(parents=True, exist_ok=True)
    after = 0 if args.all or not SEEN.exists() else int(SEEN.read_text().strip() or 0)
    reports = fetch(after, key)
    if not reports:
        print("No new reports." if after else "No reports.")
        return
    for row in reports:
        try:
            data = json.loads(row["data"])
        except ValueError:
            data = {"message": row["data"]}
        (FOLDER / f"{row['id']}.json").write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
        print(summary(row["id"], row["created"], data), end="\n\n")
    SEEN.write_text(str(max(int(SEEN.read_text() or 0) if SEEN.exists() else 0, reports[-1]["id"])))
    print(f"{len(reports)} report(s); full copies in local/reports/.")


if __name__ == "__main__":
    main()
