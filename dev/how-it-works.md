# How Audio Review works (developer notes)

What each part does and why, including the decisions that aren't obvious from the code. The user-facing version is `help/how-it-works.md`.

## The flow
```
Anki (computer)                         Relay (encrypted mailbox)           Phone (Home Screen web app)
builder.build_pack → outbox/pack.json
helper send: next-day list, audio  ──►  list, list-info, audio/b-*  ──►  sync: list + bundles, plays cards
apply.py ◄── helper fetch-grades   ◄──  grades/<day>-<phone>         ◄──  answers at Stop / end of session
```
Everything is encrypted on the devices (AES-256-GCM, keys from one pairing secret via HKDF in `pairing.py` and the same scheme in `app.js`). The relay only sees scrambled bytes and file names that reveal nothing (`audio_name` is an HMAC).

## Computer side (`addon/car_review/`)
**Two Pythons.** `anki_addon.py`, `settings.py`, `main_bar.py`, `builder.py`, `apply.py`, `speech.py`, `stats.py` and `voice_setup.py` run inside Anki (standard library, `aqt`/`anki`, `requests` only). `helper.py`, `voice.py`, `morning.py` and `ui.py` run as separate processes in the helper's own Python (`~/CarReview/venv`, made by voice setup), so they're live as soon as the files are copied; in-Anki code needs an Anki restart. `common.py` and `pairing.py` are standard-library only and shared.

**Building the list** (`builder.build_pack`): Anki's own queue, one deck block at a time in the user's play order: reviews and learning cards only (no new cards), cloze only. Cards that don't work as audio are skipped (images, tables, "shown/labeled/arrow" wording, AnKing "one by one", over 60 words, tagged `audio-review::skip` or the old `car-review::skip`). The pack carries `made_at`, `col_mod` (the collection's modified time), `anki_today` and `ratings` ([1, 2, 3, 4]: the grades this add-on can apply). Each card carries Anki's own next interval for every grade (`again_secs`, `hard_secs`, `good_secs`, `easy_secs`, from its scheduling states), which the phone uses for learning steps.

**Speech** (`speech.py`): rules, no AI. A clip's name is sha256(voice | version | spoken text), so identical text is shared across cards and any change makes a new clip. A cloze part joined to a word (`{{c1::hypo}}kalemia`) answers with the whole word.
- **Pronunciation** (December 2026, measured with `tools/pronunciation_check.py` on 5,802 real cards; misaki's phonemes, no audio): formatting tags inside a word are removed without a space (mnemonics like `<b>B</b>ad` were said "B ad": 1,817 notes in that collection have one), and a tagged capital mid-word is lowercased (`Exuda<b>T</b>es`). misaki reads some capitals as words, so `SPELL_OUT` writes them with dots (`C.O.P.D`, was "copt"; MI, ALT, BUN and others). Mixed case is said in pieces (`IgA` as "ig A"), so those go to capitals (`IGA`, `PAO2`). A lone capital A before a word was the article ("vitamin uh deficiency"), now `A.`. A 2 between letters was "to" (`T2DM`); "mm3" was "m three". The old spellings `P A O 2` and `hemoglobin A 1 C` had the same lone-A problem. 501 of those 5,802 cards got new text, so new audio. `tools/speech_check.py` holds the cases.

**The next day's list** (`morning.build_next_day_pack`): made with every send, on a temporary copy of the collection shifted one day (crt −1 day, `lrt` moved to 30 min after the next rollover, intraday learning shifted by tomorrow's real length, so daylight saving is handled). The phone switches to it at Anki's rollover (`rollList`), so the computer can be off in the morning. It matched the real next-morning queue exactly whenever no reviews happened in between.
- **Anki's engine in the helper's Python.** This needs the `anki` package, the same version as the user's Anki, inside `~/CarReview/venv`. Voice setup never installed it until December 2026, so the desktop never made a next-day list: 43 sends since 5 November all logged "No module named 'anki'". Since then:
  - The add-on records its Anki version (`anki.buildinfo.version`, e.g. "26.09.4") in `morning.json` as `anki_version`, before it starts the helper.
  - `morning.engine_needed()` compares it with the installed package ("26.09.4" equals "26.9.4").
  - If they differ, `helper.add_anki_engine` runs `uv pip install anki==<version>` into the helper's own Python. That's 5 small packages, about 1 s and 30 MB. It only happens in a send with a window (closing Anki always has one); a quick send leaves it out and says so in helper.log.
  - A failure is remembered in `anki-engine.json` and retried a day later.
  - So an Anki update is handled the next time Anki closes.
  - Voice setup also installs it.
  - It can't be hash-pinned, because it has to match whichever Anki the user runs. uv checks it against PyPI's fingerprints instead. This replaced a 4:30 am scheduled task (the `morning` command now just removes that old task, named "Car Review morning list").

