"""Pi or laptop. No database, transcription or dashboard dependencies."""

import argparse
import json
import os
import queue
import threading
import time
import wave
from collections import deque
from functools import partial
from pathlib import Path
from uuid import uuid4

import numpy as np

from .listener import CONCERN, HOP, RATE, Silero, Yamnet, dbfs, microphone
from .wire import TTL, Link
from .detection import acoustic_trigger, Utterances, semantic_snapshot, speech_factory
from .inference import IsolatedInference


def blocks(path, fast=False, on_frame=None):
    with wave.open(str(path), "rb") as wav:
        if wav.getparams()[:3] != (1, 2, RATE):
            raise ValueError("expected mono 16 kHz PCM16")
        # Capture continues on its own clock on the real microphone. Replay
        # must not add a fresh half-second sleep *after* every processing cost.
        due = time.monotonic()
        epoch = time.time()
        index = 0
        while raw := wav.readframes(HOP):
            if on_frame:
                on_frame(epoch + index * .5 if not fast else time.time())
            index += 1
            if not fast:
                due += .5
                time.sleep(max(0., due - time.monotonic()))
            yield raw.ljust(2 * HOP, b"\0")


class Screen:
    """Accumulate maxima of overlapping YAMNet frames on the last five seconds."""

    def __init__(self, threshold=0.2, context=30, vad=None, yam=None, profile="legacy"):
        if not 0 < threshold <= 1 or not 30 <= context <= 60:
            raise ValueError("threshold (0,1], context 30..60 seconds")
        models = Path(__file__).resolve().parents[1] / "models"
        self.vad = vad or Silero(models / "silero_vad.onnx")
        self.yam = yam or Yamnet(models / "yamnet.tflite")
        self.indices = [self.yam.labels.index(s) for s in CONCERN]
        self.threshold = threshold
        if profile not in ("legacy", "balanced"):
            raise ValueError("Unknown screen profile")
        self.profile = profile
        self.ring = deque(maxlen=2 * context)
        self.window = deque(maxlen=10)
        self.reset()

    def reset(self):
        self.vad.reset()
        self.ring.clear()
        self.window.clear()
        self.previous = np.zeros(HOP, dtype=np.float32)
        self.cooldown = 0
        self.trigger_in = None
        self.trigger_at = None
        self.last_speech = 0.0

    def feed(self, raw):
        if raw is None:
            self.reset()
            return
        start = time.perf_counter()
        if len(raw) != 2 * HOP:
            raise ValueError("half-second frames required")
        self.ring.append(raw)
        samples = np.frombuffer(raw, "<i2").astype(np.float32) / 32768
        # Remove DC only on the analysis copy. Preserve the original for review.
        samples -= samples.mean()
        speech = self.last_speech = float(self.vad.probability(samples))
        level = float(dbfs(samples))
        scores = np.zeros(len(CONCERN))
        if speech >= 0.5 or level >= (-55 if self.profile == "balanced" else -40):  # allow non-speech impacts through
            scores = self.yam.scores(np.concatenate((self.previous, samples)))[self.indices]
        self.previous = samples
        self.window.append((scores, speech, level))
        self.cooldown = max(0, self.cooldown - 1)
        if self.cooldown:
            return
        hit = (acoustic_trigger(dict(zip(CONCERN, scores)), self.threshold)
               if self.profile == "balanced" else max(scores) >= self.threshold)
        if self.profile == "balanced":
            if self.trigger_in is None:
                if not hit:
                    return
                self.trigger_at = time.time() - .5
                self.trigger_in = 2  # one second of post-trigger audio
                return
            self.trigger_in -= 1
            if self.trigger_in:
                return
        elif not hit:
            return
        return self._emit(start)

    def flush(self):
        """At end of a finite WAV, emit an already-triggered partial post-roll."""
        if self.trigger_in is not None and self.window:
            return self._emit(time.perf_counter())

    def _emit(self, start):
        peaks = np.max([x[0] for x in self.window], axis=0)
        self.cooldown = 10
        onset = self.trigger_at if self.trigger_at is not None else time.time() - .5
        self.trigger_in = self.trigger_at = None
        features = dict(
            context_blocks=len(self.ring),
            # Earliest detected block, not guaranteed physical event onset.
            onset_at=onset,
            sounds={s: float(p) for s, p in zip(CONCERN, peaks) if p >= min(0.02, self.threshold)},
            speech=max(x[1] for x in self.window),
            db=max(x[2] for x in self.window),
            screen_ms=1000 * (time.perf_counter() - start),
        )
        self.window.clear()
        return features, b"".join(self.ring)


