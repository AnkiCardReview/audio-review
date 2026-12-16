# Troubleshooting and FAQ

**Quick checks first:** In Anki, **Tools ▸ Audio Review ▸ Status** shows the last send. On the phone, the home screen shows **cards left today**, **Offline** and **Answers sent**, plus a message explaining anything that's waiting.

---

## Buttons and playback

### The headphone or steering-wheel buttons don't do anything
1. **Did you tap Start?** The buttons only reach Audio Review while it's playing. Tap Start first.
2. **In a car: is the phone connected to the car's Bluetooth audio** (not only for calls)? The car's display should show Audio Review as what's playing.
3. **Another app took over the buttons.** Spotify, Apple Music, podcasts and audiobook apps grab the track buttons whenever they've played recently. Close them (swipe them away), open Audio Review, and tap Start again. See the next question.
4. **In a car, try headphones** (or AirPods) while parked. If they work, the car's buttons send something other than next/previous track. Some cars only send these when the phone is in "media" mode.
5. Holding a button is not used; press and release.

### Spotify (or another music app) keeps taking over
iPhone and Android send the track buttons to whichever app played audio last. To keep them with Audio Review:
- Close the music app completely before tapping Start (swipe it away in the app switcher).
- Turn off "autoplay when connected to the car" in your car, CarPlay or the music app, if it has that setting.
- If the music app starts after you connect, tap Start in Audio Review again: it takes the buttons back.

### Setting up a Bluetooth remote
On the phone: **Remote ▸ Set up my remote**. It asks for each action in turn; press the button you want, or **Skip** the ones you don't use (many people only use Good, Again and Back a card). The last screen shows the result: **Save** keeps it, **Start over** asks again. **Back to the standard keys** (under *Keys now, and trying them*) undoes it.

A remote only reaches the app while it's on screen: turn on **Keep the screen on** (walking mode does it by itself), and hold 🔒 so the phone can go in a pocket. If a press does nothing during setup, the remote may be in the wrong mode: most have a keyboard (or "Windows" / "iOS") mode; try another.

### Hard and Easy
Set up a button for them under **Remote ▸ Set up my remote**. Pressed on a question, they play the answer first; pressed on the answer, they grade the card. They need the add-on from December 2026 or newer on the computer that sent the list; with an older one, the phone ignores them.

### AirPods
Double-tap (or press the stem twice) = ⏭. Triple-tap (or press three times) = ⏮. If your AirPods are set to something else, change it in Settings ▸ Bluetooth ▸ your AirPods.

### It plays the question and then goes quiet
That's on purpose: after a question it waits as long as you like. Say your answer, then press ⏭ to hear the answer.

### "Next card in 6 minutes"
Only cards waiting on a learning-step timer are left. Audio Review follows Anki's rules (including your "learn ahead limit"), so it waits until they're due, then plays them. You can stop for the day; they'll be finished in Anki.

### The audio stopped when I locked the phone
This is rare. When it's safe, unlock the phone, tap **Stop**, then **Start**: it carries on where you were. Make sure Audio Review was opened from the Home Screen icon rather than a browser tab.

### A card makes no sense as audio
Press ⏮ three times quickly while the question is playing (twice goes back to the card before instead). On the screen, tap **Skip (not for audio)**. The card is skipped with no grade, tagged `audio-review::skip` in Anki (cards tagged `car-review::skip` before the rename stay skipped too), and never comes back as audio. It stays due in Anki as normal.

---

## Cards and audio

### The phone says "Waiting for your first cards"
Your computer hasn't sent anything yet. On the computer:
1. Check the Audio Review box under your decks: it says what's missing (decks, the voice or the phone).
2. Open Audio Review on the phone and keep its screen on.
3. In Anki, press **Send to phone** (in the box, or **Tools ▸ Audio Review ▸ Send to phone**).

### "N more cards need audio on your computer" / no audio yet
Audio is made on your computer. The first time, it takes about 4 seconds a card on a slow laptop, well under a second with an NVIDIA graphics card; after that only new cards need audio.
- Open Audio Review on the phone, then press **Send to phone** in Anki: it makes the audio, then sends it. For many cards, press **Make audio for today and tomorrow** first and let it run (say overnight), then **Send to phone** with the phone open.
- A small window shows progress. You can keep using the computer. On battery it drains faster, so plug in for big batches.
- Leave the lid open while it works: closing the lid puts the computer to sleep, and no program can stop that. The screen turning off or locking is fine: Audio Review keeps the computer awake until the job is done.
- While **Send to phone** runs, cards reach the phone every minute or so as their audio is made, so you don't need to wait for the end.
- **A whole deck, or thousands of cards:** **Tools ▸ Audio Review ▸ Make audio for whole decks** before bed. It uses most of the computer to go faster, so it's meant for when you're done for the day. Once is enough: audio is kept, and later only new or changed cards need it. With **Also suspended cards** ticked, cards you unsuspend later already have audio.
- **Make it faster:** **Settings ▸ Voice ▸ Test speed** (a few minutes) finds how much of the computer the overnight job can use well, and saves it. Everyday jobs stay gentle either way.

### "Audio for N more cards is ready on your computer"
The audio is made but isn't on the phone yet: it only goes while the phone is open. Open Audio Review on the phone, keep its screen on, and press **Send to phone** in Anki.

