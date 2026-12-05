"""Install the add-on file you just built into this computer's Anki, keeping your settings.

    python tools/package_addon.py [--release]   # build dist/audio_review.ankiaddon first
    python tools/install_addon.py [--target <addons21 folder>]

It does what Anki's own installer does, without Anki: the old files in addons21/car_review are
removed (except meta.json, which holds your settings, and user_files/) and the file is unpacked
there. A test build (--release) brings its build.json, so this computer is offered later test
builds like a tester's; a plain build has none, so it isn't (it's a developer's copy).
Restart Anki afterwards for in-Anki code; the helper picks up its files at its next start.
"""

from __future__ import annotations

import argparse
import os
import shutil
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BUILT = ROOT / "dist" / "audio_review.ankiaddon"
KEEP = {"meta.json", "user_files"}


def anki_addons() -> Path:
    if sys.platform == "win32":
        return Path(os.environ["APPDATA"]) / "Anki2" / "addons21"
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "Anki2" / "addons21"
    return Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share") / "Anki2" / "addons21"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--target", type=Path, help="the addons21 folder (default: this computer's Anki)")
    parser.add_argument("--file", type=Path, default=BUILT, help="the .ankiaddon file to install")
    args = parser.parse_args()
    addons = args.target or anki_addons()
    if not addons.is_dir():
        sys.exit(f"No Anki add-ons folder at {addons}. Open Anki once, or pass --target.")
    if not args.file.exists():
        sys.exit(f"{args.file} doesn't exist: run python tools/package_addon.py first.")
    folder = addons / "car_review"
    folder.mkdir(exist_ok=True)
    for item in folder.iterdir():
        if item.name in KEEP:
            continue
        shutil.rmtree(item) if item.is_dir() else item.unlink()
    with zipfile.ZipFile(args.file) as z:
        for name in z.namelist():
            target = (folder / name).resolve()
            if name.endswith("/") or not str(target).startswith(str(folder.resolve()) + os.sep):
                continue
            if name.startswith("user_files/") and target.exists():
                continue
            z.extract(name, folder)
        test_build = "build.json" in z.namelist()
    print(f"Installed into {folder} ({'a test build: later ones are offered' if test_build else 'not a test build'}). "
          "Restart Anki to use it.")


if __name__ == "__main__":
    main()
