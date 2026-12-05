"""Audio Review's setup wizard, which is also its settings window.

It opens by itself the first time Anki starts with Audio Review installed, and from
Tools ▸ Audio Review ▸ Settings (or the Config button in Tools ▸ Add-ons). The steps on the
left can be clicked in any order; Next and Back walk through them:

    Welcome · Decks · Options · Voice · Phone · Done

Nothing is saved until Finish/Save, except the voice setup and the phone pairing, which take
effect straight away.
"""

from __future__ import annotations

import io
import os
import sys
import threading
from dataclasses import dataclass
from pathlib import Path

from aqt import mw
from aqt.qt import (QAbstractItemView, QCheckBox, QDialog, QFrame, QGroupBox, QHBoxLayout, QHeaderView, QLabel,
                    QListWidget, QListWidgetItem, QPixmap, QProgressBar, QPushButton, QScrollArea, QSpinBox,
                    QStackedWidget, Qt, QTimer, QTreeWidget, QTreeWidgetItem, QTreeWidgetItemIterator, QVBoxLayout,
                    QWidget)
from aqt.utils import askUser, openLink, showWarning, tooltip

from . import voice_setup
from .common import APP_URL, HOME, PAIRING, RELAY, forget_what_phone_has, load_pairing, pairing_link

APP_URL_FOR_SCREENSHOTS = APP_URL  # the app's address without a pairing code

DEFAULTS = {
    "decks": [],          # decks to hear as audio, played in this order
    "days_ahead": 1,      # send today's cards plus this many days ahead
    "voice_threads": 3,   # processor threads for making audio (Settings ▸ Voice)
    "voice_gpu": False,   # make audio on the graphics card (needs the NVIDIA engine, Settings ▸ Voice)
    "auto_apply": False,  # apply phone answers on opening without asking (summary shown afterwards)
    "auto_voice": True,   # make missing audio automatically when Anki closes while plugged in
    "main_bar": True,     # the Audio Review bar under the deck list on Anki's main screen
    "python": "",         # Audio Review's Python, if not in the default place
    "setup_done": False,  # the setup wizard has been shown once
    "profile": "",        # the one Anki profile Audio Review works in on this computer
    "check_updates": True,  # look for a newer test build when Anki opens (updates.py)
}
HELP_URL = "https://github.com/AnkiCardReview/audio-review#readme"
TROUBLESHOOTING_URL = "https://github.com/AnkiCardReview/audio-review/blob/main/help/troubleshooting.md"
# The first time, a guided setup through every page; afterwards, just the settings pages.
STEPS = ["Welcome", "Decks", "Voice", "Phone", "Options", "Done"]
SETTINGS_STEPS = ["Decks", "Voice", "Phone", "Options"]
NAV_NAMES = {"Phone": "Phone & computers"}
SETUP_GUIDE = "https://github.com/AnkiCardReview/audio-review/blob/main/help/setup.md"


# ---------- Voice setup, kept running if the window closes ----------

@dataclass
class VoiceJob:
    running: bool = False
    label: str = ""
    fraction: float | None = None
    error: str = ""
    finished: bool = False
    cancel: bool = False


job = VoiceJob()


def start_voice_setup(task=None) -> None:
    """Run voice setup (or another voice_setup task, like installing the NVIDIA engine) in the
    background; the Voice page shows its progress."""
    task = task or voice_setup.install
    if job.running:
        return
    job.__init__()  # reset
    job.running = True
    job.label = "Starting…"

    def report(label: str, fraction) -> None:
        job.label, job.fraction = label, fraction

    def work() -> None:
        try:
            task(report, lambda: job.cancel)
            job.finished = True
        except voice_setup.Cancelled:
            job.error = "Voice setup was stopped. Press the button again to carry on where it left off."
        except voice_setup.SetupError as err:
            job.error = str(err)
        except Exception as err:  # anything unexpected: say so plainly, keep the details in the log
            voice_setup._log(f"unexpected error: {err!r}")
            job.error = f"Voice setup stopped unexpectedly ({err}). Try again; details are in CarReview/setup.log."
        finally:
            job.running = False

    threading.Thread(target=work, daemon=True, name="car-review-voice-setup").start()


# ---------- Pairing ----------

def qr_pixmap(text: str) -> QPixmap:
    from .vendor import segno

    buf = io.BytesIO()
    segno.make(text, error="m").save(buf, kind="png", scale=7, border=3)
    pixmap = QPixmap()
    pixmap.loadFromData(buf.getvalue(), "PNG")
    return pixmap


