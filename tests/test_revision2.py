import time
from types import SimpleNamespace
from unittest.mock import Mock
from uuid import uuid4

import numpy as np
import pytest

from classguard.detection import Utterances, acoustic_trigger, speech_candidate
from classguard.edge import Screen
from classguard.listener import CONCERN, Moment
from classguard.verification_server import Processor
from classguard.verify import make_verifier
from classguard.wire import PREFIX, packet, parse


def test_specialist_breakage_and_postroll():
    vad, yam = Mock(), Mock()
    vad.probability.return_value = 0.
    yam.labels = CONCERN
    scores = np.zeros(len(CONCERN))
    scores[CONCERN.index("Breaking")] = .16
    yam.scores.return_value = scores
    screen = Screen(vad=vad, yam=yam, profile="balanced")
    frame = np.full(8000, 200, dtype="<i2")
    frame[::2] = -200
    assert acoustic_trigger({"Breaking": .16}, .2)
    assert not acoustic_trigger({"Thump, thud": .16}, .2)
    assert screen.feed(frame.tobytes()) is None
    assert screen.feed(bytes(16000)) is None
    features, context = screen.feed(bytes(16000))
    assert context == frame.tobytes() + bytes(32000)
    assert features["sounds"]["Breaking"] == .16
    assert screen.feed(frame.tobytes()) is None
    screen.feed(None)
    assert screen.trigger_in is None and not screen.ring
    screen.feed(frame.tobytes())
    assert screen.flush() is not None


def test_speech_gate_is_bounded_and_neutral_is_not_transmitted():
    u = Utterances()
    raw = bytes(16000)
    output = []
    for _ in range(40):
        clip = u.feed(raw, .8)
        if clip:
            output.append(clip)
    assert output and all(len(x) <= 12*16000 for x in output)
    u.feed(None, 0)
    assert u.finish() is None
    t = SimpleNamespace(transcribe=lambda _: "Please help me with homework")
    assert speech_candidate(raw, t) is None
    t.transcribe = lambda _: "I will hurt you"
    f, clip = speech_candidate(raw, t)
    assert clip == raw and f["path"] == "speech" and f["sounds"] == {}
    assert "transcript" not in f
    now = time.time()
    assert parse(PREFIX+"candidate", packet("candidate", uuid4().hex, now, clip, **f), now)[0]["path"] == "speech"
    del f["path"]
    with pytest.raises(ValueError):
        parse(PREFIX+"candidate", packet("candidate", uuid4().hex, now, clip, **f), now)


def test_acoustic_review_and_degradation():
    m = Moment("test",0,1,np.zeros(16000),b"",{"Breaking":.18},.8,-20)
    assert make_verifier("acoustic")(m)["level"] == "review"
    def fail(_):
        raise RuntimeError()
    t = SimpleNamespace(transcribe=fail)
    verify = make_verifier("local", transcriber=t)
    assert verify(m)["degraded"] is True
    m.sounds = {}
    with pytest.raises(RuntimeError):
        verify(m)


def test_health_telemetry_and_dedupe():
    p = Processor(Mock(), Mock(), Mock(), "acoustic")
    link = Mock()
    link.ready.is_set.return_value = True
    now = time.time()
    beat = dict(profile="balanced", capture_ok=True, mode="live", semantic=True, gaps=1, dropped=0, speech_checked=2,
                speech_errors=0, speech_skipped=0)
    h, pcm = parse(PREFIX+"heartbeat", packet("heartbeat", uuid4().hex, now, **beat), now)
    p.receive(h, pcm)
    p.health(link)
    assert p.status["listening"] and p.status["degraded"]
    h = dict(kind="candidate", event=uuid4().hex, at=now)
    for _ in range(20):
        p.receive(h, bytes(16000))
    assert p.inbox.qsize() == 1
    p.busy_since = time.monotonic()-9
    p.health(link)
    assert p.status["busy_overdue"]
