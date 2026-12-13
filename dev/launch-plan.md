# Launch plan: from personal testing to AnkiWeb

Written December 2026. Where Audio Review is now: phone app v32 and add-on test builds that update
themselves; Windows + iPhone used every day by the maintainer; Mac tested on the maintainer's own Mac (from December 2026);
Android untested; Report a problem live; relay on Cloudflare's free plan.

Nothing is published until the maintainer has tested it in real life and says so (roadmap goals).
Dates are targets, not promises: the beta's pace depends on testers.

Each phase ends with **exit checks**: measured facts, not feelings. Don't move on until they hold.

## The order, at a glance

| Phase | What | Target |
|---|---|---|
| 1 | Personal use, both computers, every day | rest of December 2026 |
| 2 | Decide the address (blocks everything public) | December 2026 |
| 3 | Small beta: 5–15 testers | January 2027 |
| 4 | Build what strangers need | January–February 2027, alongside the beta |
| 5 | Release candidate and clean installs | February 2027 |
| 6 | Quiet AnkiWeb launch | late February 2027 |
| 7 | Announce | March 2027 |
| 8 | After launch | from March 2027 |

## Phase 1: personal use (now to end of December)

Use it daily on both computers with one phone, the way a stranger would.

- Every annoyance goes through **Report a problem**, so the reports pipeline gets real use.
- Keep numbers: answers a day, seconds per clip, how often Anki's box says something unexpected.
- Try the paths a stranger hits that the maintainer doesn't: a fresh profile; first setup on a
  computer that never had it; a second deck; a week without opening Anki on one computer.

**Exit checks:** two weeks with no new kind of problem; every report so far explained.

## Phase 2: decide the address (before anyone else installs the phone app)

The phone app's address is hard to change later:
- the QR code opens that address;
- the phone's Home Screen app and everything it stores (audio, answers waiting) belong to that
  address, so a new address means every user re-pairs and re-downloads their audio;
- the add-on has the address and relay built in (`common.py`).

The GitHub org name contains "Anki", a trademark (roadmap). AnkiWeb's own FAQ warns about apps
that use the name in ways that suggest they're official or compatible. Options:

1. **Own domain** (about $10–15 a year, the one cost so far), e.g. `audioreview.app`, pointed at
   GitHub Pages: the website at the top, the phone app at `/app/`. Moving org later changes
   nothing users see. **Recommended.**
2. Rename the GitHub org to one without "Anki": free, but the `github.io` address changes once
   now, and again if it ever has to.
3. Keep it as it is and accept the risk.

**Decided (December 2026):** own domain, `audioreviewapp.com`, to be bought later (Cloudflare
sells it at cost); the GitHub org isn't renamed, since users only see the domain.

Whatever is chosen, move before the beta grows, with a one-time move for current testers:
the old address shows "Audio Review has moved: scan your QR code again" and the add-on shows the
new QR code. Test the move with the maintainer's own phone first.

The relay's `workers.dev` address can stay (users never see it), or move to `relay.<domain>` at
the same time.

## Phase 3: small beta (January)

**Who** (5–15 people, invited, using `help/beta.md`):
- at least 2 on Mac (one Intel if possible), 2 on Android;
- at least 1 heavy user (1,000+ reviews a day) and 1 on a slow laptop without a graphics card;
- at least 2 whose decks aren't medical, and 1 who uses a deck shared by many people;
- 1 who drives with steering-wheel buttons, 1 who walks with headphones, 1 with a Bluetooth remote.

**What to watch** (weekly): reports (`tools/reports.py`); relay use (requests a day, D1 size,
the largest box); how long first setup and first audio take; how many testers are still using it
after two weeks (and why the others stopped: ask them).

**Exit checks:**
- every tester got from install to a first session without help, or the help was fixed;
- Mac and Android each used for a week by someone;
- no lost or doubled answers in Anki (the revlog matches what the phone sent);
- two weeks with no new kind of problem.

## Phase 4: build what strangers need (alongside the beta)

**Must have before launch**

- **Relay protection** (roadmap): a limit on new boxes per address per day and a quota per box,
  so one stranger can't fill the free database.
- **Launch-day load check** (the full scale plan, with costs, is [scale-plan.md](scale-plan.md)). First setups send 60–125 MB of audio each, and D1's free database
  holds 500 MB. Audio only passes through, but on a busy day many setups overlap. Measure how
  much is waiting at peak during the beta, then decide (this is the deferred scaling work):
  a guard that slows new setups when the database is near full, sharding across free D1
  databases, or R2 (needs a payment method on Cloudflare, still $0 at this size).
