# Setup guide

This takes about 10 minutes, plus a download that runs in the background. You need:

- **Anki on a computer** (Windows, Mac or Linux), with the cards you want to review. Audio Review plays **cloze** cards.
- **An iPhone or Android phone.**
- **A way to answer:** Bluetooth headphones with next/previous track controls (such as AirPods), a Bluetooth remote, the phone's screen, or a car with Bluetooth audio and steering-wheel track buttons (⏭ / ⏮).

Nothing here needs an account, a terminal or any settings files.

---

## 1. Install the add-on

**From AnkiWeb (once the listing is up):**
1. In Anki, open **Tools ▸ Add-ons ▸ Get Add-ons…**
2. Paste the code *(coming soon)* and press OK.
3. Restart Anki.

**From a file (test builds, until then):**
1. Download [audio_review.ankiaddon](https://ankicardreview.github.io/audio-review/addon/audio_review.ankiaddon).
2. Double-click the file, or in Anki use **Tools ▸ Add-ons ▸ Install from file…**
3. Restart Anki.

A test build updates itself: when a newer one is out, the Audio Review box under your decks says **An update is ready** with an **Update** button. Nothing installs until you press it; then restart Anki. Anki looks once each time it opens (Settings ▸ Options can turn that off), and **Tools ▸ Audio Review ▸ Check for updates** looks straight away.

## 2. The setup window

A few seconds after Anki restarts, the **Audio Review setup** window opens by itself. It walks through six steps: **Welcome, Decks, Voice, Phone & computers, Options, Done**. **Next** moves on; you can also click a step on the left.

Later, **Tools ▸ Audio Review ▸ Settings** (or **Settings…** in the box under your decks) opens just the settings: **Decks, Voice, Phone & computers, Options**, with **Save** and **Cancel**.

![The welcome step](images/wizard-welcome.png)

### Decks
Tick the decks to hear. Subdecks come along. Each ticked deck appears in **Play order** on the right, and the phone plays them one at a time, top to bottom. Drag them, or use **↑ Up** / **↓ Down**, to change the order.

The first time, every top-level deck with cards due is ticked for you. That's a fine start.

![The decks step](images/wizard-decks.png)

### Voice
Press **Set up the voice**. Audio Review downloads its own voice, about **340 MB**, into a folder called `CarReview` in your home folder:
- uv, a small open-source installer
- a private copy of Python 3.12
- the voice engine (ONNX Runtime, kokoro-onnx and misaki)
- the Kokoro "Heart" voice

Nothing is installed system-wide, and you won't be asked for an administrator password. Every file is checked against a fixed fingerprint before it's used. It takes about 3–10 minutes; you can press **Next** and carry on while it runs. When it's done you'll see **✓ The voice is ready.**

**Speed (optional):** how many processor threads to use (3 leaves the computer free while you study), and on a computer with an NVIDIA graphics card, **Use my NVIDIA graphics card** (a 1.3 GB download, about 3× faster).

![The voice step](images/wizard-voice.png)

### Phone & computers
The top line says where this computer stands: connected to your phone, or not yet.

**Connect your phone:**
1. Open your phone's **Camera** and point it at the QR code. Tap the link that appears.
2. **Add Audio Review to your Home Screen:**
   - **iPhone (Safari):** tap Share **□↑** ▸ **Add to Home Screen** ▸ **Add**.
   - **Android (Chrome):** tap **⋮** ▸ **Add to Home screen** (or **Install app**) ▸ **Add**.
3. **Open Audio Review from the Home Screen icon.** On iPhone this matters: the Home Screen app keeps its own storage, separate from Safari.

The phone shows **Paired ✓** and a short walk-through of the buttons and a safety note. Tap **I understand**.

**Use Anki on more than one computer?** See [More than one computer](#more-than-one-computer) below: **Add another computer** on the one your phone is connected to, **Join from another computer** on the other.

![The phone step](images/wizard-phone.png)

### Options
The defaults suit most people:
- **Send cards due in the next 1 day(s) too** (the default). Their audio reaches the phone ahead of time. 1 is enough when you open Anki most days; cards are only played on the day they're due.
- **Make audio by itself when I close Anki (only while plugged in)** (on). It runs in a window you can stop. Turn it off if you'd rather only make audio when you press **Make audio for today and tomorrow**, or on a slow computer when another of your computers makes the audio.
- **Apply my phone answers without asking** (off). Answers are picked up when Anki opens and when it syncs. While it's off, Anki shows what they'll do and waits for you to click **Apply**.
- **Show Audio Review on Anki's main screen** (on): the box under your decks.

### Done
A checklist shows what's ready and what's left. If the voice is ready, press **Make audio for today and tomorrow now**, ideally with the computer plugged in. A window shows progress, and you can keep using the computer. Cards appear on the phone in batches as they're ready, so you don't have to wait for the end.

Press **Finish**.

**Making audio for whole decks** (Tools ▸ Audio Review): voices every card in your decks ahead of time, the ones you'll need soonest first, after showing how long it should take on this computer. It runs only when you start it, in a window you can pause or stop.

## 3. Your first session

**Before you go:**
1. Close (or sync) Anki on the computer. It sends your due cards to the phone. (If you just pressed "Make audio for today and tomorrow now", that's already happened.)
2. Open Audio Review on the phone, ideally on Wi-Fi. It downloads the cards and their audio. **Cards left today** and **Offline** show how many are ready.
3. Connect your headphones, or the phone to your car's Bluetooth. **Close Spotify or any other music app**, or it may take over the buttons.
4. Tap **Start**, lock the phone and put it away. It plays the first question.

**Answering with headphones, the lock screen or the steering wheel:**

| You hear | ⏭ next track | ⏮ previous track |
|---|---|---|
| A question (or silence after it) | Hear the answer | Repeat the question |
| A question, pressed twice | | Go back a card: undo its answer and hear its question again (⏭ then plays its answer) |
| A question, pressed three times | | Skip: "doesn't work as audio" |
| "All done" or waiting for a learning card | | Go back a card |
| The answer | **Good** (the next question starts) | **Again** (the next question starts) |

In a car, press at a steady pace, about once a second: many cars pass on at most one button press per second, so faster presses can be lost. Each ⏮ counts toward a double or triple for about 2 seconds after the one before. Nothing plays on its own: after a question, it waits silently as long as you like. Cards you answer **Again** come back after your learning step, just as in Anki.

**On a walk, the treadmill or anywhere you can glance at the screen:** in the app, turn on **Walking mode**. During a session the whole screen is two buttons: the left half is Again (on a question, it repeats it) and the right half shows the answer, then Good. Swipe right anywhere to go back a card. The screen stays on.

**A Bluetooth remote:** a remote, page turner, keyboard or game controller in keyboard mode (like the 8BitDo Zero 2) works while the app is on screen. The standard keys: G, Space, → or Page Down = show answer, then Good; J, 1, ← or Page Up = Again; K, Z or Backspace = back a card; H or R = hear it again; L = lock the screen. Change them under **Remote keys** in the app: tap **+ Add**, then press the button.

**Pocket lock:** a remote only works with the screen on, so hold 🔒 at the top of a session: the screen goes black and ignores touches, and the phone can go in a pocket. Hold the lock again to unlock.

> **Safety in the car:** set up and tap Start before you move. While driving, use only the steering-wheel buttons and never look at or touch the phone. If a card needs thought, let it wait.

**When you're done:**
Tap **Stop** on the phone (it sends your answers). Then open or sync Anki on the computer **first**, before reviewing on another device. After its usual sync, Audio Review shows your phone answers ("120 answers for 95 cards…") with an **Apply** button. Anki makes a backup first, and **Edit ▸ Undo** reverts everything in one step. Then Anki syncs as usual, so AnkiMobile or AnkiDroid see those cards as done.

## 4. Every day after that

Your routine doesn't change: **close or sync Anki when you're done on the computer, open it again later.** Audio Review sends fresh cards each time Anki syncs or closes, makes audio for new cards while the computer is plugged in, and offers to apply your phone answers when Anki opens.

## More than one computer
Use Anki on a laptop and a desktop? Both can send cards to the same phone. Pair the phone with one computer as above, then:
1. On that computer: **Tools ▸ Audio Review ▸ Settings ▸ Phone ▸ Add another computer**. It shows a code like `K7QMP-2XRAH`, which works once, for 30 minutes.
2. On the other computer (with Audio Review installed and its voice set up): **Tools ▸ Audio Review ▸ Settings ▸ Phone ▸ Join from another computer**, and type the code.

The phone doesn't change. Whichever computer you use sends your cards; the phone's **From** shows which one sent the list. A few things happen by themselves:
- **The newest list wins.** A computer whose Anki hasn't synced yet doesn't replace a list made from a newer collection; its Audio Review box says so. Sync Anki there and it catches up.
- **Audio is made once.** A card whose audio the phone already has is never voiced again, whichever computer made it. Leave the slow computer to send lists and let the fast one make audio for whole decks.
- **Answers are applied once.** Anki records which phone answers it applied, and that record syncs. If two computers with Anki open try to apply the same answers at the same moment, the second one waits for the sync instead.

Sync Anki when you switch computers, as you would anyway.

## Changing things later
- **Decks, options, voice, phone:** Tools ▸ Audio Review ▸ Settings
- **Another computer:** Tools ▸ Audio Review ▸ Settings ▸ Phone ▸ *Add another computer* / *Join from another computer*
- **New or lost phone:** Tools ▸ Audio Review ▸ Pair phone ▸ *Make a new code* (other computers that joined it then join again)
- **Updates:** Tools ▸ Audio Review ▸ Check for updates (test builds; from AnkiWeb, Anki updates it)
- **Another Anki profile:** Audio Review works in one profile per computer. In the other profile, the Audio Review box has **Use Audio Review in this profile**.
- **Something's not right:** see [Troubleshooting](troubleshooting.md)

## Removing Audio Review
1. In Anki, **Tools ▸ Add-ons**, select Audio Review and press **Delete**.
2. Delete the `CarReview` folder in your home folder (the voice, audio and pairing).
3. On the phone, delete the Audio Review icon. On iPhone, also go to Settings ▸ Apps ▸ Safari ▸ Advanced ▸ Website Data and remove `ankicardreview.github.io`.

Your Anki collection and review history aren't affected: phone answers become normal Anki reviews once they're applied.
