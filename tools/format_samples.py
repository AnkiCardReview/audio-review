"""Make the audio-format test: the same made-up cards in several formats, for docs/format-test.html.

Speech in the default voice, saved as the original (uncompressed) and in each format being
considered, so they can be compared by ear on a phone and a car's speakers. MP3 uses lameenc,
the same encoder the helper uses; Opus and AAC use ffmpeg (a developer tool, not something
users need).

    ~/CarReview/venv/Scripts/python tools/format_samples.py

Writes docs/formats/ (clips and formats.json). Only made-up cards: the folder is public.
"""

from __future__ import annotations

import json
import random
import subprocess
import sys
import tempfile
import wave
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "addon"))

from car_review import speech  # noqa: E402
from car_review.voice import RATE, Voice  # noqa: E402

OUT = ROOT / "docs" / "formats"

# Made-up cards with what tends to suffer first in compression: s and t sounds, numbers, long words.
CARDS = [
    "In COPD with chronic CO2 retention, the blood gas shows a {{c1::compensated respiratory acidosis}} "
    "with a raised bicarbonate.",
    "Metoprolol is a {{c1::beta-1 selective}} blocker; in heart failure it starts at 12.5 mg twice daily, "
    "and it's stopped slowly to avoid rebound tachycardia.",
]

# (id, what it is, file extension, MIME type, how to make it)
FORMATS = [
    ("mp3-48", "MP3, 48 kbps (what Audio Review uses now)", "mp3", "audio/mpeg", ("lame", 48)),
    ("mp3-32", "MP3, 32 kbps", "mp3", "audio/mpeg", ("lame", 32)),
    ("mp3-24", "MP3, 24 kbps", "mp3", "audio/mpeg", ("lame", 24)),
    ("opus-32", "Opus, 32 kbps (WebM)", "webm", "audio/webm; codecs=opus", ("ffmpeg", ["-c:a", "libopus", "-b:a", "32k", "-f", "webm"])),
    ("opus-24", "Opus, 24 kbps (WebM)", "webm", "audio/webm; codecs=opus", ("ffmpeg", ["-c:a", "libopus", "-b:a", "24k", "-f", "webm"])),
    ("opus-16", "Opus, 16 kbps (WebM)", "webm", "audio/webm; codecs=opus", ("ffmpeg", ["-c:a", "libopus", "-b:a", "16k", "-f", "webm"])),
    ("opus-24-caf", "Opus, 24 kbps (CAF, Apple's container)", "caf", "audio/x-caf", ("ffmpeg", ["-c:a", "libopus", "-b:a", "24k", "-f", "caf"])),
    ("opus-24-ogg", "Opus, 24 kbps (Ogg)", "ogg", "audio/ogg; codecs=opus", ("ffmpeg", ["-c:a", "libopus", "-b:a", "24k", "-f", "ogg"])),
    ("aac-32", "AAC, 32 kbps (M4A)", "m4a", "audio/mp4", ("ffmpeg", ["-c:a", "aac", "-b:a", "32k", "-movflags", "+faststart", "-f", "mp4"])),
    ("aac-24", "AAC, 24 kbps (M4A)", "m4a", "audio/mp4", ("ffmpeg", ["-c:a", "aac", "-b:a", "24k", "-movflags", "+faststart", "-f", "mp4"])),
]


def pcm16(samples) -> bytes:
    import numpy as np

    return (np.clip(samples, -1, 1) * 32767).astype(np.int16).tobytes()


def write_wav(path: Path, pcm: bytes) -> None:
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes(pcm)


def lame(pcm: bytes, kbps: int) -> bytes:
    import lameenc

    enc = lameenc.Encoder()
    enc.set_bit_rate(kbps)
    enc.set_in_sample_rate(RATE)
    enc.set_channels(1)
    enc.set_quality(2)
    return enc.encode(pcm) + enc.flush()


def ffmpeg(wav: Path, args: list[str]) -> bytes:
    out = wav.with_name("encoded.bin")  # a real file: CAF and MP4 can't be written to a pipe
    result = subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-i", str(wav), "-ac", "1",
                             "-map_metadata", "-1", *args, str(out)], capture_output=True)
    if result.returncode != 0:
        raise RuntimeError(f"ffmpeg {' '.join(args)}: {result.stderr.decode(errors='replace')[-500:]}")
    data = out.read_bytes()
    out.unlink()
    return data


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    for old in OUT.iterdir():
        old.unlink()
    voice = Voice()
    clips = []  # (name, spoken text)
    for n, html in enumerate(CARDS, 1):
        spoken = speech.to_speech(html, 1)
        clips += [(f"{n}-q", spoken.spoken_question()), (f"{n}-a", spoken.answer_text())]

    letters = [chr(ord("A") + i) for i in range(len(FORMATS))]
    order = list(range(len(FORMATS)))
    random.Random(20261206).shuffle(order)  # blind: letters don't follow the list above

    manifest = {"cards": [], "original": {"ext": "wav", "mime": "audio/wav", "bytes": 0}, "formats": []}
    entries = {fid: {"id": fid, "label": label, "ext": ext, "mime": mime, "bytes": 0}
               for fid, label, ext, mime, _ in FORMATS}
    with tempfile.TemporaryDirectory() as tmp:
        seconds = 0.0
        for name, text in clips:
            pcm = pcm16(voice.samples(text))
            seconds += len(pcm) / 2 / RATE
            wav = Path(tmp) / f"{name}.wav"
            write_wav(wav, pcm)
            (OUT / f"original-{name}.wav").write_bytes(wav.read_bytes())
            manifest["original"]["bytes"] += wav.stat().st_size
            for fid, _label, ext, _mime, (how, spec) in FORMATS:
                data = lame(pcm, spec) if how == "lame" else ffmpeg(wav, spec)
                (OUT / f"{fid}-{name}.{ext}").write_bytes(data)
                entries[fid]["bytes"] += len(data)
        for letter, index in zip(letters, order):
            fid = FORMATS[index][0]
            entries[fid]["letter"] = letter
            (OUT / f"say-{letter}.mp3").write_bytes(lame(pcm16(voice.samples(f"Sample {letter}.")), 48))
    current = entries["mp3-48"]["bytes"]
    for e in entries.values():
        e["vs_now"] = round(e["bytes"] / current, 2)
    manifest["cards"] = [name for name, _ in clips]
    manifest["seconds"] = round(seconds, 1)
    manifest["formats"] = sorted(entries.values(), key=lambda e: e["letter"])
    (OUT / "formats.json").write_text(json.dumps(manifest, indent=1), encoding="utf-8")
    for e in manifest["formats"]:
        print(f"{e['letter']}  {e['label']:45} {e['bytes'] / 1000:6.1f} KB  {e['vs_now']:.2f}x")
    print(f"original: {manifest['original']['bytes'] / 1000:.0f} KB for {seconds:.1f} s of speech")


if __name__ == "__main__":
    main()