def repair_pairing() -> None:
    """Forget the old phone: delete its mailbox on the relay and make a new secret."""
    import requests

    if PAIRING.exists():
        old = load_pairing(create=False)
        try:
            requests.delete(f"{RELAY}/{old.box_id}", headers={"X-Write-Key": old.write_key}, timeout=30)
        except requests.RequestException:
            pass  # offline: the old box is deleted by the relay after 3 days anyway
        PAIRING.unlink()
    load_pairing()


# ---------- The window ----------

def text(html: str) -> QLabel:
    label = QLabel(html)
    label.setWordWrap(True)
    label.setTextFormat(Qt.TextFormat.RichText)
    label.setOpenExternalLinks(True)
    label.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
    return label


def heading(title: str) -> QLabel:
    label = QLabel(f"<h2 style='margin:0 0 4px 0'>{title}</h2>")
    label.setTextFormat(Qt.TextFormat.RichText)
    return label


def small(html: str) -> QLabel:
    """A one-line explanation under a setting, a little dimmer than the setting itself."""
    label = text(f"<span style='color:palette(placeholder-text)'>{html}</span>")
    label.setContentsMargins(22, 0, 0, 6)
    return label


def group(title: str) -> tuple[QGroupBox, QVBoxLayout]:
    box = QGroupBox(title)
    layout = QVBoxLayout(box)
    layout.setSpacing(6)
    return box, layout


def ok_line(done: bool | None, html: str) -> str:
    """✓ done, a red dot for still to do, a grey dot when it can't be known from here."""
    mark = ("<span style='color:#27ae60'>✓</span>" if done else "<span style='color:#c0392b'>●</span>" if done is False
            else "<span style='color:palette(placeholder-text)'>●</span>")
    return f"<p style='margin:4px 0'>{mark}&nbsp; {html}</p>"


