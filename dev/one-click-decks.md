# Pick a deck and it's ready: design (not built)

Written December 2026. The goal: a new user installs the add-on, ticks their decks, scans the QR
code, and the phone is ready to play within minutes, with no voice download and no hours of audio
on their computer, for decks the shared library covers (AnKing first). Waits for: the audio format
(format test), the domain, AnKing's OK, and a card on Cloudflare for R2.

**Dropped (December 2026), by the maintainer's decision:** hosting other people's decks' audio is too hard legally, even with permission sought. Per-user cloud voicing (below) stays a possible paid option: each user's own text voiced for them alone, nothing shared between users (no re-using one user's clips for another), nothing kept after delivery. The rest of this page is kept for reference.

**Earlier (parked):** no shared library for decks someone else
owns until that owner agrees. AnkiHub's terms (community.ankihub.net/tos, January 2025) license
shared decks "for personal studies" and forbid reproducing "any portion" of the content, including
"derived artifacts". Audio each user's own computer makes from their own copy, sent encrypted only
to their own phone, is personal study and stays the design. Asking AnKing is possible later (after
the beta, with real numbers); until then, users make their own audio. The design below stands for
decks whose owners agree.

## Today, and where the time goes

| Step | Today |
|---|---|
| Install the add-on | seconds |
| Choose decks | a minute |
| Voice setup | ~340 MB download, ~1 GB on disk (the voice, its speech engine and language tools); 25–30 s on a fast connection |
| Scan the QR code | a minute |
| Make audio | ~6 minutes per 100 cards on a laptop, under 1 with NVIDIA (4 copies of the voice): hours for a big deck on a laptop, about two days for all of AnKing |

The voice download and the audio-making are what lose people. Sending lists needs only a small
Python with `requests` (the pairing's encryption is standard library), not the voice.

## The new path

1. **Install the add-on.**
2. **Choose decks.** Each deck shows what's ready: *AnKing Step: 28,000 cards, 96% have audio
   ready. 1,100 of your own cards need audio: about 7 minutes on this computer.* The add-on works
   this out on the computer from the library's index (a list of clip names, downloaded once), so
   nothing about the user's cards leaves the computer to check.
3. **Scan the QR code.** The computer sends the card list, as now (small).
4. **The phone is ready.** For library cards, the phone fetches the audio straight from the
   library; the computer only makes and sends audio for cards the library doesn't have.
5. **The voice is set up only if needed:** for the user's own cards (or, later, made in the cloud
   if they choose). If every card is covered, it's never downloaded. A small helper (Python with
   `requests`, ~30 MB) does the sending.

## Why the phone fetches library audio itself

The card list the phone already has contains each card's spoken text, so the phone can work out
each library clip's name and key on its own. Library audio then never passes through the computer
or the relay:
- a first day stops being 100–200 MB through the relay: the relay's 500 MB limit stops mattering
  for library decks;
- nothing waits for the computer to be on;
- it's faster: downloads come from Cloudflare's network, free of charge.

## How the library works

- **Names and keys come from the spoken words:** `key = HKDF-SHA256(spoken text, info = "audio
  review library v1 | voice | format")`, `name = SHA-256(key)`. Each clip is encrypted with
  AES-GCM under its key. Only someone with the card text can find or play a clip; the library and
  everyone else see random names and scrambled bytes. Phones do this with WebCrypto (in Safari),
  computers with the standard library and `cryptography`.
- **Packs, not single clips.** Clips are grouped into packs of ~50 (in deck order, so a day's
  cards share packs). The phone downloads the packs holding its due cards. Per-clip downloads would
  cost ~$4,300 a month at a million daily users; packs ~$80; packs behind Cloudflare's free cache
  less still (many people fetch the same AnKing packs). Packs also hide exactly which cards someone
  is studying (see Privacy).
- **Only the maintainer writes.** R2 write access lives only on the maintainer's desktop. Anyone
  with the deck could otherwise upload junk under real card names. Users only read.
- **Hosted on the domain:** `library.audioreviewapp.com`, an R2 bucket behind Cloudflare's cache.

## Keeping it current

- **How much AnKing changes (measured, December 2026):** AnKing updates continuously through
  AnkiHub, not in versions. Its monthly posts report 4,000–75,000 "note updates" a month, but
  nearly all are tags, images and other fields. Comparing the spoken text of every AnKing cloze
  card across 14 months of Anki backups on a tester's computer (fingerprints only):
  - **~100–300 cards a month change what's spoken** (0.3–0.6% of 34,000–49,000 cards); a day's sync
    changes 0–25. Four times as many edits change only formatting (bold, colour), and those keep
    their audio, because clips are named by the spoken text.
  - Over the whole 14 months, 6.4% of the cards present throughout changed what's spoken.
  - New cards: a few a month, apart from whole new decks.
- **AnKing updates:** after syncing on the desktop, voice only the changed cards (Audio Review's box
  already counts them) and upload: ~300–600 clips, a few minutes of the NVIDIA card, ~10 MB a month.
- **Old versions stay:** people who haven't synced in a while still find their clips. Someone a year
  behind would still match ~94% of cards with only the newest clips; keeping old clips makes it
  ~100%. Storage is pennies: a whole AnKing collection of ~49,000 cloze cards is ~2.8 GB in today's
  MP3, ~1.4 GB at 24 kbps.
