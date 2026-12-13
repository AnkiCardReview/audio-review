# Testing Audio Review

Test against throwaway data: a temp `CAR_REVIEW_HOME`, a local relay, a temp copy of a collection. Never the real collection, never production for experiments. **Mute audio** in browser tests. Delete test data containing card text afterwards (temp homes, `relay/.wrangler/state`, anything in `docs/` you made).

## Tools in `tools/`
| Command | What it checks |
|---|---|
| `python tools/platform_check.py [--relay URL] [--out folder]` | Everything a new user's computer does, from nothing, in a throwaway `CAR_REVIEW_HOME`: voice setup as Settings runs it (timed), loading the voice and 10 clips (s/clip), the next day's list from a made-up collection (24 cloze cards in "Medicine"; the helper swaps an older Anki engine for the one in `morning.json`), and with `--relay` the two-computer check. Writes `results.md`/`.json`, the logs and a sample clip. GitHub Actions runs it on a Mac and on Windows for every push (below). Needs only Python with `requests`. |
| `node tools/phone_screens.mjs [--out folder] [--screens home,drive] [--offline] [--iphone] [--size 375x812]` | Screenshots of the phone app at phone size (made-up cards, muted, everything outside this computer blocked): pairing, intro, home, home with every panel open, the Storage panel, the report form filled in, a question and an answer playing. Headless Chrome or Edge through its DevTools protocol, which can emulate a 375 px phone. Default folder `local/screens`. |
| `python tools/box_preview.py [--out folder] [--auto-voice]` | Anki's Audio Review box (`main_bar.py`) in made-up states (audio ready, cards needing audio, an old send, making audio now), as HTML pages framed like Anki's light and dark deck list: open them in a browser for screenshots. Same Python as `wizard_check.py`. |
| `~/CarReview/venv/Scripts/python tools/voice_speed.py [--gpu] [--copies 1 2 4 8]` | How fast the voice makes clips with several copies running at once (each its own process, as a cloud worker would run them), and where each clip's time goes (pronunciation, voice, MP3). Made-up text, nothing saved. Don't ask for more copies than the card's memory holds (~0.6 GB each): past that it slows to a crawl. |
| `~/CarReview/venv/Scripts/python tools/format_samples.py` | Makes the audio-format test: two made-up cards in the default voice, as the original and in MP3, Opus (WebM, Ogg, CAF) and AAC at several bitrates, into `docs/formats/` with sizes in `formats.json`. Needs ffmpeg. The phone page is `docs/format-test.html` (More ▸ *For development: compare audio formats*): blind letters, Play all with headphone buttons (⏭ next sample, ⏮ again), a check of whether the phone can play and decode each format, ratings kept on the phone. |
| `python tools/wizard_check.py --shots <folder> [--dark]` | The settings window, off-screen with a throwaway collection: every page, the real Save/Finish buttons, settings-only mode. Saves screenshots (the guide's `help/images/wizard-*.png` come from here); `--dark` uses Anki's dark theme. Needs the stand-in Anki below and `QT_QPA_PLATFORM=offscreen`. |
| `python tools/anki_screens.py [--out folder] [--windows report,status] [--themes light,dark]` | Screenshots of the add-on's own Anki windows (Report a problem, empty and filled in; Status), off-screen in Anki's light and dark themes. A new window is one entry in its `WINDOWS` table. Same Python as `wizard_check.py`. |
| `python tools/addon_check.py` | The add-on's own logic in a stand-in Anki (off-screen, throwaway everything): Report a problem (what's cleaned out, sending to a pretend relay, failures in plain words, saving to a file, the window), one profile per computer (migration from `morning.json`, nothing sent or checked in another profile, *Use Audio Review in this profile*), answers from another collection left alone, Hard and Easy from the phone (previews and the applied intervals), and updating a test build end to end from a local "website" with Anki's real installer (settings kept, a mismatched file refused, no update while a job runs). Same Python as `wizard_check.py`. |
| `python tools/speech_check.py` | The speech rules on made-up card text (acronyms, mnemonics, units). With the helper's Python (`~/CarReview/venv`, which has misaki) it also checks how the voice pronounces the results. CI runs the rules part. |
| `~/CarReview/venv/Scripts/python tools/pronunciation_check.py --profile P --decks D…` | Your real cards (a temporary copy) through the speech rules and then misaki, no audio made: words said as pieces ("IgA" as "ig A") and capitals read as a word ("COPD" as "copt"). Full lists in `local/pronunciation.txt`. How the rules below were found. |
| `python tools/live_send_check.py` | Send to phone end to end against a local relay, with a pretend phone that fetches as the app does: an ordinary send leaves no audio on the relay, Send to phone hands it over within the window and ends with nothing in the mailbox, with no phone it gives up and takes its audio back, and a second send sends nothing. Small window and timeouts, so it takes about 30 s. Fake cards and audio; run with the helper's Python. |
| `python tools/two_computers_check.py` | Two pretend computers sharing one phone against a local relay: joining with a code, newest list wins, no re-voicing, answers claimed once. Fake cards and audio. |
| `python tools/relay_check.py` | The relay's API (28 checks, problem reports included: reading them back needs `RELAY_ADMIN_KEY` or `local/reports-key.txt`). Production by default; `RELAY_URL=http://127.0.0.1:8787/v1` for a local relay. Run it after every relay deploy. With `RELAY_GUARD_BYTES=5000000` against "relay-local-guard" (port 8788, started with that small guard) it also checks the database guard: audio refused, lists and answers still accepted, audio again after deletes. |
| `python tools/reports.py [--all] [--delete-upto N]` | Reads the problem reports people sent: a summary here, full copies in `local/reports/` (git-ignored). Needs the reports key as above. |
| `python tools/package_addon.py [--release [--notes "…"] \| --check]` | Builds `dist/audio_review.ankiaddon` (without `meta.json`). `--release` makes a test build (with `build.json`) and writes it and `latest.json` to `docs/addon/`, which testers' add-ons update from once pushed. `--check` exits 1 if the add-on source changed since the last test build. |
| `python tools/install_addon.py` | Unpacks the built file into this computer's Anki (`addons21/car_review`), keeping `meta.json`. A test build brings `build.json`, so this computer then follows test builds too; a plain build doesn't. |
| `python tools/pack_check.py --profile "P" --decks "A"` | The list against Anki's own study queue, on a temp copy of a collection: buried siblings, limits, order, no new cards, no two cards of a note on one day. |
| `python tools/apply_check.py --profile "P" --decks "A"` | Applying made-up phone answers to real due cards on a temp copy: Good, Again, relearning, skips, reviewed elsewhere, an earlier day, the ledger, Undo. |
| `python tools/make_pack.py --profile "P" --decks "A" [--limit 3]` | Builds a list from a temp copy and saves it for the helper to send (what Send to phone does inside Anki). |
| `tools/collection_copy.py` | `with collection_copy("P") as col:` opens a temp copy of a profile's collection with Anki's engine (used by the tools above). |
| `python tools/timing_report.py [FILE]` | Where a session's time went, from the clip timings the phone uploads (`~/CarReview/timing`). |
| `python tools/benchmark_voice.py --profile "P" --decks "A" --cards 30` | The voice's speed on real cards (nothing saved). Run with the helper's Python. |
| `python tools/make_samples.py`, `python tools/make_sounds.py` | The voice samples in `docs/samples/` and the Good/Again sounds in `docs/sounds/`. Run with the helper's Python. |
| `python tools/speech_preview.py --profile "P" --decks "A"` | What the voice would say for real cards. Writes to `local/` (git-ignored). |

