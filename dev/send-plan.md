# Plan: handing audio over on one open connection (not built)

Written December 2026, from the maintainer's brief: the computer makes all the audio it needs, waits
for the phone, and when the phone is open and Sync is pressed, sends everything over in chunks, then
it's done, using as little of the server as possible.

## Why change

Since phone app v33, audio goes to the phone only while it's open (live sending), so no more than
12 MB waits on the relay. The relay can't tell anyone that something arrived, so both sides keep
asking: the phone every 5 s for 3 minutes after it opens and every 2.5 s while receiving, the computer
every 2 s while 12 MB waits. Nearly every answer is "nothing yet". That's an estimated 150–400
requests per person a day: Cloudflare's free 100,000 a day would cover about 400 daily users
(estimated from the code, not measured).

## The idea

The relay gets a small **room** for each mailbox (a Cloudflare Durable Object). The computer and the
phone each open one connection to it. The room passes messages and audio from one to the other, as
they happen, and stores nothing. Nobody asks "anything new?" any more.

## A send, step by step

1. **The computer makes the audio** (Send to phone, Make audio for today and tomorrow, whole decks,
   or on closing Anki). Nothing touches the relay while it does.
2. **The card list still goes to the mailbox as today** (small; after Anki's sync, open and close).
   The phone can always play what it already has, offline.
3. **The computer waits in the room** (see decision 1), its connection idle. An idle connection costs
   nothing: Cloudflare puts the room to sleep ("hibernation") and doesn't bill for it.
4. **You press Sync on the phone.** The phone fetches the list, joins the room and says which clips it
   already has.
5. **The computer sends what's missing, in chunks of about 4 MB**, encrypted with the pairing's key as
   today (the room sees only scrambled bytes). The phone saves each chunk and says "got it"; then the
   next one comes. If the connection drops, the next Sync carries on from what the phone has.
6. **Done:** the phone says so, both leave, and the room goes back to sleep.
7. **No computer in the room:** the phone says "Open Anki on your computer and press Send to phone".

**Two computers:** both can wait in the room. The room gives them turns: the first sends what it has
that the phone lacks; the second then gets the phone's updated list and sends only the rest.

**Stays on the mailbox (the database):** card lists, phone answers, problem reports, join codes. No
audio is stored on the relay any more, so the 500 MB database wall goes away (the guard stays as a
safety net).

**If a network blocks the connection** (some hospital and school Wi-Fi does): fall back to today's
mailbox path, with slow checks (every 10 s), and say so on the phone.

## What it uses (Cloudflare figures checked 2026-12-13; per person, estimated)

| | Today | With the room |
|---|---|---|
| Requests a day | ~150–400 | ~15–25 (lists, answers, 1–3 connections each side; messages count 1/20) |
| Audio stored on the relay | up to 12 MB during a send | none |
| Room awake time | — | only while audio flows: ~1–2 GB-s for a daily send, ~20 for a 200 MB first day |
| Free plan covers | ~400 daily users | ~4,000–6,000 (requests); awake time allows ~650 first days or thousands of daily sends a day |

Free plan: 100,000 requests a day, Durable Objects 100,000 requests and 13,000 GB-s a day (SQLite
kind only), received messages up to 32 MiB, sent messages and protocol pings free, idle hibernated
connections not billed. Paid ($5/month): 1 million room requests and 400,000 GB-s a month included.

## Chunk size

Each chunk is one message: about 4 MB (one of today's bundles, a few dozen clips). Fewer, bigger
chunks cost fewer messages, but a dropped connection loses more and the phone holds more at once.
200 MB is 50 chunks plus 50 "got it"s: 100 messages, billed as 5 requests. Measure the phone's save
time in the beta and adjust.

## Open decisions (the maintainer's)

1. **When the computer waits.** (a) Only after Send to phone is pressed, for up to 15 minutes; or
   (b) whenever Anki is open and there's audio the phone lacks, so pressing Sync on the phone is all
   it takes. (b) is free while idle, but a small helper runs while Anki is open, shown in the box
   ("Ready for your phone: press Sync on it") with Stop.
2. ~~Making and sending at once~~ **Decided (2026-12-15): make everything first, then send.** Send
   to phone makes all the missing audio, then asks for the phone and hands it over in batches.
   (On 2026-12-13 it was "send as it's made"; in use, the bar stood still partway waiting for a
   phone that hadn't been asked for yet, and looked stuck.) Already built this way on the mailbox.

## Build order

1. **Relay:** the room (Durable Object, SQLite kind, hibernation API), a connect address per mailbox
   checked with the mailbox's existing keys, turns for two computers, no storage. A migration in
   `wrangler.toml`. The maintainer deploys.
2. **Computer (helper):** a connection library (`websockets`, hash-pinned in the voice requirements),
   waiting, sending chunks, the fallback.
3. **Phone:** Sync joins the room, receives and saves chunks, keeps the screen on while receiving;
   the 5 s and 2.5 s checks removed.
4. **Tests:** `live_send_check.py` and `two_computers_check.py` with a pretend phone on the room
   (`wrangler dev` runs Durable Objects locally); phone screens for the new messages.
5. **Notes and guide**, and a phone app version bump.
6. **Measure in the beta:** requests and room time a day, from Cloudflare's dashboard (totals only).

About one to two days of work.
