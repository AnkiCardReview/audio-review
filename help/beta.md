# Testing Audio Review (early testers)

Thanks for trying Audio Review before it's on AnkiWeb. This page covers what you need, how to install it, how updates reach you, and what to send back when something's off. The full walk-through is the [setup guide](setup.md).

## What you need
- **Anki 24.11 or newer** on a computer, with **cloze** cards you review.
- **A phone:** iPhone (tested) or Android (should work, not tested yet).
- **A computer:**
  - **Windows:** tested every day.
  - **Mac:** each new version is set up and run automatically on a Mac (Apple silicon) on GitHub before it reaches you: voice setup, making audio, the next day's list, two computers. Nobody has used it on a real Mac day to day yet, so tell us how it goes. Intel Macs aren't checked.
  - **Linux:** should work, not tested.
- About **650 MB** of disk space and a one-time **340 MB** download.

**You don't need to install Python or anything else.** Voice setup (Settings ▸ Voice ▸ *Set up the voice*) downloads everything it needs into a folder called `CarReview` in your home folder: a small installer (uv), its own private copy of Python, the voice engine and the voice. Nothing is installed system-wide and you won't be asked for an administrator password. Every file is checked against a fixed fingerprint before it's used.

## Install
1. Download [audio_review.ankiaddon](https://ankicardreview.github.io/audio-review/addon/audio_review.ankiaddon).
2. Double-click it, or in Anki use **Tools ▸ Add-ons ▸ Install from file…**
3. Restart Anki. The setup window opens by itself after a few seconds: choose decks, set up the voice, scan the QR code with your phone.

## Updates
New test builds come often. When one is out, the **Audio Review** box under your decks says **An update is ready** with an **Update** button. Nothing installs until you press it; your settings, pairing and audio are kept. Then restart Anki.

Anki looks once each time it opens. **Tools ▸ Audio Review ▸ Check for updates** looks straight away. (The check fetches one small file from the Audio Review website and sends nothing about you.)

The phone app updates itself when you open it.

## Keep your cards yours
- **Your QR code is a key.** Anyone who scans it can see your cards and send answers to your Anki. Don't share screenshots of it or the link it opens. If it ever gets out: Tools ▸ Audio Review ▸ Pair phone ▸ *Make a new code*, then scan again.
- **Everyone pairs their own phone** with their own computer. Your cards are encrypted on your computer and phone, and nobody else, including whoever runs Audio Review, can read them.
- **One Anki profile per computer.** If your computer has several Anki profiles, Audio Review works in the one you set it up in and does nothing in the others, so one profile's cards and answers never reach another collection. To move it: open the other profile and press **Use Audio Review in this profile** in the Audio Review box.
- **Sharing a computer with another tester isn't supported yet:** one of you can use it there.

## Before you rely on it
- Phone answers go into Anki through Anki's own scheduler. Anki makes a **backup** before applying them, and **Edit ▸ Undo** reverts the lot.
- The first time, leave *Apply my phone answers without asking* off (Settings ▸ Options), so you see what each batch will do before it's applied.

## When something's off
Please send:
1. **What happened** and what you expected, roughly when, and on which computer and phone.
2. **Tools ▸ Audio Review ▸ Status**: a screenshot of the message.
3. **The logs**, from the `CarReview` folder in your home folder (Windows: `C:\Users\<you>\CarReview`; Mac: Finder ▸ Go ▸ Home ▸ `CarReview`):
   - `helper.log`: sending, making audio, the next day's list;
   - `setup.log`: voice setup.

   **Look before you send:** `helper.log` includes the first few words of cards as audio is made. Delete those lines if you'd rather not share them.
4. If something went wrong on the phone: open **More** at the bottom of the app and send a screenshot of the log there, with the app version shown at the top of **More**.

**Never send** `pairing.json`, your QR code or the pairing link.

Send it to whoever invited you to the test, or [open an issue on GitHub](https://github.com/AnkiCardReview/audio-review/issues) (it's public, so leave card text out).

## Leaving the test
See [Removing Audio Review](setup.md#removing-audio-review). Your Anki collection keeps every answer you applied, as normal reviews.