## Stand-in Anki (for the settings window and Anki's main screen)
```
python -m venv %TEMP%\crq
%TEMP%\crq\Scripts\python -m pip install "aqt[qt6]==26.9.4" "anki==26.9.4"
```
Use the same version as the Anki you run (Help ▸ About). `aqt[qt6]` brings PyQt6 and its web engine (about 250 MB).
- To run a full Anki off-screen with a throwaway base folder: set `ANKI_SINGLE_INSTANCE_KEY` to something unique, or it hands over to the real Anki if that's open.
- Skip the first-run language dialog by replacing `aqt.profiles.ProfileManager.setDefaultLang`.
- Screenshots of web views need `QTWEBENGINE_CHROMIUM_FLAGS=--disable-gpu` and `QT_OPENGL=software`.

## Local relay
```
cd relay
npm install
node node_modules/wrangler/bin/wrangler.js d1 execute car-review-relay --local --file schema.sql
node node_modules/wrangler/bin/wrangler.js dev --local --port 8787 --ip 127.0.0.1
```
For problem reports, put `REPORTS_KEY=<any long text>` in `relay/.dev.vars` (git-ignored) and pass the same as `RELAY_ADMIN_KEY`. Then point the helper at it with `CAR_REVIEW_RELAY=http://127.0.0.1:8787/v1` and a temp `CAR_REVIEW_HOME`. In Claude's desktop app, start it from `.claude/launch.json` ("relay-local") rather than a shell.

