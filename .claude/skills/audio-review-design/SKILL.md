---
name: audio-review-design
description: >-
  Design rules and the check routine for Audio Review's screens. Use it for any change a user sees, in the phone app (docs/index.html, docs/app.js: layout, buttons, wording, settings, the playing screen, new panels or forms) or in Anki (the settings window in settings.py, the main-screen box in main_bar.py, dialogs and menu items in anki_addon.py). Also use it for design reviews, critiques, mockups and "make it look better" requests about Audio Review, and when changing text users read on those screens, even for a one-line wording fix.
---

# Audio Review: designing a screen

Audio Review reads Anki cards aloud on a phone, for the car, walks, the gym and chores. Its screens are
used in two very different moments, and every design choice should serve the right one:

- **Setting up and checking**, at a desk or on the sofa: Anki's settings window and box, the phone's
  home screen. Here people read, so the words carry the design.
- **Studying**, with eyes on the road or the path: the phone's playing screen. Here people glance for
  a second at most, often in sunlight, sometimes with gloves, and mostly answer with headphone,
  steering-wheel or remote buttons rather than the screen.

The maintainer's product principles shape everything below; CLAUDE.md lists them.

## Rules, and why

**Plain words.** Users are students, not engineers. Say what happens and what to do: "Your answers
go back to Anki the next time it syncs", not "Grades are uploaded to the relay". No jargon (relay,
pack, bundle, box id, sync job), no error codes alone, no exclamation marks. Name buttons by what
they do ("Make today's audio now", not "Run"). Keep the wording identical where the same thing
appears in Anki and on the phone, and in `help/`, so people recognise it.

**Glanceable while studying.** On the playing screen: one main fact at a time, big type, large
targets (Again and Good are 132 px tall: keep study actions that generous; 44 px is the minimum for
anything tappable on the phone), high contrast.
Nothing should need reading mid-card; anything that does belongs on the home screen. Never add
something that invites touching the phone while driving.

**Nothing hidden.** Anything running shows, with a way to stop it: in Anki's Audio Review box (with
Stop) or in a window. Making audio always has a window. No popups that appear by themselves, no
timers, nothing that runs without the user seeing it (it "syncs like Anki": on Anki's sync, open
and close, or a button).

**For anyone's setup.** Everything that varies between people (keys, decks, remotes, speeds) is a
setting, with a sensible default and a one-line explanation of what it changes.

**Calm and familiar.** The phone app follows its own dark style (below); Anki windows look like the
rest of Anki. One screen does one job. Prefer fewer, clearer controls over many switches; put rarely
used ones under a collapsed `<details>` panel (as Remote, Storage and More are).

**Private and self-contained.** The phone app loads nothing from anywhere but its own folder and the
relay: no web fonts, CDNs, analytics or remote images (PRIVACY.md promises this). Use the system
font stack already in `index.html`.

## The phone app (`docs/`)

- One page: `index.html` (markup and all CSS) and `app.js`. Screens are `<section>`s shown with the
  `hidden` class: `unpaired`, `intro`, `home`, `drive`.
- **Dark only.** Colours are CSS variables in `:root`: `--bg`, `--panel`, `--panel2`, `--text`,
  `--muted`, `--accent` (blue, main actions), `--good` (green, Good and success), `--again` (red,
  Again and errors), `--warnc` (yellow, warnings), `--border`. Use them rather than new colours, and
  keep green and red for Good and Again so their meaning never blurs.
- Type: body 17 px; `h2` is the small uppercase section label; primary buttons 22 px bold on
  `--accent`.
  Keep form inputs at 16 px or more, or iPhone zooms in when they're tapped.
- Layout: `main` is at most 560 px wide; panels (`.panel`) stack vertically; respect the safe-area
  padding already on `body` (the iPhone notch and home bar).
- It runs as a Home Screen app on iPhone and Android, often offline: every state needs sensible
  words when there's no connection, no list yet, or no audio yet.
- Edit `docs/` files with the editor tools, not Windows PowerShell's `Get-Content`/`Set-Content`
  (they garble ⏮ ▸ and emoji).
- **Any change to `docs/app.js` or `docs/index.html` needs the version bumped in both places:**
  `APP_VERSION` in `app.js` and `app.js?v=` in `index.html`, or phones keep the old copy. Bump once
  per push, not per edit (check `git diff origin/main -- docs/app.js` for an earlier bump).

