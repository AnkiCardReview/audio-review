// Screenshots of the phone app at phone size, in light and dark, for checking a design change.
//
//   node tools/phone_screens.mjs [--out folder] [--screens home,drive] [--size 375x812] [--iphone] [--offline]
//
// Serves docs/ itself, drives a headless Chrome or Edge through its DevTools protocol (which can
// emulate a 375 px phone; a headless window alone can't go below ~500 px), and saves PNGs.
// The relay is a quiet stand-in served here (--offline: none, as with no signal).
// Paired screens use a made-up pairing and made-up cards ("Medicine", "Pharmacology") with
// silent clips. Audio is muted, and every address outside this computer is blocked, so it never
// reaches the relay or GitHub (whose newer app.js would otherwise replace the local one).
// Needs Node 22+ (built-in WebSocket) and Chrome or Edge; CHROME=<path> picks another browser.

import http from "node:http";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { spawn } from "node:child_process";
import { fileURLToPath } from "node:url";

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const DOCS = path.join(ROOT, "docs");
const SCREENS = {
  unpaired: "first open, before pairing",
  intro: "the short guide shown once after pairing",
  home: "the main screen, as it first appears",
  "home-full": "the main screen scrolled through, every section opened",
  receiving: "the main screen while Send to phone hands audio over",
  drive: "playing: a question",
  "drive-answer": "playing: its answer",
  storage: "the Storage panel, opened",
  report: "More ▸ Report a problem, filled in with made-up words",
};

const args = process.argv.slice(2);
const opt = (name, fallback) => {
  const i = args.indexOf(`--${name}`);
  return i >= 0 ? args[i + 1] : fallback;
};
if (args.includes("--help")) {
  console.log("Screens: " + Object.entries(SCREENS).map(([k, v]) => `\n  ${k}: ${v}`).join(""));
  console.log("\nOptions: --out <folder> (default local/screens), --screens a,b, --size 375x812, --iphone, --scheme dark|light|light,dark, --offline (no connection)");
  process.exit(0);
}
const OUT = path.resolve(opt("out", path.join(ROOT, "local", "screens")));
const WANT = (opt("screens", Object.keys(SCREENS).join(","))).split(",").map((s) => s.trim()).filter(Boolean);
const [WIDTH, HEIGHT] = opt("size", "375x812").split("x").map(Number);
// The app has one (dark) colour set; --scheme light,dark checks both if a light theme is added.
const SCHEMES = opt("scheme", "dark").split(",");
const OFFLINE = args.includes("--offline");
const UA = args.includes("--iphone")
  ? "Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.0 Mobile/15E148 Safari/604.1"
  : "Mozilla/5.0 (Linux; Android 14; Pixel 8) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Mobile Safari/537.36";
for (const s of WANT) if (!SCREENS[s]) { console.error(`Unknown screen "${s}". Known: ${Object.keys(SCREENS).join(", ")}`); process.exit(2); }

// ---- docs/ over http (the app needs http for IndexedDB and its service worker-free fetches)
const TYPES = { ".html": "text/html", ".js": "text/javascript", ".mjs": "text/javascript", ".css": "text/css",
  ".json": "application/json", ".png": "image/png", ".jpg": "image/jpeg", ".svg": "image/svg+xml",
  ".mp3": "audio/mpeg", ".webmanifest": "application/manifest+json", ".ico": "image/x-icon" };
const server = http.createServer((req, res) => {
  // A quiet stand-in relay: nothing new to download, every upload accepted.
  if (req.url.startsWith("/relay/")) {
    if (req.method === "GET") { res.writeHead(404, { "Content-Type": "application/json" }); return res.end('{"error":"not found"}'); }
    req.resume();
    res.writeHead(200, { "Content-Type": "application/json" });
    return res.end(JSON.stringify({ ok: true, updated: Date.now(), deleted: 0 }));
  }
  if (req.url === "/seed") { res.writeHead(200, { "Content-Type": "text/html" }); return res.end("<!doctype html><title>seed</title>"); }
  const rel = decodeURIComponent(new URL(req.url, "http://x").pathname).replace(/^\/+/, "") || "index.html";
  const file = path.join(DOCS, rel);
  if (!file.startsWith(DOCS) || !fs.existsSync(file) || fs.statSync(file).isDirectory()) { res.writeHead(404); return res.end(); }
  res.writeHead(200, { "Content-Type": TYPES[path.extname(file)] || "application/octet-stream", "Cache-Control": "no-store" });
  fs.createReadStream(file).pipe(res);
});
await new Promise((r) => server.listen(0, "127.0.0.1", r));
// localhost, not 127.0.0.1: the app only takes a test relay (localStorage.relayUrl) on localhost.
const ORIGIN = `http://localhost:${server.address().port}`;

