"""Run the full split demo from the repository root on Linux. Synthetic audio only."""

import argparse
import io
import wave
import json
import os
import secrets
import socket
import subprocess as sp
import sys
import time
from contextlib import ExitStack, closing
from pathlib import Path
from tempfile import TemporaryDirectory

import httpx
import numpy as np

from classguard.engine import to_wav
from classguard.secure import Store
from tests.test_secure import temporary_postgres


def port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def stop(process):
    if process.poll() is None:
        process.terminate()
        try:
            process.wait(8)
        except sp.TimeoutExpired:
            process.kill()
            process.wait()


def fixture(kind):
    # An artificial impulse chosen during tuning to exercise the existing sound rule.
    t = np.arange(8000) / 16000
    burst = np.random.default_rng(1).normal(size=8000) * np.exp(-t / 0.06)
    if kind == "reject":
        burst = np.roll(burst * 0.4 + np.sin(2 * np.pi * 1500 * t) * np.exp(-t / 0.06), 2600)
    if kind == "quiet":
        burst *= 0
    return to_wav(bytes(59 * 16000) + (burst.clip(-1, 1) * 32767).astype("<i2").tobytes())


def wait_for(check, timeout=15):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        try:
            if check():
                return
        except httpx.TransportError:
            pass
        time.sleep(0.1)
    raise TimeoutError("service did not reach expected state")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true", help="automated assertions and exit")
    parser.add_argument(
        "--browser", action="store_true", help="also measure synthetic alert in Chromium"
    )
    parser.add_argument("--result", type=Path)
    parser.add_argument(
        "--realtime", action="store_true", help="replay the impulse file in real time"
    )
    parser.add_argument(
        "--probe-verifier",
        choices=["mizar", "whisper-rules", "ai", "hybrid"],
        help="test the chosen local model without assuming a positive verdict",
    )
    parser.add_argument("--server-python", default=sys.executable)
    parser.add_argument("--sustained-seconds", type=int, default=0, help="Additional continuous normal synthetic replay (check only)")
    parser.add_argument("--semantic-threads", type=int, choices=(1,2,3,4), default=2)
    parser.add_argument("--semantic-model", type=Path,
                        help="Opt-in operational synthetic speech demo; path to local edge model. Set CLASSGUARD_WHISPER for server model.")
    args = parser.parse_args()
    if args.probe_verifier and (not args.check or args.browser or args.realtime):
        parser.error("Use --probe-verifier with --check only")
    if args.semantic_model and (args.probe_verifier or args.realtime):
        parser.error("Use --semantic-model separately from historical model probes and impulse timing")
    if args.sustained_seconds and (not args.check or not args.semantic_model or not 10 <= args.sustained_seconds <= 1800):
        parser.error("--sustained-seconds 10..1800 requires --check and --semantic-model")
    mode = "local" if args.semantic_model else args.probe_verifier or "rules"
    if not Path("dashboard/dist/index.html").exists():
        raise SystemExit("Run npm --prefix dashboard run build")
    with ExitStack() as stack:
        root = Path(stack.enter_context(TemporaryDirectory()))
        dsn = stack.enter_context(temporary_postgres())
        tls = root / "tls"
        sp.run(["sh", "deploy/certs.sh", str(tls)], check=True)
        key = root / "evidence.key"
        key.write_bytes(secrets.token_bytes(32))
        key.chmod(0o600)
        passwords = {r: secrets.token_urlsafe(16) for r in ["teacher", "admin"]}
        with closing(Store(dsn, key)) as db:
            for role, password in passwords.items():
                db.create_user(role, password, role)
        secure = args.check
        url = ("https" if secure else "http") + f"://127.0.0.1:{port()}"
        env = dict(os.environ, CG_TLS=str(tls), CG_PORT=str(port()), CG_HOST="127.0.0.1")
        for name in ["CG_KEY", "CG_DSN", "CG_WEB_KEY", "CG_WEB_CERT"]:
            env.pop(name, None)
        web = dict(
            env,
            CG_ORIGIN=url,
            CG_BIND="127.0.0.1",
            CG_DSN=dsn,
            CG_KEY=str(key),
            CG_WEB_CERT=str(tls / "web.crt"),
            CG_WEB_KEY=str(tls / "web.key"),
        )

        def launch(cmd, environment):
            proc = sp.Popen(cmd, env=environment)
            stack.callback(stop, proc)
            return proc

        mqtt = ["node", "deploy/broker.mjs"]
        broker = launch(mqtt, env)
        server = launch(
            [args.server_python, "-m", "classguard.verification_server", "--verifier", mode], web
        )
        import ssl

        client = stack.enter_context(
            httpx.Client(
                base_url=url,
                trust_env=False,
                headers={"Origin": url},
                verify=ssl.create_default_context(cafile=str(tls / "ca.crt")),
            )
        )

        def started():
            if server.poll() is not None:
                raise RuntimeError("Verification process stopped during startup")
            return client.get("/api/me").status_code == 401

        wait_for(started, timeout=240 if args.probe_verifier or args.semantic_model else 20)
        client.post(
            "/api/login", json={"username": "admin", "password": passwords["admin"]}
        ).raise_for_status()

        def state():
            return client.get("/api/notes").raise_for_status().json()

        wait_for(lambda: state()["status"]["broker"])
        result = {
            "scope": f"Generated 30 s WAVs, real Silero/YAMNet, {mode}",
            "hardware": "software loopback",
            "realtime_impulse": args.realtime,
            "runs": [],
        }
        if args.check:
            stop(broker)
            wait_for(lambda: not state()["status"]["broker"])
            launch(mqtt, env)
            wait_for(lambda: state()["status"]["broker"])
            result["broker_restart_recovered"] = True
        ws_time = []
        if (args.realtime or args.semantic_model) and args.check:
            import threading

            from websockets.sync.client import connect

            sock = stack.enter_context(
                connect(
                    url.replace("https:", "wss:") + "/ws",
                    ssl=ssl.create_default_context(cafile=str(tls / "ca.crt")),
                    origin=url,
                    proxy=None,
                    additional_headers={"Cookie": "__Host-cg=" + client.cookies["__Host-cg"]},
                )
            )

            def receive():
                for message in sock:
                    if json.loads(message)["type"] == "refresh":
                        ws_time.append(time.time())
                        return

            threading.Thread(target=receive, daemon=True).start()
        page = None
        if args.browser:
            from playwright.sync_api import sync_playwright

            pw = stack.enter_context(sync_playwright())
            browser = pw.chromium.launch(executable_path=os.getenv("CHROMIUM_PATH"))
            stack.callback(browser.close)
            # Only this isolated test context uses the generated loopback certificate.
            page = browser.new_page(
                ignore_https_errors=True, viewport={"width": 390, "height": 844}
            )
            page.set_default_timeout(6000)
            page.goto(url)
            page.get_by_label("Username").fill("teacher")
            page.get_by_label("Password").fill(passwords["teacher"])
            page.get_by_role("button", name="Sign in").click()
            page.get_by_text("Nothing to note").wait_for()
            page.get_by_role("button", name="View system health").wait_for()
            page.evaluate("""() => {
                new MutationObserver(() => {
                  if (document.querySelector('.new-alert') && !window.alertAt) window.alertAt = Date.now()
                }).observe(document.body, {childList:true,subtree:true})
            }""")

        def send(kind):
            wav = root / "generated.wav"
            if args.semantic_model:
                from evaluation.revision2 import generated
                phrase = {"lesson": "Please open your books to page ten.",
                          "threat": "I will hurt you if you tell anyone.",
                          "sustained": "Please compare your answer with the example."}[kind]
                raw = generated(phrase, "slt", 12, 0.)
                if kind == "sustained":
                    target = args.sustained_seconds*32000
                    raw = (raw * (target//len(raw)+1))[:target]
                    result["sustained_negative_seconds"] = len(raw)/32000
                wav.write_bytes(to_wav(raw))
            else:
                wav.write_bytes(fixture(kind))
            before = time.perf_counter()
            options = ["--time-frame"] if args.realtime and kind == "impulse" else ["--fast"]
            if args.semantic_model:
                # Do not accelerate live speech capture past the worker's wall clock.
                options = ["--source-start", "--metrics", "--profile", "balanced", "--semantic-model", str(args.semantic_model.resolve()), "--semantic-threads", str(args.semantic_threads)]
            else:
                options.extend(["--profile", "legacy"])
            options.append("--demo")
            run = sp.run(
                [sys.executable, "-m", "classguard.edge", "--wav", str(wav), *options],
                env=env,
                text=True,
                stdout=sp.PIPE,
                check=False,
                timeout=max(85, args.sustained_seconds+60),
            )
            lines = run.stdout.splitlines()
            if run.returncode:
                metrics = next((json.loads(line.split("=", 1)[1]) for line in lines
                                if line.startswith("metrics=")), None)
                result["failure"] = dict(fixture=kind, edge_exit_code=run.returncode, metrics=metrics)
                if args.result:
                    args.result.write_text(json.dumps(result, indent=2) + "\n")
                raise RuntimeError(f"Edge failed for {kind} with exit {run.returncode}; metrics: {metrics}")
            if len(lines) > 1 and args.realtime and args.check:
                wait_for(lambda: ws_time)
                result["impulse_onset_to_websocket_ms"] = round(
                    (ws_time[0] - float(lines[0].split("=")[1])) * 1000, 3
                )
            if len(lines) > 1 and args.realtime and page:
                page.get_by_text("Open note").wait_for()
                result["impulse_onset_to_browser_ms"] = round(
                    page.evaluate("window.alertAt") - float(lines[0].split("=")[1]) * 1000, 3
                )
            if args.semantic_model and kind == "threat":
                onset = float(next(line.split("=",1)[1] for line in lines if line.startswith("source_start="))) + 1
                if args.check:
                    wait_for(lambda: ws_time)
                    result["speech_onset_to_websocket_ms"] = round((ws_time[0]-onset)*1000, 3)
                if page:
                    page.get_by_text("Open note").wait_for()
                    result["speech_onset_to_browser_ms"] = round(page.evaluate("window.alertAt") - onset*1000, 3)
            metrics_line = next((line.split("=",1)[1] for line in lines if line.startswith("metrics=")), None)
            result["runs"].append(
                {
                    "fixture": kind,
                    "edge": lines[-1],
                    "process_ms": round((time.perf_counter() - before) * 1000, 2),
                    **({"edge_metrics": json.loads(metrics_line)} if metrics_line else {}),
                }
            )
            return lines[-1]

        if args.semantic_model:
            result["scope"] = "Synthetic English generated speech, local edge ASR + local server ASR; loopback"
            result["edge_asr_threads"] = args.semantic_threads
            assert send("lesson") == "candidates=0 dropped=0"
            assert not state()["notes"]
            if args.sustained_seconds:
                assert send("sustained") == "candidates=0 dropped=0"
                assert not state()["notes"]
            assert send("threat") == "candidates=1 dropped=0"
            data = state()
            assert len(data["notes"]) == 1
            note = data["notes"][0]
            assert "threat" in note["category"].lower()
            evidence = client.get("/api/notes/" + str(note["id"]) + "/audio").raise_for_status().content
            with wave.open(io.BytesIO(evidence), "rb") as recording:
                evidence_seconds = recording.getnframes()/recording.getframerate()
            result["speech_note"] = {"category": note["category"], "level": note["level"], "timing_ms": note["timing_ms"],
                                     "candidate_end_to_store_seconds": note["delay"], "evidence_seconds": evidence_seconds,
                                     "timestamps": note["timestamps"], "store_ms": data["status"]["last_store_ms"],
                                     "stored_at": data["status"]["last_stored_at"],
                                     "refresh_published_at": data["status"]["last_refresh_published_at"]}
            result["health"] = {k:data["status"].get(k) for k in ("missed","failed","queue_depth","duplicate_paths","degraded")}
            if page:
                page.get_by_text("Open note").wait_for()
                page.get_by_text("Open note").click()
                page.get_by_role("button", name="Harmless", exact=True).click()
                wait_for(lambda: state()["notes"][0]["outcome"] == "harmless")
                result["teacher_review"] = True
            if args.check:
                client.delete("/api/notes/" + str(note["id"])).raise_for_status()
                assert not state()["notes"]
                result["deleted"] = True
            else:
                print("Synthetic speech demo only. No actual threat or classroom audio.")
                print(url, flush=True)
                for role, password in passwords.items():
                    print(role, password, flush=True)
                try:
                    while input("Enter replays the synthetic threat. Type q to quit. ").strip() != "q":
                        send("threat")
                except (KeyboardInterrupt, EOFError):
                    pass
            print(json.dumps(result, indent=2))
            if args.result:
                args.result.write_text(json.dumps(result, indent=2) + "\n")
            return

        if args.probe_verifier:
            for i, kind in enumerate(["reject", "impulse"], start=1):
                assert send(kind) == "candidates=1 dropped=0"
                data = state()
                assert data["status"]["checked"] == i and not data["status"]["error"]
                result["runs"][-1].update(
                    verify_ms=data["status"]["last_verify_ms"], stored=bool(data["notes"])
                )
                for record in data["notes"]:
                    client.delete("/api/notes/" + str(record["id"])).raise_for_status()
            print(json.dumps(result, indent=2))
            if args.result:
                args.result.write_text(json.dumps(result, indent=2) + "\n")
            return

        if args.check:
            assert send("quiet") == "candidates=0 dropped=0"
            assert state()["status"]["checked"] == 0 and not state()["notes"]
            assert send("reject") == "candidates=1 dropped=0"
            assert state()["status"]["checked"] == 1 and not state()["notes"]
        output = send("impulse")
        assert output == "candidates=1 dropped=0"
        data = state()
        assert len(data["notes"]) == 1
        note = data["notes"][0]
        result["timing_ms"] = {k: round(v, 3) for k, v in note["timing_ms"].items()}
        result["timing_ms"]["store"] = round(data["status"]["last_store_ms"], 3)
        if page:
            page.get_by_text("Open note").wait_for()
            result["timing_ms"]["candidate_created_to_browser"] = round(
                page.evaluate("window.alertAt") - note["happened_at"] * 1000, 3
            )
            page.get_by_text("Open note").click()
            page.locator("audio").evaluate("a=>a.play()")
            page.get_by_role("button", name="Harmless", exact=True).click()
            wait_for(lambda: state()["notes"][0]["outcome"] == "harmless")
            result["teacher_review"] = True
        path = "/api/notes/" + str(note["id"])
        assert client.get(path + "/audio").content == fixture("impulse")
        result["exact_wav_roundtrip"] = True
        if args.check:
            client.delete(path).raise_for_status()
            assert not state()["notes"] and client.get(path + "/audio").status_code == 404
            if page:
                page.locator(".entry").wait_for(state="detached")
            result["deleted"] = True
            print(json.dumps(result, indent=2))
            if args.result:
                args.result.write_text(json.dumps(result, indent=2) + "\n")
        else:
            print("Synthetic demonstration only. A generated noise burst triggered a hazard rule.")
            print(url, flush=True)
            for role, password in passwords.items():
                print(role, password, flush=True)
            try:
                while True:
                    if input("Enter replays the impulse. Type q to quit. ").strip() == "q":
                        break
                    send("impulse")
            except (KeyboardInterrupt, EOFError):
                pass


if __name__ == "__main__":
    main()
