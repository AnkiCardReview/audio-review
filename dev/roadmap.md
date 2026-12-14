# Roadmap, numbers and open decisions

## Goals (the maintainer's)
- Anyone with any deck can use it, not only AnKing users. Shared or duplicate cards must never clash.
- Stay free as long as possible and scale to thousands of users (hypothetically ~100k). If hosting ever costs money, the maintainer would pay for Cloudflare's $5/month plan and add a small donate link.
- Sync feels like Anki's: the user syncs; no hourly limits, no popups, nothing hidden.
- Nothing is published (AnkiWeb, public release) until the maintainer has tested it in real life and says so. The listing draft is in `ankiweb/listing.md`.

## Measured numbers
**Relay usage** (one heavy user, November 2026):
- Before the lean-sync work: ~120 requests a day. Afterwards: ~10–25, and an unchanged send makes 0.
- Audio: ~31 KB per clip, 62 KB per card. A first setup is ~60–125 MB; daily new audio falls to a few MB once a deck is covered.
- Capacity estimate:
  - The free plan's 100k Worker requests a day ≈ 4,000–10,000 daily users.
  - The $5 plan ≈ 20–30k.
  - 100k daily users ≈ $15–40/month.
- D1 storage is fine because audio only passes through.

**Voice speed** (seconds per clip):
| Computer | Engine | s/clip |
|---|---|---|
| Slow laptop | PyTorch (early installs) | 4.5, and loading can take ~280 s |
| Slow laptop | ONNX, 3 threads (what setup installs; 8 threads no faster) | 1.8 |
| Desktop | ONNX, processor | ~1 |
| Desktop | NVIDIA (CUDA) | ~0.37 (about 970 clips in 6 minutes) |
| Desktop | NVIDIA, 4 copies of the voice (the add-on since 2026-12-11) | 0.133 in the real helper, loading included; the maintainer saw 371 cards in about 45 s |
| Desktop (RTX 3060 Ti) | NVIDIA, several copies at once (`tools/voice_speed.py`, made-up ~3 s clips) | 1 copy 0.237, 2 copies 0.127, 4 copies 0.082, 6–8 copies 0.069–0.075: **3.4x** with 8 |

Measured 2026-12-06 with `tools/voice_speed.py`: one copy keeps the card only 20–40% busy; 6–8 copies keep it at 90–100%, so the card is then the limit. Inside each clip the voice model is 94% of the time, pronunciation 1%, MP3 5%. Each copy needs ~0.6 GB of the card's memory: 12 copies overfilled 8 GB and slowed to a crawl. Built in December 2026: the add-on runs up to 4 copies on NVIDIA cards (`voice_copies`), 2.65x faster in the real helper. The model file takes one clip at a time (batch size fixed at 1); true batching would need re-exporting it.
| GitHub's Mac (Apple silicon, 3 cores) | ONNX, 3 threads | 1.8 (voice loads in 4 s; setup from nothing 23 s) |
| GitHub's Windows (4 cores) | ONNX, 3 threads | 2.0 (setup from nothing 32 s) |

**Real use:**
- Heavy users answer 250–400 cards a session.
- Cars pass about one button press a second; faster presses are lost.
- Reviews right by audio ran 81–90%, similar to in Anki.

## Open decisions and next steps
1. **AMD/Intel graphics cards:** DirectML fails on Kokoro's ConvTranspose layers. Plan: rewrite those layers in the ONNX graph (zero-insert upsample + Conv, the same maths), check the waveform matches on the processor, then run on DirectML.
2. **Shared audio library** for common decks (AnKing): **dropped** (December 2026, too hard legally), and so is cloud voicing: **no server-side features**. The relay stays a mailbox; audio is always made on the user's computer. **Future idea:** paid access to the app by a licence key (see scale-plan.md, Paying for it). Earlier: parked until a deck's owner agrees (AnkiHub's terms allow personal study only; see one-click-decks.md); the full design, with the phone fetching packs directly, is [one-click-decks.md](one-click-decks.md), needing a payment method on Cloudflare (still $0) for R2 (10 GB free, no egress fees):
   - Convergent encryption: key = HKDF(spoken text), name = hash of the key. Personal cards never match anyone else's, and the relay still can't read clips.
   - Write-once, with a "re-voice this card myself" fallback.
   - Saves hours of voicing for new users; ~6 GB for a fully used AnKing deck.
   - Without a card: shard across up to 10 free D1 databases.
3. **Small beta (December 2026):** testers install test builds from `docs/addon/`, which update themselves (`updates.py`); guide in `help/beta.md`.
   - **Mac:** the maintainer's own Apple-silicon Mac (M5: 181 cards, 322 clips in about 5 minutes), plus the GitHub checks run by hand before releases that change setup or the helper (voice setup, audio, the next day's list and two computers). Older Apple-silicon and Intel Macs aren't checked (GitHub's Intel runners are being retired).
   - **Android:** untested.
   - **Two people on one computer** (two Anki profiles, two phones) isn't supported: settings and pairing are per computer, so Audio Review is locked to one profile. Supporting it means a pairing and a `CarReview` subfolder per profile.
