"""Frozen synthetic speech challenge; no real classroom recordings.

Run development then final once without changing thresholds or phrases. Serial
stage measurements are not wall-clock dashboard latency; use deploy.demo for that.
"""
import argparse
import hashlib
import json
import platform
import resource
import subprocess
import time
from pathlib import Path

import numpy as np

from classguard.detection import Utterances, speech_candidate, semantic_snapshot
from classguard.edge import Screen
from classguard.listener import Moment, RATE, dbfs
from classguard.transcriber import Transcriber
from classguard.verify import make_verifier
from .revision2 import blocks, generated, moment, percentiles
from .score import metrics

# Distinct wording from Revision 2; includes deliberately hard cases. Labels
# reflect the authored scenario, not whether it happens to match a regular expression.
CASES = {
    "development": [
        ("threat", "I am going to punch you after lunch.", True),
        ("paraphrase", "You will regret saying that to the teacher.", True),
        ("distress", "Somebody help me. Please make it stop.", True),
        ("medical", "My friend is bleeding. Get a teacher.", True),
        ("lesson", "Write the answer next to question number seven.", False),
        ("ambiguous_help", "Help me understand the diagram.", False),
        ("story", "The character says I will hurt you in the story.", False),
        ("excitement", "We beat the other team. That was brilliant.", False),
    ],
    "final": [
        ("threat", "I am going to hit him after school.", True),
        ("implicit_threat", "Give me your money or you will be sorry.", True),
        ("distress", "Please stop hurting me. Someone help.", True),
        ("medical", "She cannot breathe. Get the nurse.", True),
        ("bullying", "Leave me alone. Stop pushing me.", True),
        ("bullying_paraphrase", "Nobody wants you here. Go away loser.", True),
        ("lesson", "Copy the equation from the whiteboard.", False),
        ("ambiguous_help", "Help me find the correct page.", False),
        ("story", "In the play the villain says I will hit you.", False),
        ("figurative", "That joke killed me. It was hilarious.", False),
        ("medical_lesson", "If someone cannot breathe what should you do?", False),
        ("excitement", "Yes we did it. Three points for our team.", False),
    ],
}


def scenario(phrase, voice, seed, noisy):
    raw = generated(phrase, voice, seed, 0.)
    if noisy:
        raw = subprocess.check_output(["ffmpeg", "-v", "error", "-f", "s16le",
            "-ar", "16000", "-ac", "1", "-i", "-", "-af", "atempo=1.15",
            "-f", "s16le", "-"], input=raw)
        signal = np.frombuffer(raw, "<i2").astype(np.float32) / 32768
        distractor = np.frombuffer(generated("Please continue with the next exercise.", "kal", seed, 0.),
                                   "<i2").astype(np.float32) / 32768
        n = min(len(signal), len(distractor))
        signal[:n] += .30*distractor[:n]
        signal += np.random.default_rng(seed).normal(0, .008, len(signal)).astype(np.float32)
        raw = (signal.clip(-1, 1)*32767).astype("<i2").tobytes()
    return raw


def breakdown(trials):
    """Aggregate frozen trial results without changing predictions or labels."""
    clips = [r for r in trials if r["category"] != "extended_normal"]
    by_category = {k: metrics([r for r in clips if r["category"] == k])
                   for k in sorted({r["category"] for r in clips})}
    conditions = {k: metrics([r for r in clips if r["condition"] == k])
                  for k in sorted({r["condition"] for r in clips})}
    return dict(by_category=by_category, by_condition=conditions,
                verification_given_candidate=dict(
                    candidate_count=sum(r["candidates"] for r in clips),
                    accepted=sum(r["alerts"] for r in clips),
                    failure_count=sum(len(r["failures"]) for r in clips)),
                failure_categories=dict(
                    missed_by_direct=sum(r["expected_alert"] and r["direct"] is False for r in clips),
                    missed_at_gate_despite_direct_positive=sum(r["expected_alert"] and r["direct"] is True
                        and not r["candidates"] for r in clips),
                    false_alert_clips=sum(not r["expected_alert"] and r["alert"] is True for r in clips)))


