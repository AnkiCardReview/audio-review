// Audio Review relay: a dumb, encrypted mailbox between a user's laptop and phone.
//
// Everything stored here is encrypted on the user's devices before upload, so the relay only
// ever holds scrambled bytes. A "box" is named by a one-way hash of the user's pairing secret.
// The first write to a box records a hash of its write key; later writes must present the
// same key, so nobody else can overwrite or fill someone's box.
//
//   GET    /v1/<box>?prefix=grades/   list files (name, size, updated)
//   GET    /v1/<box>/<name>           download a file (X-Updated header: when it was last written)
//   GET    /v1/<box>/<name>?since=<t> 204 with no body if it hasn't changed since X-Updated <t>
//   PUT    /v1/<box>/<name>           upload a file      (header X-Write-Key)
//   DELETE /v1/<box>/<name>           delete a file      (header X-Write-Key)
//   DELETE /v1/<box>                  delete the whole box (header X-Write-Key)
//   POST   /v1/<box>/<name>           upload a file      (body: write key, a newline, the file)
//   POST   /v1/<box>?delete           delete files       (body: write key, then one name per line)
//
// The POST forms are for the phone app: a browser sends them without a separate CORS
// "preflight" request first (no custom header, no content type), which halves its requests.
//
// Files older than 3 days are deleted by the daily cron job.
//
// Problem reports (from Report a problem in Anki and on the phone), the one thing here that isn't
// encrypted by the user's devices: the user writes it and sees everything it holds before sending.
//   POST   /v1/report               send a report (a JSON object, at most 100 KB)
//   GET    /v1/report?after=<id>    read reports      (header X-Admin-Key: the REPORTS_KEY secret)
//   DELETE /v1/report?upto=<id>     delete read ones  (header X-Admin-Key)
// Each sender may send 20 a day and everyone together 100 a day; reports are deleted after 30
// days. Without the REPORTS_KEY secret nobody can read them, and reading answers 404.
//
// D1's free plan allows 5 million rows read a day for everyone together, so every request
// touches only the rows it needs: each box keeps a running total of its bytes (no summing on
// upload), and prefix listings are index ranges rather than a scan of the whole box. A daily
// cap on uploads per box keeps one runaway laptop from using up the allowance for everyone.
// The box cap keeps one user (say, a phone that never fetches its audio) from filling the
// database: the laptop holds back further audio until the phone has fetched what's waiting.
// The database guard does the same for everyone together: D1's free plan holds 500 MB, and if it
// filled, every write would fail, lists and answers too. Above AUDIO_GUARD_BYTES in all, audio
// uploads get the same "box is full" answer (the add-on keeps the rest for its next send), while
// lists, answers and reports always go through.

const MAX_FILE_BYTES = 1_900_000; // D1 rows top out at 2 MB
const MAX_BOX_BYTES = 100_000_000; // the laptop keeps what's waiting under 80 MB
const MAX_DAY_WRITES = 600; // uploads and deletes per box per UTC day; a normal day is a few dozen
const MAX_BATCH = 90; // names in one batch delete (D1 allows 100 values per query, the box is one)
const KEEP_MS = 3 * 24 * 60 * 60 * 1000;
const BOX = /^[0-9a-f]{64}$/;
const MAX_REPORT_BYTES = 100_000;
const MAX_REPORTS_PER_SENDER = 20; // a day
const MAX_REPORTS_PER_DAY = 100; // everyone together: at most 100 x 100 KB x 30 days = 300 MB, under D1's free 500 MB
const REPORT_KEEP_MS = 30 * 24 * 60 * 60 * 1000;
const NAME = /^[a-z0-9][a-z0-9/_.-]{0,127}$/;
const AUDIO_GUARD_BYTES = 350_000_000; // of D1's free 500 MB; the rest is room for lists, answers and reports
const TOTAL_CACHE_MS = 60_000; // the total is read at most once a minute per Worker instance

