"""Repeat the actual loopback synthetic operational demo; never tune on classroom data."""
import argparse
import json
import os
import platform
import resource
import subprocess
import sys
import time
from pathlib import Path
from tempfile import TemporaryDirectory

from .revision2 import percentiles


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--model", required=True, type=Path)
    p.add_argument("--edge-threads", type=int, nargs="+", default=[4])
    p.add_argument("--server-threads", type=int, default=4)
    p.add_argument("--repeat", type=int, default=3)
    p.add_argument("--browser", action="store_true")
    p.add_argument("--output", required=True, type=Path)
    a = p.parse_args()
    env = dict(os.environ, CLASSGUARD_WHISPER=str(a.model.resolve()),
               CG_SERVER_ASR_THREADS=str(a.server_threads))
    report = dict(scope="Generated speech, actual split services; isolated sequential fresh processes",
                  machine=platform.machine(), server_threads=a.server_threads, browser=a.browser, configs={})
    with TemporaryDirectory() as tmp:
        for threads in a.edge_threads:
            rows = []
            for i in range(a.repeat):
                output = Path(tmp)/"result.json"
                output.unlink(missing_ok=True)
                before = resource.getrusage(resource.RUSAGE_CHILDREN)
                start = time.perf_counter()
                cmd = [sys.executable, "-m", "deploy.demo", "--check", "--semantic-model", str(a.model),
                       "--semantic-threads", str(threads), "--result", str(output)]
                if a.browser:
                    cmd.append("--browser")
                try:
                    proc = subprocess.run(cmd, env=env, timeout=180, check=False, stdout=subprocess.DEVNULL)
                    row = json.loads(output.read_text()) if proc.returncode == 0 and output.exists() else {"error": f"exit {proc.returncode}"}
                except subprocess.TimeoutExpired:
                    row = {"error": "demo timeout"}
                after = resource.getrusage(resource.RUSAGE_CHILDREN)
                row["run"] = i+1
                row["wall_seconds_including_setup"] = time.perf_counter()-start
                row["child_cpu_seconds_including_setup"] = ((after.ru_utime-before.ru_utime)+(after.ru_stime-before.ru_stime))
                # Cumulative child maximum RSS, not concurrent sum or device consumption.
                row["cumulative_child_max_rss_kib"] = after.ru_maxrss
                rows.append(row)
                print(threads, i+1, row.get("speech_onset_to_browser_ms", row.get("speech_onset_to_websocket_ms", row.get("error"))), flush=True)
                paths = ["speech_onset_to_browser_ms", "speech_onset_to_websocket_ms"]
                report["configs"][str(threads)] = dict(runs=rows, errors=sum("error" in r for r in rows),
                    latency_ms={k:percentiles([r[k] for r in rows if k in r]) for k in paths},
                    stage_ms={k:percentiles([r["speech_note"]["timing_ms"][k] for r in rows
                              if "speech_note" in r and k in r["speech_note"]["timing_ms"]])
                              for k in ("screen_frame", "edge_queue", "transport_and_retry", "queue", "verify", "server_asr", "context")},
                    store_ms=percentiles([r["speech_note"]["store_ms"] for r in rows if "speech_note" in r]))
                a.output.write_text(json.dumps(report, indent=2)+"\n")


if __name__ == "__main__":
    main()
