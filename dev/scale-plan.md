# Scale plan: from a small beta to a million daily users

Written December 2026, when one person and a handful of testers use it. Every number below is an
estimate from what was measured then (the helper log, the relay's mailbox counts, the audio cache)
and Cloudflare's published prices (fetched 2026-12-06). The beta's job is to replace the
assumptions with real numbers: see "Measure in the beta".

The short version: because each person's own computer makes their audio, which is the expensive
part, the servers cost about **$0.001 per daily user per month**. A million people using it every
day would cost roughly **$800 a month**. Charging isn't needed to pay for servers; donations would
cover it many times over.

## What one daily user costs the relay

| | Today (measured) | After the code changes below (planned) |
|---|---|---|
| Requests to the relay | 15–30 a day, 40–60 on a busy day | ~15 |
| Database rows written | about the same as requests | ~15 |
| New audio uploaded | ~10–20 MB a day for a heavy user (MP3, 48 kbps) | ~5 MB average (Opus, 24 kbps, if the format test agrees) |
| Audio bundles | ~2 MB each (the database's row limit) | ~8 MB (R2 has no such limit) |
| How long audio waits on the relay | until the phone next syncs: hours | same, ~12 hours on average |
| A first day | up to 80 MB waiting at once | the same 80 MB cap, half the data |
| List and "have" files kept per user | ~80 KB | ~80 KB |

Assumed: 2% of daily users are on their first day; each opens the app 3 times a day; the morning
rush is 5 times the average rate.

## Cost by size

Monthly, on Cloudflare's $5 Workers plan once past the free plan:

| People using it daily | Monthly | What it's made of |
|---|---|---|
| up to ~6,000 | **$0** | Free plan: 100,000 requests and 100,000 database writes a day |
| 5,000 | ~$5 | the plan itself |
| 50,000 | ~$15 | plan, requests $4, R2 uploads $4, R2 storage $2 |
| 200,000 | ~$120 | database writes $40, R2 uploads $28, requests $24, storage $18 |
| 1,000,000 | ~$820 | database writes $400, R2 uploads $156, requests $132, storage $105, processing $17 |

With today's code (2 MB bundles, MP3, ~30 requests a day): ~$55 at 50,000 and ~$2,100 at a
million. The code changes are worth about 60% of the bill.

The biggest line at scale is **database writes** ($1 per million past 50 million a month). Each
upload or delete writes the file row and updates the mailbox's running total. Counting the total
differently (once a day, from the files) would roughly halve it.

## The walls, in the order they come

| When | Wall | Fix | Cost |
|---|---|---|---|
| **Now** (6+ first days at once) | The relay's free database is 500 MB, and first days park up to 80 MB each | A guard that holds back audio (never lists or answers) when it's nearly full; audio moves to R2 | $0 (R2 needs a card on file) |
| ~6,000 daily | Free plan: 100,000 requests or writes a day | Workers Paid | $5/month |
| ~100,000 daily | Phone app hosting: GitHub Pages has a soft limit of 100 GB a month, and every app open checks the page (~7.5 KB) | Move the app to Cloudflare Pages (free, no bandwidth limit), at the same time as the move to audioreviewapp.com | $0 |
| ~100,000–150,000 daily | One database holds at most 10 GB (~125,000 users' lists), and handles roughly 1,000 short queries a second; the morning rush is ~260 requests a second at 200,000 users | Split mailboxes across several databases by mailbox ID (the first characters of the hash pick the database) | $0 (100,000 databases included) |
| Any size | The voice comes from someone else's GitHub release (kokoro-onnx) | Keep a copy in R2, where downloads are free, with the same checksum | ~$0.01/month |
| ~10,000+ | Reports: 100 a day across everyone | Raise the caps with the database split; a public forum for questions | $0 |
| Any size | Abuse: a stranger filling mailboxes or making endless ones | Per-address limits on new mailboxes, and the per-mailbox quotas already there; Cloudflare blocks floods | $0 |

Making audio stays on each person's computer, so it never becomes a server cost at any size.

## Code changes, by stage

**Before the beta grows** (the first wall is real now):
1. ~~Relay guard on database size~~: built December 2026 (audio waits above 350 MB stored; lists,
   answers and reports always go through). Enough for the first beta (3 first days at once is
   240 MB at most).
2. Audio bundles to R2, with a guard that keeps usage inside the free tier until the maintainer
   decides otherwise. Turn on Cloudflare's usage alerts.
3. Bundles of ~8 MB; the phone deletes bundles in one request; the list and its note in one upload.
4. ~~The audio format~~: decided (2026-12-13), MP3 at 48 kbps stays (roadmap, Smaller audio). A smaller format could still come later without making voice again.
5. Per-stranger limits on new mailboxes.

**Before launch:**
6. The domain, with the app on Cloudflare Pages (one move for phones; see launch-plan.md).
7. The voice model mirrored in R2.
8. Fewer database writes: the mailbox total counted once a day instead of on every write.
9. A deploy-on-push for the relay, and a weekly look at Cloudflare's numbers.

**When it's growing (tens of thousands a day):**
10. Mailboxes split across databases.
11. The shared audio library (roadmap), which also cuts new users' first-day upload.
12. Direct Wi-Fi transfer (roadmap), which takes first days and home syncs off the relay.

## Paying for it, fairly

**What it costs per person:** about a cent a year at a million daily users. Servers aren't the
reason to charge, at any size in this plan. The real costs at scale are the maintainer's time
(support, fixes, Anki updates) and, if it's offered, the shared library's audio-making.

**Donations first.** A small "Support Audio Review" link (GitHub Sponsors takes no fee on
sponsorships from personal accounts; Ko-fi and similar also work), shown quietly in the app's More panel and on the
website. Even 0.1% of a million users giving $2 a month is $2,000, well over the server bill.

**If it ever has to charge,** in order of fairness:
1. **Free for everything that runs on the user's own devices,** which is everything that matters
   for studying, forever. No limit on reviews, decks or days.
2. **Pay only for what costs real money per person,** at about cost: for example, someone moving
   several GB a day through the relay could be asked to chip in, or self-host.
3. **Optional extras,** never the core: priority help, early test builds.
4. **Self-hosting stays possible** (AGPL): a school, a club or a power user can run their own relay.

**Future idea (the maintainer, December 2026): paid access by licence key.** No server-side features (no shared library, no cloud voicing): the app itself would be paid. Sketch: buy through a merchant of record (Paddle or Lemon Squeezy: they handle sales tax and VAT), get a key, enter it once in Anki's Settings. A key check in the add-on or phone app alone can be patched out (that code is readable), so the relay, which already exists, would check the key when a phone pairs, with a limit on computers and phones per key. Versions already released under AGPL stay free to use and fork. Before charging: a business entity, terms, a refund policy and PRIVACY.md updated (emails and purchase records would be kept). Not decided: price, a free trial, what stays free.

**Never:** ads, selling or analysing data (the privacy promise), limits on reviews a day, paywalls
on making audio, or a free tier made worse to push people to pay.

Before taking any money: decide how it's received (personal account or a small organisation),
what it's spent on, and say so publicly. A tax adviser can say what reporting it needs once it's
more than pocket money.

## Measure in the beta

The plan stands on a few numbers; the beta should replace the guesses:
- requests and database writes per user per day (Cloudflare dashboard: Workers & Pages ▸
  car-review-relay ▸ Metrics; D1 ▸ Metrics);
- new audio per user per day, light and heavy (the helper log);
- how long audio waits on the relay (D1: the age of `audio/` rows);
- how many people are on their first day at once, and how big first days really are;
- app opens a day (requests for the page on Cloudflare Pages, once it's there).

Revisit this plan with those numbers before launch.