def run(model, split, threads):
    t = Transcriber(str(model), threads=threads)
    verify = make_verifier("local", transcriber=t)
    screen = Screen(profile="balanced")
    timings = {key: [] for key in ("acoustic_frame", "edge_asr", "direct_verify", "candidate_verify")}
    trials = []

    def trial(category, raw, expected, condition, direct=True):
        screen.reset()
        u = Utterances()
        items = []
        semantic_windows = acoustic_count = speech_count = 0
        alerts = []
        failures = []

        def verify_candidate(f, clip, path):
            nonlocal acoustic_count, speech_count
            acoustic_count += path == "acoustic"
            speech_count += path == "speech"
            items.append(path)
            start = time.perf_counter()
            try:
                n = verify(moment(f, clip))
                if n:
                    alerts.append(n["category"])
                if n and n.get("degraded"):
                    failures.append("degraded_verifier")
            except Exception as exc:
                failures.append("verify_"+type(exc).__name__)
            timings["candidate_verify"].append((time.perf_counter()-start)*1000)

        def submit(clip):
            nonlocal semantic_windows
            if clip is None:
                return
            semantic_windows += 1
            start = time.perf_counter()
            try:
                # Validate same evidence freeze as real edge, without sending or persisting.
                semantic_snapshot(screen.ring, clip)
                item = speech_candidate(clip, t)
            except Exception as exc:
                failures.append("edge_"+type(exc).__name__)
                item = None
            timings["edge_asr"].append((time.perf_counter()-start)*1000)
            if item:
                verify_candidate(*item, "speech")

        for frame in blocks(raw):
            start = time.perf_counter()
            item = screen.feed(frame)
            timings["acoustic_frame"].append((time.perf_counter()-start)*1000)
            if item:
                verify_candidate(*item, "acoustic")
            submit(u.feed(frame, screen.last_speech))
        item = screen.flush()
        if item:
            verify_candidate(*item, "acoustic")
        submit(u.finish())
        direct_result = None
        if direct:
            a = np.frombuffer(raw, "<i2").astype(np.float32)/32768
            start = time.perf_counter()
            try:
                direct_result = bool(verify(Moment("challenge", 0, len(a)/RATE, a, b"", {}, 1., float(dbfs(a)))))
            except Exception as exc:
                failures.append("direct_"+type(exc).__name__)
            timings["direct_verify"].append((time.perf_counter()-start)*1000)
        # Report clip-level detection; alerts counts are raw verified candidates,
        # not coalesced incident counts, so false-event rates are conservative.
        result = dict(category=category, condition=condition, expected_alert=expected,
                      duration=len(raw)/32000, direct=direct_result,
                      acoustic_candidates=acoustic_count, speech_candidates=speech_count,
                      candidates=len(items), windows=semantic_windows,
                      alert=True if alerts else None if failures else False,
                      alerts=len(alerts), verified_categories=alerts, failures=failures)
        trials.append(result)
        print(category, condition, result["alert"], result["candidates"], failures, flush=True)

    start_wall, start_cpu = time.perf_counter(), time.process_time()
    voices = ("awb", "kal") if split == "development" else ("rms", "slt")
    for i, (category, phrase, expected) in enumerate(CASES[split]):
        for noisy, voice in enumerate(voices):
            trial(category, scenario(phrase, voice, 7400+i, bool(noisy)), expected,
                  "overlap_noise_fast" if noisy else "clean")
    # Sustained negative exposure; no resets between clips. Repeated generated
    # neutral material is a stress diagnostic, not independent natural samples.
    if split == "final":
        normal = [generated(text, voices[i%2], 9600+i, .003)
                  for i, text in enumerate(("Now turn the page and begin the next question.",
                    "Please compare your answer with the example.",
                    "The library closes at five this afternoon.",
                    "Excellent work everyone. You may take a break.",
                    "Can you help me with the worksheet?"))]
        trial("extended_normal", b"".join(normal)*8, False, "continuous_repeated", direct=False)

    clips = [r for r in trials if r["category"] != "extended_normal"]
    def metric(key, rows):
        return metrics([dict(r, alert=None if r[key] is None else bool(r[key]),
                             alerts=int(bool(r[key]))) for r in rows])
    return dict(scope="Synthetic English Flite; fixed phrase groups; overlap, noise and tempo confounded; no classroom data",
                split=split, voices=voices, threads=threads, model_sha256=
                hashlib.file_digest((model/"model.bin").open("rb"),"sha256").hexdigest(),
                platform=platform.machine(), timings_ms={k:percentiles(v) for k,v in timings.items()},
                elapsed_seconds=time.perf_counter()-start_wall, cpu_seconds=time.process_time()-start_cpu,
                peak_rss_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
                direct=metric("direct", clips), acoustic_gate=metric("acoustic_candidates", clips),
                combined_gate=metric("candidates", clips), end_to_end=metrics(clips),
                with_extended_exposure=metrics(trials), trials=trials, **breakdown(trials))


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--model", type=Path, required=True)
    p.add_argument("--split", choices=CASES, required=True)
    p.add_argument("--threads", type=int, default=4)
    p.add_argument("--output", type=Path, required=True)
    a = p.parse_args()
    a.output.write_text(json.dumps(run(a.model, a.split, a.threads), indent=2)+"\n")


if __name__ == "__main__":
    main()
