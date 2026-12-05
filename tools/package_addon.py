"""Build the add-on file, for installing from a file, for testers' updates, or for AnkiWeb.

    python tools/package_addon.py                         -> dist/audio_review.ankiaddon
    python tools/package_addon.py --release [--notes "…"] -> also docs/addon/ (a test build)
    python tools/package_addon.py --check                 -> is docs/addon/ the current source?

The .ankiaddon file is a zip of addon/car_review (without caches or your meta.json, which
holds your own settings). It includes a manifest.json so double-clicking the file installs it
as "car_review"; AnkiWeb ignores the manifest and uses its own add-on number.

A test build (--release) also carries build.json (version, build number = when it was made) and
writes docs/addon/audio_review.ankiaddon plus docs/addon/latest.json (build, size, SHA-256). Once
that's committed and pushed, GitHub Pages serves it, and testers' add-ons offer the update the
next time Anki opens (updates.py). --notes is shown to them as "What's new".

--check (for CI) says whether the add-on's source has changed since the last test build, so a
push with add-on changes doesn't silently leave testers on the old version.

Nothing is uploaded: publishing on AnkiWeb is done by hand at https://ankiweb.net/shared/upload.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
import time
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SOURCE = ROOT / "addon" / "car_review"
OUT = ROOT / "dist" / "audio_review.ankiaddon"
SITE_DIR = ROOT / "docs" / "addon"
VERSION = "0.1.0"
MIN_POINT_VERSION = 241100  # Anki 24.11 (tested with 26.09)
SKIP_DIRS = {"__pycache__"}
SKIP_FILES = {"meta.json", "manifest.json", "build.json"}  # your settings; written fresh
SKIP_SUFFIXES = {".pyc", ".pyo"}


def commit_time() -> int:
    try:
        out = subprocess.run(["git", "log", "-1", "--format=%ct"], cwd=ROOT, capture_output=True, text=True, check=True)
        return int(out.stdout.strip())
    except (OSError, subprocess.CalledProcessError, ValueError):
        return int(time.time())


def files() -> list[Path]:
    found = []
    # Sorted by name as text: Windows sorts paths ignoring case, a Mac doesn't (LICENSE vs __init__.py).
    for path in sorted(SOURCE.rglob("*"), key=lambda p: p.relative_to(SOURCE).as_posix()):
        rel = path.relative_to(SOURCE)
        if path.is_dir() or any(p in SKIP_DIRS for p in rel.parts):
            continue
        if rel.name in SKIP_FILES or path.suffix in SKIP_SUFFIXES:
            continue
        found.append(path)
    return found


def source_fingerprint() -> str:
    """SHA-256 over the add-on's files (names and contents), line endings ignored, so a checkout
    on Windows and one on a Mac give the same answer."""
    digest = hashlib.sha256()
    for path in files():
        digest.update(path.relative_to(SOURCE).as_posix().encode() + b"\0")
        digest.update(path.read_bytes().replace(b"\r\n", b"\n") + b"\0")
    return digest.hexdigest()


def build_zip(out: Path, build: dict | None) -> list[str]:
    manifest = {
        "package": "car_review",
        "name": "Audio Review: hear your cards, hands-free",
        "mod": build["build"] if build else commit_time(),
        "min_point_version": MIN_POINT_VERSION,
        "human_version": VERSION,
        "homepage": "https://github.com/AnkiCardReview/audio-review",
    }
    out.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for path in files():
            z.write(path, path.relative_to(SOURCE).as_posix())
        z.writestr("manifest.json", json.dumps(manifest, indent=2))
        if build:
            z.writestr("build.json", json.dumps(build, indent=2))
    names = zipfile.ZipFile(out).namelist()
    assert "__init__.py" in names and "config.json" in names and not any("meta.json" in n for n in names)
    return names


def release(notes: str, number: int | None = None) -> None:
    build = {"version": VERSION, "build": number or int(time.time()), "source": source_fingerprint()}
    names = build_zip(OUT, build)
    target = SITE_DIR / "audio_review.ankiaddon"
    SITE_DIR.mkdir(parents=True, exist_ok=True)
    data = OUT.read_bytes()
    target.write_bytes(data)
    latest = {
        "version": VERSION,
        "build": build["build"],
        "file": target.name,
        "size": len(data),
        "sha256": hashlib.sha256(data).hexdigest(),
        "min_point_version": MIN_POINT_VERSION,
        "source": build["source"],
    }
    if notes:
        latest["notes"] = notes
    (SITE_DIR / "latest.json").write_text(json.dumps(latest, indent=2) + "\n", encoding="utf-8")
    print(f"Test build {build['build']} ({len(data) / 1e3:.0f} KB, {len(names)} files, version {VERSION}):\n"
          f"  {OUT}\n  {target}\n  {SITE_DIR / 'latest.json'}\n"
          "Commit docs/addon/ and push: testers are offered it the next time Anki opens.")


def check() -> int:
    try:
        released = json.loads((SITE_DIR / "latest.json").read_text(encoding="utf-8")).get("source")
    except (OSError, ValueError):
        released = None
    if released == source_fingerprint():
        print("docs/addon/ holds the current add-on source.")
        return 0
    print("The add-on source has changed since the last test build in docs/addon/. Testers keep the "
          "old version until you run: python tools/package_addon.py --release")
    return 1


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--release", action="store_true", help="also write a test build to docs/addon/")
    parser.add_argument("--notes", default="", help="with --release: what's new, in a sentence, for testers")
    parser.add_argument("--check", action="store_true", help="exit 1 if docs/addon/ is older than the source")
    args = parser.parse_args()
    if args.check:
        sys.exit(check())
    if args.release:
        release(args.notes)
        return
    names = build_zip(OUT, None)
    print(f"{OUT} ({OUT.stat().st_size / 1e3:.0f} KB, {len(names)} files, version {VERSION})")


if __name__ == "__main__":
    main()