- **Moving testers from the test build to AnkiWeb.** AnkiWeb installs into a numbered folder, the
  test build into `car_review`. Both installed at once would both run, and settings (decks, keys,
  profile) live in the folder's `meta.json`, so they don't carry over. Plan: the AnkiWeb build
  declares `car_review` as a conflict and copies its settings on first start; the last test build
  offers "Switch to the AnkiWeb version". Test it on a throwaway Anki folder.
- **Oldest Anki supported.** The listing says 24.11 and newer, but checks run on 26.09. Run the
  add-on checks on 24.11 too, or raise the minimum.
- **The first-run journey, reviewed end to end** (see "A full UI review" below).
- **Licences:** a short third-party notice for what voice setup downloads (Kokoro's model,
  misaki, espeak-ng, ONNX Runtime) and the bundled `segno`. All allow this use; the notice says so.

**Should have**

- A GitHub Action that deploys the relay on push (roadmap; needs a Cloudflare token secret).
- A 60-second video or audio demo for the listing and website.
- An FAQ built from beta questions (the same question twice means the words failed).

**Can wait until after launch:** AMD/Intel graphics cards, the shared audio library, two people on
one computer, other languages.

## Phase 5: release candidate (February)

- Freeze features. One build, called the release candidate, used by the maintainer and testers
  for a week.
- **Clean installs** from the `.ankiaddon` file in a new Anki folder: Windows, Mac (Apple silicon),
  and Linux if supported. Then iPhone and Android pairing from scratch.
- Checks green on Mac and Windows; `relay_check.py` 28/28; the privacy scan clean.
- Listing (`ankiweb/listing.md`): screenshots from `help/images` (2–3), the description checked
  against what the app does today, supported versions, support link.
- Help, README, PRIVACY reread as a stranger would.

**Exit checks:** a week on the release candidate with no new kind of problem; the tester move to
AnkiWeb tested.

## Phase 6: quiet launch on AnkiWeb

- The maintainer creates or uses an AnkiWeb account and uploads (Claude never publishes).
  AnkiWeb has no review step or hidden listing that we know of, so "quiet" means: published, not
  announced.
- Put the AnkiWeb code in README and `help/setup.md`; testers switch.
- For the first week, daily: reports, relay requests and D1 size, AnkiWeb reviews and messages.
- Test builds stop being offered to AnkiWeb installs (already true: numbered folder).

**Exit checks:** a week with installs from strangers and no problem that blocks setup.

## Phase 7: announce (March)

Where Anki users are: r/Anki, r/medicalschool and similar, the Anki forums' add-on section, and
the help page of decks people share. One honest post: what it does, what it doesn't (cloze only,
English, a computer makes the audio), a demo, the privacy promise.

Be ready for a wave: watch the relay daily for two weeks; have the scaling decision from Phase 4
ready to switch on; reply to reports within a day or two.

Optional: a small donate link if hosting ever costs money (roadmap).

## Phase 8: after launch

From the roadmap, in the order users are likely to ask: AMD/Intel graphics cards; the shared
audio library for decks many people use (saves new users hours of audio-making); two people on one
computer; respellings for names; a per-card "doesn't sound right".

## Decisions for the maintainer

1. ~~The address~~: decided, `audioreviewapp.com` (Phase 2). Buy it before the beta grows.
2. Who to invite to the beta, and how many.
3. Whether a website comes before launch (recommended: a simple one, see below).
4. Which scaling option to have ready for launch day (Phase 4).
5. Linux: supported at launch, or "should work".
6. How quickly to answer reports and AnkiWeb messages: it sets the pace of the launch.

## A website

Worth having before the announcement: the listing can only say so much, and people share links.
Keep it small and like the app: one page, no trackers, fonts or scripts from elsewhere.

- What it is in one sentence, a 60-second demo, three screenshots (Anki box, phone home, playing).
- How it works in four steps; what you need (a computer that's on most days, an iPhone or
  Android, cloze cards in English).
- Privacy in plain words; the driving-safety line; free and open source.
- Links: AnkiWeb, Getting started, FAQ, Report a problem, source.

It can be built from `help/` and served by GitHub Pages like the app. It can't sit at the app's
current address (the phone app is there), which is another reason to settle the address first:
with a domain, the website is at the top and the app at `/app/`.

## A full UI review

Strangers judge the add-on on its first ten minutes, so review the whole first-run journey as one:
AnkiWeb install, the setup window, voice setup, the QR code, adding to the Home Screen, the first
session, and the next morning. Use the audio-review-design skill (screenshots before and after,
both Anki themes, a small phone) with the general design and accessibility skills for a second
opinion. Fix what's confusing; don't restyle what works. Best done during the beta, when testers'
first-run experiences show where it goes wrong.