// ---- the browser
function findBrowser() {
  const candidates = process.env.CHROME ? [process.env.CHROME] : {
    win32: ["C:/Program Files/Google/Chrome/Application/chrome.exe", "C:/Program Files (x86)/Google/Chrome/Application/chrome.exe",
      "C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe", "C:/Program Files/Microsoft/Edge/Application/msedge.exe"],
    darwin: ["/Applications/Google Chrome.app/Contents/MacOS/Google Chrome", "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge"],
  }[process.platform] || ["/usr/bin/google-chrome", "/usr/bin/chromium", "/usr/bin/chromium-browser"];
  const found = candidates.find((p) => fs.existsSync(p));
  if (!found) { console.error("No Chrome or Edge found; set CHROME=<path to the browser>."); process.exit(2); }
  return found;
}
const profile = fs.mkdtempSync(path.join(os.tmpdir(), "phone-screens-"));
const browser = spawn(findBrowser(), ["--headless=new", "--remote-debugging-port=0", `--user-data-dir=${profile}`,
  "--host-resolver-rules=MAP localhost 127.0.0.1", "--no-first-run", "--no-default-browser-check", "--mute-audio", "--disable-gpu", "--hide-scrollbars", "about:blank"],
  { stdio: ["ignore", "ignore", "pipe"] });
const wsUrl = await new Promise((resolve, reject) => {
  let text = "";
  const timer = setTimeout(() => reject(new Error("the browser didn't start")), 20000);
  browser.stderr.on("data", (d) => {
    text += d;
    const m = text.match(/DevTools listening on (ws:\/\/\S+)/);
    if (m) { clearTimeout(timer); resolve(m[1]); }
  });
});
const debugPort = new URL(wsUrl).port;
const pages = await (await fetch(`http://127.0.0.1:${debugPort}/json/list`)).json();
const ws = new WebSocket(pages.find((p) => p.type === "page").webSocketDebuggerUrl);
await new Promise((r) => ws.addEventListener("open", r, { once: true }));
let nextId = 0;
const waiting = new Map();
ws.addEventListener("message", (e) => {
  const msg = JSON.parse(e.data);
  if (msg.id && waiting.has(msg.id)) {
    const { resolve, reject } = waiting.get(msg.id);
    waiting.delete(msg.id);
    msg.error ? reject(new Error(`${msg.error.message} ${msg.error.data || ""}`)) : resolve(msg.result);
  }
});
const cdp = (method, params = {}) => new Promise((resolve, reject) => {
  const id = ++nextId;
  waiting.set(id, { resolve, reject });
  ws.send(JSON.stringify({ id, method, params }));
});
const evaluate = async (expression) => {
  const r = await cdp("Runtime.evaluate", { expression, awaitPromise: true, returnByValue: true });
  if (r.exceptionDetails) throw new Error(r.exceptionDetails.exception?.description || r.exceptionDetails.text);
  return r.result.value;
};
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
async function until(expression, what, ms = 10000) {
  const end = Date.now() + ms;
  while (Date.now() < end) { if (await evaluate(expression).catch(() => false)) return; await sleep(100); }
  throw new Error(`timed out waiting for ${what}`);
}

await cdp("Page.enable");
await cdp("Runtime.enable");
const pageErrors = [];
ws.addEventListener("message", (e) => {
  const msg = JSON.parse(e.data);
  if (msg.method === "Runtime.exceptionThrown") pageErrors.push(msg.params.exceptionDetails.exception?.description || msg.params.exceptionDetails.text);
});
// Only this computer: no relay, no GitHub update check, nothing else.
await cdp("Fetch.enable", { patterns: [{ urlPattern: "*" }] });
ws.addEventListener("message", (e) => {
  const msg = JSON.parse(e.data);
  if (msg.method !== "Fetch.requestPaused") return;
  const local = msg.params.request.url.startsWith(ORIGIN);
  cdp(local ? "Fetch.continueRequest" : "Fetch.failRequest", local ? { requestId: msg.params.requestId }
    : { requestId: msg.params.requestId, errorReason: "BlockedByClient" }).catch(() => {});
});
await cdp("Emulation.setUserAgentOverride", { userAgent: UA });
await cdp("Page.addScriptToEvaluateOnNewDocument", { source: `
  (() => {
    const play = HTMLMediaElement.prototype.play;
    HTMLMediaElement.prototype.play = function () { this.muted = true; return play.call(this); };
    try { localStorage.setItem('relayUrl', ${JSON.stringify(OFFLINE ? "http://127.0.0.1:9/v1" : "RELAY")}.replace('RELAY', location.origin + '/relay/v1')); } catch {}
  })();` });