let total = { bytes: 0, at: 0 };
// Everything stored: every box's running total plus the reports. Cached for a minute, so audio
// uploads don't each read every box's row (D1 counts rows read against a daily allowance).
async function storedBytes(env) {
  if (Date.now() - total.at < TOTAL_CACHE_MS) return total.bytes;
  const boxes = await env.DB.prepare("SELECT coalesce(sum(bytes), 0) AS n FROM boxes").first();
  let reports = 0;
  try {
    reports = (await env.DB.prepare("SELECT coalesce(sum(length(data)), 0) AS n FROM reports").first()).n;
  } catch { /* no reports table yet */ }
  total = { bytes: boxes.n + reports, at: Date.now() };
  return total.bytes;
}

export default {
  async fetch(request, env) {
    const origin = request.headers.get("Origin");
    const cors = corsHeaders(origin, env);
    if (request.method === "OPTIONS") return new Response(null, { status: 204, headers: cors });
    try {
      const response = await route(request, env);
      for (const [k, v] of Object.entries(cors)) response.headers.set(k, v);
      return response;
    } catch (err) {
      return json({ error: "server error" }, 500, cors);
    }
  },

  async scheduled(_event, env) {
    const cutoff = Date.now() - KEEP_MS;
    await env.DB.prepare("DELETE FROM files WHERE updated < ?").bind(cutoff).run();
    // Once a day, recount each box's bytes after the clean-up.
    await env.DB.prepare(
      "UPDATE boxes SET bytes = (SELECT coalesce(sum(length(data)), 0) FROM files WHERE files.box = boxes.box)"
    ).run();
    // Forget boxes that have had no files for 30 days.
    await env.DB.prepare(
      "DELETE FROM boxes WHERE created < ? AND box NOT IN (SELECT DISTINCT box FROM files)"
    ).bind(Date.now() - 30 * 24 * 60 * 60 * 1000).run();
    try {
      await env.DB.prepare("DELETE FROM reports WHERE created < ?").bind(Date.now() - REPORT_KEEP_MS).run();
    } catch { /* no reports table yet (schema.sql not run again since 2026-12-05) */ }
  },
};

