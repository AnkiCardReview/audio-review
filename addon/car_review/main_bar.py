"""The Audio Review bar on Anki's main screen (under the deck list).

It shows what the laptop last sent to the phone and what the phone has picked up, with buttons
for the things you'd otherwise find in Tools ▸ Audio Review. Everything it shows comes from files
the helper already writes (status.json, phone.json): the bar itself never contacts the relay.
"Check phone" does, once, when pressed (the same request as checking for phone answers).

While the deck list is on screen, a light timer looks at those files' times every few seconds
and redraws the bar in place when one changes, so a send shows its progress and result.
"""

from __future__ import annotations

import html
import json
import time
from datetime import datetime, timedelta
from typing import Any, Callable

from aqt import gui_hooks, mw
from aqt.qt import QTimer

from . import updates
from .common import HOME, PAIRING, PHONE, STATUS, missing_text, pid_alive

LOCK = HOME / "helper.lock"
BAR_ID = "car-review-bar"

_actions: dict[str, Callable[[], None]] = {}
_setting: Callable[[str], Any] = lambda key: None
_timer: QTimer | None = None
_drawn: tuple | None = None


def _read(path) -> dict:
    try:
        return json.loads(path.read_text())
    except (OSError, ValueError):
        return {}


def _when(ts: float) -> str:
    """'just now', '12:41', 'yesterday 21:03' or 'Mon 3 Nov 08:10'."""
    if not ts:
        return "never"
    if time.time() - ts < 60:
        return "just now"
    then, now = datetime.fromtimestamp(ts), datetime.now()
    clock = then.strftime("%H:%M")
    if then.date() == now.date():
        return f"today {clock}"
    if then.date() == (now - timedelta(days=1)).date():
        return f"yesterday {clock}"
    return f"{then.strftime('%a')} {then.day} {then.strftime('%b')} {clock}"


def _helper_running() -> bool:
    try:
        return LOCK.exists() and pid_alive(int(LOCK.read_text()))
    except (OSError, ValueError):
        return False


helper_running = _helper_running  # for anki_addon (no updating while a job runs)


def _point_version() -> int:
    try:
        from anki.utils import point_version

        return point_version()
    except Exception:  # noqa: BLE001
        return 0


def _update_line() -> str:
    """A newer test build of the add-on (updates.py), or the restart it waits for."""
    done = updates.installed_now()
    if done:
        return (f'<div class="crb-working">✓ Audio Review is updated to {html.escape(updates.describe(done))}. '
                "Restart Anki to finish.</div>")
    latest = updates.waiting(_point_version())
    if not latest:
        return ""
    notes = f" <span class=crb-dim>{html.escape(str(latest['notes']))}</span>" if latest.get("notes") else ""
    return (f'<div class="crb-working">An update is ready: {html.escape(updates.describe(latest))}.{notes}'
            + _button("update", "Update…", "Download and install it with Anki's installer; your settings are kept")
            + "</div>")


def _sent_line() -> str:
    """Laptop → phone: the last send, or the one running now."""
    s = _read(STATUS)
    state = s.get("state", "")
    ready, total = s.get("ready", 0), s.get("total", 0)
    made = s.get("made", 0)
    if not s:
        return "<b>Nothing sent yet.</b> Open Audio Review on your phone, then press Send to phone."
    if state == "error":
        return (f"<b class=crb-warn>⚠ The last send stopped</b> ({_when(s.get('updated', 0))}): "
                f"{html.escape(str(s.get('error', ''))[:160])}")
    if s.get("newer_elsewhere"):
        return (f"<b>{html.escape(str(s['newer_elsewhere']))} sent a newer list</b> ({_when(s.get('updated', 0))}), "
                "so this computer didn't replace it. Sync Anki here to catch up.")
    if state == "preparing audio ahead":
        return (f"<b>Making audio</b>: {made:,} of {total:,} clips"
                + (" (running now)" if _helper_running() else f" ({_when(s.get('updated', 0))})"))
    if state == "sending" and _helper_running():
        return (f"<b>Sending now…</b> {ready:,} of {total:,} cards on the phone"
                + (f", {made:,} new clips made" if made else ""))
    if state == "sending":  # the helper stopped without saying (closed, crashed)
        return f"<b>The last send didn't finish</b> ({_when(s.get('updated', 0))}). Press Send to phone."
    line = (f"<b>{'Up to date' if s.get('unchanged') else 'Sent'} {_when(s.get('updated', 0))}</b>: "
            f"{ready:,} of {total:,} cards on the phone")  # what's missing: _ready_line
    if state == "stopped":
        line += " (stopped early)"
    return line + "."