class Outbox:
    """Hold at most four snapshots until a correlated server response or timeout."""

    def __init__(self):
        self.lock = threading.Lock()
        self.pending = {}
        self.dropped = 0
        self.offered = 0

    def offer(self, features, context, at=None):
        with self.lock:
            if len(self.pending) >= 4:
                self.dropped += 1
                return
            self.offered += 1
            now = time.time()
            at = now if at is None else at
            features = dict(features, candidate_created_at=now)
            self.pending[uuid4().hex] = [at, features, context, 0, False]

    def receive(self, h, pcm):
        with self.lock:
            item = self.pending.get(h["event"])
            if not item or item[0] != h["at"]:
                return
            if h["kind"] == "done":
                del self.pending[h["event"]]
            elif h["kind"] == "request" and not item[4]:
                item[3:] = [0, True]

    def tick(self, link):
        with self.lock:
            now = time.time()
            for event, (at, features, ctx, last, asked) in list(self.pending.items()):
                if now - at >= TTL:
                    self.dropped += 1
                    del self.pending[event]
                elif now - last >= 2:
                    # Retry candidate too, in case server restarted after requesting evidence.
                    if not asked or last:
                        if "candidate_offset" in features:
                            start = features["candidate_offset"] * 2 * HOP
                            candidate = ctx[start:start + features["candidate_blocks"] * 2 * HOP]
                        else:
                            candidate = ctx[-20 * RATE:]
                        link.send("candidate", event, at, candidate, **features)
                    if asked:
                        link.send("evidence", event, at, ctx)
                    self.pending[event][3] = now
            return len(self.pending)