## Phone app
- Serve `docs/` locally (`.claude/launch.json`: "audio-review-web", port 8765) and open it at phone size.
- Point it at a local or dead relay: `localStorage.relayUrl = 'http://127.0.0.1:8787/v1'` (port 9 for "offline"). Pair with `#pair=<code>`, or seed IndexedDB (`car-review` ▸ `kv`: `list`, `pairing`) directly.
- - Remote setup: open **Remote ▸ Set up my remote** and send key presses with `document.dispatchEvent(new KeyboardEvent('keydown', {key: 'PageDown'}))`; check `localStorage.keys` after Save. Hard and Easy only show when the seeded list has `ratings: [1, 2, 3, 4]`.
- `window.carReviewTest` exposes `forward`, `back`, `previousCard`, `next`, `advance(ms)`, `start`, `stop`, `locked`, `estimateLeft`, `studyHabits`, `dayStats`, `measureQuiet(blob)`, `clipMeta`, `list`, `state`.
- To check where clips start and stop: seed `kv` `list` and `pairing` and the `audio` store with made-up clips (both a trimmed ONNX clip and an untrimmed one), then watch the audio element's `currentTime` at `loadedmetadata` and at its last `timeupdate`. Put the test clips in a temporary folder in `docs/` and delete it afterwards.
- Edit `docs/` files with the editor tools, not Windows PowerShell 5.1's `Get-Content`/`Set-Content`: those read UTF-8 as Windows-1252 and garble ⏮ ▸ and emoji.
- Mute first: `HTMLMediaElement.prototype.play` patched to set `muted = true`.
- Screenshots: `node tools/phone_screens.mjs` (above). For a state it doesn't cover, the browser pane at 375×812 (`resize_window`). `help/images/phone-intro.jpg` is the intro screen, cropped.
- After a push, check the live version: `curl -s https://ankicardreview.github.io/audio-review/app.js | grep APP_VERSION` (usually 1–2 minutes).

## On a Mac and on Windows: GitHub Actions
`.github/workflows/checks.yml` runs **by hand only** (Actions ▸ Checks ▸ Run workflow, or `gh workflow run Checks`; until December 2026 it ran on every push), on `macos-latest` (Apple silicon) and `windows-latest`. Worth a run before a release that changes voice setup, the helper or anything Mac-specific; otherwise test locally, on Windows here and on the maintainer's Mac (`python tools/platform_check.py` runs the same steps on either):
1. `package_addon.py --check`: a warning (not a failure) if the add-on changed since the last test build.
2. A local relay (wrangler), then `platform_check.py --relay`: voice setup, audio, the next day's list, two computers.
3. `wizard_check.py` and `addon_check.py` off-screen with `aqt[qt6]` from PyPI: the settings window (with screenshots), one profile, updates.

Each run's summary page shows the results table (with timings); the logs, screenshots and a sample clip are under the run's **Artifacts**. Made-up cards only, no secrets. Nobody has used it on a real Mac day to day yet: CI covers setup and the helper, not Anki's own Mac window or a phone.

## Profiles and updates (in Anki)
- **One profile:** with the stand-in Anki, two profiles in a throwaway base folder. Open the second: the box says Audio Review works in the other profile, and nothing sends on open or close. *Use Audio Review in this profile* moves it. Phone answers whose cards are all missing from a collection are never applied or deleted there (`apply.from_another_collection`).
- **Updates:** build a test build into a temp folder, serve a `latest.json` with a higher `build`, and point `updates.SITE` at it; or test `updates.newer`/`updates.download` directly. `mw.addonManager.install` keeps `meta.json`'s config.

## The helper
- Run commands with the helper's Python from `addon/`: `CAR_REVIEW_HOME=<temp> ~/CarReview/venv/Scripts/python -m car_review.helper <command>`.
- Commands: `send`, `prepare`, `status`, `stop`, `link`, `join-offer`, `join`, `join-cancel`, `fetch-grades`, `claim-grades`, `delete-grades`, `voice-check [--gpu]`, `next-day`.
- JSON answers go to stdout and log lines to stderr (from Anki, both go to `helper.log`).
- Collection checks (the next-day list, applying answers): copy `collection.anki2` and `-wal` to a temp folder first. The real file is locked while Anki is open.
- The next day's list with its engine:
  1. Make a throwaway Python with `~/CarReview/tools/uv.exe venv --python <CarReview/python/…/python.exe>` and add `requests` and `cryptography`.
  2. Make a temp `CAR_REVIEW_HOME` with a copy of `uv.exe` in `tools/`, and a `morning.json` whose `collection` points to the collection copy and whose `anki_version` is set.
  3. Call `helper.next_day(pack, progress)`:
     - with `progress.windowless = True`, it should say the engine is added when Anki closes;
     - with a window, it adds the engine, then makes the list;
     - with an older `anki` installed first, it should replace it.
  4. Print counts only, and delete the copy afterwards.