4. **Before going public** (the full order is in [launch-plan.md](launch-plan.md)):
   - Per-stranger limits on the relay (box creation and quota).
   - A GitHub Action that deploys the relay on push (needs a Cloudflare API token secret).
   - The GitHub org name contains "Anki", a trademark: moving orgs would change the app's address again.
5. **Smaller audio** (December 2026): clips are MP3 at 48 kbps, mono, 24 kHz: 28 KB on average, 3.8 s typical. Opus or MP3 at 24 kbps would be about half the size (measured on the format test's samples), AAC at 32 kbps about 72%. Halving doubles how many people the relay's free database can take setting up at once, halves phone data and doubles the cards in the phone's storage limit (2 GB since v33). **Decided (2026-12-13): keep MP3 at 48 kbps.** Measured on the desktop's cache: 10,999 clips, 318 MB, 29 KB each, so a 30,000-card deck (~2 clips a card) is about 1.7 GB on the computer, under the phone's 2 GB limit even if it all went there; the phone only gets the cards coming up, a few MB to ~20 MB a day once a deck is covered. A smaller format can still come later without making any voice again: clips are named by their text, so old MP3s keep playing (or are converted) and only new audio changes. `docs/format-test.html` stays for that.
6. **Shared audio library cost:** R2 storage is $0.015 per GB-month past 10 GB free, downloads are free, and fetching in large chunks keeps reads to a few per user. Measured since (one-click-decks.md, Keeping it current): only ~100–300 AnKing cards a month change what's spoken, so keeping every change costs little: all of AnKing with every change kept is ~1.5–2 GB at 24 kbps, inside R2's free 10 GB; 100 GB of other big shared decks would be ~$1.35 a month, 1 TB ~$15. Hosting isn't the cost; making the audio is: about 10 hours of an NVIDIA card for ~49,000 AnKing cloze cards (an earlier estimate here said 22), then a few minutes a month.
7. **Direct Wi-Fi transfer** (idea, December 2026): when the phone app is open and the computer is on, on the same Wi-Fi, audio goes straight from the computer to the phone over WebRTC (the relay only carries the short connection messages), and the relay is the fallback. A secure web page can't fetch from a plain `http://192.168…` address, so a local web server won't do; WebRTC is allowed. It would take the first day's 100–200 MB off the relay, and daily audio for people who open the app at home while the computer is on. Needs a first test: can an iPhone Home Screen app connect to the helper (Python, aiortc) on the same Wi-Fi, given Safari hides its local address. A web app can't sync in the background, so both have to be awake at the same moment.
8. **Ideas parked:** respellings for names the voice gets wrong; a per-card "doesn't sound right" re-voice; spoken "next card in N minutes" cues. A native iOS app isn't needed unless the web app hits a wall. Phone answers straight to AnkiWeb (computer off): not possible (AnkiWeb's sync is private, it would need the user's AnkiWeb password, and Anki's scheduler rewritten in the app). "Sync once on the computer and it's on AnkiWeb" (apply phone answers, then sync again by itself): possible and small, declined for now (December 2026).

## History (highlights)
- **Oct 2026:** first version, for the car.
- **Early Nov:**
  - Next-day lists replaced the 4:30 am task.
  - Lean sync (0 requests when unchanged); walking mode and remote keys.
  - NVIDIA voice.
  - Anki's main-screen box.
  - Renamed **Car Review → Audio Review** (Nov 5).
- **Dec 3:**
  - Several computers, one phone (join code).
  - Nothing hidden: no audio without a window, Stop in Anki's box.
  - A clearer settings window (Save fixed).
  - Pocket lock, study-time estimate and self-update on the phone (v21–v26).
  - The next day's list never worked on computers set up with voice setup, because Anki's engine was missing from the helper's Python. The helper now adds the version matching the user's Anki when Anki closes. Tested on a copy of a collection: 676 cards for the next day.
  - v27: words were cut at both ends of clips made by the ONNX voice. They had only appeared on the phone since the desktop started sending its audio. The phone now measures each clip's quiet instead of skipping a fixed 0.3 s and 0.4 s.
- **Dec 5:** ready for a small beta.
  - One Anki profile per computer, so profiles never cross; answers whose cards aren't in the open collection are never applied or deleted there.
  - Test builds on GitHub Pages that the add-on offers as updates.
  - Mac and Windows checks on GitHub Actions (`tools/platform_check.py`). On the desktop, from nothing: voice setup 25 s, voice loads in 3.6 s, 1.2 s a clip on 3 threads.
  - Tester guide (`help/beta.md`).
