# For early testers

Thanks for trying Audio Review before it's on AnkiWeb. To install and set it up, follow [Getting started](setup.md). This page is what's different for testers.

## What's tested
- **Windows + iPhone:** used every day.
- **Mac:** each new version is set up and run automatically on an Apple-silicon Mac on GitHub before it reaches you (voice setup, making audio, the next day's list, two computers). Nobody uses it on a Mac day to day yet, so tell us how it goes. Intel Macs aren't checked.
- **Android and Linux:** should work, not tested.
- **Anki 24.11 or newer.** About 650 MB of disk space.

## Updates
New test builds come often. The **Audio Review** box under your decks says **An update is ready** with an **Update** button; nothing installs until you press it, and your settings, pairing and audio are kept. Then restart Anki. (The check fetches one small file from the Audio Review website and sends nothing about you.) The phone app updates itself.

## Keep your cards yours
- **Your QR code is a key.** Anyone who scans it can see your cards and send answers to your Anki. Don't share screenshots of it or the link it opens. If it gets out: Tools ▸ Audio Review ▸ Connect phone ▸ *Make a new code*, then scan again.
- **One Anki profile per computer,** and one person per computer for now.
- The first time, leave *Apply my phone answers without asking* off, so you see what each batch will do. Anki makes a backup before applying, and **Edit ▸ Undo** reverts the lot.

## When something's off
Please send:
1. **What happened** and what you expected, roughly when, on which computer and phone.
2. A screenshot of **Tools ▸ Audio Review ▸ Status**.
3. **The logs** from the `CarReview` folder in your home folder (Windows: `C:\Users\<you>\CarReview`; Mac: Finder ▸ Go ▸ Home ▸ `CarReview`): `helper.log` (sending and making audio) and `setup.log` (the voice download). `helper.log` has the first few words of cards as audio is made: delete those lines if you'd rather not share them.
4. For the phone: a screenshot of the log under **More** at the bottom of the app (the app version is at the top of **More**).

**Never send** `pairing.json`, your QR code or the pairing link.

Send it to whoever invited you, or [open an issue on GitHub](https://github.com/AnkiCardReview/audio-review/issues) (it's public, so leave card text out).

## Leaving the test
See [Removing Audio Review](setup.md#removing-audio-review). Your Anki collection keeps every answer you applied, as normal reviews.