// ---- made-up data: a pairing and a list of cards, as the add-on would send them
function demoList() {
  const now = Math.floor(Date.now() / 1000);
  const decks = ["Medicine", "Pharmacology"];
  const cards = [
    ["The most common cause of community-acquired pneumonia is ___.", "Streptococcus pneumoniae"],
    ["First-line treatment for uncomplicated hypertension in most adults is a thiazide, an ACE inhibitor, an ARB or a ___.", "calcium channel blocker"],
    ["Kussmaul breathing is deep, rapid breathing seen in ___.", "metabolic acidosis, as in diabetic ketoacidosis"],
    ["The antidote for warfarin is ___.", "vitamin K, with prothrombin complex concentrate when bleeding"],
    ["Metformin's main serious side effect is ___.", "lactic acidosis"],
    ["Beta blockers can mask the warning signs of ___.", "hypoglycemia"],
  ].map(([q, a], i) => ({
    cid: 1700000000000 + i, nid: 1600000000000 + i, block: i < 3 ? 0 : 1, deck: decks[i < 3 ? 0 : 1], kind: "review",
    due_day: 900, due_at: null, again_secs: 600, hard_secs: null, good_secs: null, easy_secs: null,
    learn_steps: [60, 600], relearn_steps: [600], remaining_steps: null, is_relearning: false,
    question: q, answer: a, q_audio: `demo-q${i}`, a_audio: `demo-a${i}`,
  }));
  return {
    version: 1, made_at: now - 3600, col_mod: (now - 7200) * 1000, anki_today: 900, next_day_at: now + 12 * 3600,
    learn_ahead_secs: 1200, voice: "demo", ratings: [1, 2, 3, 4], blocks: decks, review_limits: [9999, 9999],
    cards, skipped: {},
    announce: { blocks: decks.map((d, i) => ({ text: `${d} done.`, audio: `demo-done${i}` })), end: { text: "All decks done.", audio: "demo-end" } },
  };
}
const seed = (introDone, extra = {}) => `(async () => {
  const list = ${JSON.stringify({ ...demoList(), ...extra })};
  // A short silent WAV for every clip, so cards count as ready offline.
  const rate = 8000, n = rate / 2, buf = new ArrayBuffer(44 + n * 2), v = new DataView(buf);
  const str = (o, s) => [...s].forEach((c, i) => v.setUint8(o + i, c.charCodeAt(0)));
  str(0, 'RIFF'); v.setUint32(4, 36 + n * 2, true); str(8, 'WAVEfmt '); v.setUint32(16, 16, true); v.setUint16(20, 1, true);
  v.setUint16(22, 1, true); v.setUint32(24, rate, true); v.setUint32(28, rate * 2, true); v.setUint16(32, 2, true);
  v.setUint16(34, 16, true); str(36, 'data'); v.setUint32(40, n * 2, true);
  const clip = new Blob([buf], { type: 'audio/wav' });
  const names = [...list.cards.flatMap((c) => [c.q_audio, c.a_audio]), ...list.announce.blocks.map((a) => a.audio), list.announce.end.audio];
  const db = await new Promise((res, rej) => { const r = indexedDB.open('car-review', 1);
    r.onupgradeneeded = () => { r.result.createObjectStore('kv'); r.result.createObjectStore('audio'); };
    r.onsuccess = () => res(r.result); r.onerror = () => rej(r.error); });
  const put = (store, key, value) => new Promise((res, rej) => { const tx = db.transaction(store, 'readwrite');
    tx.objectStore(store).put(value, key); tx.oncomplete = res; tx.onerror = () => rej(tx.error); });
  await put('kv', 'pairing', 'demo0pairing0code0made0up0for0screenshots0only0000');
  await put('kv', 'list', list);
  for (const name of names) await put('audio', name, clip);
  db.close();
  ${introDone ? "localStorage.setItem('introDone', '1');" : "localStorage.removeItem('introDone');"}
  return true;
})()`;

