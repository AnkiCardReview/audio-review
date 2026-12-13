# For early testers

Thanks for trying Audio Review before it's on AnkiWeb. To install and set it up, follow [Getting started](setup.md). This page is what's different for testers.

## Before you start
- **One person per computer.** Two people sharing a computer can't both use it, even with separate Anki profiles: Audio Review works in one profile per computer and does nothing in the others. One of you can use it there.
- **One phone.** Each person connects one phone. Two computers (say a laptop and a desktop) can send to the same phone.
- **Open Anki on your computer most days.** The phone gets new cards only when Anki opens, syncs or closes. Each send covers today and tomorrow, so the phone runs out after a day or two without Anki.
- **Cloze cards you've already started**, in English. New cards and other card types stay in Anki as usual.
- **The first audio takes a while.** It's made on your computer, about 2 clips a card, only while it's plugged in. Measured: about 6 minutes per 100 cards on a slow laptop, 3–4 minutes on a fast desktop, under a minute with an NVIDIA graphics card. After that only new cards need audio. Keep the lid open while it works.
- **Lots of cards a day (500 or more)?** The first time, use **Tools ▸ Audio Review ▸ Make audio for whole decks…** once, overnight while plugged in (1,000 cards take about an hour on a slow laptop). After that each day is quick. The phone keeps up to 2 GB of audio by default (about 32,000 cards); raise **Storage** to 3 GB if you have the room.
- **Audio goes to the phone only while it's open.** Open Audio Review on your phone, keep its screen on, then press **Send to phone** in Anki. The first time, the last step of setup does this for you: leave the phone open while the computer makes and sends the first audio (the window shows how much the phone has). After that, do it once a day, usually the evening before. Between times, Anki's syncs only update the card list.
- **Your answers change your Anki schedule,** through Anki's own scheduler, as if you'd pressed the buttons in Anki. The first time, leave *Apply my phone answers without asking* off (Settings ▸ Options) so you see what each batch will do. Anki makes a backup first, and **Edit ▸ Undo** reverts the lot.
- **In the car:** set up and tap Start before you drive, then use only the steering-wheel buttons. Never look at or touch the phone while driving.

## What's tested
- **Windows + iPhone:** used every day.
- **Mac:** each new version is set up and run automatically on an Apple-silicon Mac on GitHub before it reaches you (voice setup, making audio, the next day's list, two computers). Nobody uses it on a Mac day to day yet, so tell us how it goes, especially the progress window and whether the Mac stays awake while it makes audio. Intel Macs aren't checked.
- **Android:** should work, not tested yet. Please check the headphone buttons, adding it to the Home screen, and that it keeps playing with the screen locked.
- **Linux:** should work, not tested.
- **Anki 24.11 or newer.** About 1 GB of disk space for the voice (1.7 GB more if you choose to use an NVIDIA graphics card), plus about 60 KB for each card's audio: about 300 MB for 5,000 cards.

## Updates
New test builds come often. The **Audio Review** box under your decks says **An update is ready** with an **Update** button; nothing installs until you press it, and your settings, pairing and audio are kept. Then restart Anki. (The check fetches one small file from the Audio Review website and sends nothing about you.) The phone app updates itself.

## Keep your cards yours
- **Your QR code is a key.** Anyone who scans it can see your cards and send answers to your Anki. Don't share screenshots of it or the link it opens. If it gets out: Tools ▸ Audio Review ▸ Connect phone ▸ *Make a new code*, then scan again.
- Your cards are encrypted on your computer and phone; the mailbox in between only ever holds scrambled bytes, for at most 3 days. Nobody else, including whoever runs Audio Review, can read them. See [Privacy](../PRIVACY.md).

## When something's off
Use **Report a problem**: in Anki, **Tools ▸ Audio Review ▸ Report a problem**; on the phone, **More ▸ Report a problem**. Say in your own words what happened, what you expected, and roughly when. Send it from the side where it went wrong; if you're not sure, send it from both.

It adds what helps find the cause (versions, settings, counts and the logs) but no card text, deck names or pairing code: **See exactly what's sent** shows all of it first. [What's in a report](../PRIVACY.md#problem-reports).

If it can't be sent, Anki offers to save it as a file: send that file to whoever invited you. On the phone, your words stay in the box until you're online again.

**Never send** `pairing.json`, your QR code or the pairing link. You can also [open an issue on GitHub](https://github.com/AnkiCardReview/audio-review/issues), but it's public, so leave card text out.

## Leaving the test
See [Removing Audio Review](setup.md#removing-audio-review). Your Anki collection keeps every answer you applied, as normal reviews.
