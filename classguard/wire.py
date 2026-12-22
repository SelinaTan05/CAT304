"""One classroom pair. Binary PCM follows a size-bounded JSON header."""

import ipaddress
import json
import math
import os
import re
import ssl
import threading
import time
from pathlib import Path

import paho.mqtt.client as mqtt

from .listener import CONCERN, HOP, RATE

TTL = 30
PREFIX = "cg/v1/room1/"
UP = ("candidate", "evidence", "heartbeat")
DOWN = ("request", "done")
MAX_BYTES = 60 * RATE * 2 + 4096


def packet(kind, event, at, pcm=b"", **extra):
    header = dict(kind=kind, event=event, at=at, **extra)
    return json.dumps(header, allow_nan=False, separators=(",", ":")).encode() + b"\n" + pcm


def number(value, lo, hi):
    return type(value) in (int, float) and lo <= value <= hi and math.isfinite(value)


def parse(topic, data, now):
    if len(data) > MAX_BYTES:
        raise ValueError("size")
    raw, sep, pcm = data.partition(b"\n")
    if not sep or len(raw) > 4095:
        raise ValueError("header")
    h = json.loads(raw)
    if (
        not isinstance(h, dict)
        or not isinstance(h.get("event"), str)
        or not re.fullmatch("[0-9a-f]{32}", h["event"])
    ):
        raise ValueError("id")
    k = h.get("kind")
    if k not in UP + DOWN or topic != PREFIX + k or not number(h.get("at"), now - TTL, now + 3):
        raise ValueError("wrong topic or delayed")
    expected = {"kind", "event", "at"}
    if k in ("candidate", "evidence"):
        if (
            not pcm
            or len(pcm) % (2 * HOP)
            or len(pcm) > 2 * RATE * (10 if k == "candidate" else 60)
        ):
            raise ValueError("invalid PCM")
    elif pcm:
        raise ValueError("unexpected data")
    if k == "candidate":
        expected.update(("context_blocks", "sounds", "speech", "db", "screen_ms"))
        scores = h.get("sounds")
        count = h.get("context_blocks")
        if type(count) is not int or not 1 <= count <= 120:
            raise ValueError("incomplete window")
        if (
            not isinstance(scores, dict)
            or (not scores and h.get("path") != "speech")
            or any(s not in CONCERN or not number(p, 0, 1) for s, p in scores.items())
            or not number(h.get("speech"), 0, 1)
            or not number(h.get("db"), -110, 0)
            or not number(h.get("screen_ms"), 0, 60000)
        ):
            raise ValueError("bad features")
        if "candidate_offset" in h or "candidate_blocks" in h:
            expected.update(("candidate_offset", "candidate_blocks"))
            offset, blocks = h.get("candidate_offset"), h.get("candidate_blocks")
            if (h.get("path") != "speech" or type(offset) is not int or type(blocks) is not int
                    or not 0 <= offset <= 16 or not 1 <= blocks <= 12
                    or offset + blocks != count or len(pcm) != blocks * 2 * HOP):
                raise ValueError("invalid candidate slice")
        elif len(pcm) != min(count, 20) * 2 * HOP:
            raise ValueError("incomplete window")
        if "edge_queue_ms" in h:
            expected.add("edge_queue_ms")
            if not number(h["edge_queue_ms"], 0, 60000):
                raise ValueError("invalid edge queue timing")
        for key, lo, hi in (("onset_at", h["at"]-10, h["at"]),
                            ("candidate_created_at", h["at"], now+3)):
            if key in h:
                expected.add(key)
                if not number(h[key], lo, hi):
                    raise ValueError("invalid candidate timing")
    if k == "candidate" and "path" in h:
        expected.add("path")
        if h["path"] != "speech" or h["speech"] < .5 or ("candidate_offset" not in h and count > 12):
            raise ValueError("invalid speech candidate")
    if k == "heartbeat" and "profile" in h:
        counters = ("dropped", "gaps", "speech_skipped", "speech_errors", "speech_checked")
        expected.update((*counters, "profile", "semantic"))
        if "mode" in h:
            expected.add("mode")
            if h["mode"] not in ("live", "demo", "complete"):
                raise ValueError("invalid mode")
        for key in ("capture_ok", "speech_overdue"):
            if key in h:
                expected.add(key)
                if type(h[key]) is not bool:
                    raise ValueError("invalid edge health")
        if (h["profile"] not in ("legacy", "balanced") or type(h.get("semantic")) is not bool
                or any(type(h.get(k)) is not int or not 0 <= h[k] <= 2**53 for k in counters)):
            raise ValueError("invalid edge health")
    if set(h) != expected:
        raise ValueError("bad fields")
    return h, pcm


def broker_host():
    # Do not resolve external DNS or send a clip to a public address.
    address = ipaddress.ip_address(os.environ.get("CG_HOST", "127.0.0.1"))
    networks = ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "fc00::/7")
    if not address.is_loopback and not any(address in ipaddress.ip_network(n) for n in networks):
        raise ValueError("Use a private LAN or loopback broker IP")
    return str(address)


class Link:
    def __init__(self, role, receive):
        self.ready = threading.Event()
        self.topics = UP if role == "server" else DOWN
        c = self.client = mqtt.Client(
            mqtt.CallbackAPIVersion.VERSION2,
            client_id="cg-" + role,
            clean_session=True,
            protocol=mqtt.MQTTv311,
        )
        c.max_queued_messages_set(8)
        c.reconnect_delay_set(1, 8)
        keys = Path(os.environ["CG_TLS"])
        ctx = ssl.create_default_context(cafile=str(keys / "ca.crt"))
        ctx.minimum_version = ssl.TLSVersion.TLSv1_2
        ctx.load_cert_chain(keys / (role + ".crt"), keys / (role + ".key"))
        c.tls_set_context(ctx)

        def connect(client, userdata, flags, reason, properties):
            if not reason.is_failure:
                client.subscribe([(PREFIX + t, 1) for t in self.topics])

        def subscribed(client, userdata, mid, reasons, properties):
            if len(reasons) == len(self.topics) and not any(r.is_failure for r in reasons):
                self.ready.set()

        def message(client, userdata, msg):
            if msg.retain or len(msg.payload) > MAX_BYTES:
                return
            try:
                header, pcm = parse(msg.topic, msg.payload, time.time())
            except (ValueError, RecursionError, OverflowError):
                return
            receive(header, pcm)

        c.on_message = message
        c.on_connect = connect
        c.on_subscribe = subscribed
        c.on_disconnect = lambda *args: self.ready.clear()
        c.connect_async(broker_host(), int(os.environ.get("CG_PORT", "8883")), 15)
        c.loop_start()

    def send(self, kind, *args, **kwargs):
        if self.ready.is_set():
            return (
                self.client.publish(
                    PREFIX + kind, packet(kind, *args, **kwargs), qos=1, retain=False
                ).rc
                == 0
            )
        return False

    def close(self):
        self.client.disconnect()
        self.client.loop_stop()