class SettingsDialog(QDialog):
    def __init__(self, config: dict, defaults: dict, first_run: bool, start_at: str = "Welcome") -> None:
        super().__init__(mw)
        self.config = dict(defaults, **config)
        self.first_run = first_run
        self.steps = STEPS if first_run else SETTINGS_STEPS
        self.setWindowTitle("Audio Review setup" if first_run else "Audio Review settings")
        self.resize(820, 620)

        outer = QHBoxLayout(self)
        self.nav = QListWidget()
        self.nav.setFixedWidth(170)
        for i, name in enumerate(self.steps, 1):
            label = NAV_NAMES.get(name, name)
            self.nav.addItem(f"{i}. {label}" if first_run else label)
        outer.addWidget(self.nav)

        right = QVBoxLayout()
        self.pages = QStackedWidget()
        builders = {"Welcome": self.page_welcome, "Decks": self.page_decks, "Voice": self.page_voice,
                    "Phone": self.page_phone, "Options": self.page_options, "Done": self.page_done}
        for name in STEPS:  # every page is built (the settings use their widgets); only self.steps are shown
            page = QWidget()
            layout = QVBoxLayout(page)
            builders[name](layout)
            scroll = QScrollArea()
            scroll.setWidget(page)
            scroll.setWidgetResizable(True)
            scroll.setFrameShape(QFrame.Shape.NoFrame)
            self.pages.addWidget(scroll)
        right.addWidget(self.pages, 1)

        buttons = QHBoxLayout()
        help_button = QPushButton("Help")
        help_button.clicked.connect(lambda: openLink(SETUP_GUIDE))
        buttons.addWidget(help_button)
        buttons.addStretch(1)
        self.back_button = QPushButton("Back")
        self.next_button = QPushButton("Next")
        self.save_button = QPushButton("Finish" if first_run else "Save")
        cancel = QPushButton("Cancel")
        self.back_button.clicked.connect(lambda: self.go(self.nav.currentRow() - 1))
        self.next_button.clicked.connect(lambda: self.go(self.nav.currentRow() + 1))
        # clicked() passes a "checked" flag: without the lambda it would arrive as close=False,
        # so Save would save but never close or say so.
        self.save_button.clicked.connect(lambda: self.save())
        cancel.clicked.connect(self.reject)
        for b in (self.back_button, self.next_button, self.save_button, cancel):
            buttons.addWidget(b)
        self.back_button.setVisible(first_run)
        self.next_button.setVisible(first_run)
        right.addLayout(buttons)
        outer.addLayout(right, 1)

        self.nav.currentRowChanged.connect(self.go)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.refresh_voice)
        self.timer.start(400)
        self.check_engine()
        self.go_to(start_at if start_at in self.steps else self.steps[0])

    # ----- navigation -----
    def go_to(self, name: str) -> None:
        self.go(self.steps.index(name) if name in self.steps else 0)

    def go(self, index: int) -> None:
        index = max(0, min(len(self.steps) - 1, index))
        if self.nav.currentRow() != index:
            self.nav.setCurrentRow(index)  # calls go() again
            return
        name = self.steps[index]
        self.pages.setCurrentIndex(STEPS.index(name))
        last = index == len(self.steps) - 1
        if self.first_run:
            self.back_button.setEnabled(index > 0)
            self.next_button.setVisible(not last)
            self.next_button.setDefault(not last)
            self.save_button.setDefault(last)
        else:
            self.save_button.setDefault(True)
        if name == "Voice":
            self.check_engine()
        elif name == "Phone":
            self.show_qr()
        elif name == "Done":
            self.fill_summary()

    # ----- Welcome (first time only) -----
    def page_welcome(self, layout: QVBoxLayout) -> None:
        layout.addWidget(heading("Hear your Anki cards, hands-free"))
        layout.addWidget(text(
            "Audio Review reads your due <b>cloze</b> cards out loud on your phone: on a walk, at the gym, "
            "doing chores or driving. Answer with your headphones, a Bluetooth remote, the screen, or your "
            "car's steering-wheel buttons. Your answers go back into Anki through Anki's own scheduler, "
            "exactly as if you'd pressed the buttons in Anki."))
        layout.addSpacing(8)
        layout.addWidget(text(
            "<b>Setup takes about 10 minutes:</b>"
            "<ol style='margin-top:4px'>"
            "<li><b>Decks</b>: choose what to hear.</li>"
            "<li><b>Voice</b>: a one-time download of the natural voice.</li>"
            "<li><b>Phone</b>: scan a code with your phone's camera.</li>"
            "<li><b>Options</b>: the defaults are fine.</li></ol>"))
        layout.addWidget(text(
            "<b>In the car, safety first:</b> set everything up and press Start <i>before</i> you drive, and "
            "use only the steering-wheel buttons while driving.<br><br>"
            f"Free and open source, no account needed. <a href='{SETUP_GUIDE}'>Read the setup guide</a>"))
        layout.addStretch(1)

    # ----- 2. Decks -----
    def page_decks(self, layout: QVBoxLayout) -> None:
        layout.addWidget(heading("Decks"))
        layout.addWidget(text(
            "Tick the decks to hear. Subdecks come along. Your phone plays one deck at a time, top to bottom "
            "in <b>Play order</b> (drag or use ↑ ↓ to change it). Only cloze cards are played; the rest stay "
            "in Anki as usual."))
        row = QHBoxLayout()
        self.tree = QTreeWidget()
        self.tree.setHeaderLabels(["Deck", "Due today"])
        self.tree.header().setStretchLastSection(False)
        self.tree.header().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.tree.header().setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        row.addWidget(self.tree, 3)
        order_box = QVBoxLayout()
        order_box.addWidget(QLabel("<b>Play order</b>"))
        self.order = QListWidget()
        self.order.setDragDropMode(QAbstractItemView.DragDropMode.InternalMove)
        order_box.addWidget(self.order, 1)
        arrows = QHBoxLayout()
        up, down = QPushButton("↑ Up"), QPushButton("↓ Down")
        up.clicked.connect(lambda: self.move_deck(-1))
        down.clicked.connect(lambda: self.move_deck(1))
        arrows.addWidget(up)
        arrows.addWidget(down)
        order_box.addLayout(arrows)
        row.addLayout(order_box, 2)
        layout.addLayout(row, 1)
        self.fill_decks()
        self.tree.itemChanged.connect(self.deck_ticked)

    def fill_decks(self) -> None:
        chosen = list(self.config.get("decks") or [])
        tree = mw.col.sched.deck_due_tree()
        if not chosen and self.first_run:
            # Default: every top-level deck with cards due, in deck-list order.
            chosen = [n.name for n in tree.children if n.review_count + n.learn_count + n.new_count]
        self._filling = True

        def add(node, parent, prefix: str) -> None:
            for child in node.children:
                full = prefix + child.name
                due = child.review_count + child.learn_count + child.new_count
                item = QTreeWidgetItem([child.name, str(due) if due else ""])
                item.setData(0, Qt.ItemDataRole.UserRole, full)
                item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
                item.setCheckState(0, Qt.CheckState.Checked if full in chosen else Qt.CheckState.Unchecked)
                (parent.addChild(item) if isinstance(parent, QTreeWidgetItem) else self.tree.addTopLevelItem(item))
                add(child, item, full + "::")

        add(tree, self.tree, "")
        self.tree.expandAll()
        self.order.clear()
        existing = {self.tree_item_name(i) for i in self.all_items()}
        for name in chosen:
            if name in existing:
                self.order.addItem(name)
        self._filling = False

    def all_items(self):
        it = QTreeWidgetItemIterator(self.tree)
        while it.value():
            yield it.value()
            it += 1

    @staticmethod
    def tree_item_name(item) -> str:
        return item.data(0, Qt.ItemDataRole.UserRole)

    def deck_ticked(self, item, column: int) -> None:
        if self._filling or column != 0:
            return
        name = self.tree_item_name(item)
        listed = [self.order.item(i).text() for i in range(self.order.count())]
        if item.checkState(0) == Qt.CheckState.Checked and name not in listed:
            self.order.addItem(name)
        elif item.checkState(0) != Qt.CheckState.Checked and name in listed:
            self.order.takeItem(listed.index(name))

    def move_deck(self, step: int) -> None:
        row = self.order.currentRow()
        if row < 0 or not 0 <= row + step < self.order.count():
            return
        item = self.order.takeItem(row)
        self.order.insertItem(row + step, item)
        self.order.setCurrentRow(row + step)

    def chosen_decks(self) -> list[str]:
        return [self.order.item(i).text() for i in range(self.order.count())]

    # ----- Options -----
    def page_options(self, layout: QVBoxLayout) -> None:
        layout.addWidget(heading("Options"))
        layout.addWidget(text("The defaults suit most people."))
        layout.addSpacing(6)

        days_row = QHBoxLayout()
        days_row.addWidget(QLabel("Send cards due in the next"))
        self.days = QSpinBox()
        self.days.setRange(0, 7)
        self.days.setValue(int(self.config.get("days_ahead", 1)))
        days_row.addWidget(self.days)
        days_row.addWidget(QLabel("day(s) too, so their audio is on the phone ahead of time"))
        days_row.addStretch(1)
        layout.addLayout(days_row)
        layout.addWidget(small("1 is enough if you open Anki most days. Cards only play on the day they're due."))

        self.auto_voice = QCheckBox("Make audio by itself when I close Anki (only while plugged in)")
        self.auto_voice.setChecked(bool(self.config.get("auto_voice")))
        layout.addWidget(self.auto_voice)
        layout.addWidget(small("It runs in a window you can stop. Off: audio is only made when you press "
                               "<b>Make audio for today and tomorrow</b>. Turn it off on a slow computer if "
                               "another of your computers makes the audio."))

        self.auto_apply = QCheckBox("Apply my phone answers without asking")
        self.auto_apply.setChecked(bool(self.config.get("auto_apply")))
        layout.addWidget(self.auto_apply)
        layout.addWidget(small("Answers are picked up when Anki opens and when it syncs. Off: Anki shows what "
                               "they'll do and waits for <b>Apply</b>. Either way it makes a backup first, and "
                               "Edit ▸ Undo reverts them."))

        self.main_bar = QCheckBox("Show Audio Review on Anki's main screen")
        self.main_bar.setChecked(bool(self.config.get("main_bar", True)))
        layout.addWidget(self.main_bar)
        layout.addWidget(small("A box under your decks: what was sent, what your phone has, what's running "
                               "now, and the buttons."))

        self.check_updates = QCheckBox("Check for Audio Review updates when Anki opens")
        self.check_updates.setChecked(bool(self.config.get("check_updates", True)))
        layout.addWidget(self.check_updates)
        layout.addWidget(small("It fetches one small file from the Audio Review website; nothing about you or "
                               "your cards is sent. A new version shows in the box with an <b>Update</b> "
                               "button, and only installs when you press it."))
        layout.addStretch(1)

    # ----- Voice -----
    def page_voice(self, layout: QVBoxLayout) -> None:
        layout.addWidget(heading("Voice"))
        layout.addWidget(text(
            "Audio Review reads your cards with <b>Kokoro “Heart”</b>, a natural voice that runs on this "
            "computer: your cards are never sent anywhere to be read out."))
        layout.addSpacing(6)
        self.voice_status = text("Checking…")
        layout.addWidget(self.voice_status)
        self.voice_bar = QProgressBar()
        self.voice_bar.setVisible(False)
        layout.addWidget(self.voice_bar)
        row = QHBoxLayout()
        self.voice_button = QPushButton("Set up the voice")
        self.voice_button.clicked.connect(self.voice_clicked)
        row.addWidget(self.voice_button)
        row.addStretch(1)
        layout.addLayout(row)
        layout.addWidget(small(
            f"A one-time download of about {voice_setup.DOWNLOAD_MB} MB into a <i>CarReview</i> folder in your "
            "home folder; nothing is installed system-wide. You can carry on with the next steps while it "
            f"downloads. <a href='{SETUP_GUIDE}#voice'>What's downloaded</a>"))
        layout.addSpacing(10)

        speed, speed_layout = group("Speed (optional)")
        cores = os.cpu_count() or 4
        threads_row = QHBoxLayout()
        threads_row.addWidget(QLabel("Use"))
        self.threads = QSpinBox()
        self.threads.setRange(1, cores)
        self.threads.setValue(min(cores, int(self.config.get("voice_threads") or 3)))
        threads_row.addWidget(self.threads)
        threads_row.addWidget(QLabel(f"of {cores} processor threads"))
        threads_row.addStretch(1)
        speed_layout.addLayout(threads_row)
        speed_layout.addWidget(small("3 leaves the computer free while you study. More can help on a desktop."))
        self.gpu_status = text("Graphics card: checking…")
        speed_layout.addWidget(self.gpu_status)
        gpu_row = QHBoxLayout()
        self.gpu = QCheckBox("Make audio on the graphics card")
        self.gpu.setChecked(bool(self.config.get("voice_gpu")))
        self.gpu.setEnabled(False)
        gpu_row.addWidget(self.gpu)
        self.gpu_button = QPushButton("Use my NVIDIA graphics card")
        self.gpu_button.setVisible(False)
        self.gpu_button.clicked.connect(self.gpu_clicked)
        gpu_row.addWidget(self.gpu_button)
        gpu_row.addStretch(1)
        speed_layout.addLayout(gpu_row)
        speed_layout.addWidget(small(
            f"NVIDIA cards: about 3× faster, after a one-time download of about {voice_setup.NVIDIA_DOWNLOAD_GB} GB. "
            "If the card can't make audio, the processor is used instead. AMD and Intel cards: not yet."))
        layout.addWidget(speed)
        self.cards: list[str] = []
        self.gpu_ready = False
        layout.addStretch(1)
        self.engine: str | None = None
        self.engine_checked = False

    def check_engine(self) -> None:
        if job.running:
            return

        custom = self.config.get("python")
        python = Path(custom) if custom else voice_setup.helper_python()

        def work() -> None:
            self.engine = voice_setup.installed_engine(python)
            self.cards = voice_setup.graphics_cards()
            self.gpu_ready = voice_setup.gpu_engine_installed(python)
            self.engine_checked = True

        threading.Thread(target=work, daemon=True).start()

    def voice_clicked(self) -> None:
        if job.running:
            job.cancel = True
            return
        reason = voice_setup.supported()
        if reason:
            showWarning(reason, parent=self)
            return
        start_voice_setup()

    def refresh_voice(self) -> None:
        if job.running:
            self.voice_status.setText(f"<b>{job.label}</b>")
            self.voice_bar.setVisible(True)
            if job.fraction is None:
                self.voice_bar.setRange(0, 0)  # busy, can't be measured
            else:
                self.voice_bar.setRange(0, 1000)
                self.voice_bar.setValue(int(job.fraction * 1000))
            self.voice_button.setText("Stop" if not job.cancel else "Stopping…")
            return
        self.voice_bar.setVisible(False)
        if job.finished:
            job.finished = False
            self.engine_checked = False
            self.check_engine()  # what's installed now (the voice, or the NVIDIA engine)
        if job.error:
            self.voice_status.setText(f"<span style='color:#c0392b'><b>{job.error}</b></span> "
                                      f"<a href='{TROUBLESHOOTING_URL}'>Troubleshooting</a>")
            self.voice_button.setText("Try again")
            return
        if not self.engine_checked:
            return
        if self.engine:
            self.voice_status.setText("<span style='color:#27ae60'><b>✓ The voice is ready.</b></span>"
                                      + (" (PyTorch engine)" if self.engine == "torch" else ""))
            self.voice_button.setText("Reinstall the voice")
            self.refresh_gpu()
        else:
            self.voice_status.setText("<b>Not set up yet.</b>")
            self.voice_button.setText("Set up the voice")

    def refresh_gpu(self) -> None:
        nvidia = any("nvidia" in c.lower() for c in self.cards)
        last = voice_setup.last_device()
        lines = [f"<b>Graphics card:</b> {', '.join(self.cards) or 'none found'}"]
        if self.gpu_ready:
            lines.append("NVIDIA engine installed ✓")
        if last.get("device") == "graphics card":
            lines.append("<span style='color:#27ae60'>audio is being made on it</span>")
        elif self.gpu_ready and last.get("note"):
            lines.append(f"<span style='color:#c0392b'>{last['note']}</span>")
        self.gpu_status.setText(" · ".join(lines))
        self.gpu.setEnabled(self.gpu_ready and self.engine == "onnx")
        if not self.gpu_ready:
            self.gpu.setChecked(False)
        self.gpu_button.setVisible(nvidia and self.engine == "onnx" and not voice_setup.gpu_supported())
        self.gpu_button.setText("Remove NVIDIA's engine" if self.gpu_ready else "Use my NVIDIA graphics card")

    def gpu_clicked(self) -> None:
        if job.running:
            return
        if self.gpu_ready:
            if askUser("Remove NVIDIA's engine and go back to making audio on the processor? "
                       "(Frees about 3 GB.)", parent=self):
                self.gpu.setChecked(False)
                start_voice_setup(voice_setup.remove_gpu)
            return
        if askUser(f"Download NVIDIA's engine (about {voice_setup.NVIDIA_DOWNLOAD_GB} GB, "
                   f"{voice_setup.NVIDIA_DISK_GB} GB on disk) so audio is made on your graphics card? "
                   "It's checked like the rest of the voice, and Audio Review tests the card afterwards.",
                   parent=self):
            self.gpu.setChecked(True)
            start_voice_setup(voice_setup.install_gpu)

    # ----- Phone & computers -----
    def page_phone(self, layout: QVBoxLayout) -> None:
        layout.addWidget(heading("Phone & computers"))
        self.phone_status = text("")
        layout.addWidget(self.phone_status)
        layout.addSpacing(4)

        connect, connect_layout = group("Connect your phone")
        row = QHBoxLayout()
        self.qr = QLabel()
        self.qr.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.qr.setFixedSize(230, 230)
        self.qr.setScaledContents(True)
        row.addWidget(self.qr)
        row.addWidget(text(
            "<ol style='margin-left:-20px; margin-top:0'>"
            "<li>Point your phone's <b>Camera</b> at this code and tap the link.</li>"
            "<li><b>Add it to your Home Screen</b>.<br>iPhone: Share <b>□↑</b> ▸ Add to Home Screen.<br>"
            "Android: <b>⋮</b> ▸ Add to Home screen.</li>"
            "<li><b>Open Audio Review from the Home Screen.</b> It says “Paired ✓”.</li></ol>"
            "<small>Keep this code private: it's the key to your cards. Everything is encrypted on this "
            "computer and your phone.</small>"), 1)
        connect_layout.addLayout(row)
        layout.addWidget(connect)

        others, others_layout = group("Use Anki on more than one computer?")
        others_layout.addWidget(text(
            "Your phone can get cards from all your computers. Connect the phone to one of them, then:"))
        buttons = QHBoxLayout()
        for label, tip, handler, where in (
                ("Add another computer…", "Shows a one-time code to type on your other computer",
                 self.add_computer_clicked, "on the computer your phone is connected to"),
                ("Join from another computer…", "Type the code your other computer shows",
                 self.join_clicked, "on the computer you're adding")):
            column = QVBoxLayout()
            button = QPushButton(label)
            button.setToolTip(tip)
            button.clicked.connect(handler)
            column.addWidget(button)
            hint = QLabel(f"<small>{where}</small>")
            hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
            column.addWidget(hint)
            buttons.addLayout(column)
        buttons.addStretch(1)
        others_layout.addLayout(buttons)
        others_layout.addWidget(small("Whichever computer you use sends your cards; the newest list wins, and "
                                      "audio is only made once. Sync Anki when you switch computers."))
        layout.addWidget(others)

        repair = QPushButton("Phone lost or replaced? Make a new code…")
        repair.setFlat(True)
        repair.setStyleSheet("text-align:left; color:palette(link)")
        repair.clicked.connect(self.repair_clicked)
        layout.addWidget(repair)
        layout.addStretch(1)

    def phone_status_html(self) -> str:
        """Where this computer stands, in one line."""
        import json

        try:
            pairing = json.loads(PAIRING.read_text()) if PAIRING.exists() else {}
        except (OSError, ValueError):
            pairing = {}
        if pairing.get("joined_from"):
            return ok_line(True, f"This computer sends to the same phone as <b>{pairing['joined_from']}</b>.")
        if (HOME / "last-sent.json").exists():
            return ok_line(True, "This computer sends cards to your phone.")
        return ok_line(False, "No phone yet: scan the code below with your phone, or join a phone your other "
                              "computer already uses.")

    def show_qr(self) -> None:
        forget_what_phone_has()  # a phone may be (re)pairing, with no audio yet: the next send checks
        self.qr.setPixmap(qr_pixmap(pairing_link(load_pairing())))
        self.phone_status.setText(self.phone_status_html())

    def run_helper_here(self, *args: str) -> tuple[bool, str]:
        """Run a short helper command with a wait cursor: (worked, its output or error)."""
        from aqt.qt import QApplication, QCursor

        from . import anki_addon

        if not voice_setup.helper_python().exists():
            return False, "Set up the voice on this computer first (the Voice step): it also does the encryption."
        QApplication.setOverrideCursor(QCursor(Qt.CursorShape.WaitCursor))
        try:
            result = anki_addon.run_helper(*args)
        except Exception as err:  # noqa: BLE001 - shown to the user
            return False, str(err)
        finally:
            QApplication.restoreOverrideCursor()
        if result.returncode != 0:
            lines = [line for line in result.stderr.strip().splitlines() if line.strip()]
            return False, lines[-1] if lines else "It didn't work (no details)."
        return True, result.stdout.strip()

    def add_computer_clicked(self) -> None:
        import json

        from aqt.qt import QMessageBox

        ok, out = self.run_helper_here("join-offer")
        if not ok:
            showWarning(f"Couldn't make a code: {out}", parent=self)
            return
        code = json.loads(out)["code"]
        box = QMessageBox(self)
        box.setWindowTitle("Audio Review: add another computer")
        box.setText(f"<p>On your other computer, in Anki: <b>Tools ▸ Audio Review ▸ Settings ▸ Phone ▸ Join from "
                    f"another computer</b>, and type this code:</p>"
                    f"<p style='font-size:28px; font-weight:700; letter-spacing:3px'>{code}</p>"
                    "<p>It works once, for the next 30 minutes. Keep this window open until the other computer "
                    "says it has joined. Both computers then send to the same phone; the phone doesn't change.</p>")
        box.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        box.addButton("Done", QMessageBox.ButtonRole.AcceptRole)
        box.exec()
        from . import anki_addon

        anki_addon.start_helper("join-cancel", code)  # used or not, the code stops working now

    def join_clicked(self) -> None:
        from aqt.qt import QInputDialog

        code, ok = QInputDialog.getText(self, "Audio Review: join from another computer",
                                        "On the computer that's paired with your phone, open Tools ▸ Audio Review ▸ "
                                        "Settings ▸ Phone ▸ Add another computer.\nType the code it shows:")
        if not ok or not code.strip():
            return
        from .pairing import clean_join_code

        if clean_join_code(code) is None:
            showWarning("That isn't a join code. It's 10 letters and digits, like ABCDE-FGHJK.", parent=self)
            return
        if (HOME / "last-sent.json").exists() and not askUser(
                "This computer has been sending to a phone with its own code. After joining, it sends to the "
                "phone your other computer uses instead. Join?", parent=self):
            return
        ok, out = self.run_helper_here("join", code)
        if not ok:
            showWarning(out, parent=self)
            return
        import json

        other = json.loads(out).get("from") or "your other computer"
        self.show_qr()
        tooltip(f"Joined ✓ This computer now sends to the same phone as {other}.", parent=self, period=8000)

    def repair_clicked(self) -> None:
        if not askUser("Make a new pairing code? The phone that's paired now stops working until it scans "
                       "the new code, and any other computers that joined it need to join again.", parent=self):
            return
        repair_pairing()
        self.show_qr()
        tooltip("New code made. Scan it with your phone.", parent=self)

    # ----- Done (first time only) -----
    def page_done(self, layout: QVBoxLayout) -> None:
        self.done_heading = heading("You're all set")
        layout.addWidget(self.done_heading)
        self.checklist = text("")
        layout.addWidget(self.checklist)
        row = QHBoxLayout()
        self.prepare_button = QPushButton("Make audio for today and tomorrow now")
        self.prepare_button.clicked.connect(self.prepare_now)
        row.addWidget(self.prepare_button)
        row.addStretch(1)
        layout.addLayout(row)
        layout.addWidget(small("The first time this takes a while; a window shows progress and you can keep "
                               "using the computer."))
        layout.addSpacing(10)
        self.summary = text("")
        layout.addWidget(self.summary)
        layout.addStretch(1)

    def fill_summary(self) -> None:
        decks = self.chosen_decks()
        voice_ok = bool(self.engine)
        checks = [
            ok_line(bool(decks), f"<b>Decks</b>: {', '.join(decks)}" if decks else "<b>Decks</b>: none chosen yet (step 2)"),
            ok_line(voice_ok, "<b>Voice</b>: ready" if voice_ok else
                    "<b>Voice</b>: downloading… you can press Finish; it carries on" if job.running else
                    "<b>Voice</b>: not set up yet (step 3)"),
            ok_line(None, "<b>Phone</b>: if you scanned the code in step 4, you're connected."),
        ]
        ready = bool(decks) and (voice_ok or job.running)
        self.done_heading.setText(f"<h2 style='margin:0 0 4px 0'>{'You’re all set' if ready else 'Almost done'}</h2>")
        self.checklist.setText("".join(checks))
        self.summary.setText(
            "<b>Every day</b><ol style='margin-top:4px'>"
            "<li><b>Close or sync Anki</b>: your cards go to your phone"
            + (", and new audio is made while plugged in." if self.auto_voice.isChecked()
               else ". Press <b>Make audio for today and tomorrow</b> (under your decks) for new cards.") + "</li>"
            "<li><b>On your phone</b>: open Audio Review, tap <b>Sync</b>, then <b>Start</b>.</li>"
            "<li><b>Back in Anki</b>: your answers are picked up when it syncs"
            + (" and applied." if self.auto_apply.isChecked() else ", with an <b>Apply</b> button.") + "</li></ol>"
            f"<a href='{SETUP_GUIDE}'>Read the setup guide</a>")
        self.prepare_button.setEnabled(bool(decks) and voice_ok)

    def prepare_now(self) -> None:
        from . import anki_addon

        self.save(close=False)
        anki_addon.prepare_audio()

    # ----- saving -----
    def collect(self) -> dict:
        cfg = dict(self.config)
        cfg.update({
            "decks": self.chosen_decks(),
            "days_ahead": self.days.value(),
            "auto_voice": self.auto_voice.isChecked(),
            "auto_apply": self.auto_apply.isChecked(),
            "main_bar": self.main_bar.isChecked(),
            "check_updates": self.check_updates.isChecked(),
            "voice_threads": self.threads.value(),
            "voice_gpu": self.gpu.isChecked(),
            "setup_done": True,
            "profile": mw.pm.name,  # saving settings here makes this the profile Audio Review works in
        })
        return cfg

    def save(self, close: bool = True) -> None:
        cfg = self.collect()
        mw.addonManager.writeConfig(__name__, cfg)
        self.config = cfg
        if cfg["decks"]:
            try:
                from . import anki_addon

                anki_addon.remember_settings()  # the helper reads the voice settings from there
            except Exception as err:  # saving the settings themselves must not fail over this
                print(f"Audio Review: couldn't pass the settings to the helper yet: {err}")
        try:
            from . import main_bar

            main_bar.redraw()  # show or hide the bar on the main screen
        except Exception as err:
            print(f"Audio Review: couldn't redraw the main screen: {err}")
        if close:
            self.timer.stop()
            self.accept()
            if not cfg["decks"]:
                tooltip("Audio Review: saved. No decks are chosen, so nothing goes to your phone yet.", period=6000)
            elif self.first_run:
                tooltip("Audio Review is set up. Close or sync Anki and your cards go to your phone.", period=6000)
            else:
                tooltip("Audio Review settings saved.", period=3000)

    def reject(self) -> None:
        self.timer.stop()
        super().reject()


def open_settings(start_at: str = "Welcome", first_run: bool = False) -> None:
    if not mw.col:
        return
    existing = getattr(mw, "_car_review_settings", None)
    if existing is not None and existing.isVisible():
        existing.go_to(start_at)
        existing.raise_()
        existing.activateWindow()
        return
    config = mw.addonManager.getConfig(__name__) or {}
    if not first_run and start_at == "Welcome":
        start_at = "Decks"
    dialog = SettingsDialog(config, DEFAULTS, first_run=first_run, start_at=start_at)
    dialog.show()  # not modal, so Anki stays usable while the voice downloads
    mw._car_review_settings = dialog  # keep a reference