async function route(request, env) {
  const url = new URL(request.url);
  const parts = url.pathname.split("/").filter(Boolean);
  if (parts[0] === "v1" && parts[1] === "report" && parts.length === 2) return reports(request, env, url);
  if (parts[0] !== "v1" || !BOX.test(parts[1] || "")) return json({ error: "not found" }, 404);
  const box = parts[1];
  const name = parts.slice(2).join("/");
  if (name && !NAME.test(name)) return json({ error: "bad file name" }, 400);

  if (request.method === "GET" && !name) {
    const prefix = url.searchParams.get("prefix") || "";
    if (prefix && !NAME.test(prefix)) return json({ error: "bad prefix" }, 400);
    // name >= prefix AND name < prefix + U+FFFF reads only the matching rows of the index.
    const { results } = await env.DB.prepare(
      "SELECT name, length(data) AS size, updated FROM files WHERE box = ? AND name >= ? AND name < ? ORDER BY name"
    ).bind(box, prefix, prefix + "￿").all();
    return json({ files: results });
  }

  if (request.method === "GET") {
    const since = url.searchParams.get("since");
    const row = await env.DB.prepare("SELECT updated FROM files WHERE box = ? AND name = ?").bind(box, name).first();
    if (!row) return json({ error: "not found" }, 404);
    const headers = { "Cache-Control": "no-store", "X-Updated": String(row.updated) };
    if (since && since === String(row.updated)) return new Response(null, { status: 204, headers });
    const file = await env.DB.prepare("SELECT data FROM files WHERE box = ? AND name = ?").bind(box, name).first();
    if (!file) return json({ error: "not found" }, 404);
    // D1 hands BLOB columns back as an array of byte values.
    return new Response(new Uint8Array(file.data), { headers: { ...headers, "Content-Type": "application/octet-stream" } });
  }

  // Everything below changes the box, so it needs the box's write key: in the X-Write-Key header,
  // or (POST) as the body's first line.
  let key = request.headers.get("X-Write-Key") || "";
  let body = null;
  if (request.method === "POST") {
    const raw = new Uint8Array(await request.arrayBuffer());
    const nl = raw.subarray(0, 256).indexOf(10);
    if (nl < 0) return json({ error: "missing write key" }, 401);
    key = new TextDecoder().decode(raw.subarray(0, nl));
    body = raw.subarray(nl + 1);
  }
  const owner = await checkWriteKey(key, env, box);
  if (owner instanceof Response) return owner;
  const day = Math.floor(Date.now() / 86_400_000);
  if (request.method !== "GET" && owner.day === day && owner.writes >= MAX_DAY_WRITES) {
    return json({ error: "too many uploads today" }, 429);
  }

  if (request.method === "POST" && !name && url.searchParams.has("delete")) {
    const names = new TextDecoder().decode(body).split("\n").map((n) => n.trim()).filter(Boolean);
    if (names.length > MAX_BATCH || names.some((n) => !NAME.test(n))) return json({ error: "bad file names" }, 400);
    if (!names.length) return json({ ok: true, deleted: 0 });
    const marks = names.map(() => "?").join(",");
    const { results } = await env.DB.prepare(
      `SELECT name, length(data) AS size FROM files WHERE box = ? AND name IN (${marks})`
    ).bind(box, ...names).all();
    const freed = results.reduce((sum, r) => sum + r.size, 0);
    await env.DB.batch([
      env.DB.prepare(`DELETE FROM files WHERE box = ? AND name IN (${marks})`).bind(box, ...names),
      env.DB.prepare(
        "UPDATE boxes SET bytes = max(0, bytes - ?), writes = CASE WHEN day = ? THEN writes + 1 ELSE 1 END, day = ? WHERE box = ?"
      ).bind(freed, day, day, box),
    ]);
    total.bytes -= freed;
    return json({ ok: true, deleted: results.length });
  }

  if ((request.method === "PUT" || request.method === "POST") && name) {
    if (!body) body = await request.arrayBuffer();
    if (body.byteLength > MAX_FILE_BYTES) return json({ error: "file too large" }, 413);
    const old = await oldSize(env, box, name);
    if (owner.bytes - old + body.byteLength > MAX_BOX_BYTES) return json({ error: "box is full" }, 413);
    const guard = Number(env.AUDIO_GUARD_BYTES) || AUDIO_GUARD_BYTES;
    if (name.startsWith("audio/") && (await storedBytes(env)) + body.byteLength > guard) {
      return json({ error: "box is full (the relay is nearly full: audio waits, lists and answers don't)" }, 413);
    }
    const updated = Date.now();
    await env.DB.batch([
      env.DB.prepare(
        "INSERT INTO files (box, name, data, updated) VALUES (?, ?, ?, ?) " +
        "ON CONFLICT (box, name) DO UPDATE SET data = excluded.data, updated = excluded.updated"
      ).bind(box, name, body, updated),
      env.DB.prepare(
        "UPDATE boxes SET bytes = max(0, bytes - ? + ?), writes = CASE WHEN day = ? THEN writes + 1 ELSE 1 END, day = ? WHERE box = ?"
      ).bind(old, body.byteLength, day, day, box),
    ]);
    total.bytes += body.byteLength - old;
    return json({ ok: true, updated });
  }

  if (request.method === "DELETE" && name) {
    const old = await oldSize(env, box, name);
    await env.DB.batch([
      env.DB.prepare("DELETE FROM files WHERE box = ? AND name = ?").bind(box, name),
      env.DB.prepare(
        "UPDATE boxes SET bytes = max(0, bytes - ?), writes = CASE WHEN day = ? THEN writes + 1 ELSE 1 END, day = ? WHERE box = ?"
      ).bind(old, day, day, box),
    ]);
    total.bytes -= old;
    return json({ ok: true });
  }

  if (request.method === "DELETE") {
    await env.DB.batch([
      env.DB.prepare("DELETE FROM files WHERE box = ?").bind(box),
      env.DB.prepare("DELETE FROM boxes WHERE box = ?").bind(box),
    ]);
    total.at = 0; // read the total again next time
    return json({ ok: true });
  }

  return json({ error: "method not allowed" }, 405);
}