- **Pronunciation fixes** change the spoken text of some cards; the maintainer re-voices those
  once, for everyone.
- **Cards that don't match** (personal edits, a different cloze or hint, a version nobody voiced)
  are made on the user's computer, as today.

## Cloud voicing (an option, not built)

Rented graphics cards could make audio for the cards the library lacks, so the user's computer
doesn't have to. The table below is from the desktop's 0.37 s per clip (~2 clips per card) with
one copy of the voice, assuming a cloud card is about as fast (unmeasured):

| Job | 1 cloud card | 10 at once | Cost (~$0.80 an hour) |
|---|---|---|---|
| 300 cards (a day's uncovered cards) | ~4 min | under 1 min | ~$0.05 |
| 1,100 cards (own cards beside AnKing) | ~14 min | ~1.5 min | ~$0.18 |
| 5,800 cards (a whole personal deck) | ~72 min | ~7 min | ~$0.95 |

- **Speed is nearly free:** billing is per second, so 10 cards for 7 minutes cost the same as 1
  for 70. Each card needs ~10–30 s to start. Voice due cards first: the phone is usable in about a
  minute, and the rest follow.
- **Several copies per card (measured on the desktop's RTX 3060 Ti):** one copy of the voice keeps
  a card only 20–40% busy. 6–8 copies keep it at 90–100% and make clips **3.4x faster** (0.069 s
  per ~3 s clip, 45x real time), so the times and costs above fall to about a third: all of AnKing
  (~98,000 clips) in ~3 hours on that card, 1,100 cards in ~4 minutes. Each copy needs ~0.6 GB of
  the card's memory. Pronunciation and MP3 are only 6% of the time, so a cloud worker needs about
  one processor core per copy.
- **Choose cloud cards by cost per clip,** not power: rent each candidate for a few minutes, run
  `tools/voice_speed.py --gpu --copies 4 8 16`, and divide the hourly price by clips an hour. Once a
  card is full, speed follows its raw compute and memory speed, so a big card is worth it only if
  its price rises more slowly than its speed.
- **True batching** (many clips in one pass) needs the model re-exported (the file takes one clip at
  a time). With copies already filling the card, it would mainly save memory: worth it only if
  memory, not compute, limits copies on the chosen card.
- **Run it as a queue:** each worker loads the voice once (~20–30 s) and runs its copies on the
  queue; more workers when the queue is long, none when it's empty.
- **The phone could ask directly:** its list already holds each card's spoken text, so no computer
  is needed to make audio, only to send the list.
- **Privacy:** the card text reaches the server. Opt-in, said plainly; text deleted after voicing;
  nothing logged.
- **The library can take cloud-made clips safely:** the server voices exactly the text the name
  comes from, so nobody can put wrong audio under a real name. Add a clip only when two or more
  people asked for the same text, so one person's own cards stay out.
- **It's the one cost that grows with people:** ~$0.60–0.95 once for a big personal deck, then
  ~$0.15–1 a month for a heavy user's new cards; ~$1,500–10,000 a month at 10,000 users. That fits
  "pay only for what costs real money per person" (scale-plan.md): free with your own computer,
  a small charge for cloud voicing. It needs accounts and limits, because every request costs money.
- **Free alternative:** the same voice running on the phone itself (kokoro-js, WebGPU in iOS 26):
  untested on an iPhone.
- **Measure first:** one rented cloud card for an hour (~$1) gives its real speed with copies
  (`tools/voice_speed.py`). That needs an account with a GPU service (Modal, RunPod): the maintainer's call.

## Privacy

- Personal cards never touch the library.
- Downloading packs shows the library which packs a phone fetched. Someone with the AnKing deck
  could tell roughly which part of it a person studies. Packs blur it; no request logging is kept;
  PRIVACY.md says it plainly.
- The library index is downloaded whole, so checking coverage reveals nothing.

## Cost

| | Monthly |
|---|---|
| Storing AnKing plus every change kept (~1.5–2 GB at 24 kbps) | ~$0 (inside R2's free 10 GB) |
| Downloads | free (R2 has no download charge) |
| Pack reads: 10,000 / 100,000 / 1,000,000 daily users | ~$0 / ~$5 / ~$80 |
| Voicing AnKing once on the desktop | ~3.5 hours of the NVIDIA card with 4 copies (~98,000 clips at 0.133 s; 10 hours with one); minutes a month after |

## What to build, in order

1. The audio format (format test), so the library is made once.
2. The domain, and R2 with the library bucket.
3. A library tool on the maintainer's desktop: voice whole decks, pack, encrypt, upload, publish
   the index; then update only changed cards.
4. Phone: work out names and keys from the list, fetch packs, decrypt, play; count library clips as
   ready.
5. Computer: download the index, show coverage per deck, send only uncovered audio, skip voice
   setup when nothing needs it; the small helper.
6. Setup window: coverage on the Decks step; the Voice step only when needed.
7. PRIVACY.md and help/ updated; AnKing's OK before it's public.

## Measure first

- How many cards match between two testers with AnKing: compare their clip names (hashes only,
  never text).
- How big AnKing is in the chosen format (estimated above from clip averages; measure the real
  thing once the format is chosen). How much AnKing changes is measured (Keeping it current).
- How long a new tester takes from install to first card, before and after.