- **Dec 5 (later):** simpler for new users.
  - Setup in three steps (decks, phone, done); the voice downloads by itself meanwhile, with Stop in the window and in Anki's box.
  - Shorter Anki box and phone first screen; "Pair phone" is now "Connect phone".
  - Phone v28: **Remote ▸ Set up my remote** asks for each action in turn, with skips. Hard and Easy from a remote (the add-on now applies ratings 2 and 4).
  - Pronunciation: mnemonic letters in bold no longer split words, and acronyms the voice said wrong are spelled out (`tools/pronunciation_check.py`). 501 of 5,802 cards in a real collection got new audio.
  - The phone's study-time estimate counts replays (`took`): it had promised about 150 cards in 30 minutes to someone who got through 80. Anki's review times are unchanged.
  - New cards stay off, now explained in setup and the FAQ: a word said wrong is easy to spot on a card you know.
  - Help rewritten: a short README, a one-page Getting started, the FAQ. It had said about 10 s of voice a card on a typical laptop; measured, it's about 4 s on the slow laptop (2 clips at 1.8 s).
  - **Report a problem** in Anki and on the phone (v29): the user's own words plus versions, settings, counts and logs, with names and card text left out, to the relay (`/v1/report`, read with `tools/reports.py`). Replaces asking testers to find and send log files.
  - Design skill (`.claude/skills/audio-review-design`) with screenshot tools for the phone and Anki (`tools/phone_screens.mjs`, `tools/anki_screens.py`, `wizard_check.py --dark`). Its first test runs gave a tidier Report a problem window (the description first, one quiet line on what's sent, the same words on the phone) and, in phone v30, a Storage panel that says in one sentence what happens when the phone runs low on space instead of "Kept safe: Not guaranteed".
  - Opening Anki now always sends a fresh list (2026-12-06). Before, it sent only when the collection had changed, so after the pronunciation fix the phone kept a list made by the Anki that was running before the update, and "COPD" and split mnemonics were still heard in the car.
  - Relay deployed with reports (2026-12-05), then their limits lowered so they can never fill D1's free 500 MB: 100 KB each and 100 a day in all (was 300 KB and 300), at most 300 MB over the 30 days they're kept. A real computer report measured 32 KB; the add-on and phone (v31) now cut theirs to 90 KB.
- **Dec 6–11:**
  - Plans written: launch (`launch-plan.md`), scale up to a million daily users (`scale-plan.md`), and "pick a deck and it's ready" from a shared library, with cloud voicing (`one-click-decks.md`). The address will be audioreviewapp.com (not bought yet).
  - Measured how much AnKing changes: 14 months of a tester's Anki backups (fingerprints only) showed ~100–300 cards a month changing what's spoken. A card with a cloze hint of just "?" crashed the speech rules on the way; fixed.
  - Phone v32: an audio format test (More ▸ *For development: compare audio formats*), blind, for the phone and the car.
  - NVIDIA cards run up to 4 copies of the voice at once (`tools/voice_speed.py` found one copy left the card idle most of the time): 2.65x faster.
  - Audio is made only on a button press (or on closing Anki, if that's on), never on sync or open; Anki's box says "✓ Audio ready for today and tomorrow" or how many cards still need it.
  - Study time counts at most 40 s between answers, in Audio stats and on the phone: a few long stops had been a third of the measured session time.
  - Parked: phone answers straight to AnkiWeb (not possible), and one-press "apply then sync again" (declined for now).
- **Dec 12:** mnemonics written in capitals are said as words ("PLANTS Grow FaST" was spelled out: the voice spells capitals when other words follow). 196 of 50,613 cards in a real collection got new text. A day the phone seemed short of cards was checked against Anki's backups: for that day Anki had 414 cards due, the phone's list 370, and the 44 left out were the usual ones (15 pictures on the front, 27 one-by-one lists, 2 others). Audio now goes to the phone only on **Send to phone**, with the phone open (the maintainer's choice: "make audio, then send with the phone open" is a little more work but nothing is ever stuck on the relay, whose 500 MB is shared). Anki's syncs only update the list; the phone watches for a send for 3 minutes after opening and keeps its screen on while receiving (app v33). The phone keeps 2 GB of audio by default. Later, with more storage, this could go back to one step. First real Mac setup (an Apple M5, processor only): 181 cards, 322 clips in about 5 minutes (about 0.9 s a clip, 3 minutes per 100 cards), like a fast Windows desktop's processor. Found on it and fixed the same night: invisible deck tick boxes, a popup offering Apple's developer tools during voice setup, and Send to phone skipping audio on battery (the battery rule is gone). Untried: Apple's Neural Engine through onnxruntime's CoreML provider, if older Macs prove too slow. Then, on the maintainer's call (no daily overnight runs; whole decks once): **Test speed** and overnight copies on the processor for Make audio for whole decks (dev/how-it-works.md, Voice). Everyday jobs stay one gentle copy. Mac numbers to come from the maintainer's M5 and testers' reports, not from the desktop.