### The computer says "Waiting for your phone"
**Send to phone** hands the audio over only while Audio Review is open on the phone. Open it and keep the screen on (the phone says *Receiving from your computer…*). Send to phone makes the audio first, then asks for the phone: the window says **Waiting for phone** until the phone picks the audio up, and its bar counts the cards on your phone. If the phone was already open while the audio was being made, tap **Sync** on it. If nothing picks it up (3 minutes at the start, 10 once it has begun), the computer stops waiting and keeps the rest for next time; **Stop waiting** does the same at once.

### "No cards to send" / fewer cards than I expected
- Audio Review only plays **cloze** cards. Basic cards stay in Anki.
- It skips cards with an image on the front, cards that point at a picture, AnKing "one by one" cards and very long questions. They stay due in Anki as normal.
- Check the decks: **Tools ▸ Audio Review ▸ Settings ▸ Decks**.
- The phone only plays cards due **today** (Anki's day starts at its "next day starts at" hour, usually 4 am).

### Why aren't new cards played?
On purpose. A new card is best met on the screen, where you can read it properly: the voice sometimes says a word wrong (an unusual drug name, an abbreviation), and that's easy to spot on a card you know but could teach you the wrong thing on one you don't. So learn new cards in Anki as usual; from their first review they join your audio reviews. If a word keeps coming out wrong, please [tell us](https://github.com/AnkiCardReview/audio-review/issues) which one.

### Voice setup failed
The voice downloads by itself the first time the setup window opens. If it stopped:
- Check your internet connection and press **Try again** (at the bottom of the setup window, or in Settings ▸ Voice). It continues where it stopped.
- It needs about 1 GB of free disk space (1.7 GB more for the NVIDIA option).
- Corporate or school computers sometimes block downloads from GitHub or PyPI; try another network.
- Details are in `CarReview/setup.log` in your home folder. **Tools ▸ Audio Review ▸ Report a problem** sends it along with your description.

---

## Applying phone answers

### Nothing happened when I opened Anki
- Anki waits for its opening sync first (up to a minute).
- If the phone still shows answers "waiting" to upload, open Audio Review on the phone with signal so it uploads them, then use **Tools ▸ Audio Review ▸ Apply phone answers…** in Anki.
- If there are no answers, you'll see "No phone answers waiting" when you use the menu.

### Some answers were "not applied"
That's the safety checks working. A card's phone answers are skipped if you already reviewed it elsewhere after the audio list was made (for example in AnkiMobile before opening Anki on the computer), or if it was deleted, suspended or moved out of your audio decks. Nothing is lost: the card simply keeps the review you did elsewhere.

### "Some answers are from an earlier day"
The answers are from a session before Anki's day changed (usually 4 am). Applying them now counts their next interval from today, so they land about a day later than they would have. Tick the box to apply them anyway, or leave it unticked to skip them.

### I applied by mistake
**Edit ▸ Undo** right away reverts the whole batch in one step. Anki also made a backup just before applying (**File ▸ Switch Profile ▸ Open Backup…**).

### "Problems (please report these)"
Audio Review checks every card after applying it. If Anki's result differs from what Anki promised, it tells you instead of hiding it. Please send it with **Tools ▸ Audio Review ▸ Report a problem**, pasting the message into the box (it contains card IDs, not card text).

---

## Phone and pairing

### I lost my phone, or got a new one
On the computer: **Tools ▸ Audio Review ▸ Connect phone ▸ Make a new code**. The old phone stops working immediately, and its mailbox is deleted. Scan the new code with the new phone. Grades the old phone hadn't uploaded yet are lost.

### The Home Screen icon says "Not set up yet" (iPhone)
On iPhone, the Home Screen app keeps its own storage, separate from Safari. If you added the icon before scanning the code, delete the icon, scan the QR code again, and add to Home Screen from the page that opens.

### Android
Audio Review works in Chrome on Android: scan the code, then ⋮ ▸ **Add to Home screen**. Android hasn't been tested as widely as iPhone; please report anything odd.

### Will my phone delete Audio Review's cards?
Audio Review asks the browser to keep its data. iPhones can still clear website data that isn't used for a few weeks. If that happens, scan the QR code again; your cards download again and nothing in Anki is affected.

### Can I use two phones?
One phone per computer for now. Pairing a second phone with the same code works, but both would play the same cards.

### Can I use two computers?
Yes, with one phone: Tools ▸ Audio Review ▸ Settings ▸ Phone ▸ *Add another computer* on the first one, *Join from another computer* on the second. The newest list wins, and answers are applied once. See [More than one computer](setup.md#more-than-one-computer).

### Audio Review says it works in another Anki profile
Audio Review works in one Anki profile per computer, so one profile's cards never replace another's on the phone and phone answers never reach the wrong collection. In other profiles it does nothing. To move it, open the profile you want and press **Use Audio Review in this profile** in the Audio Review box, then choose that profile's decks. Answers not yet applied in the old profile stay in the mailbox for 3 days: apply them there first if you want them.

Two people sharing one computer, each with their own phone, isn't supported yet: one of you can use it.

---

## Privacy and cost

### Does anyone see my cards?
No. Everything is encrypted on your computer or phone before it's sent, and the mailbox only stores scrambled bytes for 3 days. See [Privacy](../PRIVACY.md).

### Does it cost anything?
No. Audio Review is free and open source. The only cost is your computer's electricity while it makes audio.

### Something else?
Use **Report a problem**: **Tools ▸ Audio Review ▸ Report a problem** in Anki, or **More ▸ Report a problem** on the phone. Describe it in your own words; it adds the versions, settings and logs that help find the cause, never card text (see [what's in a report](../PRIVACY.md#problem-reports)). Or [open an issue on GitHub](https://github.com/AnkiCardReview/audio-review/issues). Please never paste your QR code or pairing link.
