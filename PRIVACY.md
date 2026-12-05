# Privacy policy

*Last updated: 5 December 2026*

Audio Review is a free, open-source project. It's built so that nobody but you can read your cards or your answers, including the people who run it. This page explains, in plain words, what data exists, where it goes and who can see it.

## The short version
- Your cards and answers are **encrypted on your own computer or phone** before they go anywhere. The relay that passes them between your devices only stores scrambled bytes, and deletes them after 3 days.
- There are **no accounts**, no analytics, no ads, no tracking and no third-party scripts.
- The voice is made **on your computer**. Your cards are never sent to a speech service.
- We never sell, share or look at your data. We couldn't read it even if we wanted to.
- The one exception is a **problem report**, and only when you send one yourself (see below). It holds no card text, and you can read all of it before sending.

## What data exists, and where

| Data | Where it's kept | Who can read it |
|---|---|---|
| Your Anki collection | Your computer (and AnkiWeb, if you use Anki's own sync, under Anki's own privacy policy) | You. Audio Review never uploads it |
| Card list: the spoken text of your due cards, their audio, and scheduling details (card IDs, due days, learning steps) | Encrypted, in your own mailbox on the relay, for at most 3 days (audio is deleted from it as soon as the phone has downloaded it). Decrypted copies on your phone | Only your devices |
| Which audio clips your phone holds: their random-looking file names only | Encrypted, in your mailbox, so the computer only sends clips the phone is missing | Only your devices |
| Your phone answers: card ID, Again or Good, the time, how long you took | On your phone until uploaded; encrypted in your mailbox until applied (at most 3 days); then as normal reviews in your Anki collection | Only your devices |
| Clip timings: for each clip, how long it took to start after a button press, how long it played and how long you took to press after it (times only, no card text) | Sent along with your answers, encrypted the same way; then the last 14 days on your computer (`CarReview/timing`), for speed tuning | Only your devices |
| The pairing key (the QR code) | Your computer (`CarReview/pairing.json` in your home folder) and your phone's browser storage | Only you |
| Audio clips and the voice | Your computer (`CarReview` folder) | Only you |
| Audio Review settings | Anki's add-ons folder on your computer (add-on config) | Only you |
| Problem reports, only if you send one | On the relay, **not encrypted**, for 30 days | The maintainer |

## How the encryption works
When you set up Audio Review, your computer makes a random 256-bit secret and shows it as a QR code. Scanning it gives your phone the same secret. From it, each device works out:
- a **mailbox name**: a one-way fingerprint, so the relay can't work back to your secret;
- a **write key**, so nobody else can put files in or delete files from your mailbox;
- an **encryption key** that never leaves your devices. Every file is sealed with AES-256-GCM before upload. Audio files are named with a keyed fingerprint, so even the file names reveal nothing about your cards.

The secret travels in the part of the link after `#`, which browsers never send to any server. If you lose a phone, **Tools ▸ Audio Review ▸ Connect phone ▸ Make a new code** deletes your old mailbox and makes a new secret; the old phone can no longer read or write anything.

## Problem reports
**Tools ▸ Audio Review ▸ Report a problem** (on the computer) and **More ▸ Report a problem** (on the phone) send your own description of a problem, plus what helps find its cause. Nothing is sent unless you press **Send**, and **See exactly what's sent** shows every word first. A report is the only thing Audio Review sends that isn't encrypted, so the maintainer can read it.

What's in it:
- **Your words**, and a way to reach you if you add one.
- **From the computer:** the add-on, Anki and system versions (operating system, processor cores, free disk space), Audio Review's settings (how many decks, not their names), the state of the last send and the phone as files in `CarReview` record them (card counts and times), the names and sizes of the files in that folder, and the last 250 lines of `helper.log` and 150 of `setup.log`.
- **From the phone:** the app version, the phone's type and screen size (as the browser reports them), its settings and remote keys, counts from today's session and the list (cards, answers, how long), how much audio it holds, clip timings, and the app's own log.
- The first 8 characters of your mailbox name, so a computer's and a phone's report can be matched up. They can't be used to open the mailbox.

Never in it: card text or audio, your collection, the pairing key or link. Your home folder's path, your user and computer names, your Anki profile's name and your deck names are replaced by placeholders such as `<deck 1>`, and anything in quotes in the logs is left out.

Reports are kept on the relay for 30 days, then deleted automatically; the maintainer may delete them sooner once read. Each address can send 20 a day (counted with a one-way fingerprint of the address and the day, never the address itself). If sending fails, the computer offers to save the report as a file, for you to send however you like.

## Services involved

| Service | Why | What it can see |
|---|---|---|
| **GitHub Pages** (GitHub, Inc.) | Hosts the phone app (a web page), and test builds of the add-on: a test build fetches one small file (`addon/latest.json`) each time Anki opens to see if there's a newer version, and downloads the update only when you press **Update** | That a device loaded the page or the file: IP address, browser type and time, as in any web server's logs. Not your key or cards. The update check sends nothing about you; Settings ▸ Options turns it off. [GitHub's privacy statement](https://docs.github.com/site-policy/privacy-policies/github-general-privacy-statement) |
| **Cloudflare Workers and D1** (Cloudflare, Inc.) | Runs the relay ("mailbox"), and keeps problem reports you send | Encrypted files, their sizes and times, your mailbox name, problem reports you send, and the IP addresses of requests, as Cloudflare processes them to run the service. Audio Review doesn't log or keep IP addresses. [Cloudflare's privacy policy](https://www.cloudflare.com/privacypolicy/) |
| **GitHub, PyPI and Astral** | One-time voice setup downloads uv, Python, the voice engine and the voice model. It starts by itself when the setup window first opens, and shows with a Stop button | Ordinary download requests (IP address, time). Nothing about you or your cards |

The phone app talks only to the relay. It loads nothing from anywhere else. (The one exception is an experimental developer page, `voice-test.html`, which isn't part of the app: it downloads an open-source voice engine from jsDelivr and a model from Hugging Face, and sends them nothing but the download requests.)

## How long data is kept
- On the relay: **at most 3 days**, then deleted automatically. Mailboxes with no files are forgotten after 30 days. Problem reports: 30 days.
- On your phone: the list until a newer one replaces it. Audio until it passes the limit you choose under **Storage** (1 GB by default), oldest-used first. Your daily stats stay on the phone and are never uploaded. **Storage ▸ Clear audio from this phone** deletes it any time; **Unpair this phone** or deleting the app's website data removes everything.
- On your computer: audio clips are kept so each card is only voiced once, until no list has used them for 180 days. Delete the `CarReview` folder in your home folder to remove everything.

## Your choices
- **Unpair the phone:** in the app, More ▸ *Unpair this phone* (deletes everything on the phone).
- **Delete your mailbox:** Tools ▸ Audio Review ▸ Connect phone ▸ *Make a new code*.
- **Remove Audio Review completely:** see [Removing Audio Review](help/setup.md#removing-audio-review).

## Children
Audio Review is meant for adult learners. It doesn't knowingly collect anything from anyone, of any age.

## Self-hosting
If you'd rather trust nobody, you can host your own copy of the phone app and relay; the code is all public. See [CONTRIBUTING.md](CONTRIBUTING.md).

## Changes and contact
Changes to this policy are made in the public repository, so every version is visible in its history. Questions: [open an issue](https://github.com/AnkiCardReview/audio-review/issues). Never post your QR code or pairing link.
