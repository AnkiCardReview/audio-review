"""End-to-end check of the relay with a throwaway pairing: encrypt, upload, list, download,
decrypt, and confirm wrong keys and oversized files are refused. Deletes its box at the end.

    python tools/relay_check.py
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

import requests

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "addon"))
from car_review.pairing import Pairing  # noqa: E402

# RELAY_URL=http://localhost:8787/v1 checks a local `wrangler dev` instead.
RELAY = os.environ.get("RELAY_URL", "https://car-review-relay.ankicardreview.workers.dev/v1")


def main() -> None:
    p = Pairing.new()
    box = f"{RELAY}/{p.box_id}"
    auth = {"X-Write-Key": p.write_key}
    results = []

    def check(label: str, ok: bool) -> None:
        results.append(ok)
        print(("PASS " if ok else "FAIL ") + label)

    secret_text = b'{"cards": ["made-up test card"]}'
    blob = p.encrypt("list", secret_text)
    check("encrypted data doesn't contain the plain text", b"made-up" not in blob)

    r = requests.put(f"{box}/list", data=blob, headers=auth, timeout=30)
    check(f"upload accepted ({r.status_code})", r.status_code == 200)

    r = requests.get(f"{box}/list", timeout=30)
    check("download matches upload", r.status_code == 200 and r.content == blob)
    check("downloaded file decrypts to the original", p.decrypt("list", r.content) == secret_text)
    stamp = r.headers.get("X-Updated", "")
    r = requests.get(f"{box}/list", params={"since": stamp}, timeout=30)
    check(f"unchanged file answers 204 with no body ({r.status_code})", r.status_code == 204 and not r.content)
    r = requests.get(f"{box}/list", params={"since": "1"}, timeout=30)
    check("changed file is sent again", r.status_code == 200 and r.content == blob)

    try:
        p.decrypt("grades/x", r.content)
        check("file can't be passed off under another name", False)
    except Exception:
        check("file can't be passed off under another name", True)

    r = requests.get(box, timeout=30)
    check("listing shows the file", r.ok and [f["name"] for f in r.json()["files"]] == ["list"])

    for name in ("audio/a1", "grades/g1", "grades/g2"):
        requests.put(f"{box}/{name}", data=b"x" * 10, headers=auth, timeout=30)
    r = requests.get(box, params={"prefix": "grades/"}, timeout=30)
    check("prefix listing shows only those files",
          r.ok and [f["name"] for f in r.json()["files"]] == ["grades/g1", "grades/g2"])
    r = requests.delete(f"{box}/grades/g1", headers=auth, timeout=30)
    r = requests.get(box, params={"prefix": "grades/"}, timeout=30)
    check("single file deleted", r.ok and [f["name"] for f in r.json()["files"]] == ["grades/g2"])

    # The phone's forms: the key as the body's first line, no custom header (no CORS preflight).
    key_line = p.write_key.encode() + b"\n"
    r = requests.post(f"{box}/have", data=key_line + b"phone upload", timeout=30)
    check(f"POST upload accepted ({r.status_code})", r.status_code == 200)
    r = requests.get(f"{box}/have", timeout=30)
    check("POST upload stored without the key line", r.ok and r.content == b"phone upload")
    r = requests.post(f"{box}/have", data=Pairing.new().write_key.encode() + b"\nx", timeout=30)
    check(f"POST with the wrong key refused ({r.status_code})", r.status_code == 403)
    for name in ("audio/b1", "audio/b2", "audio/b3"):
        requests.put(f"{box}/{name}", data=b"y" * 100, headers=auth, timeout=30)
    r = requests.post(f"{box}?delete", data=key_line + b"audio/b1\naudio/b2\naudio/none", timeout=30)
    left = [f["name"] for f in requests.get(box, params={"prefix": "audio/b"}, timeout=30).json()["files"]]
    check(f"batch delete removed the named files only ({r.status_code}, {r.text[:40]})",
          r.ok and r.json().get("deleted") == 2 and left == ["audio/b3"])
    r = requests.post(f"{box}?delete", data=key_line + b"../list", timeout=30)
    check(f"batch delete refuses bad names ({r.status_code})", r.status_code == 400)
    r = requests.options(f"{box}/have", headers={"Origin": "https://ankicardreview.github.io",
                                                 "Access-Control-Request-Method": "POST"}, timeout=30)
    check("CORS allows POST", "POST" in r.headers.get("Access-Control-Allow-Methods", ""))

    r = requests.put(f"{box}/list", data=b"x", headers={"X-Write-Key": Pairing.new().write_key}, timeout=30)
    check(f"write with the wrong key refused ({r.status_code})", r.status_code == 403)

    r = requests.put(f"{box}/list", data=b"x", timeout=30)
    check(f"write with no key refused ({r.status_code})", r.status_code == 401)

    r = requests.put(f"{box}/big", data=b"0" * 2_000_000, headers=auth, timeout=60)
    check(f"oversized file refused ({r.status_code})", r.status_code == 413)

    r = requests.get(f"{RELAY}/{Pairing.new().box_id}/list", timeout=30)
    check(f"someone else's empty box has nothing ({r.status_code})", r.status_code == 404)

    r = requests.delete(box, headers=auth, timeout=30)
    check("box deleted", r.status_code == 200 and requests.get(f"{box}/list", timeout=30).status_code == 404)

    # Problem reports. Reading them needs the REPORTS_KEY secret: from RELAY_ADMIN_KEY, else
    # local/reports-key.txt. Without it the test report is left to expire (30 days).
    report = f"{RELAY}/report"
    r = requests.post(report, data='{"message": "relay_check test report", "test": true}', timeout=30)
    check(f"report accepted ({r.status_code})", r.status_code == 200 and isinstance(r.json().get("id"), int))
    sent = r.json().get("id") if r.ok else None
    r = requests.post(report, data="not json", timeout=30)
    check(f"something that isn't a report refused ({r.status_code})", r.status_code == 400)
    r = requests.post(report, data='{"message": "' + "x" * 110_000 + '"}', timeout=30)
    check(f"oversized report refused ({r.status_code})", r.status_code == 413)
    r = requests.get(report, timeout=30)
    check(f"reports can't be read without the key ({r.status_code})", r.status_code in (403, 404))
    r = requests.get(report, headers={"X-Admin-Key": "wrong"}, timeout=30)
    check(f"reports can't be read with a wrong key ({r.status_code})", r.status_code in (403, 404))
    key_file = Path(__file__).resolve().parent.parent / "local" / "reports-key.txt"
    key = os.environ.get("RELAY_ADMIN_KEY") or (key_file.read_text().strip() if key_file.exists() else "")
    if key and sent:
        admin = {"X-Admin-Key": key}
        r = requests.get(report, params={"after": sent - 1}, headers=admin, timeout=30)
        got = r.json().get("reports", []) if r.ok else []
        check(f"report read back with the key ({r.status_code})", bool(got) and got[0]["id"] == sent
              and "relay_check test report" in got[0]["data"])
        r = requests.delete(report, params={"upto": sent}, headers=admin, timeout=30)
        check(f"read reports deleted ({r.status_code})", r.ok and r.json().get("deleted", 0) >= 1)
    else:
        print("(no reports key here: reading reports not checked)")

    # The database guard, only against a local relay started with a small guard, e.g.
    #   wrangler dev --local --var AUDIO_GUARD_BYTES:5000000
    # (production's is 350 MB, which a check can't fill).
    guard = int(os.environ.get("RELAY_GUARD_BYTES") or 0)
    if guard:
        q = Pairing.new()
        gbox, gauth = f"{RELAY}/{q.box_id}", {"X-Write-Key": q.write_key}
        refused, sent_audio = None, 0
        for i in range(guard // 1_500_000 + 3):
            r = requests.put(f"{gbox}/audio/g{i}", data=os.urandom(1_500_000), headers=gauth, timeout=60)
            if r.status_code == 413:
                refused = r
                break
            sent_audio += r.ok
        check(f"audio refused once the relay is nearly full, after {sent_audio} files "
              f"({refused.status_code if refused is not None else 'never'})",
              refused is not None and "full" in refused.text and sent_audio >= 1)
        r = requests.put(f"{gbox}/list", data=b"x" * 200_000, headers=gauth, timeout=60)
        check(f"a list still goes through when it's nearly full ({r.status_code})", r.ok)
        r = requests.put(f"{gbox}/grades/g1", data=b"answers", headers=gauth, timeout=60)
        check(f"answers still go through when it's nearly full ({r.status_code})", r.ok)
        requests.delete(f"{gbox}/audio/g0", headers=gauth, timeout=30)
        requests.delete(f"{gbox}/audio/g1", headers=gauth, timeout=30)
        r = requests.put(f"{gbox}/audio/again", data=os.urandom(1_500_000), headers=gauth, timeout=60)
        check(f"audio goes again once the phone has fetched some ({r.status_code})", r.ok)
        requests.delete(gbox, headers=gauth, timeout=30)

    print(f"\n{sum(results)} of {len(results)} checks passed")
    sys.exit(0 if all(results) else 1)


if __name__ == "__main__":
    main()
