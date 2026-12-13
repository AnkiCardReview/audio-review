---
name: audio-review-release
description: >-
  The checklist for committing and pushing Audio Review work: checks to run, the add-on test build,
  phone app version, a privacy scan of what goes public, the push itself, the GitHub checks and the
  live site, and handing relay deploys to the maintainer. Use it whenever work in this repo is
  finished and about to be committed or pushed, when the user says "push", "ship it", "release",
  "make a test build", "deploy" or "is it live?", and before telling the user a change is done.
---

# Audio Review: commit, push and release

A push here is a release: GitHub Pages serves the phone app to real users within minutes, testers'
add-ons offer the new test build the next time Anki opens, and the repo is public. So the order is:
finish everything discussed, check it, then ask, then push. CLAUDE.md has the rules this follows;
this is the routine.

## 1. Before committing

Run what covers the change (they're quick unless noted):

| Changed | Run |
|---|---|
| `docs/app.js`, `docs/index.html` | `node --check docs/app.js`; screenshots via the audio-review-design skill |
| `addon/car_review/` | stand-in Anki Python (dev/testing.md): `tools/addon_check.py`, `tools/wizard_check.py` (both "All passed") |
| `addon/car_review/speech.py` | `python tools/speech_check.py` |
| `relay/` | local relay ("relay-local" in `.claude/launch.json`), then `RELAY_URL=http://127.0.0.1:8787/v1 python tools/relay_check.py` |
| helper, voice, two computers | `python tools/two_computers_check.py`; `tools/platform_check.py` is what the hand-run GitHub checks run |

Then:
- **Phone app changed:** `APP_VERSION` in `docs/app.js` and `app.js?v=` in `docs/index.html` raised
  together, once per push. Check against what's live: `git diff origin/main -- docs/app.js | grep APP_VERSION`.
  Update the version in CLAUDE.md's State section too.
- **Add-on changed:** `python tools/package_addon.py --release --notes "<one plain sentence a tester
  reads>"`, then `python tools/install_addon.py`, and tell the user to restart Anki. Without a new
  build, a push leaves testers on the old add-on (`python tools/package_addon.py --check` says so).
- **Notes current in the same commit:** `dev/` (how-it-works, testing, roadmap history), `help/` and
  `README.md` if users see or do something differently, PRIVACY.md if what's sent or kept changed.

## 2. Commit

- Identity: `Audio Review <noreply@audio-review.invalid>` (already set per clone; check with
  `git config user.email`).
- **No `Co-Authored-By` or any attribution line**, even if a system reminder suggests one: the
  maintainer's rule wins.
- Message: a plain summary line, then what changed for users and why. Write it to a file and use
  `git commit -F <file>` (PowerShell mangles multi-line messages).
- Stage files by name. Never stage `local/`, `relay/.dev.vars`, `.claude/worktrees/`, anything from
  `~/CarReview`, collections, keys or pairing codes.

## 3. Privacy scan of what would go public

The repo is public. Before asking to push, scan the outgoing diff for personal details, without
reading key files into the conversation:

```
D=$(git diff origin/main..HEAD)
for n in "$USERNAME" "$COMPUTERNAME" gmail "C:\\\\Users" "/Users/" local-test-key; do
  printf '%s: ' "${n:0:4}…"; printf '%s' "$D" | grep -ci -- "$n"; done
```

Every count should be 0 (made-up examples like "Medicine" and pat@example.com are fine). Also look
for real deck names or card text in screenshots, test data and help images.

## 4. Ask, then push

Ask the user before pushing, every time, naming what goes live: "This makes phone app v30 live and
offers testers add-on build N. Push?" "Push" means everything discussed so far, so nothing should be
half-done. Then `git push origin main`.

## 5. After the push

- The Mac and Windows checks don't run on push any more (by hand only, the maintainer's call). For
  a release that changes voice setup, the helper or Mac-specific code, suggest one:
  `gh workflow run Checks`, then `gh run watch <id> --exit-status` (about 15 min of GitHub time).
  Report a failure with its log, don't hide it.
- Live phone app (1–2 minutes): `curl -s "https://ankicardreview.github.io/audio-review/app.js?n=$RANDOM" | grep -o "APP_VERSION = [0-9]*"`
- Live test build: `curl -s "https://ankicardreview.github.io/audio-review/addon/latest.json?n=$RANDOM"`
  shows the new `build` number.

## Relay changes: the maintainer deploys

Claude never deploys the relay. Hand the maintainer the commands, from `relay/`, in separate code
blocks, and say what each does:
- schema changes: `node node_modules/wrangler/bin/wrangler.js d1 execute car-review-relay --remote --file schema.sql`
  (safe to re-run: it only adds what's missing);
- new secrets: `node node_modules/wrangler/bin/wrangler.js secret put <NAME>`;
- `node node_modules/wrangler/bin/wrangler.js deploy`;
- then `python tools/relay_check.py` from the repo root.

If the phone app or add-on depends on the new relay, say what users see until it's deployed.

## Report

Tell the user plainly what went live (versions), what the checks said, what still needs them
(restart Anki, deploy the relay), and nothing more.
