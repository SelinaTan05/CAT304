import os
import time
from unittest.mock import Mock
from uuid import uuid4

import pytest

from classguard.detection import semantic_snapshot
from classguard.edge import Outbox
from classguard.inference import InferenceError, IsolatedInference
from classguard.verification_server import Processor
from classguard.wire import PREFIX, packet, parse

BLOCK = 16000


def worker_factory():
    def work(value):
        if value == "hang":
            time.sleep(60)
        if value == "crash":
            os._exit(7)
        if value == "error":
            raise ValueError("private input")
        return value
    return work


def unavailable():
    raise RuntimeError("no model")


def test_native_timeout_crash_and_restart():
    worker = IsolatedInference(worker_factory, timeout=.4)
    try:
        worker.warm()
        assert worker("ok") == "ok"
        for bad in ("hang", "crash", "error"):
            with pytest.raises(InferenceError) as err:
                worker(bad)
            assert "private input" not in str(err.value)
            assert worker.process is None
            assert worker("recovered") == "recovered"
    finally:
        worker.close()


def test_startup_failure_is_not_negative():
    worker = IsolatedInference(unavailable, startup_timeout=5)
    with pytest.raises(InferenceError):
        worker.warm()
    assert worker.process is None


def candidate(at, event, offset=16, count=2):
    return dict(kind="candidate", event=event, at=at, context_blocks=offset+count,
                sounds={}, speech=1., db=-20., screen_ms=1., path="speech",
                candidate_offset=offset, candidate_blocks=count, onset_at=at-count*.5,
                candidate_created_at=at)


def test_context_is_frozen_bounded_and_not_transmitted_until_requested():
    frames = [bytes([i])*BLOCK for i in range(30)]
    utterance = b"".join(frames[-2:])
    context, offset, count = semantic_snapshot(frames, utterance)
    assert (offset, count) == (16, 2)
    assert context == b"".join(frames[-18:])
    with pytest.raises(ValueError):
        semantic_snapshot(frames[:-1], utterance)
    now = time.time()
    h = candidate(now, uuid4().hex)
    features = {k:v for k,v in h.items() if k not in ("kind","event","at")}
    out, link = Outbox(), Mock()
    out.offer(features, context, at=now)
    out.tick(link)
    kind, event, at, pcm = link.send.call_args.args
    assert kind == "candidate" and pcm == utterance
    parse(PREFIX+kind, packet(kind, event, at, pcm, **link.send.call_args.kwargs), time.time())
    out.receive(dict(event=event, at=at, kind="request"), b"")
    out.tick(link)
    assert link.send.call_args.args == ("evidence", event, at, context)


@pytest.mark.parametrize("changes", [
    {"candidate_offset": 17}, {"candidate_blocks": 13}, {"candidate_offset": -1},
    {"candidate_offset": True}, {"context_blocks": 19}, {"onset_at": 0},
    {"edge_queue_ms": -1},
])
def test_candidate_slice_bounds(changes):
    now = time.time()
    h = dict(candidate(now, uuid4().hex), **changes)
    with pytest.raises(ValueError):
        parse(PREFIX+"candidate", packet(pcm=bytes(2*BLOCK), **h), now)


def test_matching_context_and_cross_path_dedup_and_escalation():
    now = time.time()
    store, feed, link = Mock(), Mock(), Mock()
    store.settings.return_value = {"min_level": "review"}
    note = {"level": "review", "category": "Threat"}
    proc = Processor(store, feed, lambda _: dict(note), "local")
    raw = bytes(2*BLOCK)
    first = candidate(now, uuid4().hex)
    context = b"x"*(16*BLOCK) + raw
    proc.handle(link, first, raw, now)
    proc.handle(link, dict(first, kind="evidence"), b"y"*len(context), now)
    store.add.assert_not_called()
    proc.handle(link, dict(first, kind="evidence"), context, now)
    assert store.add.call_count == 1
    second = {k:v for k,v in first.items() if k not in ("candidate_blocks","candidate_offset","path")}
    second.update(event=uuid4().hex, context_blocks=2, sounds={"Shout": .6})
    proc.handle(link, second, raw, now)
    assert link.send.call_args.args[0] == "done"  # do not request redundant private context
    proc.handle(link, dict(second, kind="evidence"), raw, now)
    assert store.add.call_count == 1
    assert proc.status["duplicate_paths"] == 1
    note["level"] = "high"
    second["event"] = uuid4().hex
    proc.handle(link, second, raw, now)
    proc.handle(link, dict(second, kind="evidence"), raw, now)
    assert store.add.call_count == 2
    timestamps = store.add.call_args.args[1]["timestamps"]
    assert timestamps["capture_end_at"] == now
    assert timestamps["verified_at"] >= timestamps["verify_started_at"]
    assert timestamps["evidence_received_at"] >= timestamps["verified_at"]


def test_realtime_wav_pacing_does_not_add_processing_to_capture_clock(monkeypatch, tmp_path):
    import wave
    from classguard.edge import blocks
    p = tmp_path / "generated.wav"
    with wave.open(str(p), "wb") as f:
        f.setparams((1, 2, 16000, 0, "NONE", "not compressed"))
        f.writeframes(bytes(3 * BLOCK))
    clock = [0.]
    monkeypatch.setattr(time, "monotonic", lambda: clock[0])
    monkeypatch.setattr(time, "time", lambda: 100+clock[0])
    monkeypatch.setattr(time, "sleep", lambda n: clock.__setitem__(0, clock[0]+n))
    starts = []
    for _ in blocks(p, on_frame=starts.append):
        clock[0] += .2  # model work, independent capture
    assert starts == [100., 100.5, 101.]
    assert clock[0] == pytest.approx(1.7)


def test_bounded_queues_count_dropped_work():
    proc, out = Processor(Mock(), Mock(), Mock(), "local"), Outbox()
    at = time.time()
    for _ in range(15):
        proc.receive(dict(kind="candidate", event=uuid4().hex, at=at), bytes(BLOCK))
    assert proc.inbox.qsize() == 12 and proc.status["missed"] == 3
    for _ in range(6):
        out.offer({}, bytes(BLOCK))
    assert len(out.pending) == 4 and out.dropped == 2


def test_operational_model_directory_validated_before_capture(tmp_path):
    from classguard.transcriber import require_model_directory
    with pytest.raises(ValueError, match="model.bin"):
        require_model_directory(tmp_path)
    with pytest.raises(ValueError, match="pre-provisioned"):
        require_model_directory(None)
    for name in ("config.json", "model.bin", "tokenizer.json", "vocabulary.txt"):
        (tmp_path/name).touch()
    assert require_model_directory(tmp_path) == str(tmp_path.resolve())
