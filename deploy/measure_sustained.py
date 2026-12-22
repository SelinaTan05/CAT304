"""Measure a synthetic, local semantic replay and child-process resource usage."""
import argparse
import json
import os
import resource
import subprocess
import sys
import time
from pathlib import Path


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--model", required=True)
    p.add_argument("--seconds", type=int, default=1800)
    p.add_argument("--output", type=Path, required=True)
    args = p.parse_args()
    start = time.monotonic()
    before = resource.getrusage(resource.RUSAGE_CHILDREN)
    command = [sys.executable, "-m", "deploy.demo", "--check", "--semantic-model", args.model,
               "--semantic-threads", "4", "--sustained-seconds", str(args.seconds),
               "--result", str(args.output.with_suffix(".demo.json"))]
    result = subprocess.run(command, check=False)
    usage = resource.getrusage(resource.RUSAGE_CHILDREN)
    args.output.write_text(json.dumps(dict(
        scope="Synthetic normal speech replay and one subsequent threat; Linux child resource accounting",
        requested_audio_seconds=args.seconds, elapsed_seconds=round(time.monotonic()-start, 3),
        exit_code=result.returncode, child_user_seconds=round(usage.ru_utime-before.ru_utime, 3),
        child_system_seconds=round(usage.ru_stime-before.ru_stime, 3),
        max_child_rss_kib=usage.ru_maxrss,
        memory_note="Maximum resident set of a child, not aggregate concurrent memory"
    ), indent=2)+"\n")
    raise SystemExit(result.returncode)


if __name__ == "__main__":
    main()
