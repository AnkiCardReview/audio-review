---
name: audio-review-reports
description: >-
  Reading and acting on the problem reports testers send with Report a problem (in Anki and on the
  phone): fetching them with tools/reports.py, matching a computer's report with its phone's,
  reading the logs and status files in them, finding the cause, and replying. Use it whenever the
  user mentions tester reports, bug reports, "someone said it doesn't work", feedback from the
  beta, or asks to check for new reports.
---

# Audio Review: problem reports

Testers press **Report a problem** (Anki: Tools ▸ Audio Review; phone: More). The report holds their
own words plus what helps find the cause, and goes to the relay, which keeps it 30 days. It's the one
thing Audio Review sends unencrypted, so treat it as private: it never goes into the repo, an issue,
or anywhere public.

## Fetch

```
python tools/reports.py              new reports since the last run
python tools/reports.py --all        everything the relay still keeps
python tools/reports.py --delete-upto N    once handled, remove them from the relay
```

It needs the relay's `REPORTS_KEY`: `RELAY_ADMIN_KEY`, else `local/reports-key.txt` (git-ignored;
copied by hand to the maintainer's other computer). If it's missing on this computer, say so and
stop: never ask the user to paste the key into the chat. Full copies land in `local/reports/<n>.json`.

## Read

Start with the person's words: what they did, expected and saw, and when. Then:

- **Match both sides.** `phone_pairing` (first 8 characters of the mailbox name) is the same in a
  computer's and its phone's report; reports from the same tester close together usually describe one
  problem from both ends.
- **Computer report** (`"from": "computer"`): `addon` (test build number), `anki`, `system`
  (OS, cores, free disk), `settings`, `profiles` (is Audio Review set to this profile?), `files`
  (`status.json`: the last send's state, ready/total, made, elapsed; `last-sent.json`;
  `voice-device.json`: processor or graphics card, threads; `voice-speed.json`), `phone` (the phone's
  state as of the last send), `folder` (what's in `CarReview`), and the ends of `helper.log` and
  `setup.log`. Names are placeholders (`<deck 1>`, `<computer>`, `~`) and quoted text is `“…”`.
- **Phone report** (`"from": "phone"`): `app` (version), `phone` (agent, iOS or not, Home Screen app
  or browser tab, online), `settings` and remote `keys`, `list` (cards, when made, Anki day, pending),
  `today` (answers, unsent), `audio` (clips, storage, persisted), `timing` (recent clip timings) and
  `log`.
- **Common causes** to check first:
  - a browser tab instead of the Home Screen app (iPhone keeps their storage apart);
  - answers waiting (`unsent`) because Anki hasn't synced or opened since;
  - a different Anki profile from the one Audio Review uses;
  - voice setup failed (`setup.log`);
  - an old app version or add-on build;
  - two people on one computer.
  `help/troubleshooting.md` lists the known ones with fixes.

## Act

- Reproduce with made-up data, never theirs: the tools in dev/testing.md (`two_computers_check.py`,
  a local relay, `phone_screens.mjs`, a temp copy of a collection).
- If it's a bug, fix it with a test that would have caught it, and note in `dev/roadmap.md` history
  what testers hit (no names, no deck names, no study details).
- If the help was unclear, fix the help: the same question twice means the words failed.
- Draft a short plain reply the maintainer can send (they choose whether and how; Claude never sends
  it). Only if the report gave a contact.

## Tidy up

Once handled, `python tools/reports.py --delete-upto N`, and delete `local/reports/` copies that are
no longer needed. Summaries for the user say what was reported and found, without quoting anything
that could identify the tester.