// Returns the box's row ({ write_hash, bytes, day, writes }), or an error Response. The first
// write to a new box claims it.
async function checkWriteKey(key, env, box) {
  if (key.length < 32) return json({ error: "missing write key" }, 401);
  const hash = await sha256Hex(key);
  const lookup = () => env.DB.prepare("SELECT write_hash, bytes, day, writes FROM boxes WHERE box = ?").bind(box).first();
  let row = await lookup();
  if (!row) {
    await env.DB.prepare("INSERT OR IGNORE INTO boxes (box, write_hash, created, bytes) VALUES (?, ?, ?, 0)")
      .bind(box, hash, Date.now()).run();
    row = await lookup();
  }
  return row.write_hash === hash ? row : json({ error: "wrong write key" }, 403);
}

async function reports(request, env, url) {
  if (request.method === "POST") {
    const raw = await request.arrayBuffer();
    if (raw.byteLength > MAX_REPORT_BYTES) return json({ error: "report too large" }, 413);
    const text = new TextDecoder().decode(raw);
    let report;
    try { report = JSON.parse(text); } catch { return json({ error: "not a report" }, 400); }
    if (!report || typeof report !== "object" || typeof report.message !== "string") return json({ error: "not a report" }, 400);
    const now = Date.now();
    const dayStart = Math.floor(now / 86_400_000) * 86_400_000;
    // Who sent it, only to cap reports a day: a hash of the address and the day, never the address.
    const sender = await sha256Hex(`${request.headers.get("CF-Connecting-IP") || "?"} ${dayStart}`);
    const [mine, all] = await env.DB.batch([
      env.DB.prepare("SELECT count(*) AS n FROM reports WHERE sender = ?").bind(sender),
      env.DB.prepare("SELECT count(*) AS n FROM reports WHERE created >= ?").bind(dayStart),
    ]);
    if (mine.results[0].n >= MAX_REPORTS_PER_SENDER || all.results[0].n >= MAX_REPORTS_PER_DAY) {
      return json({ error: "too many reports today" }, 429);
    }
    const row = await env.DB.prepare("INSERT INTO reports (created, sender, data) VALUES (?, ?, ?) RETURNING id")
      .bind(now, sender, text).first();
    return json({ ok: true, id: row.id });
  }
  // Reading and deleting: only with the REPORTS_KEY secret (set with `wrangler secret put`).
  if (!env.REPORTS_KEY) return json({ error: "not found" }, 404);
  const given = await sha256Hex(request.headers.get("X-Admin-Key") || "");
  if (given !== await sha256Hex(env.REPORTS_KEY)) return json({ error: "wrong key" }, 403);
  if (request.method === "GET") {
    const after = Number(url.searchParams.get("after") || 0);
    const { results } = await env.DB.prepare("SELECT id, created, data FROM reports WHERE id > ? ORDER BY id LIMIT 50")
      .bind(after).all();
    return json({ reports: results });
  }
  if (request.method === "DELETE") {
    const upto = Number(url.searchParams.get("upto") || 0);
    const { meta } = await env.DB.prepare("DELETE FROM reports WHERE id <= ?").bind(upto).run();
    return json({ ok: true, deleted: meta.changes });
  }
  return json({ error: "method not allowed" }, 405);
}

// Size of a file already in the box (0 if none): one row read through the primary key.
async function oldSize(env, box, name) {
  const row = await env.DB.prepare("SELECT length(data) AS size FROM files WHERE box = ? AND name = ?")
    .bind(box, name).first();
  return row ? row.size : 0;
}

async function sha256Hex(text) {
  const digest = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(text));
  return [...new Uint8Array(digest)].map((b) => b.toString(16).padStart(2, "0")).join("");
}

function corsHeaders(origin, env) {
  const allowed = (env.ALLOWED_ORIGINS || "").split(",").map((s) => s.trim());
  if (!origin || !allowed.includes(origin)) return {};
  return {
    "Access-Control-Allow-Origin": origin,
    "Access-Control-Allow-Methods": "GET, PUT, POST, DELETE, OPTIONS",
    "Access-Control-Allow-Headers": "Content-Type, X-Write-Key",
    "Access-Control-Expose-Headers": "X-Updated",
    "Access-Control-Max-Age": "86400",
    Vary: "Origin",
  };
}

function json(value, status = 200, headers = {}) {
  return new Response(JSON.stringify(value), {
    status,
    headers: { "Content-Type": "application/json", "Cache-Control": "no-store", ...headers },
  });
}