**Sending** (`helper send`), in order:
1. Takes the one-job-at-a-time lock (`helper.lock`). A job with a window that finds it held **waits visibly** (`wait_turn`). A windowless quick send hands off and exits.
2. **Zero requests** if the pack fingerprint (order-insensitive, without `made_at`/`col_mod`) is unchanged, the last send was complete, and it's under 36 h old.
3. One mailbox listing. "have" (the clips the phone holds) is downloaded only if its stamp changed (`have.json` cache).
4. **Several computers:** reads `list-info` only if another computer wrote it (each computer remembers the relay's `updated` for its own note). If that computer's `col_mod` is newer, this send stops and says so (`newer_elsewhere` in status.json).
5. Makes missing audio (only if asked and only in a job with a window), nearest due first. A card counts as ready if the phone already holds its clips, even if this computer never made them, so audio is never made twice across computers.
6. Uploads clips the phone lacks in ~1.8 MB bundles, keeping at most 80 MB waiting in the mailbox (the relay allows 100 MB). The rest goes once the phone has fetched.
7. Uploads the gzipped list (only if its fingerprint changed, or another computer's list is there) plus `list-info` {computer id, name, col_mod, made_at}.

**When it sends:** after Anki's sync, on opening and closing Anki, after a review session, and on **Send to phone**. While Anki is open these are quick windowless sends that never make audio and show in Anki's Audio Review box. On closing Anki the send always has a window, and it makes audio too if "Make audio by itself when I close Anki" (`auto_voice`) is on and the computer is plugged in. **Make audio for today and tomorrow** (`prepare_audio`) always opens a window. **Make audio for whole decks** voices every playable card, soonest due first, into the cache only (it reaches the phone with later sends), with a time estimate from `voice-speed.json`.

**Applying answers** (`apply.py`): ratings 1 Again, 2 Hard, 3 Good, 4 Easy (0 = skipped as not audio). Every answer goes through Anki's own answer function with the time it was pressed on the phone, so FSRS/SM-2, learning steps, the load balancer, leeches and burying behave as in Anki. Revlog ids equal the phone's answer times. Answers are skipped if the card was reviewed anywhere after the list was made, deleted, suspended, moved or in another state. The collection config `carReviewApplied` records what was applied (it syncs with the collection, so no computer applies an answer twice). Before applying, `claim-grades` leaves `claims/<computer id>` in the mailbox. If another computer claimed the same files in the last 10 minutes and earlier, this one backs off. A backup is made first, and Edit ▸ Undo reverts the lot.

**Anki's main-screen box** (`main_bar.py`): shows the last send (`status.json`), the phone's state as of the last send or check (`phone.json`: audio waiting in the mailbox, answers waiting, when the phone last reported clips), and "⏳ Working now… [Stop]" while the helper holds the lock (`helper stop` ends that process). It never contacts the relay itself: a 3-second timer only looks at file times.

**One Anki profile per computer.** The add-on's settings and the pairing belong to the computer (`addons21/car_review/meta.json`, `~/CarReview`), not to a profile. With several profiles, one profile's list would replace another's on the phone, and its answers could be applied to the wrong collection. So the config holds `profile`: set the first time a profile opens (to `morning.json`'s profile for installs from before, else the open one) and whenever Settings is saved. Other profiles don't send, check the phone or apply answers; the box offers *Use Audio Review in this profile*, and menu actions ask first. Also, a phone answer file none of whose cards exist in the open collection is never applied or deleted from there (`apply.from_another_collection`); the relay removes it after 3 days.

**Updates for test builds** (`updates.py`, until the add-on is on AnkiWeb):
- `tools/package_addon.py --release` makes a test build: the zip carries `build.json` (version, build = when it was made, the source fingerprint), and it goes to `docs/addon/` with `latest.json` (build, size, SHA-256, min Anki, optional notes). Pushing publishes it on GitHub Pages.
- The add-on fetches `latest.json` once per Anki start (10 s after the profile opens, if `check_updates` is on) and from Tools ▸ Audio Review ▸ Check for updates. A newer build shows in the box with **Update…**.
- Update: refused while the helper runs; downloads the file, checks size and SHA-256, installs with `mw.addonManager.install` (Anki's own installer: the old folder goes to the trash, `meta.json`'s config is kept), then asks for a restart. Helper processes started before the restart already use the new files.
- Only a `car_review` folder with a `build.json` updates this way: a copy from source has none (a developer's), and an AnkiWeb install lives in a numbered folder that Anki updates.
- The SHA-256 guards against a broken or half-published download, not against someone who can push to the repo: they could change `latest.json` too (the same trust as the phone app).
- CI warns when the add-on source changed since the last test build (`package_addon.py --check`).

**Settings** (`settings.py`): every page is built (`PAGES`: Decks, Voice, Phone, Options, Done); what shows depends on the mode.
- **First time** (`STEPS`): three steps, *Choose decks*, *Connect your phone*, *Done*. The voice download starts by itself as soon as the window has checked there's no voice yet (`AUTO_VOICE_SETUP`, once per window), and a bar at the bottom shows it with Stop / Try again. The Voice and Options pages keep their defaults. Joining another computer is one link on the phone step; Done says what's still missing and offers *Make today's audio now* once the voice is ready.
- **Afterwards** (`SETTINGS_STEPS`): Decks, Voice, Phone & computers, Options, with Save and Cancel.
- A voice download keeps running if the window closes; Anki's box shows it with Stop (`main_bar._voice_line`).

The settings the helper needs are copied to `~/CarReview/morning.json`.

**Pairing and several computers:**
- Pairing: one random 32-byte secret, shown as a QR link `…/audio-review/#pair=<code>` (the part after `#` never reaches a server). Box id, write key, encryption key and name key are derived from it.
- **Add another computer** (`helper join-offer`): makes a new code with `secrets.choice`: 10 symbols from an alphabet without 0/O/1/I/L, about 50 bits. The code goes through PBKDF2 (300,000 rounds) to a throwaway pairing. The real pairing code is uploaded, encrypted, into that throwaway box with a timestamp.
- **Join from another computer** (`helper join CODE`): derives the same throwaway box, reads and decrypts it, refuses it if older than 30 minutes, saves the pairing and deletes the box (one use). Closing the code window on the first computer also deletes it (`join-cancel`). Leftovers are deleted by the relay after 3 days.
- No relay change was needed, and the phone isn't involved. **Make a new code** deletes the mailbox, so joined computers must join again.

**Voice** (`voice.py`, `voice_setup.py`): Kokoro "Heart" (af_heart) through kokoro-onnx on ONNX Runtime, with misaki for pronunciation. It's installed into `~/CarReview` by voice setup (uv, Python 3.12, hash-pinned packages, the fp16 model; about 340 MB). Threads: `voice_threads` (default 3). NVIDIA: onnxruntime-gpu with CUDA 13 + cuDNN 9 from `gpu-nvidia-requirements.txt` (about 1.3 GB, hash-pinned). The card is tested, and audio falls back to the processor with the reason in `voice-device.json`. AMD/Intel via DirectML fails on Kokoro's ConvTranspose layer (see the roadmap). An older PyTorch engine is still supported for early installs.

**Files in `~/CarReview`** (per computer, never copied between computers): `venv`, `voice`, `audio-cache` (kept forever), `pairing.json`, `computer.json` (random id + computer name), `outbox/pack.json`, `status.json`, `phone.json`, `list-sent.json`, `have.json`, `bundles.json`, `last-sent.json`, `voice-speed.json`, `voice-device.json`, `morning.json`, `anki-engine.json`, `update.json` (what the last update check found), `helper.lock`, `helper.log`, `setup.log`, `inbox/`, `timing/`.

## Phone (`docs/app.js`)
- **Storage:** IndexedDB (`car-review`: `kv` and `audio` stores) and localStorage. A Home Screen app on iPhone has its own storage, separate from Safari.
  - The app asks for persistent storage (`navigator.storage.persist()`). Without it the phone may delete the audio when space runs low; `checkAudioKept` notices clips missing between openings (`clipsMissing`), and the computer sends them again. The **Storage** panel says this in one sentence that starts "If the phone runs low on space:" (since v30; it used to be "Kept safe by the phone: Not guaranteed" plus "Audio last lost", which read as a warning about something the user can't change and that does no harm).
- **Sync** (`runSync`): on tap, by itself when opened on a new Anki day or with answers waiting, and after Stop. Order: upload answers, then fetch the list if it changed (`?since=`), then the audio bundles, delete them from the mailbox in one batch POST (90 names max), and upload "have".
  - Uploads are POSTs with the write key as the body's first line, so no CORS preflight.
  - Downloads over 50 MB ask first. Clips are kept up to the storage limit (`audioLimit`, default 1 GB), oldest used first.
- **Playing:** a looping near-silent clip keeps iOS sending ⏮ ⏭ to the page (Media Session).
  - **Quiet at each end of a clip:** the two engines differ. PyTorch clips have about 0.3 s of quiet before the words and 0.5 s after; ONNX clips (voice setup, NVIDIA) are trimmed by kokoro-onnx to about 0.05 s. Up to v26 the phone skipped a fixed 0.3 s and 0.4 s, which cut the first syllable and the last word (often a hint like "which drug?") off ONNX clips. Since v27 each clip is decoded once (`measureQuiet`, OfflineAudioContext, never played), its quiet is kept in `clipMeta` as `[bytes, day, before, after]`, and playback skips only that, leaving 0.08 s. Measuring happens **at sync, never during a drive** (the maintainer's choice: a drive must not wait). `keepClip` measures each clip as it downloads, and `measureListClips` catches up on stored clips the list uses (phones from before v27), shown as "Getting audio ready…". A clip still unmeasured at play time is measured just before it plays (about 2 ms in desktop Chrome); if measuring fails, nothing is skipped. A clip downloaded again is measured again, since another computer's engine may have made it.
  - ⏭ shows the answer, then Good. ⏮ is Again, or on a question repeats it. ⏮⏮ goes back a card. ⏮⏮⏮ skips the card as not audio-friendly.
  - Presses within 2.3 s of each other count toward a double or triple. Some cars pass at most one press a second.
  - Learning cards come back after their steps, following Anki's learn-ahead limit.
- **On screen:** walking mode makes two big halves (left Again/repeat, right answer/Good, swipe right = back a card). Remote keys (`keyMap` in localStorage `keys`; defaults G/Space/→/Page Down/Enter forward, J/1/←/Page Up Again, K/Z/Backspace back, H/R repeat, L lock, none for Hard and Easy). **Remote ▸ Set up my remote** asks for each action in turn (`KEY_ACTIONS`): one press learns the key, Skip leaves the action out, a key already taken is refused, and Save replaces the whole map. Hard and Easy are offered only when the list's `ratings` include them, so an older add-on never gets answers it can't apply. Hard on a learning card repeats its current step; on a review it's done for today, like Good and Easy. The **pocket lock** (hold 🔒) blacks out the screen and ignores touches while keys still work: a locked iPhone doesn't pass keyboard keys to web apps, so the screen must stay on.
- **Stats** (kept on the phone only):
  - Today: cards, minutes, reviews right per deck (from the first answer of the day, `state.first`), sessions, past days.
  - **Study-time estimate:** answers per card × seconds per answer, from the last 14 days. Each answer carries two times: `ms`, from the last time its question started (capped at a minute), which goes to Anki as the review's time, unchanged; and `took` (v28 on), the whole time the card was up, replays, going back a card and skips included, waits for learning steps not, capped at 3 minutes. The estimate uses `took`. Counting only `ms` made it about twice too fast: the clip logs of 5 sessions showed 0.6–1.0 replays an answer and 15–21 s an answer, against ~11 s counted. Days from before v28 use session minutes per answer instead.
  - "From" shows which computer sent the list.
- **Self-update:** GitHub Pages lets phones cache for 10 minutes, so on opening the app fetches its page past the cache (at most every 10 minutes) and reloads once if it names a newer `app.js?v=`.
- **Old address:** `ankicardreview.github.io/car-review/` is a separate tiny repo (`AnkiCardReview/car-review`) that forwards to `/audio-review/`, keeping the `#hash`.

## Relay (`relay/src/index.js`)
- A box is named by a hash of the pairing secret. The first write records a hash of the write key; later writes must match.
- Files older than 3 days are deleted daily. Each box is capped at 100 MB and 600 writes a day.
- Listings read only the matching index range. D1's free plan allows 100 bound values per query, hence the 90-name batch delete.
- The Worker's 100k requests a day is the free limit that bites first (see the roadmap).
- **Problem reports** (`POST /v1/report`): the one thing that isn't encrypted, since the maintainer has to read it. A JSON body with a `message` string, at most 300 KB; 20 a day per sender (a hash of the IP and the day, never the IP) and 300 a day in all; kept 30 days (the daily cron). Reading (`GET ?after=N`, 50 at a time) and deleting (`DELETE ?upto=N`) need the header `X-Admin-Key` matching the Worker secret `REPORTS_KEY`; without the secret they answer 404. The maintainer reads them with `tools/reports.py`; the key is in `local/reports-key.txt` (git-ignored) on their computers.
  - Computer side: `report.py` (Anki's own Python, so it works even when voice setup failed) gathers versions, settings, `CarReview`'s status files, a listing of that folder (`pairing.json` and `venv` only as "present") and the ends of `helper.log`/`setup.log`, then replaces the home path, user, computer, profile and deck names with placeholders and drops anything quoted of 12+ characters (older versions logged the first words of cards in quotes). The user's own words are kept as written. Shortened to 250 KB by cutting the logs. If sending fails, it offers to save the report as a file. The window is `report_problem()` in `anki_addon.py`.
  - Phone side: `problemReport()` in `app.js`: settings, remote keys, today's counts, the list's state, study habits, audio storage, the last 200 clip timings and log lines. Sent as `text/plain` so it needs no CORS preflight.
  - Both carry `phone_pairing`, the first 8 characters of the box name, to match a computer's report with its phone's.
