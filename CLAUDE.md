# Audio Review: notes for Claude (start here)

**Audio Review** (called *Car Review* until November 2026) reads a user's due Anki cloze cards aloud on their phone, for walks, the gym, chores or the car. Answers come from headphone/steering-wheel ⏮ ⏭, a Bluetooth remote, or the screen, and go back into Anki through Anki's own scheduler. Free and open source (AGPL v3). This repo is **public**.

Three parts:

| Part | Where | Runs on |
|---|---|---|
| Phone app (Home Screen web app) | `docs/index.html`, `docs/app.js` | GitHub Pages: https://ankicardreview.github.io/audio-review/ |
| Anki add-on + its helper | `addon/car_review/` | The user's computer(s): Anki's Python, plus a private helper Python in `~/CarReview/venv` |
| Relay (encrypted mailbox) | `relay/` | Cloudflare Worker + D1 (free plan): https://car-review-relay.ankicardreview.workers.dev/v1 |

Read next, as needed:
- [`dev/how-it-works.md`](dev/how-it-works.md): how every part works and why, with the details that aren't obvious from the code.
- [`dev/testing.md`](dev/testing.md): how to test each part without touching real data.
- [`dev/roadmap.md`](dev/roadmap.md): goals, measured numbers, open decisions and ideas.
- [`dev/one-click-decks.md`](dev/one-click-decks.md): design for "pick a deck and it's ready": a shared library the phone fetches from directly (not built).
- [`dev/scale-plan.md`](dev/scale-plan.md): cost per user and by size (up to a million daily users), the limits in the order they come, the code changes for each, and paying for it fairly.
- [`dev/launch-plan.md`](dev/launch-plan.md): the phases from personal testing to an AnkiWeb launch, with exit checks and the maintainer's open decisions.
- `.claude/skills/`: routines Claude loads by itself when a task needs them: `audio-review-design` (rules and screenshot checks for any screen), `audio-review-release` (checks, test build, privacy scan, push, relay hand-over), `audio-review-reports` (tester problem reports), `audio-review-pronunciation` (speech rules).
- [`CONTRIBUTING.md`](CONTRIBUTING.md): the public developer guide. `help/` and `README.md`: the user guide.

## Starting a session
1. `git pull` first. Work happens on one computer at a time (a laptop or a desktop), and GitHub is the hand-over between them. Nothing else syncs between the computers.
2. `git log --oneline -15` shows the latest work. The newest notes are in `dev/`.
3. Paths differ per computer: use `%USERPROFILE%` (Windows) or `~`, never a fixed user name.

## Working rules (from the maintainer)
- **Ask before pushing to GitHub.** A push makes the phone app live for real users, offers a new test build of the add-on to testers (if `docs/addon/` changed), The Mac and Windows checks (`.github/workflows/checks.yml`) run only by hand (`gh workflow run Checks`), for a release that changes setup or the helper; day to day, test locally (this computer, and the maintainer's Mac). "Push" means everything discussed so far: implement it all, then push. Commit locally whenever a piece of work is done.
- **Relay deploys are done by the maintainer**, not Claude. Hand them the command: `cd relay` then `node node_modules/wrangler/bin/wrangler.js deploy`, then run `tools/relay_check.py`.
- **Never commit card content, collections, keys, pairing codes or anything from `~/CarReview`.** Previews from real cards go in `local/` (git-ignored). Delete test data containing card text when done.
- **Mute audio in browser tests** (patch `HTMLMediaElement.prototype.play` to set `muted` first). Clips once played aloud overnight.
- **Never touch the real Anki collection**: work on a temp copy (`collection.anki2` + `-wal`).
- **Ask before installing system software, creating accounts or publishing** (AnkiWeb, public releases). A private draft release on GitHub carries test builds for the maintainer's other computer.
- After changing the add-on: `python tools/package_addon.py --release --notes "…"` (a test build in `docs/addon/`: once pushed, testers' add-ons offer it as an update), then `python tools/install_addon.py` (installs it into `%APPDATA%\Anki2\addons21\car_review`, keeping `meta.json`, which holds the user's settings), and say Anki needs a restart for in-Anki code. A push with add-on changes but no new test build leaves testers on the old one (CI warns).
- **Keep these notes current in the same commit** as the change they describe.
- **Commit as `Audio Review <noreply@audio-review.invalid>`** (set once per clone: `git config user.name "Audio Review"` and `git config user.email noreply@audio-review.invalid`). Add **no `Co-Authored-By` or other attribution lines** to commit messages or PRs. History was rewritten on 2026-12-03 to remove personal details and attribution; never force-push old history back.
- **Nothing personal in the repo** (it's public): no names, emails, computer names, home paths, deck names, study details, car model, or Claude session details. Use made-up examples (decks "Medicine", "Pharmacology").

## Product principles (from the maintainer)
- **Syncs like Anki:** on Anki's sync, open and close, or a button. No timers, no popups, no hourly limits.
- **Nothing hidden:** anything running shows in Anki's Audio Review box (with Stop) or in a window. Making audio, which takes a while and uses power, always has a window. Background sends are only a few seconds.
- **For anyone's decks and remotes:** everything customizable (keys, decks), and shared or duplicate cards must never clash.
- **Free to run** as long as possible; scale to many users on Cloudflare's free plan.
- Don't shorten cards (context matters). Keep the default voice. Keep made audio forever on the computer.
- **Measure, don't guess:** claims about speed, usage or behaviour come from real data (helper.log, D1 insights, the revlog, the audio cache, a temp copy of the collection). Correct wrong numbers openly.
- Plain words in everything a user reads.

## State (December 2026)
- Phone app **v35**. The version is in `docs/app.js` (`APP_VERSION`) and `docs/index.html` (`app.js?v=`): bump both together, or phones keep the old copy. The app checks GitHub for a newer version each time it opens.
- **Audio goes to the phone only on Send to phone, with the phone open** (since v33): the computer hands it over live and never leaves it waiting on the relay; Anki's syncs only update the card list. See `dev/how-it-works.md`, Sending step 6.
- The maintainer uses **two computers with one phone**: a fast desktop with an NVIDIA card makes the audio, and a slow laptop just sends lists (its "Make audio by itself when I close Anki" is off). Both must run the same add-on version.
- The add-on isn't on AnkiWeb yet. **Test builds** are served from `docs/addon/` (https://ankicardreview.github.io/audio-review/addon/audio_review.ankiaddon, with `latest.json`); an installed test build checks when Anki starts and after each Anki sync, and offers newer ones in its box (then asks for a restart until there is one) (`updates.py`). Install it once on each computer (testers too); after that it follows releases. The old private draft release (tag `v0.1.0-test`) isn't needed any more.
- **Problem reports:** testers use Report a problem (Anki's Tools menu, the phone's More); read them with `python tools/reports.py`. Its key (the relay secret `REPORTS_KEY`) is in `local/reports-key.txt`, never committed: copy it to the other computer by hand.
- **Small beta:** the tester guide is `help/beta.md`. Windows + iPhone are tested by use; Mac by the maintainer's own Mac (and the hand-run checks); Android untested.
- **One Anki profile per computer:** the add-on config's `profile`. Other profiles do nothing and offer *Use Audio Review in this profile*.
- Internal names still say car on purpose (package `car_review`, data folder `CarReview`, relay `car-review-relay`, IndexedDB `car-review`, the encryption salt, the ledger key `carReviewApplied`). Renaming them would break existing pairings and installs.