## Anki windows (`addon/car_review/`)

- Qt through `aqt.qt`. In-Anki code uses only the standard library, `aqt`/`anki` and `requests`, and
  needs an Anki restart to show changes.
- **Follow Anki's theme, light and dark.** Use palette roles for colour
  (`palette(placeholder-text)`, `palette(link)`), never fixed greys or whites. The only fixed
  colours are status ones that read on both: green `#27ae60` for done or ready, red `#c0392b` for
  problems.
- Windows: `settings.py` (first-run steps Decks ▸ Phone ▸ Done, then the Settings pages), dialogs in
  `anki_addon.py` (Report a problem, Status), the main-screen box in `main_bar.py` (HTML in Anki's
  deck list; keep it short: one line per fact).
- Use Anki's helpers for messages (`showInfo`, `askUser`, `tooltip`) so they look native.

## Check every change by looking at it

Take screenshots before you change anything, then after, and look at both yourself: read each PNG
and compare. Words cut off, overlapping, wrapping badly, a control that moved or a colour that's hard
to read are what to look for; tests don't catch these.

**Phone:**

```
node tools/phone_screens.mjs --out local/screens/before
… make the change …
node tools/phone_screens.mjs --out local/screens/after
```

Screens: `unpaired`, `intro`, `home`, `home-full` (scrolled through, every panel open),
`storage`, `report` (More ▸ Report a problem, filled in), `drive` (a question playing),
`drive-answer`; add a screen to its `SCREENS` table when a change needs one. `--screens home,drive` picks some; `--offline` shows the
no-connection state; `--iphone` uses an iPhone user agent (the intro and "add to Home Screen" hints
differ); `--size 320x640` checks a small phone, where long values wrap first (use a no-break space,
` `, inside values like "1 GB"). It uses made-up cards, mutes audio and blocks
everything outside this computer, so it can't touch the real relay. For a state it doesn't cover
(a message after an action, say), use the browser pane at 375×812 with the
app served by `.claude/launch.json` ("audio-review-web"), and mute audio first
(`HTMLMediaElement.prototype.play` patched to set `muted`).

**Anki:**

```
python tools/wizard_check.py --shots local/screens/after          (Anki's light theme)
python tools/wizard_check.py --shots local/screens/after --dark   (Anki's dark theme)
python tools/anki_screens.py --out local/screens/after             (other windows, both themes)
```

Run these with the stand-in Anki's Python (dev/testing.md, "Stand-in Anki"). `wizard_check.py` covers
the first-run steps and every Settings page; `anki_screens.py` covers Report a problem (empty and
filled in) and Status, and a new window is one entry in its `WINDOWS` table, so add it there rather
than writing a one-off script. Check both themes whenever colours or text styles change. (If text
comes out as empty boxes in a script of your own, the off-screen renderer has no fonts: set
`QT_QPA_FONTDIR` to the system font folder and the app font to Segoe UI 9, as these tools do.)

Then run the checks that cover the code behind the screen: `node --check docs/app.js`, and for the
add-on `tools/addon_check.py` and `tools/wizard_check.py` (both must end "All passed").

Show the user the after screenshots (and before, if the change is visible) with SendUserFile, and say
what changed in plain words. Screenshots go in `local/` (git-ignored); never commit ones made from
real cards.

Change only what was asked. If a better behaviour suggests itself (a shortcut, a button that greys
out), mention it, or do it and say so plainly; don't slip it in.

## Finishing

- Phone change: version bumped in both places (above).
- If a screen pictured in the help changed, update its picture: `help/images/phone-intro.jpg` (the
  intro), `help/images/wizard-*.png` (from `wizard_check.py --shots help/images`).
- Update the words in `help/` (and `README.md`) if what users see or do changed, and the notes in
  `dev/` in the same commit, as CLAUDE.md asks.
- Add-on change: build and install the test build (`tools/package_addon.py --release --notes "…"`,
  then `tools/install_addon.py`) and say Anki needs a restart.
- Commit locally; ask before pushing (a push makes the phone app live for real users).

## With other design skills

General design skills (such as frontend-design) are welcome for taste: hierarchy, spacing, type.
Where they conflict with this skill, this one wins: no external fonts or scripts, dark-only phone
colours, Anki's own theme in Anki, and plain words over clever ones.