def _ready_line() -> str:
    """At a glance: do the coming days' cards all have audio, as of the last send (which happens
    on every Anki sync, open and close)? If not, the Make audio button makes the rest."""
    s = _read(STATUS)
    if _helper_running() or s.get("state") not in ("done", "stopped") or not s.get("total"):
        return ""
    days = _audio_label().removeprefix("Make audio for ")
    if datetime.fromtimestamp(s.get("updated", 0)).date() != datetime.now().date():
        return (f"<div class=crb-ready>Audio for {days}: not checked today. "
                "<span class=crb-dim>Sync Anki or press Send to phone.</span></div>")
    unvoiced, unsent = s.get("unvoiced", 0), s.get("unsent", 0)
    if "unsent_today" in s and (unsent or unvoiced):  # says whether today's cards are missing, or only later ones
        today = s["unsent_today"] + s.get("unvoiced_today", 0)
        later = unsent + unvoiced - today
        what = missing_text(today, later, s.get("later_days", 1))
        head = (f"⚠ Not on your phone yet: {what}." if today
                else f"Today's cards are all on your phone. Not there yet: {what}.")
        how = ("Their audio is ready here. Open Audio Review on your phone, then press Send to phone."
               if not unvoiced else
               "Open Audio Review on your phone and press Send to phone: it makes the missing audio, then sends "
               f"it. For a big batch, {html.escape(_audio_label())} makes it first, without the phone (say overnight).")
        return f"<div class=crb-ready>{head} <span class=crb-dim>{how}</span></div>"
    if unsent and not unvoiced:
        return (f"<div class=crb-ready>⚠ {unsent:,} card{'s' * (unsent != 1)} aren't on your phone yet "
                "(their audio is ready here). <span class=crb-dim>Open Audio Review on your phone, "
                "then press Send to phone.</span></div>")
    if not unvoiced:
        return f"<div class='crb-ready crb-ok'>✓ Audio ready for {days}, all on your phone</div>"
    return (f"<div class=crb-ready>⚠ {unvoiced:,} card{'s' * (unvoiced != 1)} need audio for {days}. "
            "<span class=crb-dim>Open Audio Review on your phone and press Send to phone: it makes them, then "
            f"sends them. For a big batch, {html.escape(_audio_label())} makes them first, without the phone "
            "(say overnight).</span></div>")


def _voice_line() -> str:
    """The voice download, if it carries on after the setup window closed (settings.job)."""
    from .settings import job

    if not job.running:
        return ""
    done = f" ({round(job.fraction * 100)}%)" if job.fraction is not None else ""
    return (f"<div class=crb-working>⏳ <b>Getting the voice ready</b>: {html.escape(job.label)}{done} "
            + _button("voice-stop", "Stop", "Stop the download. It carries on where it stopped next time.") + "</div>")


def _working_line() -> str:
    """While Audio Review is doing something in the background, say so plainly, with Stop."""
    if not _helper_running():
        return ""
    s = _read(STATUS)
    made = s.get("made", 0)
    what = ("making audio" if s.get("state") == "preparing audio ahead" or made
            else "sending to your phone (keep Audio Review open on it)")
    since = _when(s.get("started") or s.get("updated", 0))
    return (f"<div class=crb-working>⏳ <b>Working now: {what}</b>"
            + (f" ({made:,} new clips so far)" if made else "") + f". <span class=crb-dim>Started {since}.</span> "
            + _button("stop", "Stop", "Stop it now. Audio made so far is kept.") + "</div>")


def _phone_line() -> str:
    """What the phone had picked up, as of the last time this computer looked."""
    p = _read(PHONE)
    if not p:
        return "Phone: not checked yet."
    if p.get("waiting"):
        mb = p.get("waiting_bytes", 0) / 1e6
        line = f"Phone: <b>{mb:.0f} MB of audio waiting for it</b>. Open Audio Review on the phone."
    else:
        line = "Phone: <b>nothing waiting to download</b>."
    if p.get("grades"):
        line += " <b>Answers waiting</b>: Check phone applies them."
    return line + f" <span class=crb-dim>(Checked {_when(p.get('checked', 0))}.)</span>"


def _auto_hint() -> str:
    """Exactly what runs without a button press."""
    audio = (" and after Anki closes" if _setting("auto_voice") else "")
    return ("The phone's card list updates by itself when Anki syncs, opens or closes. New audio is made when you "
            f"press Make audio or Send to phone{audio}, and goes to the phone when you press Send to phone "
            "with Audio Review open on it.")


def _audio_label() -> str:
    days = int(_setting("days_ahead") or 1)
    return "Make audio for today and tomorrow" if days == 1 else f"Make audio for the next {days + 1} days"


def _button(action: str, label: str, title: str) -> str:
    return (f"<button onclick=\"pycmd('carreview:{action}');return false;\" title=\"{html.escape(title)}\">"
            f"{html.escape(label)}</button>")


def _other_profile() -> str:
    """The profile Audio Review works in, if it isn't the one that's open."""
    profile = _setting("profile") or ""
    return profile if profile and mw.pm is not None and mw.pm.name != profile else ""


