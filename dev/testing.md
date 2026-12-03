# Testing Audio Review

Test against throwaway data: a temp `CAR_REVIEW_HOME`, a local relay, a temp copy of a collection. Never the real collection, never production for experiments. **Mute audio** in browser tests. Delete test data containing card text afterwards (temp homes, `relay/.wrangler/state`, anything in `docs/` you made).

## Tools in `tools/`
| Command | What it checks |
|---|---|
| `python tools/wizard_check.py --shots <folder>` | The settings window, off-screen with a throwaway collection: every page, the real Save/Finish buttons, settings-only mode. Saves screenshots (the guide's `help/images/wizard-*.png` come from here). Needs the stand-in Anki below and `QT_QPA_PLATFORM=offscreen`. |
| `python tools/two_computers_check.py` | Two pretend computers sharing one phone against a local relay: joining with a code, newest list wins, no re-voicing, answers claimed once. Fake cards and audio. |
| `python tools/relay_check.py` | The relay's API (21 checks). Production by default; `RELAY_URL=http://127.0.0.1:8787/v1` for a local relay. Run it after every relay deploy. |
| `python tools/package_addon.py` | Builds `dist/audio_review.ankiaddon` (without `meta.json`). |
| `python tools/speech_preview.py --profile "P" --decks "A"` | What the voice would say for real cards. Writes to `local/` (git-ignored). |

## Stand-in Anki (for the settings window and Anki's main screen)
```
python -m venv %TEMP%\crq
%TEMP%\crq\Scripts\python -m pip install "aqt[qt6]==26.9.3" "anki==26.9.3"
```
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
Then point the helper at it with `CAR_REVIEW_RELAY=http://127.0.0.1:8787/v1` and a temp `CAR_REVIEW_HOME`. In Claude's desktop app, start it from `.claude/launch.json` ("relay-local") rather than a shell.

## Phone app
- Serve `docs/` locally (`.claude/launch.json`: "audio-review-web", port 8765) and open it at phone size.
- Point it at a local or dead relay: `localStorage.relayUrl = 'http://127.0.0.1:8787/v1'` (port 9 for "offline"). Pair with `#pair=<code>`, or seed IndexedDB (`car-review` ▸ `kv`: `list`, `pairing`) directly.
- `window.carReviewTest` exposes `forward`, `back`, `previousCard`, `next`, `advance(ms)`, `start`, `stop`, `locked`, `estimateLeft`, `studyHabits`, `dayStats`, `measureQuiet(blob)`, `clipMeta`, `list`, `state`.
- To check where clips start and stop: seed `kv` `list` and `pairing` and the `audio` store with made-up clips (both a trimmed ONNX clip and an untrimmed one), then watch the audio element's `currentTime` at `loadedmetadata` and at its last `timeupdate`. Put the test clips in a temporary folder in `docs/` and delete it afterwards.
- Edit `docs/` files with the editor tools, not Windows PowerShell 5.1's `Get-Content`/`Set-Content`: those read UTF-8 as Windows-1252 and garble ⏮ ▸ and emoji.
- Mute first: `HTMLMediaElement.prototype.play` patched to set `muted = true`.
- After a push, check the live version: `curl -s https://ankicardreview.github.io/audio-review/app.js | grep APP_VERSION` (usually 1–2 minutes).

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
