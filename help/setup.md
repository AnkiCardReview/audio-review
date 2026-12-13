# Getting started

About 5 minutes of your time, plus a download that runs by itself. You need:
- **Anki on a computer** (Windows, Mac or Linux) with **cloze** cards.
- **An iPhone or Android phone.**
- **Something to press:** headphones with track buttons (AirPods work), a car's steering-wheel buttons, a Bluetooth remote, or the phone's screen.

No account, no Python, no settings files.

## 1. Install the add-on

Download [audio_review.ankiaddon](https://ankicardreview.github.io/audio-review/addon/audio_review.ankiaddon) and double-click it (or in Anki: **Tools ▸ Add-ons ▸ Install from file…**). Restart Anki. *(Once it's on AnkiWeb: Tools ▸ Add-ons ▸ Get Add-ons… and paste the code.)*

## 2. Three steps in Anki

The setup window opens by itself. While you go through it, the voice downloads in the background (about 340 MB, once); the bar at the bottom shows how far it is.

1. **Choose decks.** Tick the decks to hear. Decks with cards due are already ticked. Drag them in **Play order** to choose which plays first. Only cards you've already seen are played: learn new cards in Anki first (see [Why not new cards?](troubleshooting.md#why-arent-new-cards-played)).
2. **Connect your phone.** Point the phone's **Camera** at the QR code and tap the link. Then add Audio Review to your Home Screen (iPhone: Share **□↑** ▸ *Add to Home Screen*; Android: **⋮** ▸ *Add to Home screen*) and open it from there.
3. **Done.** A checklist shows what's ready. When the voice is ready, keep Audio Review open on your phone (screen on, ideally on Wi-Fi) and press **Send to phone now**, with the computer plugged in. Your computer makes the audio and hands it to the phone as it goes; a window shows how many cards the phone has. Cards appear on the phone every minute or so, so you don't have to wait for the end. The first time takes a while (about 6 minutes per 100 cards on a slow laptop).

| | |
|---|---|
| ![Choose decks](images/wizard-decks.png) | ![Connect your phone](images/wizard-phone.png) |

## 3. Listen

1. Open Audio Review on the phone. Its big number is the cards ready to play today.
2. Connect your headphones or the car's Bluetooth. **Close Spotify and other music apps**, or they take the buttons.
3. Tap **Start**, then lock the phone.

| You hear | ⏭ next track | ⏮ previous track |
|---|---|---|
| A question | Hear the answer | Hear the question again |
| The answer | **Good** | **Again** |

Press ⏮ twice on a question to go back a card, three times to skip a card that doesn't work as audio. Nothing plays on its own: after a question it waits for you. In a car, press about once a second; faster presses can be lost.

> **In the car:** tap Start *before* you drive. Then use only the steering-wheel buttons; never look at or touch the phone.

**On a walk or the treadmill:** turn on **Walking mode**: the left half of the screen is Again, the right half is answer/Good, and a swipe right goes back a card.

**A Bluetooth remote** (page turner, keyboard, or a game controller in keyboard mode): on the phone, open **Remote ▸ Set up my remote**. It asks for each action in turn (*Answer, then Good*, *Again*, *Back a card*, *Hear it again*, *Hard*, *Easy*, *Lock the screen*): press the button you want, or **Skip** the ones you don't use. A remote only works with the screen on, so hold 🔒 to black out the screen and put the phone in a pocket.

**When you're done,** tap **Stop**. Next time Anki opens or syncs, it shows what your answers will do and asks before applying them (Anki makes a backup first, and **Edit ▸ Undo** reverts the lot). Then Anki syncs as usual, so AnkiMobile and AnkiDroid see those cards as done.

## Every day after that

**Once a day, say the evening before:** open Audio Review on your phone, then press **Send to phone** in Anki (in the Audio Review box under your decks). Keep the phone's screen on until the window on your computer says it's done. That's all: it makes any missing audio for today and tomorrow (while plugged in) and sends only what the phone doesn't have yet, usually in a minute or two.

The Audio Review box tells you when it's needed:
- **✓ Audio ready for today and tomorrow, all on your phone:** nothing to do.
- **⚠ N cards need audio:** press **Send to phone** with the phone open (plugged in).
- **⚠ N cards aren't on your phone yet:** their audio is made; press **Send to phone** with the phone open.

**Many new cards at once?** Press **Make audio for today and tomorrow** and leave it running, say overnight (it makes the audio without the phone), then **Send to phone** in the morning. Or turn on **Make audio by itself when I close Anki** (Settings ▸ Options).

Otherwise use Anki as usual. When Anki syncs, opens or closes, it updates the phone's card list and picks up your phone answers, but it doesn't send audio.

*Why the phone has to be open:* the audio passes through a small mailbox shared by everyone, and sending it only while your phone collects it means nothing ever waits there. If the phone doesn't pick up for 10 minutes, the computer stops and keeps the rest for the next **Send to phone**.

---

## The voice

The voice download goes into a folder called `CarReview` in your home folder: uv (a small open-source installer), a private copy of Python 3.12, the voice engine (ONNX Runtime, kokoro-onnx, misaki) and the Kokoro "Heart" voice. Nothing is installed system-wide, you're never asked for an administrator password, and every file is checked against a fixed fingerprint. It takes 3–10 minutes. If you stop it, **Settings ▸ Voice** starts it again where it left off.

In **Settings ▸ Voice** you can also choose how many processor threads to use, and, with an NVIDIA graphics card, **Use my NVIDIA graphics card** (a 1.3 GB download, about 3× faster).

## Settings

**Tools ▸ Audio Review ▸ Settings** (or **Settings…** in the box under your decks) has **Decks, Voice, Phone & computers** and **Options**. The options:
- **Send cards due in the next 1 day(s) too:** their audio reaches the phone ahead of time.
- **Make audio by itself when I close Anki (only while plugged in):** on. The audio goes to the phone at your next **Send to phone**. Turn it off on a slow computer if another one makes the audio.
- **Apply my phone answers without asking:** off, so you see what each batch will do first.
- **Show Audio Review on Anki's main screen:** the box under your decks.
- **Check for Audio Review updates when Anki opens:** a newer test build shows in the box with **Update**. Nothing installs until you press it; then restart Anki.

**Making audio for whole decks** (Tools ▸ Audio Review) voices every card ahead of time, soonest first, after showing how long it should take.

## More than one computer

Use Anki on a laptop and a desktop? Both can send to the same phone. Connect the phone to one, then:
1. On that computer: **Settings ▸ Phone & computers ▸ Add another computer**. It shows a code like `K7QMP-2XRAH` (works once, for 30 minutes).
2. On the other: **Settings ▸ Phone & computers ▸ Join from another computer**, and type the code. (The first-time setup window offers this too.)

The newest list wins: a computer whose Anki hasn't synced yet doesn't replace a newer list. Audio is made once, whichever computer made it, and answers are applied once. Sync Anki when you switch computers, as you would anyway.

## Changing things later
- **New or lost phone:** Tools ▸ Audio Review ▸ Connect phone ▸ *Make a new code*. Other computers that joined then join again.
- **Updates:** Tools ▸ Audio Review ▸ Check for updates. The phone app updates itself.
- **Another Anki profile:** Audio Review works in one profile per computer. In another profile, its box has **Use Audio Review in this profile**.
- **Something's not right:** see [Troubleshooting](troubleshooting.md).

## Removing Audio Review
1. In Anki, **Tools ▸ Add-ons**, select Audio Review and press **Delete**.
2. Delete the `CarReview` folder in your home folder (the voice, audio and pairing).
3. On the phone, delete the Audio Review icon. On iPhone, also go to Settings ▸ Apps ▸ Safari ▸ Advanced ▸ Website Data and remove `ankicardreview.github.io`.

Your Anki collection and review history aren't affected: phone answers become normal Anki reviews once they're applied.