async function open(paired, introDone = true, extra = {}) {
  await cdp("Storage.clearDataForOrigin", { origin: ORIGIN, storageTypes: "all" });
  if (paired) {
    await cdp("Page.navigate", { url: `${ORIGIN}/seed` });
    await sleep(300);
    await evaluate(seed(introDone, extra));
  }
  await cdp("Page.navigate", { url: `${ORIGIN}/index.html` });
  await until("document.readyState === 'complete'", "the page to load");
}
const visible = (id) => `!!document.getElementById('${id}') && !document.getElementById('${id}').classList.contains('hidden')`;

async function shot(name, full = false) {
  await sleep(400); // fonts and transitions
  let params = { format: "png" };
  if (full) {
    const h = await evaluate("Math.ceil(document.documentElement.scrollHeight)");
    params = { ...params, captureBeyondViewport: true, clip: { x: 0, y: 0, width: WIDTH, height: h, scale: 1 } };
  }
  const { data } = await cdp("Page.captureScreenshot", params);
  const file = path.join(OUT, `${name}.png`);
  fs.writeFileSync(file, Buffer.from(data, "base64"));
  return file;
}

fs.mkdirSync(OUT, { recursive: true });
const saved = [];
const problems = [];
try {
  for (const scheme of SCHEMES) {
    await cdp("Emulation.setDeviceMetricsOverride", { width: WIDTH, height: HEIGHT, deviceScaleFactor: 2, mobile: true });
    await cdp("Emulation.setEmulatedMedia", { features: [{ name: "prefers-color-scheme", value: scheme }] });
    for (const screen of WANT) {
      try {
        if (screen === "unpaired") {
          await open(false); await until(visible("unpaired"), "the pairing screen");
          saved.push(await shot(`${screen}-${scheme}`));
        } else if (screen === "intro") {
          await open(true, false); await until(visible("intro"), "the intro");
          saved.push(await shot(`${screen}-${scheme}`));
        } else if (screen === "home" || screen === "home-full") {
          await open(true); await until(visible("home"), "the main screen");
          await until("!document.getElementById('start').disabled", "cards to be ready");
          if (screen === "home-full") await evaluate("document.querySelectorAll('details').forEach((d) => d.open = true); true");
          saved.push(await shot(`${screen}-${scheme}`, screen === "home-full"));
        } else if (screen === "receiving") {
          await open(true, true, { sending: Math.floor(Date.now() / 1000), pending: 24 });
          await until(visible("home"), "the main screen");
          saved.push(await shot(`${screen}-${scheme}`));
        } else if (screen === "storage") {
          await open(true); await until(visible("home"), "the main screen");
          await evaluate(`(() => { const d = document.getElementById('audio-limit').closest('details');
            d.open = true; d.scrollIntoView({ block: 'start' }); return true; })()`);
          saved.push(await shot(`${screen}-${scheme}`));
        } else if (screen === "report") {
          await open(true); await until(visible("home"), "the main screen");
          await evaluate(`(() => {
            document.getElementById('report-open').closest('details').open = true;
            document.getElementById('report-open').click();
            document.getElementById('report-text').value = 'The headphone buttons stopped working after a phone call, around 8 am.';
            document.getElementById('report-contact').value = 'pat@example.com';
            document.getElementById('report').scrollIntoView({ block: 'center' });
            return true; })()`);
          saved.push(await shot(`${screen}-${scheme}`));
        } else if (screen === "drive" || screen === "drive-answer") {
          await open(true); await until("!document.getElementById('start').disabled", "cards to be ready");
          await evaluate("document.getElementById('start').click(); true");
          await until(visible("drive"), "the playing screen");
          await sleep(800);
          if (screen === "drive-answer") { await evaluate("window.carReviewTest.forward(); true"); await sleep(800); }
          saved.push(await shot(`${screen}-${scheme}`));
        }
      } catch (err) {
        problems.push(`${screen} (${scheme}): ${err.message}`);
      }
    }
  }
  for (const err of new Set(pageErrors)) problems.push(`page error: ${err.split("\n")[0]}`);
} finally {
  ws.close();
  browser.kill();
  server.close();
  setTimeout(() => fs.rmSync(profile, { recursive: true, force: true }), 500);
}
console.log(`Phone screens (${WIDTH}x${HEIGHT}, ${SCHEMES.join(" and ")}), saved to ${OUT}:`);
for (const f of saved) console.log("  " + path.basename(f));
if (problems.length) { console.log("Problems:"); for (const p of problems) console.log("  " + p); process.exitCode = 1; }
