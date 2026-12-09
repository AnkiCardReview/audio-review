**Use Tools ▸ Audio Review ▸ Settings instead of editing this.** The Config button opens the same settings window; this page only describes what it stores.

**decks**: the decks to hear as audio, played one after another in this order. Subdecks are included.

**days_ahead**: how many days past today the audio list covers (default 1). Each list also carries the next day's exact cards, so 1 is enough when you open Anki most days; more covers days without Anki, with bigger downloads. Cards are only played on the day they're due.

**auto_apply**: phone answers are picked up when Anki opens and after each sync. `false` (default) shows what they will do and waits for you to click Apply. `true` applies them straight away (with a backup first) and shows a summary afterwards.

**auto_voice**: `true` (default) makes missing audio automatically when Anki closes while the computer is plugged in. `false` only makes audio when you use Tools ▸ Audio Review ▸ Make audio for today and tomorrow. Audio is never made on battery.

**voice_copies**: with an NVIDIA graphics card, how many copies of the voice make audio at once. `0` (default) chooses by the card's free memory, up to 4 (each copy needs about 0.6 GB); on an 8 GB card that makes audio about 3 times faster than one copy. `1` uses one copy, as before. Ignored on the processor.

**main_bar**: `true` (default) shows the Audio Review bar under the deck list on Anki's main screen: when cards were last sent, what the phone has downloaded, and buttons for Send to phone, Make audio for today and tomorrow, Check phone and Settings. `false` hides it (everything is still in Tools ▸ Audio Review).


**python**: leave empty. Only set it if Audio Review's voice helper runs from a Python other than the `CarReview/venv` folder that voice setup makes.

**setup_done**: set once the setup window has opened by itself, so it only does that once.

**profile**: the one Anki profile Audio Review works in on this computer. Other profiles don't send, check the phone or apply answers, so one person's cards and answers never reach another profile's collection. Set by itself the first time; to move it, open Anki in the other profile and press “Use Audio Review in this profile” in the Audio Review box.

**check_updates**: `true` (default) looks for a newer test build of Audio Review once each time Anki opens. It fetches one small file from the Audio Review website; nothing about you or your cards is sent. A new version shows in the Audio Review box with an Update button. Tools ▸ Audio Review ▸ Check for updates does it by hand.