def bar_html() -> str:
    if _other_profile():
        body = (f"Audio Review is set up for the Anki profile “{html.escape(_other_profile())}”, so it does nothing "
                "here. (One profile at a time keeps each collection's cards and answers apart.)")
        buttons = _button("this-profile", "Use Audio Review in this profile…",
                          "Send this profile's cards to the phone instead (the other profile stops sending)")
    elif not _setting("decks"):
        body = "Choose the decks to hear, and connect your phone."
        buttons = _button("settings", "Set up Audio Review…", "Choose decks, set up the voice and pair your phone")
    elif not PAIRING.exists():
        body = "Connect your phone: scan a code with its camera."
        buttons = _button("pair", "Connect phone…", "Show the code to scan with your phone's camera")
    else:
        body = f"{_working_line()}{_ready_line()}<div>{_sent_line()}</div><div>{_phone_line()}</div>"
        buttons = (_button("send", "Send to phone",
                           "Open Audio Review on your phone first: makes any missing audio "
                           "and hands it straight to the phone")
                   + _button("prepare", _audio_label(),
                             "Make the missing audio now, without sending it: for a big batch, "
                             "say overnight. Then press Send to phone with your phone open")
                   + _button("check", "Check phone",
                             "See what the phone has downloaded, and pick up its phone answers")
                   + _button("settings", "Settings…", "Audio Review settings"))
    hint = "" if _other_profile() else f'<div class="crb-hint">{_auto_hint()}</div>'
    update = _update_line() + _voice_line()
    return f"""
<div id="{BAR_ID}">
<style>
#{BAR_ID} {{ max-width: 46em; margin: 1.2em auto 0; padding: .7em 1em; text-align: left;
  border: 1px solid rgba(128,128,128,.35); border-radius: 8px; font-size: .92em; line-height: 1.45; }}
#{BAR_ID} .crb-title {{ font-weight: 600; margin-bottom: .25em; }}
#{BAR_ID} .crb-dim {{ opacity: .65; }}
#{BAR_ID} .crb-working {{ margin: 0 0 .35em; padding: .35em .6em; border-radius: 6px; background: rgba(79,140,255,.12); }}
#{BAR_ID} .crb-working button {{ margin-left: .4em; }}
#{BAR_ID} .crb-warn {{ color: #c0392b; }}
#{BAR_ID} .crb-ready {{ font-weight: 600; margin-bottom: .2em; }}
#{BAR_ID} .crb-ready .crb-dim {{ font-weight: normal; }}
#{BAR_ID} .crb-ok {{ color: #27ae60; }}
#{BAR_ID} .crb-buttons {{ margin-top: .55em; display: flex; flex-wrap: wrap; gap: .4em; }}
#{BAR_ID} .crb-hint {{ margin-top: .5em; font-size: .85em; opacity: .65; }}
</style>
<div class="crb-title">🎧 Audio Review</div>
{update}{body}
<div class="crb-buttons">{buttons}</div>
{hint}
</div>"""


def _signature() -> tuple:
    def mtime(path) -> float:
        try:
            return path.stat().st_mtime
        except OSError:
            return 0

    # The minute too, so "just now" and "today" stay right; and whether a job is still running.
    return (mtime(STATUS), mtime(PHONE), mtime(LOCK), LOCK.exists(), PAIRING.exists(), bool(_setting("decks")),
            _other_profile(), mtime(updates.FOUND), bool(updates.installed_now()), _voice_line(),
            int(time.time() // 60))


def on_render(deck_browser, content) -> None:
    global _drawn
    if not _setting("main_bar"):
        return
    content.stats += bar_html()
    _drawn = _signature()


def refresh() -> None:
    """Redraw the bar in place (no page reload) if something it shows has changed."""
    global _drawn
    if not _setting("main_bar") or mw.state != "deckBrowser" or not getattr(mw, "deckBrowser", None):
        return
    sig = _signature()
    if sig == _drawn:
        return
    _drawn = sig
    mw.deckBrowser.web.eval(
        f"(function(){{var e=document.getElementById('{BAR_ID}');if(e)e.outerHTML={json.dumps(bar_html())};}})();")


def redraw() -> None:
    """After a settings change: the whole deck list again, with or without the bar."""
    if mw.state == "deckBrowser" and getattr(mw, "deckBrowser", None):
        mw.deckBrowser.refresh()


def on_js_message(handled: tuple[bool, Any], message: str, context: Any) -> tuple[bool, Any]:
    if not message.startswith("carreview:"):
        return handled
    action = _actions.get(message.split(":", 1)[1])
    if action:
        action()
        QTimer.singleShot(1_500, refresh)
    return (True, None)


def setup(actions: dict[str, Callable[[], None]], setting: Callable[[str], Any]) -> None:
    global _setting, _timer
    _actions.update(actions)
    _setting = setting
    gui_hooks.deck_browser_will_render_content.append(on_render)
    gui_hooks.webview_did_receive_js_message.append(on_js_message)
    # Only file times are looked at (no network), and only while the deck list is showing.
    _timer = QTimer(mw)
    _timer.timeout.connect(refresh)
    _timer.start(3_000)
