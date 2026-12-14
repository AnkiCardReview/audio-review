'use strict';
// Audio Review phone app: downloads the encrypted card list and audio from the relay, plays cards
// with headphone, remote, on-screen or steering-wheel (next/previous track) buttons, and keeps your grades on the phone,
// uploading them (encrypted) for the Anki add-on. Grades are not applied to Anki by this app.
//
// Like Anki, it syncs when you tap Sync, plus three times by itself: when it opens on a new
// Anki day (or with answers still to send), after Stop, and when a session reaches the end. A sync
// downloads the list only if it changed, fetches new audio in a few bundles and deletes them
// from the mailbox, and tells the laptop which clips this phone holds, so nothing is sent twice.
(() => {
  // A local test relay can be set on a localhost page only (tools: wrangler dev).
  const RELAY = (location.hostname === 'localhost' && localStorage.getItem('relayUrl'))
    || 'https://car-review-relay.ankicardreview.workers.dev/v1';
  const APP_VERSION = 35; // also in index.html (app.js?v=); sent with grades so problems can be traced
  // Audio kept on the phone (Storage ▸ Keep up to; 0 = no limit): the oldest-used clips go first.
  const audioCap = () => { const mb = Number(localStorage.getItem('audioLimit') || 2000); return mb > 0 ? mb * 1e6 : Infinity; };
  const BIG_DOWNLOAD = 50e6;   // ask first before downloading more audio than this at once
  const $ = (id) => document.getElementById(id);
  const enc = new TextEncoder();
  const dec = new TextDecoder();
  let clockOffset = 0; // only changed by the test hooks
  const now = () => Date.now() + clockOffset;

  // ---------- Storage (IndexedDB: settings/state in "kv", decrypted clips in "audio") ----------
  const DB = (() => {
    let opening;
    const open = () => opening || (opening = new Promise((resolve, reject) => {
      const req = indexedDB.open('car-review', 1);
      req.onupgradeneeded = () => { req.result.createObjectStore('kv'); req.result.createObjectStore('audio'); };
      req.onsuccess = () => resolve(req.result);
      req.onerror = () => reject(req.error);
    }));
    // iOS can close the database connection while the app is in the background ("connection
    // lost"); then open it again and retry once instead of failing for the rest of the drive.
    async function run(store, mode, fn, retry = true) {
      try {
        const db = await open();
        return await new Promise((resolve, reject) => {
          const tx = db.transaction(store, mode);
          const req = fn(tx.objectStore(store));
          tx.oncomplete = () => resolve(req ? req.result : undefined);
          tx.onerror = () => reject(tx.error);
          tx.onabort = () => reject(tx.error || new Error('transaction aborted'));
        });
      } catch (err) {
        opening = null;
        if (retry) return run(store, mode, fn, false);
        throw err;
      }
    }
    return {
      get: (store, key) => run(store, 'readonly', (s) => s.get(key)),
      set: (store, key, value) => run(store, 'readwrite', (s) => { s.put(value, key); }),
      del: (store, key) => run(store, 'readwrite', (s) => { s.delete(key); }),
      keys: (store) => run(store, 'readonly', (s) => s.getAllKeys()),
      clear: (store) => run(store, 'readwrite', (s) => { s.clear(); }),
    };
  })();

  // ---------- Encryption (same scheme as the add-on's pairing.py) ----------
  const fromB64url = (s) => {
    s = s.replace(/-/g, '+').replace(/_/g, '/');
    while (s.length % 4) s += '=';
    return Uint8Array.from(atob(s), (c) => c.charCodeAt(0));
  };
  const toB64url = (bytes) => btoa(String.fromCharCode(...bytes)).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');
  const toHex = (bytes) => [...bytes].map((b) => b.toString(16).padStart(2, '0')).join('');

  async function derive(secret, label) {
    const base = await crypto.subtle.importKey('raw', secret, 'HKDF', false, ['deriveBits']);
    const bits = await crypto.subtle.deriveBits(
      { name: 'HKDF', hash: 'SHA-256', salt: enc.encode('car-review-v1'), info: enc.encode(label) }, base, 256);
    return new Uint8Array(bits);
  }
  async function makeKeys(code) {
    const secret = fromB64url(code);
    const aes = await crypto.subtle.importKey('raw', await derive(secret, 'encrypt'), 'AES-GCM', false, ['encrypt', 'decrypt']);
    return { box: toHex(await derive(secret, 'box')), write: toB64url(await derive(secret, 'write')), aes };
  }
  async function decrypt(name, buffer) {
    const b = new Uint8Array(buffer);
    return crypto.subtle.decrypt({ name: 'AES-GCM', iv: b.slice(0, 12), additionalData: enc.encode(name) }, keys.aes, b.slice(12));
  }
  async function encrypt(name, bytes) {
    const iv = crypto.getRandomValues(new Uint8Array(12));
    const sealed = new Uint8Array(await crypto.subtle.encrypt({ name: 'AES-GCM', iv, additionalData: enc.encode(name) }, keys.aes, bytes));
    const out = new Uint8Array(12 + sealed.length);
    out.set(iv);
    out.set(sealed, 12);
    return out;
  }

  // ---------- Relay ----------
  let keys = null;
  // A weak signal can leave a request hanging for minutes; give up and retry later instead.
  const timeout = () => AbortSignal.timeout ? AbortSignal.timeout(20000) : undefined;
  async function relayGet(name) {
    const r = await fetch(`${RELAY}/${keys.box}/${name}`, { cache: 'no-store', signal: timeout() });
    if (r.status === 404) return null;
    if (!r.ok) throw new Error(`relay said ${r.status}`);
    return decrypt(name, await r.arrayBuffer());
  }
  // The list, unless it's unchanged since `since` (then the relay answers 204 with no body).
  async function relayGetIfChanged(name, since) {
    const q = since ? `?since=${encodeURIComponent(since)}` : '';
    const r = await fetch(`${RELAY}/${keys.box}/${name}${q}`, { cache: 'no-store', signal: timeout() });
    if (r.status === 404) return { missing: true };
    if (r.status === 204) return { unchanged: true };
    if (!r.ok) throw new Error(`relay said ${r.status}`);
    return { data: await decrypt(name, await r.arrayBuffer()), stamp: r.headers.get('X-Updated') };
  }
  // Uploads and deletes go as plain POSTs with the write key as the body's first line, which a
  // browser sends without a separate permission request ("preflight") first: half the requests.
  // A relay too old for them answers 401 or 405, and then the PUT and DELETE forms are used.
  let oldRelay = false;
  const relayPost = (path, bytes) => fetch(`${RELAY}/${keys.box}${path}`, {
    method: 'POST', body: new Blob([enc.encode(`${keys.write}\n`), bytes]), signal: timeout(),
  });
  async function relayPut(name, bytes) {
    const sealed = await encrypt(name, bytes);
    if (!oldRelay) {
      const r = await relayPost(`/${name}`, sealed);
      if (r.ok) return;
      if (r.status !== 401 && r.status !== 405) throw new Error(`relay said ${r.status}`);
      oldRelay = true;
    }
    const r = await fetch(`${RELAY}/${keys.box}/${name}`, {
      method: 'PUT', headers: { 'X-Write-Key': keys.write }, body: sealed, signal: timeout(),
    });
    if (!r.ok) throw new Error(`relay said ${r.status}`);
  }
  async function relayDeleteMany(names) {
    // At most 90 names a request: the relay's database takes 100 values per query.
    for (let i = 0; i < names.length && !oldRelay; i += 90) {
      const r = await relayPost('?delete', enc.encode(names.slice(i, i + 90).join('\n')));
      if (r.ok) continue;
      if (r.status !== 401 && r.status !== 405) throw new Error(`relay said ${r.status}`);
      oldRelay = true;
    }
    if (oldRelay) for (const name of names) await relayDelete(name);
  }
  async function relayDelete(name) {
    const r = await fetch(`${RELAY}/${keys.box}/${name}`, { method: 'DELETE', headers: { 'X-Write-Key': keys.write }, signal: timeout() });
    if (!r.ok && r.status !== 404) throw new Error(`relay said ${r.status}`);
  }
  const pipe = (bytes, stream) => new Response(new Blob([bytes]).stream().pipeThrough(stream)).arrayBuffer();
  async function unzip(buffer) {
    const b = new Uint8Array(buffer);
    return b[0] === 0x1f && b[1] === 0x8b ? pipe(b, new DecompressionStream('gzip')) : buffer;
  }
  async function zip(bytes) {
    return window.CompressionStream ? new Uint8Array(await pipe(bytes, new CompressionStream('gzip'))) : bytes;
  }

  // ---------- App state ----------
  let rawList = null;        // the card list as downloaded from the add-on
  let list = null;           // the list in use: rawList, or its next day's part once that day has begun
  let state = null;          // today's progress on this phone
  let audioReady = new Set();// clip names stored on the phone
  let clipMeta = {};         // clip name -> [bytes, the last Anki day a list used it, quiet before, quiet after]
  let synced = { at: 0, day: -1, stamp: null, cleared: false }; // the last successful sync
  // The log survives closing the app, so after a drive it shows what happened (Settings ▸ Log).
  const logLines = (() => { try { return JSON.parse(localStorage.getItem('log') || '[]'); } catch { return []; } })();
  function log(text) {
    logLines.push(`${new Date().toLocaleString([], { weekday: 'short', hour: 'numeric', minute: '2-digit', second: '2-digit' })}  ${text}`);
    logLines.splice(0, Math.max(0, logLines.length - 300));
    try { localStorage.setItem('log', JSON.stringify(logLines)); } catch { /* full: the log is only a help */ }
    $('log').textContent = logLines.slice(-120).join('\n');
  }

  function ankiDay() {
    // Anki's day changes at its rollover hour; the list says when the day after `anki_today` starts.
    if (!list) return 0;
    const secs = now() / 1000;
    return secs < list.next_day_at ? list.anki_today : list.anki_today + 1 + Math.floor((secs - list.next_day_at) / 86400);
  }
  function freshState(day) {
    return { day, done: {}, learning: {}, grades: [], sessions: [], uploaded: 0, phone: state?.phone || crypto.randomUUID().slice(0, 8) };
  }
  async function loadState() {
    // Two copies: IndexedDB and localStorage. Use the one that's further along.
    let saved = null;
    try { saved = await DB.get('kv', 'state'); } catch (err) { log(`state: ${err.message}`); }
    let backup = null;
    try { backup = JSON.parse(localStorage.getItem('state') || 'null'); } catch { backup = null; }
    const progress = (x) => (x ? x.day * 1e6 + x.grades.length : -1);
    state = (progress(backup) > progress(saved) ? backup : saved) || freshState(ankiDay());
    newDayState();
  }
  function newDayState() {
    if (!state || state.day === ankiDay()) return;
    // A new Anki day: keep grades that still need uploading, start fresh otherwise.
    const pending = state.grades.slice(state.uploaded);
    saveDay(state); // its totals stay in "Past days"
    state = { ...freshState(ankiDay()), carried: [...(state.carried || []), ...pending] };
    saveState();
  }

  // A list also carries the next Anki day's cards (list.next), worked out by Anki's own scheduler
  // when the list was sent. Once Anki's day changes, that is today's list, so the computer can be
  // off in the morning. A card the list already has carries only what changes ("same").
  function rollList(raw) {
    const n = raw && raw.next;
    if (!n || now() / 1000 < raw.next_day_at) return raw;
    const byId = new Map(raw.cards.map((c) => [c.cid, c]));
    const cards = n.cards.map((c) => (c.same ? byId.has(c.cid) && { ...byId.get(c.cid), ...c } : c)).filter(Boolean);
    // made_at stays the list's: audio answers are checked against reviews done elsewhere since then.
    return { ...raw, anki_today: n.anki_today, next_day_at: n.next_day_at, review_limits: n.review_limits,
      learn_ahead_secs: n.learn_ahead_secs, cards, held_back: [], next: null, rolled: true };
  }
  // Called when the app opens, comes back on screen, or starts a session: past the rollover, use
  // the next day's list and start the new day's progress.
  function refreshList() {
    if (!rawList) return;
    const fresh = rollList(rawList);
    if (list && fresh.anki_today === list.anki_today && fresh.rolled === list.rolled) return;
    list = fresh;
    fallback = { key: null, ids: new Set() };
    newDayState();
  }
  function saveState() {
    try { localStorage.setItem('state', JSON.stringify(state)); } catch { /* IndexedDB still has it */ }
    return DB.set('kv', 'state', state).catch((err) => log(`state not saved to storage: ${err.message}`));
  }

  function cardReady(c) { return audioReady.has(c.q_audio) && audioReady.has(c.a_audio); }
  // Every card carries the first Anki day it can be played (learning cards due today, interday
  // learning on their day, buried cards from tomorrow, reviews on their due day).
  // Only a list for the current Anki day is played: its "today" part is Anki's own study queue for
  // the day (buried siblings, limits and order all Anki's), whether sent that day or carried as
  // the next day's list. Cards for later days are sent ahead only so their audio downloads early.
  const listIsToday = () => !!list && list.anki_today === ankiDay();
  // Fallback when today's list never arrived (the laptop was asleep or unplugged): from the
  // previous day's list, play only reviews due today. Anki shows every due review up to the
  // review limit, so these are cards Anki shows today too. Left out, to be safe: new and learning
  // cards (which ones Anki picks can change overnight), notes with two cards due (Anki buries
  // one), and anything past the deck's review limit. Older lists without limits play nothing.
  const listIsYesterday = () => !!list && list.anki_today === ankiDay() - 1 && Array.isArray(list.review_limits);
  let fallback = { key: null, ids: new Set() };
  function fallbackIds() {
    const day = ankiDay();
    const key = `${list.made_at}:${day}`;
    if (fallback.key === key) return fallback.ids;
    const dueNow = list.cards.filter((c) => c.due_day <= day);
    const perNote = {};
    for (const c of dueNow) perNote[c.nid] = (perNote[c.nid] || 0) + 1;
    for (const [nid, dueDay] of list.held_back || []) if (dueDay <= day) perNote[nid] = (perNote[nid] || 0) + 1;
    const perBlock = {};
    const ids = new Set();
    for (const c of dueNow) {
      if (c.kind !== 'review' || perNote[c.nid] > 1) continue;
      perBlock[c.block] = (perBlock[c.block] || 0) + 1;
      if (perBlock[c.block] <= (list.review_limits[c.block] ?? 0)) ids.add(c.cid);
    }
    fallback = { key, ids };
    return ids;
  }
  function isDueToday(c) {
    if (listIsToday()) return c.due_day <= list.anki_today;
    return listIsYesterday() && fallbackIds().has(c.cid);
  }
  function todaysCards() { return list ? list.cards.filter((c) => isDueToday(c) && !state.done[c.cid]) : []; }

  // ---------- Choosing the next card, the way Anki does ----------
  function learningDue(c) {
    const own = state.learning[c.cid];
    if (own) return own.due;
    if (c.kind === 'learn') return (c.due_at || 0) * 1000;
    return null;
  }
  function nextCard() {
    const ahead = (list.learn_ahead_secs || 0) * 1000;
    const t = now();
    const cards = todaysCards().filter(cardReady);
    // Decks play one after another. As in Anki, a learning card from the list waits for its
    // deck's turn; cards you missed in a session come back when due, whichever deck is playing.
    const firstOther = cards.find((c) => learningDue(c) === null);
    const currentBlock = firstOther ? firstOther.block : Infinity;
    // As in Anki: learning cards due now come first, then the rest of the queue, and only when
    // nothing else is left, learning cards due within the learn-ahead limit.
    let soonest = null;
    let learning = null;
    let other = null;
    for (const c of cards) {
      const due = learningDue(c);
      if (due !== null) {
        if (!state.learning[c.cid] && c.block > currentBlock) continue; // its deck hasn't started yet
        if (due <= t + ahead && (!learning || due < learningDue(learning))) learning = c;
        if (soonest === null || due < soonest) soonest = due;
      } else if (!other) {
        other = c; // list order = Anki's order, one deck block after another
      }
    }
    if (learning && learningDue(learning) <= t) return { card: learning };
    if (other) return { card: other };
    if (learning) return { card: learning };
    if (soonest !== null) return { waitUntil: soonest };
    return {};
  }

  // What each answer changed, so a double-Back can undo it.
  const history = [];
  function remember(card) {
    const own = state.learning[card.cid];
    history.push({ card, learning: own ? { ...own } : undefined, done: !!state.done[card.cid], grades: state.grades.length });
    if (history.length > 50) history.shift();
  }
  // Returns what it took back, so redoUndone can put it back.
  function undoLast() {
    const h = history.pop();
    if (!h) return null;
    const cid = h.card.cid;
    const undone = {
      h, learning: state.learning[cid] ? { ...state.learning[cid] } : undefined, done: !!state.done[cid],
      grades: state.grades.slice(h.grades), uploaded: state.uploaded, resend: !!state.resend,
    };
    if (h.learning) state.learning[h.card.cid] = h.learning; else delete state.learning[h.card.cid];
    if (h.done) state.done[h.card.cid] = true; else delete state.done[h.card.cid];
    state.grades.length = h.grades;
    if (state.uploaded > h.grades) { state.uploaded = h.grades; state.resend = true; } // replace the uploaded file
    saveState();
    log(`undid the answer for ${h.card.cid}`);
    return undone;
  }
  function redoUndone(undone) {
    const cid = undone.h.card.cid;
    if (undone.learning) state.learning[cid] = undone.learning; else delete state.learning[cid];
    if (undone.done) state.done[cid] = true; else delete state.done[cid];
    state.grades.push(...undone.grades);
    state.uploaded = undone.uploaded;
    state.resend = undone.resend;
    history.push(undone.h);
    saveState();
    log(`put back the answer for ${cid}`);
  }

  function answer(card, rating) {
    remember(card);
    const t = now();
    const own = state.learning[card.cid];
    // For the stats: what the card was at its first answer today (the list changes afterwards,
    // so it can't be looked up later). Kept on the phone only.
    state.first = state.first || {};
    if (!state.first[card.cid]) state.first[card.cid] = { review: card.kind === 'review' && !own, deck: card.deck.split('::')[0] };
    let delay = null; // seconds until it comes back, or null when done for today
    if (own) {
      if (rating === 1) { own.idx = 0; delay = own.steps[0] ?? null; }
      else if (rating === 2) delay = own.steps[own.idx] ?? null; // Hard: the same step again
      else if (rating === 4) delay = null; // Easy: done for today
      else if (own.idx + 1 < own.steps.length) { own.idx += 1; delay = own.steps[own.idx]; }
      if (delay !== null) own.due = t + delay * 1000;
    } else {
      // First answer today: Anki itself worked out what each button does when the list was made.
      delay = { 1: card.again_secs, 2: card.hard_secs, 3: card.good_secs, 4: card.easy_secs }[rating];
      if (delay !== null && delay !== undefined) {
        let steps;
        let idx;
        if (card.kind === 'review') { steps = card.relearn_steps; idx = 0; }
        else if (card.kind === 'new') { steps = card.learn_steps; idx = rating <= 2 ? 0 : 1; }
        else {
          steps = card.is_relearning ? card.relearn_steps : card.learn_steps;
          const current = Math.max(0, steps.length - (card.remaining_steps || 1));
          idx = rating === 1 ? 0 : rating === 2 ? current : current + 1;
        }
        state.learning[card.cid] = { steps, idx, due: t + delay * 1000 };
      } else {
        delay = null;
      }
    }
    if (delay === null) {
      delete state.learning[card.cid];
      state.done[card.cid] = true;
    }
    // ms: from the last time the question started to the answer, capped at a minute. It goes to
    // Anki as the review's time, the same as before. took: the whole time this card was up,
    // hearing it again and going back included, for the phone's own estimate only.
    state.grades.push({ cid: card.cid, rating, at: t, ms: Math.min(60000, t - shownAt), took: tookSince(t), day: state.day, list: list.made_at });
    if (driving && session) session.end = t;
    saveState();
    saveDay();
    log(`${['Skip', 'Again', 'Hard', 'Good', 'Easy'][rating] || 'Skip'} ${card.cid}${delay ? ` (back in ${Math.round(delay / 60)} min)` : ''}`);
  }

  function skip(card) {
    remember(card);
    delete state.learning[card.cid];
    state.done[card.cid] = true;
    state.grades.push({ cid: card.cid, rating: 0, at: now(), ms: 0, day: state.day, list: list.made_at, skip: 'not audio friendly' });
    saveState();
    log(`skipped ${card.cid} (marked not audio friendly)`);
  }

  // ---------- Uploading grades ----------
  // Only at Stop, at the end of a drive, and in a sync: never after each answer, never on a timer.
  const unsent = () => (state ? Math.max(0, state.grades.length - state.uploaded) + (state.carried || []).length : 0);
  const gradesWaiting = () => !!state && (unsent() > 0 || !!state.resend);
  let uploading = false;
  async function uploadGrades() {
    if (!keys || !state || uploading || !gradesWaiting()) return true;
    // No signal: grades stay on the phone, and go up when the 'online' event fires or at the next sync.
    if (navigator.onLine === false) { offline = true; renderSync(); return false; }
    uploading = true;
    try {
      const sent = state.grades.length;
      const all = [...(state.carried || []), ...state.grades];
      const body = enc.encode(JSON.stringify({ phone: state.phone, day: state.day, app: APP_VERSION, grades: all, timing: state.timing || [] }));
      await relayPut(`grades/${state.day}-${state.phone}`, body);
      state.uploaded = sent;
      state.carried = [];
      state.resend = false;
      offline = false;
      saveState();
      log(`${sent} answers uploaded`);
      return true;
    } catch (err) {
      log(`answers wait on the phone (${err.message})`);
      offline = true;
      return false;
    } finally {
      uploading = false;
      renderSync();
      showHome();
    }
  }

  // ---------- Sync: the list and audio down, answers up ----------
  let syncing = false;
  let offline = false;   // the last attempt couldn't reach the relay
  let syncNote = '';     // progress shown under the Sync button while it runs
  let audioWaiting = 0;  // bytes of audio left in the mailbox after "Later" on the download question
  function saveSync() { return DB.set('kv', 'sync', synced).catch(() => {}); }
  // Why a sync is needed now ('' when it isn't). On a new Anki day, or with answers to send, the
  // app syncs by itself when it opens; otherwise only when you tap Sync.
  function syncReason() {
    if (!list) return 'Get your cards';
    if (gradesWaiting()) return `${unsent() || 'Changed'} answers to send`;
    if (synced.cleared) return 'Audio cleared: download it again';
    if (synced.day !== ankiDay()) return 'New Anki day';
    if (liveSending()) return 'Receiving audio from your computer';
    if (list.pending) return `${list.pending} more cards are being prepared`;
    if (audioWaiting) return `${Math.round(audioWaiting / 1e6)} MB of audio to download`;
    return '';
  }
  async function runSync(why) {
    if (!keys || syncing || driving) return;
    syncing = true;
    syncNote = 'Checking…';
    renderSync();
    try {
      if (!(await uploadGrades())) throw new Error('no connection');
      const got = await relayGetIfChanged('list', list ? synced.stamp : null);
      if (got.missing) {
        message('Waiting for your first cards. Keep this screen open and press Send to phone in Anki on your computer. '
          + 'The first time, your computer also makes the audio, which can take a while; cards appear here as they arrive.');
      } else if (got.data) {
        rawList = JSON.parse(dec.decode(await unzip(got.data)));
        list = rollList(rawList);
        fallback = { key: null, ids: new Set() };
        synced.stamp = got.stamp;
        await DB.set('kv', 'list', rawList);
        log(`new list: ${list.cards.length} cards${list.pending ? `, ${list.pending} more still being prepared` : ''}`);
      }
      // While the computer is handing audio over, a check that finds the list unchanged has nothing
      // else to do (new audio always comes with a new list).
      if (list && !(got.unchanged && why === 'receiving')) {
        await loadState();
        if (Array.isArray(list.bundles)) await fetchBundles(); else await downloadClips();
        await measureListClips();
        await tidyAudio(); // also saves clipMeta, with the measurements
        if (!liveSending()) await sendHave(); // once, at the end: the computer follows the mailbox meanwhile
        noteClipCount();
        await clearFetched(); // the computer sees these go and sends the next part
      }
      offline = false;
      synced = { ...synced, at: now(), day: list ? ankiDay() : -1, cleared: false };
      await saveSync();
      log(`synced (${why})${got.unchanged ? ': list unchanged' : ''}`);
      if (list) {
        message(liveSending() ? `Receiving audio from your computer: ${list.cards.length} cards on this phone`
            + `${list.pending ? `, ${list.pending} to come` : ''}. Keep this screen open.`
          : list.pending ? `Your computer is still preparing ${list.pending} more cards. Sync again later.`
          : 'unsent_today' in list && (list.unsent || list.unvoiced) ? missingMessage(list)
          : list.unsent ? `Audio for ${list.unsent} more cards is ready on your computer. With this screen open, press Send to phone in Anki.`
          : list.unvoiced ? `${list.unvoiced} more cards need audio on your computer. With this screen open, press Send to phone in Anki.`
          : !todaysCards().length ? 'Nothing left to review today in your audio decks. 🎉'
          : '');
      }
    } catch (err) {
      offline = true;
      log(`sync stopped: ${err.message}`);
      message(list ? 'No connection: using the cards already on this phone. Answers send by themselves when you have signal.'
        : 'No internet connection, and no cards on this phone yet. Connect to Wi-Fi and tap Sync.');
    } finally {
      syncing = false;
      syncNote = '';
      $('h-progress').classList.add('hidden');
      renderSync();
      showHome();
      scheduleWatch();
    }
  }

  // ---------- Receiving from Send to phone ----------
  // Audio comes to the phone only while it's open: Send to phone in Anki hands it over a little at
  // a time and waits for the phone to fetch each part (helper.py, LIVE_WINDOW), so nothing big
  // waits on the shared relay. So for a few minutes after the app opens (or Sync is tapped) it
  // watches for a Send to phone, and while one runs it fetches every few seconds with the screen
  // kept on. Then it stops: nothing runs in the background.
  const WATCH_MS = 3 * 60 * 1000;
  let watchUntil = 0;
  let watchTimer = null;
  const liveSending = () => !!list && !!list.sending && now() / 1000 - list.sending < 180;
  function watchForComputer() { watchUntil = now() + WATCH_MS; scheduleWatch(); }
  function scheduleWatch() {
    clearTimeout(watchTimer);
    const live = liveSending();
    if (document.visibilityState !== 'visible' || driving || !keys || (!live && now() > watchUntil)) {
      holdScreen(false);
      return;
    }
    holdScreen(live);
    watchTimer = setTimeout(watchTick, live ? 2500 : 5000);
  }
  async function watchTick() {
    if (!syncing) {
      try {
        if (liveSending()) await runSync('receiving');
        else if ((await relayGetIfChanged('list', list ? synced.stamp : null)).data) await runSync('computer sent a list');
      } catch { /* no connection for a moment: try again */ }
    }
    scheduleWatch();
  }
  let receiveLock = null;
  async function holdScreen(on) {
    try {
      if (on && !receiveLock && navigator.wakeLock) {
        receiveLock = await navigator.wakeLock.request('screen');
        receiveLock.addEventListener('release', () => { receiveLock = null; });
      } else if (!on && receiveLock) {
        await receiveLock.release();
        receiveLock = null;
      }
    } catch { /* this browser can't keep the screen on */ }
  }

  // Only when it's needed: a new Anki day, answers to send, no list yet, or audio cleared.
  function syncIfNeeded(why) { if (syncReason()) runSync(why); }

  function renderSync() {
    const b = $('sync');
    if (!b) return;
    let cls, label, sub;
    const reason = syncReason();
    if (liveSending() && !offline) {
      cls = 'busy'; label = 'Receiving from your computer…'; sub = syncNote || 'Keep this screen open';
    } else if (syncing) {
      cls = 'busy'; label = 'Syncing…'; sub = syncNote;
    } else if (offline && gradesWaiting()) {
      cls = 'off'; label = 'Answers saved on this phone'; sub = "They send by themselves when you're online";
    } else if (offline) {
      cls = 'off'; label = 'No connection'; sub = 'Using the cards on this phone · tap to try again';
    } else if (reason) {
      cls = 'need'; label = 'Sync now'; sub = reason;
    } else {
      cls = 'ok';
      label = `✓ Synced · ${new Date(synced.at).toLocaleTimeString([], { hour: 'numeric', minute: '2-digit' })}`;
      sub = 'Up to date: nothing to do';
    }
    b.className = `sync ${cls}`;
    $('sync-label').textContent = label;
    $('sync-sub').textContent = sub;
  }
  function tapSync() {
    watchForComputer();
    // Just synced and nothing has changed: say so instead of asking the relay again.
    if (!syncReason() && !offline && now() - synced.at < 60000) {
      $('sync-sub').textContent = 'Already up to date';
      return;
    }
    runSync('tapped');
  }

  const cueNames = () => (list.announce ? [...list.announce.blocks, list.announce.end].map((a) => a.audio) : []);
  const listClips = () => new Set([...list.cards.flatMap((c) => [c.q_audio, c.a_audio]), ...cueNames()]);
  // ---------- The quiet before and after a clip's words ----------
  // Clips differ: the PyTorch voice leaves about 0.3 s of quiet before the words and 0.5 s after,
  // the ONNX voice (what voice setup installs, and the NVIDIA one) only about 0.05 s. A fixed skip
  // cut the words off ONNX clips, so each clip is measured once (decoded, never played) and only
  // its own quiet is skipped. Measuring happens at sync, when a clip downloads, so a drive has
  // nothing to do. The result is kept in clipMeta. A clip not measured skips nothing.
  const QUIET_KEEP = 0.08; // seconds of quiet left at each end, so no sound is ever cut
  let decoder = null;
  async function measureQuiet(blob) {
    try {
      decoder = decoder || new OfflineAudioContext(1, 1, 22050);
      const audio = await decoder.decodeAudioData(await blob.arrayBuffer());
      const x = audio.getChannelData(0);
      let peak = 0;
      for (let i = 0; i < x.length; i++) peak = Math.max(peak, Math.abs(x[i]));
      const floor = peak * 0.003; // 50 dB under the loudest moment
      let first = 0;
      while (first < x.length && Math.abs(x[first]) <= floor) first++;
      if (!peak || first >= x.length) return null;
      let last = x.length - 1;
      while (last > first && Math.abs(x[last]) <= floor) last--;
      const secs = (n) => Math.round((n / audio.sampleRate) * 1000) / 1000;
      return [secs(first), secs(x.length - 1 - last)];
    } catch (err) {
      log(`audio: couldn't measure a clip (${err.message})`);
      return null;
    }
  }
  const knownQuiet = (name) => (clipMeta[name]?.length >= 4 ? [clipMeta[name][2], clipMeta[name][3]] : null);
  async function rememberQuiet(name, blob) {
    const quiet = await measureQuiet(blob);
    if (!quiet) return null;
    const meta = clipMeta[name] || (clipMeta[name] = [blob.size, ankiDay()]);
    meta[2] = quiet[0];
    meta[3] = quiet[1];
    return quiet;
  }
  // Clips stored before v27 have no measurement: catch up on the ones the list uses, at sync.
  // Clips no list uses are left until a list needs them.
  async function measureListClips() {
    const todo = [...listClips()].filter((name) => audioReady.has(name) && !knownQuiet(name));
    if (!todo.length) return;
    let done = 0;
    for (const name of todo) {
      const blob = await DB.get('audio', name).catch(() => null);
      if (blob) await rememberQuiet(name, blob);
      done += 1;
      if (done % 50 === 0 || done === todo.length) {
        syncNote = `Getting audio ready… ${done} of ${todo.length}`;
        renderSync();
      }
      if (done % 500 === 0) await DB.set('kv', 'clipMeta', clipMeta).catch(() => {});
    }
    log(`audio: measured the quiet at each end of ${todo.length} clips`);
  }

  async function keepClip(name, blob) {
    audioReady.add(name);
    // Measured again even if a clip of this name was here: another computer's voice may have made it.
    const quiet = await measureQuiet(blob);
    clipMeta[name] = quiet ? [blob.size, ankiDay(), ...quiet] : [blob.size, ankiDay()];
    return DB.set('audio', name, blob);
  }
  // A bundle is many clips in one file: "CRB1", a 4-byte header length, the JSON header
  // [[name, size], ...], then the clips back to back (helper.py pack_bundle).
  async function storeBundle(buffer) {
    const b = new Uint8Array(buffer);
    if (String.fromCharCode(...b.slice(0, 4)) !== 'CRB1') throw new Error('not an audio bundle');
    const len = new DataView(buffer).getUint32(4);
    const header = JSON.parse(dec.decode(b.slice(8, 8 + len)));
    let at = 8 + len;
    for (const [name, size] of header) {
      await keepClip(name, new Blob([b.slice(at, at + size)], { type: 'audio/mpeg' }));
      at += size;
    }
    return header.length;
  }
  // Bundles listed in the list that this phone hasn't stored yet. Each is deleted from the
  // mailbox once "have" (below) tells the laptop its clips are here.
  async function fetchBundles() {
    const fetched = new Set((await DB.get('kv', 'fetched')) || []);
    const todo = list.bundles.filter((name) => !fetched.has(name));
    audioWaiting = 0;
    if (!todo.length) return;
    // A big download (a first setup, or many new cards): ask first. Phones don't let a web app
    // see whether it's on Wi-Fi, so the user decides.
    const bytes = todo.reduce((sum, name) => sum + ((list.bundle_bytes || {})[name] || 0), 0);
    if (bytes > BIG_DOWNLOAD && !confirm(`About ${Math.round(bytes / 1e6)} MB of new audio to download. `
      + 'On mobile data this counts toward your plan.\n\nDownload it now? (Cancel: later, for example on Wi-Fi.)')) {
      audioWaiting = bytes;
      log(`audio: ${Math.round(bytes / 1e6)} MB left for later`);
      return;
    }
    const bar = $('h-progress');
    bar.classList.remove('hidden');
    let done = 0;
    let clips = 0;
    for (const name of todo) {
      const data = await relayGet(name);
      if (data) clips += await storeBundle(data);
      fetched.add(name);
      await DB.set('kv', 'fetched', [...fetched]);
      done += 1;
      bar.value = Math.round((100 * done) / todo.length);
      syncNote = `Downloading audio… ${done} of ${todo.length}`;
      renderSync();
    }
    log(`audio: ${clips} clips from ${todo.length} bundles`);
  }
  // Lists from an add-on older than bundles name every clip as its own file.
  async function downloadClips() {
    const needed = [...listClips()].filter((n) => !audioReady.has(n));
    let done = 0;
    for (const name of needed) {
      const data = await relayGet(name);
      if (data) await keepClip(name, new Blob([data], { type: 'audio/mpeg' }));
      done += 1;
      syncNote = `Downloading audio… ${done} of ${needed.length}`;
      renderSync();
    }
  }
  // Clips stay on the phone after their card is played, so a card that comes back doesn't need
  // downloading again. Over the storage limit, the clips used longest ago go first (never ones
  // the current list needs).
  async function tidyAudio() {
    const day = ankiDay();
    const inList = listClips();
    for (const name of audioReady) {
      if (!clipMeta[name]) {
        const blob = await DB.get('audio', name).catch(() => null);
        clipMeta[name] = [blob ? blob.size : 30000, day];
      }
      if (inList.has(name)) clipMeta[name][1] = day;
    }
    let total = Object.values(clipMeta).reduce((sum, [size]) => sum + size, 0);
    const old = Object.entries(clipMeta).filter(([name]) => !inList.has(name)).sort((a, b) => a[1][1] - b[1][1]);
    let removed = 0;
    for (const [name, [size, last]] of old) {
      if (total <= audioCap()) break;
      await DB.del('audio', name);
      audioReady.delete(name);
      delete clipMeta[name];
      total -= size;
      removed += 1;
    }
    for (const name of Object.keys(clipMeta)) if (!audioReady.has(name)) delete clipMeta[name];
    await DB.set('kv', 'clipMeta', clipMeta);
    if (removed) log(`audio: removed ${removed} old clips`);
  }
  // Tell the laptop which clips are on this phone, so it only sends the missing ones.
  async function sendHave() {
    const names = [...audioReady].sort();
    const sig = `${names.length}:${names[0] || ''}:${names[names.length - 1] || ''}:${Object.values(clipMeta).reduce((s, [b]) => s + b, 0)}`;
    if ((await DB.get('kv', 'haveSent')) === sig) return;
    await relayPut('have', await zip(enc.encode(JSON.stringify({ clips: names, app: APP_VERSION }))));
    await DB.set('kv', 'haveSent', sig);
  }
  async function clearFetched() {
    const fetched = (await DB.get('kv', 'fetched')) || [];
    await relayDeleteMany(fetched); // one request for all of them
    await DB.set('kv', 'fetched', []);
  }
  const audioBytes = () => Object.values(clipMeta).reduce((sum, [size]) => sum + size, 0);

  // ---------- Home screen ----------
  function message(text) { $('h-message').textContent = text; }
  // Cards the computer has but this phone doesn't, saying whether today's are among them or only
  // the coming days' (the same words as Anki's box: common.missing_text).
  function missingMessage(list) {
    const today = (list.unsent_today || 0) + (list.unvoiced_today || 0);
    const later = Math.max(0, (list.unsent || 0) + (list.unvoiced || 0) - today);
    const when = (list.later_days || 1) <= 1 ? 'tomorrow' : `the next ${list.later_days} days`;
    const laterText = `${later} ${later === 1 ? 'card' : 'cards'} for ${when}`;
    const how = 'With this screen open, press Send to phone in Anki.';
    if (today) return `${today} of today's cards${later ? ` and ${laterText}` : ''} ${today + later === 1 ? "isn't" : "aren't"} on this phone yet. ${how}`;
    return `Today's cards are all here. Not here yet: ${laterText}. ${how}`;
  }
  function show(section) {
    for (const id of ['unpaired', 'intro', 'home', 'drive']) $(id).classList.toggle('hidden', id !== section);
  }
  // On iPhone the Home Screen app has its own storage, so the walk-through waits until then.
  const isIOS = /iPhone|iPad|iPod/.test(navigator.userAgent) || (navigator.platform === 'MacIntel' && navigator.maxTouchPoints > 1);
  const standalone = navigator.standalone === true || matchMedia('(display-mode: standalone)').matches;
  const introNeeded = () => localStorage.getItem('introDone') !== '1' && !(isIOS && !standalone);
  function showHome() {
    if (!keys) { show('unpaired'); return; }
    if (!$('drive').classList.contains('hidden')) return; // don't interrupt a drive
    if (introNeeded()) { show('intro'); return; }
    show('home');
    const due = todaysCards();
    const ready = due.filter(cardReady).length;
    $('h-due').textContent = list ? String(due.length) : '–';
    $('h-ready').innerHTML = list ? (ready === due.length ? `<span class="ok">✓ ${ready}</span>` : `<span class="warn">${ready} of ${due.length}</span>`) : '–';
    // When the laptop last sent (the next day's part rides along); flagged when it doesn't cover today.
    // Which computer sent it (several computers can share this phone), and when.
    $('h-made').innerHTML = list ? esc(`${list.computer ? `${list.computer} · ` : ''}${new Date(list.made_at * 1000).toLocaleString([], { weekday: 'short', hour: 'numeric', minute: '2-digit' })}`)
      + (listIsToday() ? '' : ' <span class="warn">⚠ old</span>') : '–';
    const total = state ? state.grades.length : 0;
    $('h-up').innerHTML = !state || !total ? '–' : state.uploaded >= total ? '<span class="ok">✓ all</span>' : `<span class="warn">${total - state.uploaded} waiting</span>`;
    $('start').disabled = !list || ready === 0;
    renderEstimate(due);
    renderToday();
    renderSync();
    renderStorage();
    if (list && !listIsToday()) {
      message("Today's list isn't here yet: sync or close Anki on your computer, then tap Sync here. "
        + '(Each list also carries the next day\'s cards, so normally the phone has them by itself.) '
        + (listIsYesterday() && due.length
          ? `Meanwhile you can play the ${due.length} reviews due today from last night's list; new and learning cards wait for today's list.`
          : 'Cards sent ahead are already downloaded.'));
    }
  }

  // ---------- Today's stats ----------
  // Every Start..Stop is a session (in the car or on screen). The "Today" panel adds up today's
  // sessions from the answers themselves, so it's right whether or not Stop was pressed, and
  // answers undone with ⏮⏮ don't count. Each day's totals stay on this phone for "Past days"
  // (they are never uploaded; Anki has its own Car stats).
  let session = null;
  const DAYS_KEPT = 30;
  const pastDays = (() => { try { return JSON.parse(localStorage.getItem('days') || '{}'); } catch { return {}; } })();
  function todaysSessions(s = state) {
    if (!s) return [];
    const recorded = (s.sessions || []).map((x) => ({ ...x, grades: [] }));
    const loose = [];
    for (const g of s.grades) {
      if (!(g.rating > 0)) continue;
      const into = recorded.find((x) => g.at >= x.start && g.at <= x.end);
      if (into) into.grades.push(g); else loose.push(g);
    }
    // Answers from before sessions were kept (app 12): a 10-minute gap starts a new session.
    const out = recorded.filter((x) => x.grades.length);
    let group = null;
    for (const g of loose) {
      if (!group || g.at - group.end > 600000) { group = { start: g.at - (g.ms || 0), end: g.at, grades: [] }; out.push(group); }
      group.grades.push(g);
      group.end = g.at;
    }
    return out.sort((a, b) => a.start - b.start);
  }
  // Study time: the time between answers, each gap counted up to 40 s (and the first answer's own
  // time), so a stop mid-session (parked, a call) isn't counted as study. Like Anki's cap on an
  // answer's time; measured (December 2026): 95% of gaps were under 47 s, yet a few long stops made
  // up a third of the session minutes.
  const GAP_MAX = 40000;
  function studyMs(x) {
    const gs = [...x.grades].sort((a, b) => a.at - b.at);
    let t = gs.length ? Math.min(GAP_MAX, gs[0].ms || 0) : 0;
    for (let i = 1; i < gs.length; i += 1) t += Math.min(GAP_MAX, gs[i].at - gs[i - 1].at);
    return t;
  }
  function dayStats(s = state) {
    const sessions = todaysSessions(s);
    const firstSeen = s.first || {};
    const seen = new Set();
    const decks = new Map(); // deck -> [right, reviews], first answer of the day only
    let answers = 0, again = 0, right = 0, reviews = 0, ms = 0, active = 0, spent = 0, timed = 0;
    for (const x of sessions) {
      ms += studyMs(x);
      for (const g of x.grades) {
        answers += 1;
        active += Math.min(60000, g.ms || 0);
        if (g.took != null) { spent += g.took; timed += 1; } // app 28 on
        if (g.rating === 1) again += 1;
        const first = !seen.has(g.cid);
        seen.add(g.cid);
        // Reviews right: first answer of the day on a card that was a review then (answers from
        // before app 17 didn't record that, and are left out rather than guessed).
        const info = firstSeen[g.cid];
        if (!first || !info || !info.review) continue;
        const deck = info.deck;
        const d = decks.get(deck) || [0, 0];
        d[0] += g.rating > 1 ? 1 : 0;
        d[1] += 1;
        decks.set(deck, d);
        reviews += 1;
        right += g.rating > 1 ? 1 : 0;
      }
    }
    return { sessions, answers, again, right, reviews, cards: seen.size, ms, active, spent, timed, mins: Math.round(ms / 60000), decks: [...decks] };
  }
  // Keep a day's totals for "Past days" (after every answer, and before a new day replaces them).
  function saveDay(s = state) {
    if (!s) return;
    const d = dayStats(s);
    if (!d.answers) { delete pastDays[s.day]; } else {
      pastDays[s.day] = { at: d.sessions[0].start, cards: d.cards, answers: d.answers, mins: d.mins, right: d.right, reviews: d.reviews,
        again: d.again, active: d.active, spent: d.spent, timed: d.timed, v: 4 };
    }
    for (const day of Object.keys(pastDays).map(Number).sort((a, b) => b - a).slice(DAYS_KEPT)) delete pastDays[day];
    try { localStorage.setItem('days', JSON.stringify(pastDays)); } catch { /* only a summary */ }
  }
  const esc = (t) => String(t).replace(/[&<>]/g, (ch) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;' }[ch]));
  const pct = (a, b) => (b ? `${Math.round((100 * a) / b)}%` : '–');
  const minutes = (ms) => (ms > 0 && ms < 30000 ? '<1' : String(Math.round(ms / 60000)));
  const clock = (ms) => new Date(ms).toLocaleTimeString([], { hour: 'numeric', minute: '2-digit' });
  // ---------- How long the rest of today should take ----------
  // From this phone's own history (the last 14 days with answers, plus today so far):
  // - answers per card: how often a card is heard in a day, Again repeats and learning steps included;
  // - seconds per answer: the whole time each card was up, from its question first starting to
  //   your answer, hearing it again and going back included (`took`, app 28 on). Up to app 27 it
  //   counted only from the last replay, which made the estimate about twice too fast for someone
  //   who hears questions again often (measured: 0.6-1.0 replays an answer, 15-21 s an answer
  //   against ~11 s counted). Waits for learning steps and pauses over 3 minutes don't count;
  // - the Again rate, for cards already started today (each Again brings a card back once more).
  // New cards aren't in Audio Review, so they're not in it either.
  const EST_DAYS = 14;
  function studyHabits() {
    const today = dayStats();
    const days = Object.entries(pastDays).filter(([day, v]) => (!state || Number(day) < state.day) && v.answers)
      .sort((a, b) => b[0] - a[0]).slice(0, EST_DAYS).map(([, v]) => v);
    const sum = (rows, key) => rows.reduce((n, v) => n + (v[key] || 0), 0);
    const all = [...days, today];
    const timed = all.filter((v) => v.timed);
    const cards = sum(all, 'cards'), answers = sum(all, 'answers');
    let secs = timed.length ? sum(timed, 'spent') / 1000 / sum(timed, 'timed') : null;
    // Days from before app 28: session minutes per answer, which include replays (and the odd
    // wait), are closer than the old per-answer time, which left replays out.
    if (!secs && answers) secs = Math.min(60, Math.max(3, (sum(all, 'mins') * 60) / answers));
    const againRows = [...days.filter((v) => v.v >= 3), today];
    const againOf = sum(againRows, 'answers');
    return {
      perCard: cards ? Math.max(1, answers / cards) : 1.3,
      secs: secs || 15,
      again: againOf ? Math.min(0.6, sum(againRows, 'again') / againOf) : 0.15,
      days: days.length + (today.answers ? 1 : 0),
      known: answers > 0,
    };
  }
  function estimateLeft(cards) {
    const h = studyHabits();
    const first = (state && state.first) || {};
    const started = cards.filter((c) => first[c.cid]).length;
    const answers = (cards.length - started) * h.perCard + started / (1 - h.again);
    return { ms: answers * h.secs * 1000, answers: Math.round(answers), ...h };
  }
  function duration(ms) {
    const mins = ms / 60000;
    if (mins < 1) return 'under a minute';
    if (mins < 30) return `${Math.round(mins)} min`;
    const r = Math.round(mins / 5) * 5; // a guess: no false precision
    return r < 60 ? `${r} min` : `${Math.floor(r / 60)} h${r % 60 ? ` ${r % 60} min` : ''}`;
  }
  function renderEstimate(due) {
    const show = !!list && due.length > 0;
    $('h-estimate').classList.toggle('hidden', !show);
    if (!show) return;
    const e = estimateLeft(due);
    $('h-est-time').textContent = `about ${duration(e.ms)} of study`;
    $('h-est-why').textContent = e.known
      ? `≈ ${e.answers} answers, ${Math.round(e.secs)} s each with replays · from your last ${e.days} day${e.days === 1 ? '' : 's'}`
      : 'A first guess: it learns your pace as you go';
  }

  function renderToday() {
    const d = dayStats();
    $('t-cards').textContent = String(d.cards);
    $('t-mins').textContent = minutes(d.ms);
    $('t-right').textContent = pct(d.right, d.reviews);
    const rows = d.answers ? [
      ['Answers', `${d.answers} (${d.again} Again)`],
      ...d.decks.map(([deck, [r, n]]) => [`${deck}: reviews right`, `${pct(r, n)} (${r} of ${n})`]),
      ['Time per answer', `${Math.round(d.ms / 1000 / d.answers)} s`],
    ] : [];
    $('t-body').innerHTML = rows.map(([k, v]) => `<div class="stat"><span>${esc(k)}</span><b>${esc(v)}</b></div>`).join('')
      || '<p>No reviews yet today.</p>';
    $('t-sessions').innerHTML = d.sessions.map((x) => {
      const how = x.buttons === undefined ? '' : ` · ${[['hands-free', x.buttons], ['on screen', x.screen], ['remote', x.keys || 0]].sort((a, b) => b[1] - a[1])[0][0]}`;
      return `<div class="session"><span>${esc(clock(x.start))}</span><b>${minutes(studyMs(x))} min · ${x.grades.length} answers${how}</b></div>`;
    }).join('');
    $('t-sessions-head').classList.toggle('hidden', !d.sessions.length);
    const older = Object.entries(pastDays).map(([day, v]) => [Number(day), v])
      .filter(([day]) => !state || day < state.day).sort((a, b) => b[0] - a[0]).slice(0, 7);
    $('t-days').innerHTML = older.map(([, v]) => {
      const date = new Date(v.at).toLocaleDateString([], { weekday: 'short', month: 'short', day: 'numeric' });
      // Days saved before app 17 counted "right" wrongly: show their cards and minutes only.
      const right = v.v >= 2 && v.reviews ? ` · ${pct(v.right, v.reviews)} right` : '';
      return `<div class="session"><span>${esc(date)}</span><b>${v.cards} cards · ${v.mins} min${right}</b></div>`;
    }).join('');
    $('t-days-head').classList.toggle('hidden', !older.length);
  }

  // ---------- Audio player ----------
  // One audio element is the "now playing" source. Between clips it loops near-silence so iOS
  // keeps sending the steering-wheel buttons to this page.
  const player = new Audio();
  player.preload = 'auto';
  const silenceUrl = (() => {
    const rate = 22050, n = rate * 2, buf = new ArrayBuffer(44 + n * 2), v = new DataView(buf);
    const str = (o, s) => [...s].forEach((c, i) => v.setUint8(o + i, c.charCodeAt(0)));
    str(0, 'RIFF'); v.setUint32(4, 36 + n * 2, true); str(8, 'WAVE'); str(12, 'fmt ');
    v.setUint32(16, 16, true); v.setUint16(20, 1, true); v.setUint16(22, 1, true); v.setUint32(24, rate, true);
    v.setUint32(28, rate * 2, true); v.setUint16(32, 2, true); v.setUint16(34, 16, true); str(36, 'data'); v.setUint32(40, n * 2, true);
    for (let i = 0; i < n; i++) v.setInt16(44 + i * 2, Math.round((Math.random() - 0.5) * 6), true);
    return URL.createObjectURL(new Blob([buf], { type: 'audio/wav' }));
  })();
  let clipUrl = null;
  let afterClip = null;
  let clipActive = false;  // a card clip is playing (not the silence between clips)
  let trimEnd = null;      // where the clip's trailing silence starts
  let clipQuiet = null;    // [quiet before, quiet after] the words of the clip loading now, in seconds
  const speed = () => Number($('speed').value);
  const playFailed = (e) => { if (e.name !== 'AbortError') log(`audio: ${e.name} ${e.message}`); };

  // ---------- Timing: how long each gap really is on this phone ----------
  // For each clip: how long after your press (or the clip before it) it started playing, how long
  // it played, and how long you took to press after it ended. Only times, no card text. They go
  // up with the grades, so the laptop can show where a drive's time goes (tools/timing_report.py).
  let pressT = null;   // when a button was last pressed (performance.now)
  let pressVia = null; // 'f' (⏭) or 'b' (⏮)
  let prevEnd = null;  // when the last clip ended
  let rec = null;      // the clip playing now
  let lastRec = null;  // the last finished clip, waiting for your next press
  let driveStartedAt = 0;
  let revealTimer = null; // plays the answer by itself (Settings: "Play the answer by itself")
  const perf = () => Math.round(performance.now());
  function markPress(via) {
    clearTimeout(revealTimer);
    if (via === 't' && lastRec?.entry) lastRec.entry.auto = 1;
    const t = perf();
    if (rec && rec.endAt == null) finishRec(t, true);
    if (lastRec && !lastRec.entry.cut && lastRec.entry.wait === undefined) lastRec.entry.wait = t - lastRec.endAt;
    lastRec = null;
    pressT = t;
    pressVia = via;
  }
  function startRec(kind) {
    if (rec && rec.endAt == null) finishRec(perf(), true);
    if (!driving) return;
    rec = { k: kind, from: pressT ?? prevEnd ?? perf(), via: pressT != null ? pressVia : null, at: now() };
    pressT = null;
  }
  function finishRec(t, cut = false) {
    const r = rec;
    rec = null;
    if (!r) return;
    r.endAt = t;
    prevEnd = t;
    const entry = { k: r.k, at: r.at, lag: r.playAt != null ? r.playAt - r.from : -1, len: r.playAt != null ? t - r.playAt : 0 };
    if (r.via) entry.via = r.via;
    if (cut) entry.cut = 1;
    r.entry = entry;
    lastRec = r;
    if (state) {
      state.timing = state.timing || [];
      state.timing.push(entry);
      state.timing.splice(0, Math.max(0, state.timing.length - 800));
    }
  }
  function timingSummary() {
    const xs = (state?.timing || []).filter((e) => e.at >= driveStartedAt);
    const med = (a) => (a.length ? a.slice().sort((x, y) => x - y)[Math.floor(a.length / 2)] : 0);
    const secs = (ms) => (ms / 1000).toFixed(1);
    const lags = xs.filter((e) => e.via && e.lag >= 0 && !(e.via === 'b' && e.k === 'q')).map((e) => e.lag);
    const len = (k) => xs.filter((e) => e.k === k && !e.cut).map((e) => e.len);
    const waits = xs.filter((e) => e.wait >= 0).map((e) => e.wait);
    return `timing (${xs.length} clips): sound ${med(lags)} ms after a press (slowest ${lags.length ? Math.max(...lags) : 0} ms); `
      + `questions ${secs(med(len('q')))} s, answers ${secs(med(len('a')))} s; you pressed ${secs(med(waits))} s after a clip ended`;
  }
  function playSilence() {
    if (rec) finishRec(perf(), true);
    clipToken += 1; // a clip still loading must not start after this
    clipActive = false;
    trimEnd = null;
    player.loop = true;
    player.src = silenceUrl;
    player.play().catch(playFailed);
  }
  function playSource(src, rate) {
    clipActive = true;
    trimEnd = null;
    player.loop = false;
    player.src = src;
    player.defaultPlaybackRate = rate;
    player.playbackRate = rate;
    player.preservesPitch = true;
    player.play().catch((e) => { playFailed(e); if (e.name !== 'AbortError') clipDone(); });
  }
  // Clips for the drive are copied into memory when it starts: iOS can cut a locked app off from
  // its stored data after a while, which used to stop the app until it was opened again.
  const memory = new Map();
  async function loadForDrive() {
    const names = [...todaysCards().flatMap((c) => [c.q_audio, c.a_audio]), ...cueNames()];
    let loaded = 0;
    for (const name of names) {
      if (memory.has(name)) continue;
      try {
        const blob = await DB.get('audio', name);
        if (blob) { memory.set(name, new Blob([await blob.arrayBuffer()], { type: 'audio/mpeg' })); loaded += 1; }
      } catch (err) { log(`audio not loaded: ${err.message}`); }
    }
    log(`drive: ${loaded} clips loaded into memory`);
  }

  let clipToken = 0;
  async function playClip(name, then = null) {
    const token = ++clipToken;
    afterClip = then;
    let blob = memory.get(name);
    if (!blob) {
      try { blob = await DB.get('audio', name); } catch (err) { log(`audio: ${err.message}`); }
    }
    if (token !== clipToken) return; // a button press moved on while the clip was loading
    if (!blob) { log(`audio: clip missing on the phone (${name.slice(0, 8)})`); clipActive = true; clipDone(); return; }
    // Clips are measured at sync; one that somehow wasn't is measured now (a few milliseconds).
    const quiet = knownQuiet(name) || (await rememberQuiet(name, blob));
    if (token !== clipToken) return;
    clipQuiet = quiet;
    startRec(current && name === current.q_audio ? 'q' : current && name === current.a_audio ? 'a' : 'cue');
    if (clipUrl) URL.revokeObjectURL(clipUrl);
    clipUrl = URL.createObjectURL(blob);
    playSource(clipUrl, speed());
  }
  function clipDone() {
    if (!clipActive) return;
    clipActive = false;
    trimEnd = null;
    finishRec(perf());
    const next = afterClip;
    afterClip = null;
    if (next) next(); else playSilence();
  }
  player.addEventListener('loadedmetadata', () => {
    if (!clipActive || !clipQuiet || !isFinite(player.duration)) return;
    const skip = Math.max(0, clipQuiet[0] - QUIET_KEEP);
    const cut = Math.max(0, clipQuiet[1] - QUIET_KEEP);
    if (player.duration < skip + cut + 0.5) return;
    if (skip > 0) player.currentTime = skip;
    if (cut > 0) trimEnd = player.duration - cut;
  });
  player.addEventListener('timeupdate', () => { if (clipActive && trimEnd && player.currentTime >= trimEnd) clipDone(); });
  player.addEventListener('ended', () => { if (!player.loop) clipDone(); });
  player.addEventListener('playing', () => { if (rec && clipActive && rec.playAt == null) rec.playAt = perf(); });
  // A clip that fails to load must not leave the app waiting.
  player.addEventListener('error', () => { if (clipActive) { log('audio: a clip failed to load, skipping it'); clipDone(); } });
  // iOS can pause the audio (a call, Siri, a navigation prompt). While driving, start it again,
  // or iOS hands the steering-wheel buttons to another app.
  player.addEventListener('pause', () => {
    if (!driving) return;
    setTimeout(() => { if (driving && player.paused && !player.ended) player.play().catch(playFailed); }, 800);
  });
  let heartbeat = null;

  // ---------- Driving ----------
  let driving = false;
  let current = null;   // card being played
  let stage = 'idle';   // question | answer | waiting | done
  let shownAt = 0;
  // When the card now up first came up (hearing it again doesn't reset it; going back a card or
  // skipping one carries the time over). The estimate counts from here; Anki's time from shownAt.
  let cardSince = 0;
  let carryFrom = null;
  const TOOK_MAX = 180000; // longer is a pause, not study
  const tookSince = (t) => Math.max(0, Math.min(TOOK_MAX, t - (cardSince || shownAt || t)));
  let waitTimer = null;
  let playedThisDrive = 0;
  let lastBlock = null; // the furthest deck reached this drive, for the "<deck> done" cue

  // The two big buttons on the screen do what their label says (no double taps needed there).
  const CONTROLS = {
    question: ['Hear again', 'Show answer', 'q'],
    answer: ['Again', 'Good', 'a'],
    waiting: ['Previous card', 'Check now', 'w'],
    done: ['Previous card', 'All done', 'w'],
    idle: ['Back', 'Forward', 'w'],
  };
  function setScreen(text, extra = '') {
    $('d-stage').textContent = text;
    $('d-count').textContent = extra;
    const [left, right, cls] = CONTROLS[stage] || CONTROLS.idle;
    $('d-back-label').textContent = left;
    $('d-fwd-label').textContent = right;
    $('d-controls').className = `row controls stage-${cls}`;
    $('z-left-label').textContent = left;
    $('z-right-label').textContent = right;
    $('d-fwd').disabled = stage === 'done' || stage === 'idle';
    $('d-skip').disabled = stage !== 'question';
    $('d-prev').disabled = !history.length;
    const remaining = todaysCards().filter(cardReady).length;
    $('d-bar').style.width = `${Math.round((100 * playedThisDrive) / Math.max(1, playedThisDrive + remaining))}%`;
    const title = current ? `${text} · ${current.deck}` : text;
    if (navigator.mediaSession) navigator.mediaSession.metadata = new MediaMetadata({ title, artist: 'Audio Review' });
  }
  function counts() {
    const cards = todaysCards().filter(cardReady);
    return `${playedThisDrive} done this session · ${cards.length} left`
      + (cards.length ? ` · ~${duration(estimateLeft(cards).ms)}` : '');
  }
  const cue = (which) => (list.announce && audioReady.has(which.audio) ? which.audio : null);

  // After a question ends: silence, and if "Play the answer by itself" is on, the answer after
  // the chosen number of seconds (any press first cancels it).
  function playQuestion(card) {
    playClip(card.q_audio, () => {
      playSilence();
      if (!$('auto-answer').checked) return;
      clearTimeout(revealTimer);
      revealTimer = setTimeout(() => {
        if (!driving || current !== card || stage !== 'question') return;
        markPress('t');
        reveal('Answer (played by itself)');
      }, answerSecs() * 1000);
    });
  }
  const answerSecs = () => Math.min(60, Math.max(1, Math.round(Number($('answer-secs').value) || 8)));

  function goNext() {
    clearTimeout(waitTimer);
    clearTimeout(revealTimer);
    if (!driving) return;
    const pick = nextCard();
    if (pick.card) {
      current = pick.card;
      stage = 'question';
      shownAt = now();
      cardSince = carryFrom ?? shownAt;
      carryFrom = null;
      $('d-deck').textContent = current.deck;
      $('card-text').textContent = $('show-text').checked ? current.question : '';
      setScreen('Question', counts());
      // Moving on to the next deck: say the last one is done first.
      const done = lastBlock !== null && current.block > lastBlock && list.announce ? cue(list.announce.blocks[lastBlock]) : null;
      lastBlock = Math.max(lastBlock ?? current.block, current.block);
      const card = current;
      if (done) playClip(done, () => { if (current === card && stage === 'question') playQuestion(card); });
      else playQuestion(current);
    } else if (pick.waitUntil) {
      carryFrom = null; // waiting for a learning step isn't study
      current = null;
      stage = 'waiting';
      const mins = Math.max(1, Math.round((pick.waitUntil - now()) / 60000));
      setScreen(`Next card in ${mins} min`, counts());
      $('card-text').textContent = '';
      playSilence();
      prevEnd = null; // the next question starts from its timer, not from a press
      waitTimer = setTimeout(goNext, Math.min(60000, Math.max(1000, pick.waitUntil - now())));
    } else {
      current = null;
      const first = stage !== 'done';
      stage = 'done';
      setScreen('All done for today 🎉', counts());
      $('card-text').textContent = '';
      const end = list.announce ? cue(list.announce.end) : null;
      if (first && end) playClip(end); else playSilence();
      if (first) uploadGrades(); // the drive is over: send the answers now if there's signal
    }
  }

  function reveal(screen = 'Answer') {
    stage = 'answer';
    setScreen(screen, counts());
    if ($('show-text').checked) $('card-text').textContent = `${current.question}\n\n→ ${current.answer}`;
    playClip(current.a_audio);
  }

  function forward() {
    markPress('f');
    if (stage === 'question') {
      reveal();
    } else if (stage === 'answer') {
      grade(3);
    } else if (stage === 'waiting' || stage === 'done') {
      goNext();
    }
  }

  // ⏮ on a question: once = hear it again, twice = go back to the card before, from its question
  // (⏭ then plays its answer), three times = skip the card you were on as not audio-friendly.
  // Every press acts at once. Car buttons can reach the phone well over a second apart (1.0 to
  // 1.9 s on the first car tested, while deliberate repeats were 2.8 s or more apart), so each
  // press counts toward the same run for BACK_WINDOW ms after the one before.
  // After the last card (or while waiting for one), a single ⏮ goes back a card.
  const BACK_WINDOW = 2300;
  let backRun = { n: 0, at: 0, card: null, undone: null };
  function back() {
    markPress('b');
    if (stage === 'answer') { backRun.n = 0; grade(1); return; }
    if (stage === 'waiting' || stage === 'done') { backRun.n = 0; previousCard(); return; }
    if (stage !== 'question') return;
    const t = performance.now();
    const n = backRun.n > 0 && backRun.card === current && t - backRun.at < BACK_WINDOW ? backRun.n + 1 : 1;
    if (n === 1) {
      backRun = { n, at: t, card: current, undone: null };
      repeatQuestion();
    } else if (n === 2) {
      const from = current, since = cardSince;
      const undone = previousCard();
      backRun = { n, at: t, card: current, undone: undone && { ...undone, from, since } };
    } else {
      // The third press: put back the answer the second one undid, and skip the card you were on.
      const { undone } = backRun;
      backRun = { n: 0, at: 0, card: null, undone: null };
      if (undone) {
        redoUndone(undone);
        playedThisDrive += 1;
        current = undone.from;
        cardSince = undone.since; // the skipped card's own time, not the one gone back to
        stage = 'question';
      }
      skipCurrent();
    }
  }
  function repeatQuestion() {
    if (stage !== 'question') return;
    shownAt = now();
    setScreen('Question', counts());
    playQuestion(current);
  }
  // Undo the last answer of this session and play that card again from its question.
  function previousCard() {
    const undone = undoLast();
    if (!undone) {
      if (stage === 'question') { setScreen('No earlier card this session', counts()); playQuestion(current); }
      return null;
    }
    const card = undone.h.card;
    playedThisDrive = Math.max(0, playedThisDrive - 1);
    clearTimeout(waitTimer);
    current = card;
    stage = 'question';
    shownAt = now();
    // The undone answer's time, and the time since, both go to this card's next answer.
    const was = undone.grades[0];
    cardSince = was && was.took != null ? was.at - was.took : shownAt;
    $('d-deck').textContent = current.deck;
    $('card-text').textContent = $('show-text').checked ? current.question : '';
    setScreen('Back one card · ⏭ answer', counts());
    saveDay();
    playQuestion(current);
    return undone;
  }
  function skipCurrent() {
    if (stage !== 'question' || !current) return;
    skip(current);
    carryFrom = cardSince || null; // a skipped card's time counts toward the next answer
    goNext();
  }

  function grade(rating) {
    answer(current, rating);
    playedThisDrive += 1;
    if (playedThisDrive % 25 === 0) log(timingSummary());
    goNext(); // straight on to the next question: no sound in between
  }

  // Keeps the screen from locking during a session when that setting (or walking mode) is on.
  // The browser lets go of it whenever the app is hidden.
  let wakeLock = null;
  async function keepScreenOn(on) {
    try {
      if (on && screenWanted() && navigator.wakeLock && !wakeLock) {
        wakeLock = await navigator.wakeLock.request('screen');
        wakeLock.addEventListener('release', () => { wakeLock = null; });
      } else if (!on && wakeLock) {
        await wakeLock.release();
        wakeLock = null;
      }
    } catch (err) { log(`screen can't stay on: ${err.message}`); }
  }
  const pressed = (kind, fn) => () => { if (session) session[kind] += 1; fn(); };

  async function startDrive() {
    refreshList(); // the app may have stayed open past Anki's rollover
    driving = true;
    clearTimeout(watchTimer); // no watching for Send to phone while studying
    holdScreen(false);
    driveStartedAt = now();
    carryFrom = null;
    session = { start: driveStartedAt, end: driveStartedAt, buttons: 0, screen: 0, keys: 0 };
    state.sessions = state.sessions || [];
    state.sessions.push(session);
    saveState();
    pressT = null; prevEnd = null; lastRec = null;
    playedThisDrive = 0;
    lastBlock = null;
    history.length = 0;
    backRun.n = 0;
    playSilence(); // must start from the Start tap: iOS only allows audio after a tap
    keepScreenOn(true);
    if (navigator.mediaSession) {
      navigator.mediaSession.setActionHandler('nexttrack', pressed('buttons', forward));
      navigator.mediaSession.setActionHandler('previoustrack', pressed('buttons', back));
      // Play/pause from a lock screen or headset: keep playing so the buttons stay connected.
      navigator.mediaSession.setActionHandler('play', () => player.paused && playSilence());
      navigator.mediaSession.setActionHandler('pause', () => setTimeout(() => player.paused && playSilence(), 300));
    }
    $('drive').classList.toggle('walk', walking());
    show('drive');
    setScreen('Getting the cards ready…');
    await loadForDrive();
    // Keep the audio running: if anything paused it, start it again.
    clearInterval(heartbeat);
    heartbeat = setInterval(() => {
      if (driving && player.paused) { log('audio was paused, restarting it'); player.play().catch(playFailed); }
    }, 5000);
    log(`drive started (app ${APP_VERSION})`);
    goNext();
  }
  function stopDrive() {
    unlockScreen(true);
    if (driving && playedThisDrive) log(timingSummary());
    driving = false;
    stage = 'idle';
    session = null;
    clearTimeout(waitTimer);
    clearInterval(heartbeat);
    clearTimeout(revealTimer);
    keepScreenOn(false);
    player.pause();
    memory.clear();
    show('home');
    showHome();
    runSync('after Stop'); // sends the answers; the list check is a tiny "unchanged" reply
    watchForComputer();
  }

  // ---------- On the screen: walking mode, remotes and keyboards ----------
  // The left button (and left half, and the "again" key) does what its label says: hear the
  // question again, Again, or, with no card up, go back a card. No double presses on screen.
  function leftAction() {
    if (stage === 'question') { markPress('b'); backRun.n = 0; repeatQuestion(); } else back();
  }
  function backACard() { markPress('b'); previousCard(); }
  function repeatAction() {
    markPress('b');
    if (stage === 'question') { backRun.n = 0; repeatQuestion(); } else if (stage === 'answer') playClip(current.a_audio);
  }
  const walking = () => $('walk-mode').checked;

  // Walking mode: the whole screen is two buttons, and a swipe to the right goes back a card.
  let touch = null;
  $('d-zones').addEventListener('pointerdown', (e) => { touch = { x: e.clientX, y: e.clientY }; });
  $('d-zones').addEventListener('pointercancel', () => { touch = null; });
  $('d-zones').addEventListener('pointerup', (e) => {
    if (!touch || !driving) return;
    const dx = e.clientX - touch.x;
    const dy = e.clientY - touch.y;
    touch = null;
    if (dx > 60 && Math.abs(dy) < dx) { pressed('screen', backACard)(); return; }
    if (Math.hypot(dx, dy) > 25) return; // a swipe some other way: not a tap
    const rect = $('d-zones').getBoundingClientRect();
    pressed('screen', e.clientX < rect.left + rect.width / 2 ? leftAction : forward)();
  });

  // ---------- Pocket lock ----------
  // Hold 🔒 for a moment: the screen goes black, a lock snaps shut, and touches do nothing, so
  // the phone can go in a pocket. Remote keys, headphones and car buttons keep working, and the
  // screen stays on (a remote's keys only reach the app on screen). Hold the lock to unlock.
  let locked = false;
  let lockTimers = [];
  const screenWanted = () => $('keep-awake').checked || walking() || locked;
  const later = (ms, fn) => lockTimers.push(setTimeout(fn, ms));
  function clearLockTimers() { lockTimers.forEach(clearTimeout); lockTimers = []; }
  function dimLockSoon() { $('lock').classList.remove('dim'); later(2500, () => locked && $('lock').classList.add('dim')); }
  function lockScreen() {
    if (locked || !driving) return;
    locked = true;
    clearLockTimers();
    const el = $('lock');
    el.classList.remove('hidden', 'closed', 'dim');
    $('lock-hint').textContent = 'Hold the lock to unlock';
    void el.offsetWidth; // start the fade from transparent
    el.classList.add('shown');
    later(380, () => el.classList.add('closed')); // the shackle snaps down
    later(400, () => navigator.vibrate?.(30));
    dimLockSoon();
    keepScreenOn(true);
    log('screen locked');
  }
  function unlockScreen(now = false) {
    if (!locked) return;
    locked = false;
    clearLockTimers();
    const el = $('lock');
    $('lock-hold').classList.remove('holding');
    el.classList.remove('dim', 'closed'); // the shackle springs open
    const gone = () => { el.classList.remove('shown'); later(350, () => el.classList.add('hidden')); };
    if (now) { el.classList.remove('shown'); el.classList.add('hidden'); } else later(380, gone);
    if (driving && !screenWanted()) keepScreenOn(false);
    log('screen unlocked');
  }
  const toggleLock = () => (locked ? unlockScreen() : lockScreen());
  // Press and hold: fn runs after ms unless the finger lifts or slides off first. A quick tap
  // calls tapped instead (a reminder to hold).
  function onHold(el, ms, fn, tapped) {
    let timer = null;
    const cancel = () => {
      if (timer === null) return false;
      clearTimeout(timer);
      timer = null;
      el.classList.remove('holding');
      return true;
    };
    el.addEventListener('pointerdown', (e) => {
      e.preventDefault();
      cancel();
      el.classList.add('holding');
      timer = setTimeout(() => { timer = null; el.classList.remove('holding'); fn(); }, ms);
    });
    el.addEventListener('pointerup', () => { if (cancel() && tapped) tapped(); });
    el.addEventListener('pointerleave', cancel);
    el.addEventListener('pointercancel', cancel);
    el.addEventListener('contextmenu', (e) => e.preventDefault());
  }
  onHold($('d-lock'), 800, lockScreen, () => {
    $('d-lock').classList.add('nudge');
    setTimeout(() => $('d-lock').classList.remove('nudge'), 1500);
  });
  onHold($('lock-hold'), 1200, () => unlockScreen());
  // A touch anywhere else on the lock screen does nothing but show how to unlock.
  for (const type of ['pointerdown', 'pointerup', 'click', 'touchstart', 'touchmove', 'contextmenu']) {
    $('lock').addEventListener(type, (e) => {
      if (e.target.closest('#lock-hold')) return;
      if (e.cancelable) e.preventDefault();
      e.stopPropagation();
      if (type === 'pointerdown' && locked) {
        $('lock-hint').textContent = 'Locked: hold the lock to unlock';
        dimLockSoon();
      }
    }, { passive: false });
  }
  $('lock-hold').addEventListener('pointerdown', () => locked && dimLockSoon());

  // Keys from a Bluetooth remote, page turner, keyboard, or a controller in keyboard mode (like
  // the 8BitDo Zero 2). Each action can have several keys. "Set up my remote" (under Remote on the
  // home screen) asks for each action in turn; "Keys now" lists and changes them one by one.
  // Phones only pass keys to the app on screen, so the screen has to stay on.
  const KEY_ACTIONS = [
    ['forward', 'Answer, then Good', 'Press the button you want for hearing the answer. Pressed again on the answer, it means Good.'],
    ['again', 'Again', 'Press the button you want for Again. On a question, it plays the question again.'],
    ['back', 'Back a card', 'Press the button you want for going back to the card before.'],
    ['repeat', 'Hear it again', 'Press the button you want for hearing the question or answer again, without grading.'],
    ['hard', 'Hard', 'Press the button you want for Hard. On a question, it plays the answer first. Many people only use Again and Good.'],
    ['easy', 'Easy', 'Press the button you want for Easy. On a question, it plays the answer first.'],
    ['lock', 'Lock the screen', 'Press the button you want for locking and unlocking the screen, so the phone can go in a pocket.'],
  ];
  const DEFAULT_KEYS = { forward: ['g', ' ', 'arrowright', 'pagedown', 'enter'], again: ['j', '1', 'arrowleft', 'pageup'], back: ['k', 'z', 'backspace'], repeat: ['h', 'r'], hard: [], easy: [], lock: ['l'] };
  // Hard and Easy only when the computer that made the list can apply them (add-on from December 2026).
  const canGrade = (rating) => (list?.ratings || rawList?.ratings || [1, 3]).includes(rating);
  const actionsInUse = () => KEY_ACTIONS.filter(([a]) => (a !== 'hard' || canGrade(2)) && (a !== 'easy' || canGrade(4)));
  function gradeAs(rating) {
    return () => {
      if (!canGrade(rating)) return;
      markPress('f');
      if (stage === 'question') reveal();
      else if (stage === 'answer') grade(rating);
    };
  }
  const KEY_DO = { forward, again: leftAction, back: backACard, repeat: repeatAction, hard: gradeAs(2), easy: gradeAs(4), lock: toggleLock };
  let keyMap = (() => {
    try { return { ...DEFAULT_KEYS, ...JSON.parse(localStorage.getItem('keys') || '{}') }; } catch { return { ...DEFAULT_KEYS }; }
  })();
  let capturing = null; // the action waiting for its new key
  const keyName = (k) => ({ ' ': 'Space', arrowright: '→', arrowleft: '←', arrowup: '↑', arrowdown: '↓', pagedown: 'Page Down',
    pageup: 'Page Up', enter: 'Enter', backspace: 'Backspace', escape: 'Esc' }[k] || (k.length === 1 ? k.toUpperCase() : k));
  const actionLabel = (a) => KEY_ACTIONS.find(([x]) => x === a)[1];
  function saveKeys() {
    try { localStorage.setItem('keys', JSON.stringify(keyMap)); } catch { /* the defaults still work */ }
    renderKeys();
  }
  function renderKeys() {
    $('key-rows').innerHTML = actionsInUse().map(([action, label]) => `<div class="keyrow"><span>${esc(label)}</span><div class="keys">${
      keyMap[action].map((k) => `<button class="key" data-action="${action}" data-key="${esc(k)}" title="Remove">${esc(keyName(k))} ×</button>`).join('')
    }<button class="key add" data-add="${action}">${capturing === action ? 'Press a key…' : '+ Add'}</button></div></div>`).join('');
  }
  $('key-rows').addEventListener('click', (e) => {
    const b = e.target.closest('button');
    if (!b) return;
    if (b.dataset.add) { capturing = capturing === b.dataset.add ? null : b.dataset.add; renderKeys(); return; }
    keyMap[b.dataset.action] = keyMap[b.dataset.action].filter((k) => k !== b.dataset.key);
    saveKeys();
  });
  $('keys-reset').addEventListener('click', () => { keyMap = { ...DEFAULT_KEYS }; capturing = null; saveKeys(); });
  $('keys-panel').addEventListener('toggle', () => { if (!$('keys-panel').open) closeRemoteSetup(); renderKeys(); });

  // "Set up my remote": one action at a time, press its button or skip it, then Save.
  let setup = null; // { steps: [[action, label, hint]], i, keys: {action: key|null}, timer }
  function showSetupPart(part) {
    for (const id of ['keys-main', 'remote-setup', 'remote-done']) $(id).classList.toggle('hidden', id !== part);
  }
  function startRemoteSetup() {
    capturing = null;
    setup = { steps: actionsInUse(), i: 0, keys: {}, timer: null };
    showSetupPart('remote-setup');
    showSetupStep();
  }
  function showSetupStep() {
    clearTimeout(setup.timer);
    if (setup.i >= setup.steps.length) { showSetupSummary(); return; }
    const [, label, hint] = setup.steps[setup.i];
    $('rs-step').textContent = `Step ${setup.i + 1} of ${setup.steps.length}`;
    $('rs-title').textContent = label;
    $('rs-hint').textContent = hint;
    $('rs-heard').textContent = 'Waiting for a press…';
    $('rs-heard').classList.remove('used');
    $('rs-back').disabled = setup.i === 0;
    $('rs-nothing').classList.add('hidden');
    setup.timer = setTimeout(() => $('rs-nothing').classList.remove('hidden'), 10000);
  }
  function setupKey(k) {
    if (setup.done) return;
    const [action] = setup.steps[setup.i];
    const taken = Object.keys(setup.keys).find((a) => a !== action && setup.keys[a] === k);
    if (taken) {
      $('rs-heard').innerHTML = `<b>${esc(keyName(k))}</b> is already ${esc(actionLabel(taken))}. Press another button, or tap “I don't use this”.`;
      $('rs-heard').classList.remove('used');
      return;
    }
    setup.keys[action] = k;
    $('rs-heard').innerHTML = `✓ <b>${esc(keyName(k))}</b>`;
    $('rs-heard').classList.add('used');
    setup.done = true; // ignore more presses until the next step shows
    setTimeout(() => { if (!setup) return; setup.done = false; setup.i += 1; showSetupStep(); }, 700);
  }
  function showSetupSummary() {
    showSetupPart('remote-done');
    $('rs-summary').innerHTML = setup.steps.map(([a, label]) => `<div class="stat"><span>${esc(label)}</span>${
      setup.keys[a] ? `<b>${esc(keyName(setup.keys[a]))}</b>` : '<b class="off">Not used</b>'}</div>`).join('');
    $('rs-no-forward').classList.toggle('hidden', !!setup.keys.forward);
  }
  function closeRemoteSetup() {
    if (setup) clearTimeout(setup.timer);
    setup = null;
    showSetupPart('keys-main');
  }
  $('remote-setup-start').addEventListener('click', startRemoteSetup);
  $('rs-skip').addEventListener('click', () => { if (!setup || setup.done) return; delete setup.keys[setup.steps[setup.i][0]]; setup.i += 1; showSetupStep(); });
  $('rs-back').addEventListener('click', () => { if (!setup || setup.i === 0) return; setup.i -= 1; showSetupStep(); });
  $('rs-cancel').addEventListener('click', closeRemoteSetup);
  $('rs-done-cancel').addEventListener('click', closeRemoteSetup);
  $('rs-again').addEventListener('click', startRemoteSetup);
  $('rs-save').addEventListener('click', () => {
    // The remote's buttons replace the keys of every action asked about; Hard and Easy stay as
    // they were when the list doesn't offer them yet.
    for (const [a] of setup.steps) keyMap[a] = setup.keys[a] ? [setup.keys[a]] : [];
    closeRemoteSetup();
    saveKeys();
    $('keys-now').open = true;
    log(`remote set up: ${Object.entries(keyMap).filter(([, ks]) => ks.length).map(([a, ks]) => `${a} ${ks.join('/')}`).join(', ')}`);
  });

  document.addEventListener('keydown', (e) => {
    const k = e.key.toLowerCase();
    if (setup && !$('remote-setup').classList.contains('hidden')) {
      if (e.repeat || ['shift', 'control', 'alt', 'meta', 'unidentified'].includes(k)) return;
      e.preventDefault();
      setupKey(k);
      return;
    }
    if (capturing) {
      e.preventDefault();
      if (k !== 'escape') { // Esc cancels
        for (const action of Object.keys(keyMap)) keyMap[action] = keyMap[action].filter((x) => x !== k);
        keyMap[capturing].push(k);
      }
      capturing = null;
      saveKeys();
      return;
    }
    const action = actionsInUse().map(([a]) => a).find((a) => keyMap[a].includes(k));
    // Trying a remote: with Remote open (and no session), show what each button sends and what
    // it would do, without doing it.
    if (!driving && $('keys-panel').open) {
      if (action || k.length === 1 || /^(arrow|page|enter|backspace|escape|tab|home|end|f\d)/.test(k)) e.preventDefault();
      const label = action ? actionLabel(action) : 'not used (Set up my remote, or + Add, to use it)';
      $('key-test').innerHTML = `<b>${esc(keyName(k))}</b> → ${esc(label)}`;
      $('key-test').classList.toggle('used', !!action);
      return;
    }
    if (!driving || e.repeat || e.metaKey || e.altKey) return;
    if (!action) return;
    e.preventDefault();
    pressed('keys', KEY_DO[action])();
  });

  // ---------- Storage ----------
  async function renderStorage() {
    const cap = audioCap();
    // Non-breaking spaces: on a small phone the label wraps, not "of 1 GB".
    $('h-storage').textContent = (`${Math.round(audioBytes() / 1e6)} MB`
      + (cap === Infinity ? '' : ` of ${cap >= 1e9 ? `${cap / 1e9} GB` : `${Math.round(cap / 1e6)} MB`}`)).replace(/ /g, '\u00a0');
    // Whether the browser has marked this app's storage as one to keep (navigator.storage.persist).
    // If not, the phone may delete the audio when it runs low on space, which is normal for web
    // apps and harmless: the computer sends missing audio again. checkAudioKept notes when it happened.
    const kept = await navigator.storage?.persisted?.().catch(() => null);
    const lost = (localStorage.getItem('clipsMissing') || '').match(/^(.+): (\d+) clips$/);
    const lostNote = lost ? ` It last deleted some on ${lost[1]} (${Number(lost[2]).toLocaleString()} clips).`
      : kept === false ? " It hasn't so far." : '';
    $('h-kept').innerHTML = '<b>If the phone runs low on space:</b> ' + (kept === true
      ? '<span class="ok">✓</span> it keeps this audio.'
      : (kept === false ? 'it may delete this audio, as phones can with web apps.'
        : "this phone doesn't say whether it keeps this audio.")
        + `${lostNote} To get it back, press Send to phone in Anki with this screen open.`);
  }
  $('audio-limit').addEventListener('change', async () => {
    localStorage.setItem('audioLimit', $('audio-limit').value);
    if (list) await tidyAudio(); // a lower limit takes effect now
    renderStorage();
  });

  // ---------- Is the phone keeping the audio? ----------
  // Phones may delete a web app's stored data when space runs low. If clips go missing between
  // two openings (and Clear audio wasn't used), say so in the log.
  function noteClipCount() { try { localStorage.setItem('clipCount', String(audioReady.size)); } catch { /* only a check */ } }
  async function checkAudioKept() {
    const before = Number(localStorage.getItem('clipCount') || 0);
    if (before && audioReady.size < before) {
      log(`audio: ${before - audioReady.size} of ${before} clips went missing since the app was last open (the phone removed them)`);
      try {
        localStorage.setItem('clipsMissing', `${new Date().toLocaleDateString([], { month: 'short', day: 'numeric' })}: ${before - audioReady.size} clips`);
      } catch { /* only a note */ }
    }
    const kept = await navigator.storage?.persisted?.().catch(() => null);
    if (kept === false) log("audio: the phone may remove this app's audio when space runs low (storage isn't marked as kept)");
    noteClipCount();
  }

  // ---------- Startup ----------
  async function init() {
    $('app-version').textContent = String(APP_VERSION);
    checkForUpdate(); // before anything else, so even an unpaired phone gets a new version
    const speedSaved = localStorage.getItem('speed');
    if (speedSaved) $('speed').value = speedSaved;
    $('speed-val').textContent = Number($('speed').value).toFixed(1);
    $('d-speed').textContent = `${Number($('speed').value).toFixed(1)}×`;
    $('audio-limit').value = localStorage.getItem('audioLimit') || '2000';
    $('show-text').checked = localStorage.getItem('showText') === '1';
    $('auto-answer').checked = localStorage.getItem('autoAnswer') === '1';
    $('answer-secs').value = localStorage.getItem('answerSecs') || '8';
    $('keep-awake').checked = localStorage.getItem('keepAwake') === '1';
    $('walk-mode').checked = localStorage.getItem('walkMode') === '1';
    renderKeys();

    // Pairing link from the add-on's QR code: #pair=<secret> (never sent to any server).
    // A Home Screen app on iPhone gets its own storage, separate from Safari's, so in Safari the
    // code stays in the address: "Add to Home Screen" then saves it, and the Home Screen app
    // pairs itself when it first opens.
    const m = location.hash.match(/pair=([A-Za-z0-9_-]{40,})/);
    if (m) {
      const old = await DB.get('kv', 'pairing');
      if (old && old !== m[1]) {
        await DB.clear('audio');
        for (const key of ['list', 'state', 'sync', 'clipMeta', 'fetched', 'haveSent']) await DB.del('kv', key);
      }
      await DB.set('kv', 'pairing', m[1]);
      if (!old || old !== m[1]) log('paired with this laptop');
    }
    $('add-home').classList.toggle('hidden', standalone || !m);
    $('add-home-ios').classList.toggle('hidden', !isIOS);
    $('add-home-android').classList.toggle('hidden', isIOS);
    const code = await DB.get('kv', 'pairing');
    if (!code) { show('unpaired'); return; }
    // Ask the browser to keep our cards and audio even when storage gets tight.
    navigator.storage?.persist?.().catch(() => {});
    keys = await makeKeys(code);
    rawList = (await DB.get('kv', 'list')) || null;
    list = rollList(rawList);
    audioReady = new Set(await DB.keys('audio'));
    clipMeta = (await DB.get('kv', 'clipMeta')) || {};
    synced = { ...synced, ...((await DB.get('kv', 'sync')) || {}) };
    await loadState();
    showHome();
    log(`app version ${APP_VERSION} started`);
    await checkAudioKept();
    syncIfNeeded('opened');
    watchForComputer();
  }

  $('start').addEventListener('click', startDrive);
  $('sync').addEventListener('click', tapSync);
  $('clear-audio').addEventListener('click', async () => {
    if (!confirm(`Delete the audio stored on this phone (${Math.round(audioBytes() / 1e6)} MB)? `
      + 'Your cards and answers stay. To get the audio back, press Send to phone in Anki with this screen open, ideally on Wi-Fi.')) return;
    await DB.clear('audio');
    for (const key of ['clipMeta', 'haveSent']) await DB.del('kv', key);
    audioReady = new Set();
    clipMeta = {};
    noteClipCount();
    synced.cleared = true;
    await saveSync();
    log('audio cleared from this phone');
    showHome();
  });
  $('intro-done').addEventListener('click', () => { localStorage.setItem('introDone', '1'); showHome(); window.scrollTo(0, 0); });
  $('show-intro').addEventListener('click', () => { localStorage.removeItem('introDone'); showHome(); window.scrollTo(0, 0); });

  // ---------- Report a problem ----------
  // The user's own words, plus what helps find the cause. Never card text (the log has card
  // numbers only) and never the pairing code: only the start of the box's name, which matches the
  // computer's reports and can't be used to read or write anything.
  async function problemReport() {
    const settings = {};
    for (const el of document.querySelectorAll('#home input[id], #home select[id]')) {
      if (el.closest('#report')) continue;
      settings[el.id] = el.type === 'checkbox' ? el.checked : el.value;
    }
    let storage = null;
    try { const e = await navigator.storage.estimate(); storage = { used_mb: Math.round(e.usage / 1e6), quota_mb: Math.round(e.quota / 1e6) }; } catch { /* not offered */ }
    let persisted = null;
    try { persisted = await navigator.storage.persisted(); } catch { /* not offered */ }
    const d = state ? dayStats() : null;
    return {
      message: $('report-text').value.trim(),
      contact: $('report-contact').value.trim(),
      from: 'phone',
      sent: new Date().toString(),
      app: APP_VERSION,
      phone: { agent: navigator.userAgent, platform: navigator.platform, ios: isIOS, home_screen_app: standalone,
        screen: `${screen.width}x${screen.height}`, online: navigator.onLine, touch: navigator.maxTouchPoints },
      phone_pairing: keys ? keys.box.slice(0, 8) : null,
      settings: { ...settings, keys: keyMap, audioLimit: localStorage.getItem('audioLimit') },
      list: list ? { cards: list.cards.length, made_at: list.made_at, anki_today: list.anki_today, pending: list.pending || 0,
        ratings: list.ratings || null } : null,
      today: state ? { day: state.day, answers: d.answers, cards: d.cards, minutes: d.mins, sessions: d.sessions.length,
        unsent: unsent(), done: Object.keys(state.done || {}).length, learning: Object.keys(state.learning || {}).length } : null,
      habits: studyHabits(),
      audio: { clips: audioReady.size, storage, persisted },
      timing: (state?.timing || []).slice(-200),
      log: logLines.slice(-200),
    };
  }
  $('report-open').addEventListener('click', () => {
    $('report').classList.toggle('hidden');
    if (!$('report').classList.contains('hidden')) $('report-text').focus();
  });
  $('report-see').addEventListener('click', async (e) => {
    e.preventDefault();
    const pre = $('report-preview');
    pre.classList.toggle('hidden');
    if (!pre.classList.contains('hidden')) pre.textContent = JSON.stringify(await problemReport(), null, 2);
  });
  $('report-send').addEventListener('click', async () => {
    const status = $('report-status');
    if (!$('report-text').value.trim()) { status.textContent = 'Please describe what happened first: that\'s the most useful part.'; return; }
    const report = await problemReport();
    let body = JSON.stringify(report);
    while (body.length > 90000 && report.log.length) { report.log = report.log.slice(50); report.timing = report.timing.slice(50); body = JSON.stringify(report); }
    $('report-send').disabled = true;
    status.textContent = 'Sending…';
    try {
      // A plain-text POST: no CORS preflight, like the other phone uploads.
      const r = await fetch(`${RELAY}/report`, { method: 'POST', body, signal: timeout() });
      if (r.status === 429) throw new Error('too many reports from here today');
      if (r.status === 404) throw new Error('the server doesn\'t take reports yet');
      if (!r.ok) throw new Error(`the server answered ${r.status}`);
      const { id } = await r.json();
      status.textContent = `Sent: thank you! It's report number ${id}.`;
      $('report-text').value = '';
      $('report-preview').classList.add('hidden');
      log(`problem report ${id} sent`);
    } catch (err) {
      const offline = err.name === 'AbortError' || err.name === 'TypeError';
      status.textContent = `Couldn't send it (${offline ? 'no connection?' : err.message}). Your words are kept here: try again ${offline ? 'when you\'re online' : 'later'}.`;
    } finally {
      $('report-send').disabled = false;
    }
  });
  $('d-fwd').addEventListener('click', pressed('screen', forward));
  $('d-back').addEventListener('click', pressed('screen', leftAction));
  $('d-prev').addEventListener('click', pressed('screen', backACard));
  $('d-skip').addEventListener('click', pressed('screen', () => {
    if (stage !== 'question' || !confirm("Skip this card in Audio Review from now on? (It doesn't work as audio.) It stays due in Anki as normal.")) return;
    markPress('b');
    skipCurrent();
  }));
  $('d-stop').addEventListener('click', stopDrive);
  $('keep-awake').addEventListener('change', () => {
    localStorage.setItem('keepAwake', $('keep-awake').checked ? '1' : '0');
    if (driving) keepScreenOn(screenWanted());
  });
  $('walk-mode').addEventListener('change', () => localStorage.setItem('walkMode', $('walk-mode').checked ? '1' : '0'));
  // − and + in a session nudge the same speed setting (the clip just plays faster or slower).
  function nudgeSpeed(step) {
    $('speed').value = String(Math.min(2, Math.max(0.8, Math.round((speed() + step) * 10) / 10)));
    $('speed').dispatchEvent(new Event('input'));
  }
  $('d-slower').addEventListener('click', () => nudgeSpeed(-0.1));
  $('d-faster').addEventListener('click', () => nudgeSpeed(0.1));
  $('speed').addEventListener('input', () => {
    $('d-speed').textContent = `${Number($('speed').value).toFixed(1)}×`;
    $('speed-val').textContent = Number($('speed').value).toFixed(1);
    localStorage.setItem('speed', $('speed').value);
    if (!player.loop) player.playbackRate = speed();
  });
  $('show-text').addEventListener('change', () => localStorage.setItem('showText', $('show-text').checked ? '1' : '0'));
  $('auto-answer').addEventListener('change', () => localStorage.setItem('autoAnswer', $('auto-answer').checked ? '1' : '0'));
  $('answer-secs').addEventListener('change', () => {
    $('answer-secs').value = String(answerSecs());
    localStorage.setItem('answerSecs', $('answer-secs').value);
  });
  $('clear-today').addEventListener('click', async () => {
    if (!confirm("Reset today's progress on this phone? Grades not yet uploaded will be lost.")) return;
    state = freshState(ankiDay());
    await saveState();
    showHome();
  });
  $('unpair').addEventListener('click', async () => {
    if (!confirm('Unpair this phone? Its downloaded cards and audio are deleted. You can pair again by scanning the QR code in Anki.')) return;
    await DB.clear('audio'); await DB.clear('kv');
    keys = null; rawList = null; list = null; state = null; audioReady = new Set(); clipMeta = {};
    synced = { at: 0, day: -1, stamp: null, cleared: false };
    show('unpaired');
  });
  // A new version of the app: GitHub Pages lets a phone keep the page for 10 minutes, and a Home
  // Screen app can hold on to it longer. On opening (never during a session), ask for the page
  // past any cache and, if it names a newer app.js, load it. One small request to GitHub, at most
  // every 10 minutes; nothing to do with the relay.
  let updateCheckedAt = 0;
  async function checkForUpdate() {
    if (driving || !navigator.onLine || Date.now() - updateCheckedAt < 600000) return;
    updateCheckedAt = Date.now();
    try {
      const page = await (await fetch(location.pathname, { cache: 'no-cache' })).text();
      const latest = Number((page.match(/app\.js\?v=(\d+)/) || [])[1]);
      if (!(latest > APP_VERSION)) return;
      if (sessionStorage.getItem('updatedTo') === String(latest)) return; // tried once: don't loop
      sessionStorage.setItem('updatedTo', String(latest));
      log(`app version ${latest} is out: loading it`);
      location.reload();
    } catch { /* offline or GitHub unreachable: try next time */ }
  }

  document.addEventListener('visibilitychange', () => {
    if (document.visibilityState !== 'visible') return;
    if (!driving) { checkForUpdate(); refreshList(); showHome(); syncIfNeeded('opened'); watchForComputer(); return; }
    if (player.paused) player.play().catch(playFailed);
    keepScreenOn(true);
  });
  window.addEventListener('online', () => { offline = false; if (gradesWaiting() && !driving) uploadGrades(); else renderSync(); });

  // Lets a desktop browser simulate the buttons and the clock while testing.
  window.carReviewTest = {
    forward, back, previousCard, next: () => goNext(), advance: (ms) => { clockOffset += ms; },
    start: startDrive, stop: stopDrive, get locked() { return locked; }, estimateLeft, studyHabits,
    timingSummary, dayStats, measureQuiet, get clipMeta() { return clipMeta; }, get stage() { return stage; }, get current() { return current; }, get state() { return state; }, get list() { return list; },
  };

  init().catch((err) => { log(`startup error: ${err.message}`); show('home'); });
})();
