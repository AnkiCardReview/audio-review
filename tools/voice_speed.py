"""How fast the voice makes clips, where the time goes, and what running several copies at once gives.

    ~/CarReview/venv/Scripts/python tools/voice_speed.py [--gpu] [--copies 1 2 4 8] [--clips 240]

Made-up card text only; nothing is saved. Each copy is its own process with its own voice (as a
cloud worker would run), all working through one shared list of clips. Answers the question:
is the graphics card (or processor) busy, or waiting on the pronunciation rules and MP3 encoding?
"""

from __future__ import annotations

import argparse
import multiprocessing as mp
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "addon"))

# Made-up clips, about as long as real ones (real cards average ~60 characters a clip).
TEXTS = [
    "In COPD with chronic CO2 retention, the blood gas shows a blank with a raised bicarbonate.",
    "compensated respiratory acidosis.",
    "Metoprolol is a which drug class? blocker.",
    "beta-1 selective.",
    "The most common cause of community-acquired pneumonia is blank.",
    "Streptococcus pneumoniae.",
    "First-line treatment for an uncomplicated urinary tract infection is blank.",
    "nitrofurantoin.",
    "Loop diuretics act on the blank of the loop of Henle.",
    "thick ascending limb.",
    "A raised anion gap metabolic acidosis with a high osmolar gap suggests blank.",
    "methanol or ethylene glycol.",
    "Warfarin blocks the vitamin K dependent clotting factors two, seven, nine and ten, and protein C and S.",
    "Heparin works by activating blank.",
    "antithrombin.",
    "The cranial nerve that leaves through the jugular foramen with nine and eleven is blank.",
]


def worker(model_dir: str, gpu: bool, threads: int, jobs, results, ready, go) -> None:
    import numpy as np
    import onnxruntime as ort
    import lameenc
    from kokoro_onnx import Kokoro
    from misaki import en, espeak

    g2p = en.G2P(trf=False, british=False, fallback=espeak.EspeakFallback(british=False), unk="")
    options = ort.SessionOptions()
    options.intra_op_num_threads = threads
    options.inter_op_num_threads = 1
    providers = [("CUDAExecutionProvider", {"cudnn_conv_algo_search": "HEURISTIC"}), "CPUExecutionProvider"] if gpu \
        else ["CPUExecutionProvider"]
    if gpu and hasattr(ort, "preload_dlls"):
        ort.preload_dlls()
    session = ort.InferenceSession(str(Path(model_dir) / "kokoro-v1.0.fp16.onnx"), options, providers=providers)
    model = Kokoro.from_session(session, str(Path(model_dir) / "voices-v1.0.bin"))
    for text in TEXTS:  # warm up on every length once
        model.create(g2p(text)[0], voice="af_heart", speed=1.0, is_phonemes=True)
    ready.put(session.get_providers()[0])
    go.wait()
    spent = {"pronounce": 0.0, "voice": 0.0, "mp3": 0.0, "clips": 0, "audio": 0.0}
    while True:
        text = jobs.get()
        if text is None:
            break
        t0 = time.perf_counter()
        phonemes, _ = g2p(text)
        t1 = time.perf_counter()
        audio, _ = model.create(phonemes, voice="af_heart", speed=1.0, is_phonemes=True)
        t2 = time.perf_counter()
        pcm = (np.clip(audio, -1, 1) * 32767).astype(np.int16).tobytes()
        enc = lameenc.Encoder()
        enc.set_bit_rate(48)
        enc.set_in_sample_rate(24000)
        enc.set_channels(1)
        enc.set_quality(2)
        enc.encode(pcm) + enc.flush()
        t3 = time.perf_counter()
        spent["pronounce"] += t1 - t0
        spent["voice"] += t2 - t1
        spent["mp3"] += t3 - t2
        spent["clips"] += 1
        spent["audio"] += len(audio) / 24000
    results.put(spent)


def run(copies: int, clips: int, gpu: bool, threads: int, model_dir: str) -> None:
    ctx = mp.get_context("spawn")
    jobs, results, ready, go = ctx.Queue(), ctx.Queue(), ctx.Queue(), ctx.Event()
    procs = [ctx.Process(target=worker, args=(model_dir, gpu, threads, jobs, results, ready, go)) for _ in range(copies)]
    for p in procs:
        p.start()
    on = {ready.get() for _ in procs}
    for i in range(clips):
        jobs.put(TEXTS[i % len(TEXTS)])
    for _ in procs:
        jobs.put(None)
    started = time.perf_counter()
    go.set()
    parts = [results.get() for _ in procs]
    took = time.perf_counter() - started
    for p in procs:
        p.join()
    total = {k: sum(p[k] for p in parts) for k in parts[0]}
    busy = total["pronounce"] + total["voice"] + total["mp3"]
    print(f"{copies} cop{'y' if copies == 1 else 'ies'} ({', '.join(sorted(on))}, {threads} thread{'s' * (threads > 1)} each): "
          f"{clips} clips in {took:.1f} s = {clips / took:.1f} clips/s, {took / clips:.3f} s per clip; "
          f"{total['audio'] / took:.0f}x real time")
    print(f"   inside each clip: pronunciation {total['pronounce'] / busy:.0%}, voice {total['voice'] / busy:.0%}, "
          f"MP3 {total['mp3'] / busy:.0%}; avg clip {total['audio'] / total['clips']:.1f} s of speech")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--gpu", action="store_true", help="use the NVIDIA card (CUDA)")
    ap.add_argument("--copies", type=int, nargs="+", default=[1, 2, 4, 8])
    ap.add_argument("--clips", type=int, default=240)
    ap.add_argument("--threads", type=int, default=3, help="processor threads per copy")
    ap.add_argument("--model-dir", default=str(Path.home() / "CarReview" / "voice"))
    args = ap.parse_args()
    for n in args.copies:
        run(n, args.clips, args.gpu, args.threads, args.model_dir)


if __name__ == "__main__":
    main()