def main():
    p = argparse.ArgumentParser()
    source = p.add_mutually_exclusive_group(required=True)
    source.add_argument("--wav", type=Path)
    source.add_argument("--mic", help="input index or name")
    p.add_argument("--fast", action="store_true", help="accelerate WAV only")
    p.add_argument("--threshold", type=float, default=0.2)
    p.add_argument("--context", type=int, default=30)
    p.add_argument("--profile", choices=("legacy", "balanced"), default="balanced")
    p.add_argument("--semantic-model", default=os.getenv("CG_EDGE_ASR") or None, help="Opt-in local model DIRECTORY; requires consent and edge ASR dependencies")
    p.add_argument("--semantic-threads", type=int, default=int(os.getenv("CG_EDGE_ASR_THREADS", "2")), choices=(1,2,3,4), help="CPU threads for opt-in local speech screening")
    p.add_argument("--time-frame", action="store_true", help="print WAV trigger block start time")
    p.add_argument("--source-start", action="store_true", help="print first WAV block start epoch")
    p.add_argument("--demo", action="store_true", help="Label finite synthetic replay in health telemetry")
    p.add_argument("--metrics", action="store_true", help="print bounded synthetic WAV metrics")
    args = p.parse_args()
    if args.demo and not args.wav:
        p.error("--demo requires WAV input")
    if args.metrics and not args.wav:
        p.error("--metrics requires a finite WAV")
    screen, out = Screen(args.threshold, args.context, profile=args.profile), Outbox()
    stop = threading.Event()
    speech_jobs = queue.Queue(maxsize=2)
    utterances = Utterances()
    health = dict(gaps=0, speech_skipped=0, speech_errors=0, speech_checked=0)
    failure_reasons = {}
    def count_failure(reason):
        failure_reasons[reason] = failure_reasons.get(reason, 0) + 1
    frame_times = deque(maxlen=1200)  # recent numeric timings only
    capture_at = 0.0
    speech_started = None
    semantic = None
    if args.semantic_model:
        from .transcriber import require_model_directory
        try:
            model = require_model_directory(args.semantic_model)
        except ValueError as exc:
            p.error(str(exc))
        if not 1 <= args.semantic_threads <= 4:
            p.error("CG_EDGE_ASR_THREADS must be 1..4")
        semantic = IsolatedInference(partial(speech_factory, model, args.semantic_threads))
        semantic.warm()  # fail visibly before capture

    def speech_worker():
        nonlocal speech_started
        while not stop.is_set() or not speech_jobs.empty():
            try:
                at, clip, context, offset, count = speech_jobs.get(timeout=.1)
            except queue.Empty:
                continue
            try:
                if time.time() - at >= TTL:
                    health["speech_skipped"] += 1
                    count_failure("expired_before_inference")
                    continue
                start = speech_started = time.perf_counter()
                item = semantic(clip)
                health["speech_checked"] += 1
                if item:
                    item[0]["screen_ms"] = min(60000., (time.perf_counter() - start)*1000)
                    if time.time() - at < TTL:
                        features, _ = item
                        features.update(context_blocks=len(context)//(2*HOP),
                                        edge_queue_ms=max(0., min(60000., (time.time()-at)*1000-features["screen_ms"])),
                                        candidate_offset=offset, candidate_blocks=count,
                                        onset_at=at-count*.5)
                        out.offer(features, context, at=at)
                    else:
                        health["speech_skipped"] += 1
                        count_failure("expired_after_inference")
            except Exception as exc:
                health["speech_errors"] += 1
                count_failure("inference_" + type(exc).__name__)
            finally:
                speech_started = None
                speech_jobs.task_done()
                del clip, context

    def submit(clip):
        if clip is not None:
            try:
                context, offset, count = semantic_snapshot(screen.ring, clip)
                speech_jobs.put_nowait((time.time(), clip, context, offset, count))
            except (queue.Full, ValueError) as exc:
                health["speech_skipped"] += 1
                count_failure("queue_full" if isinstance(exc, queue.Full) else "snapshot_unavailable")

    speech_thread = threading.Thread(target=speech_worker, daemon=True) if semantic else None
    if speech_thread:
        speech_thread.start()
    link = Link("edge", out.receive)

    def maintain():
        beat = 0
        while not stop.wait(0.05):
            if time.time() - beat > 3 and link.ready.is_set():
                beat = time.time()
                link.send("heartbeat", uuid4().hex, beat, profile=args.profile,
                          semantic=bool(semantic), dropped=out.dropped,
                          mode="demo" if args.demo else "live",
                          capture_ok=time.monotonic()-capture_at < 3,
                          speech_overdue=speech_started is not None and time.perf_counter()-speech_started > 8,
                          **health)
            out.tick(link)

    worker = threading.Thread(target=maintain, daemon=True)
    worker.start()
    count = 0
    try:
        if args.wav:
            if not link.ready.wait(10):
                raise SystemExit("MQTT unavailable")
            starts = deque(maxlen=1)
            def record_frame(at):
                if args.source_start and not starts:
                    print(f"source_start={at}", flush=True)
                starts.append(at)
            stream = blocks(args.wav, args.fast, record_frame)
        else:
            stream = microphone(int(args.mic) if args.mic.isdigit() else args.mic, stop)
        for raw in stream:
            frame_start = time.perf_counter()
            result = screen.feed(raw)
            if args.metrics:
                frame_times.append((time.perf_counter()-frame_start)*1000)
            if raw is None:
                health["gaps"] += 1
            else:
                capture_at = time.monotonic()
            if semantic:
                submit(utterances.feed(raw, screen.last_speech))
            if result:
                if args.wav and args.time_frame:
                    print(f"frame_start={starts[0]}", flush=True)
                count += 1
                out.offer(*result)
                del result
        if args.wav:
            final = screen.flush()
            if final:
                count += 1
                out.offer(*final)
            if semantic:
                submit(utterances.finish())
                speech_jobs.join()
            while out.tick(link):
                time.sleep(0.05)
            if args.metrics:
                print("metrics="+json.dumps(dict(health, failure_reasons=failure_reasons, offered=out.offered, dropped=out.dropped,
                      frame_samples=len(frame_times),
                      frame_ms={k: float(np.percentile(frame_times,q)) for k,q in
                                (("p50",50),("p95",95),("max",100))} if frame_times else {})), flush=True)
            if args.demo:
                link.send("heartbeat", uuid4().hex, time.time(), profile=args.profile,
                          semantic=bool(semantic), dropped=out.dropped, capture_ok=True,
                          speech_overdue=False, mode="complete", **health)
                time.sleep(.2)  # allow MQTT loop to flush before disconnect
            print(f"candidates={out.offered} dropped={out.dropped}", flush=True)
            if out.dropped or health["speech_errors"] or health["speech_skipped"]:
                raise SystemExit(2)
    finally:
        stop.set()
        worker.join()
        if speech_thread:
            speech_thread.join(timeout=12)
            if not speech_thread.is_alive():
                semantic.close()
        link.close()


if __name__ == "__main__":
    main()
