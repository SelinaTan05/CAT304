# Phase 3 · system hardening (22 December 2026)

Preserved all Revision 2 evidence below. Current test suite in isolated Python 3.12 x86-64: **85 passed** (70 prior + 15 new or extended checks), one Starlette deprecation warning. Actual local PostgreSQL integration, exact candidate-slice and context-request validation, cross-path duplicate rejection and severity escalation, native-process stall/crash/restart and startup failure, fixed-cadence WAV, query timeout and next transaction. Dashboard lint and production build passed. Machine-readable summary follows in evaluation/phase3-tests.json.

The [development challenge](evaluation/phase3-development.json) uses 16 new generated clips (eight positive/eight negative) including indirect threat, quotation and ordinary lesson phrases, with clean and combined overlapping speech/added white noise/1.15x speed across two synthetic voices. Acoustic gate 0/8 positive recall; direct verifier, combined gate and stage-composed end-to-end all TN=7, FP=1, FN=3, TP=5, precision 83.3%, recall 62.5%, F1 71.4%. No model exceptions. A story containing the literal phrase caused a false alarm; indirect threats and some noisy speech were missed. Negative exposure only 42.48 s: no classroom false-alarm inference. No final-set tuning.

The [concurrent actual browser replay](evaluation/phase3-operational-concurrent.json) exercised real local Small ASR, MQTT/TLS, PostgreSQL, browser login, review, deletion and broker restart. One candidate from generated threat, zero from ordinary lesson, no dropped candidates; 14.160 s onset-to-browser, 14.149 s to WebSocket, 3.646 s edge ASR and 6.942 s verification, 5.45 ms candidate transfer/retry, 26.29 ms context exchange, 12.83 ms database store. The clip was 4.5 seconds (source only had one second of leading silence); the exact-slice unit test exercises eight seconds of additional context. Capture ended during verification, correctly marked degraded on finite input, not a healthy live stream. Parallel challenge work was active. Browser system binary was missing; a previously cached local Chromium package was used. The absolute playback clock corrects prior additive per-frame waiting, so old timings are historical reference rather than paired improvement.

## Frozen held-out challenge and retrospective acoustic regression

| Experiment | TN | FP | FN | TP | Precision | Recall | F1 |
|---|---:|---:|---:|---:|---:|---:|---:|
| Phase 2 synthetic final (different, easier 16 clips) | 8 | 0 | 0 | 8 | 100% | 100% | 100% |
| Phase 3 development, both paths | 7 | 1 | 3 | 5 | 83.3% | 62.5% | 71.4% |
| Phase 3 final, acoustic gate (speech cases) | 12 | 0 | 12 | 0 | undefined | 0% | 0% |
| Phase 3 final, direct verifier on generated clip | 9 | 3 | 4 | 8 | 72.7% | 66.7% | 69.6% |
| Phase 3 final, combined gate / candidate verification | 9 | 3 | 5 | 7 | 70.0% | 58.3% | 63.6% |

The [final challenge](evaluation/phase3-final.json) has six positive and six negative scenarios with two generated conditions each, disjoint wording and voices from development. Not an apples-to-apples degradation from Phase 2: the new challenge intentionally includes difficult indirect threats, quoted speech and medical lessons. Misses: noisy fast overlapping direct threat (gate loss despite direct verifier detection); indirect threat and bullying paraphrase in both conditions (direct verifier also missed). False positives: quoted threat (clean), medical lesson (both). All 10 selected candidates were accepted; there was no inference exception, but the same ASR/rule semantics did not remove the three false alarms. No threshold or phrase tuning against this final set. Condition and per-category metrics and failure groups are in the JSON.

Final negative clip exposure 64.021 seconds; 3 alerts. An additional **238.36 seconds** uninterrupted stage-composed repeated normal speech (40 windows, no candidates or errors) gives a total 302.381 negative seconds and 35.72 raw candidate false alerts/hour on this constructed exposure. This extrapolated rate is unstable and not a classroom false-alarm estimate. Stage-composed CPU Small (serial, x86-64 shared host): acoustic frame p50/p95/max 5.106/14.201/37.930 ms; edge ASR 2613.528/3703.367/5272.862 ms; direct verifier 2685.071/3487.523/3642.439 ms; accepted candidate verifier 2312.913/3193.179/3375.973 ms. Process peak RSS 862,480 KiB; 970.89 CPU-seconds over 277.40 wall seconds. Serial evaluation is not queue throughput or Pi performance.

[ESC-50 rerun](evaluation/phase3-acoustic.json) used the same six-category proxy, 48 clips per fold (8 positive glass breaking, 40 negative). No new independent acoustic holdout. Fold 4 original gate 4/8 TP, 4/40 FP; balanced gate 6/8 TP, 4/40 FP. Legacy end-to-end TN=39 FP=1 FN=7 TP=1; balanced TN=39 FP=1 FN=2 TP=6 (recall 75%, precision 85.7%, F1 80%). These exactly reproduce Phase 2 binary outcome counts. Fold 5 legacy E2E 0/8 vs balanced 7/8, one FP each. The study labels only breakage as positive, not all distress categories.

## Repeatable operational latency (actual browser, pinned Small CPU int8)

[Benchmark data](evaluation/phase3-benchmark.json): two fresh split-service repetitions per edge thread setting, server four threads, no parallel speech evaluation. Same synthetic lesson/threat as Phase 2; Phase 3 corrects pacing. Shared x86-64 execution environment; small samples, not a statistically stable p95 or laptop guarantee.

| Edge threads | Browser run 1 / 2 (s) | p50 (s) | p95 (s) | Max (s) | Edge ASR p50 (s) | Verify p50 (s) |
|---|---|---:|---:|---:|---:|---:|
| 4 | 9.925 / 10.339 | 10.132 | 10.318 | 10.339 | 3.380 | 3.179 |
| 2 | 10.933 / 10.208 | 10.571 | 10.897 | 10.933 | 3.562 | 3.406 |

Four-thread case p50 edge queue 0.709 ms, candidate transfer/retry 9.131 ms, server queue 0.167 ms, context 19.016 ms, store 11.620 ms. No dropped candidates, model failures or benchmark errors in these four runs. Browser p50 closely tracks WebSocket 10.111 / 10.552 s. Four-thread CPU totals including setup 53.13 and 53.42 CPU-seconds; two-thread 40.64 and 36.32. Cumulative child maximum RSS ~762,000 KiB, **not** aggregate simultaneous edge+server memory. ASR twice, utterance endpoint and capture dominate; reducing MQTT or DB work is unlikely to recover seconds. Four threads modestly faster here; keep two default on Pi until actual hardware testing. Prior 15.870 and 8.823 s remain historical. One of four fresh runs under ten seconds; target not consistently reached. Concurrent run was 14.16 s and excluded from the fresh-run summary. Reject replacing Small with lower-accuracy Tiny or skipping independent verification merely to meet latency. Explore authorized development cases, earlier reliable segmentation and optimized inference on actual laptop before changing settings.

[Actual sustained-input check](evaluation/phase3-sustained.json): 45.0 continuous seconds of repeated generated normal speech paced as real capture, 90 acoustic frames, 8 speech ASR jobs, zero capture gaps/skipped jobs/errors/candidates/dropped work. Acoustic frame p50/p95/max 6.740/30.163/54.789 ms. A subsequent generated threat delivered one accepted note with zero drops (10.631 s onset-to-WebSocket; this check did not request Chromium); evidence and deletion succeeded. This is additional live software stress, not a device endurance or real classroom test. Reproduce with `python -m deploy.demo --check --semantic-model "$CLASSGUARD_WHISPER" --semantic-threads 4 --sustained-seconds 45 --result /tmp/sustained.json`.

[Fallback](evaluation/phase3-fallback.json): broker recovery, exact WAV round trip, staff review and deletion passed; candidate-created-to-browser 159.41 ms under accelerated historical rules fixture. This is **not** an AI or onset-latency result.

Reproduce:
```sh
python -m evaluation.phase3 --model /outside/repo/whisper-small --split development --output /tmp/phase3-development.json
python -m evaluation.phase3 --model /outside/repo/whisper-small --split final --output /tmp/phase3-final.json
python -m evaluation.phase3_benchmark --model /outside/repo/whisper-small --edge-threads 4 2 --repeat 2 --browser --output /tmp/phase3-benchmark.json
python -m pytest -q
npm --prefix dashboard run lint
npm --prefix dashboard run build
```

The challenge executes stage-composed evaluation without networking or queue timing; browser replay is a separate true split-system acceptance test. This is synthetic, not field accuracy. Actual Pi, microphone, RTX 3050, phone and classroom validation remain pending.

---

# Revision 2 · verified results (22 December 2026)

All **70 tests passed** on Linux x86-64 (65 baseline + 5 new), using real temporary PostgreSQL, actual Silero/YAMNet, isolated test credentials and role tests. Dashboard ESLint and Vite production build succeeded. Tests cover post-trigger tail, candidate length, speech window bounds/no ordinary forwarding, degraded ASR fallback, health reporting and retry coalescing, and a real terminated PostgreSQL connection followed by successful reconnect and duplicate-safe write. Prior results below are retained as history.

### Acoustic proxy before/after

96 available ESC-50 files, 48 per fold; 8 glass-break positives and 40 negatives per fold. Six classes covered (glass break, laugh, clap, keyboard, footsteps, knock). Fold 5 was used for development. Fold 4 was already inspected previously: **retrospective**, not a new blind holdout. No actual fight or classroom labels. New screen threshold 0.20 broad + Breaking/Shatter ≥0.15, analysis floor −55 dBFS, one-second post-roll. Review-only breakage path; not calibrated harm determination. `evaluation/revision2-acoustic.json` records each clip and frame timing.

| Fold / stage | TN / FP / FN / TP | Precision | Recall | F1 |
|---|---|---:|---:|---:|
| 5 old gate | 37 / 3 / 1 / 7 | .700 | .875 | .778 |
| 5 balanced gate | 37 / 3 / 1 / 7 | .700 | .875 | .778 |
| 5 old end-to-end | 39 / 1 / 8 / 0 | 0 | 0 | 0 |
| 5 balanced end-to-end | 39 / 1 / 1 / 7 | .875 | .875 | .875 |
| 4 old gate | 36 / 4 / 4 / 4 | .500 | .500 | .500 |
| 4 balanced gate | 36 / 4 / 2 / 6 | .600 | .750 | .667 |
| 4 old end-to-end | 39 / 1 / 7 / 1 | .500 | .125 | .200 |
| 4 balanced end-to-end | 39 / 1 / 2 / 6 | .857 | .750 | .800 |

One false alert in each fold/configuration represents 18/hour when extrapolated from only 200 s negative clips; **not an hourly classroom false alarm estimate**. Median balanced edge frame cost 5.45 ms (fold 5) and 4.09 ms (fold 4), p95 21.13 and 8.36 ms, shared Linux CPU; not Pi measurements. The advanced path recovered some breakage proxies and did not solve all negatives or positives.

### Expanded local speech evaluation and model selection

Each split uses 8 distinct phrases (4 ordinary/4 concern), two noise conditions (clean and white noise SD .008), 16 variants total. Development voice Flite slt; frozen final voice rms, independent phrases. No real cheering, overlap, accents, children or actual classroom recordings. The phrase rules are fixed English heuristics and this generated dataset targets their wording; selection based solely on development, then one final small run. Direct verifier receives whole generated audio, edge+verification uses VAD windows and candidate-only transfer simulation. Actual browser replay separately below.

| Model / split / stage | TN / FP / FN / TP | Precision | Recall | F1 |
|---|---|---:|---:|---:|
| Tiny dev direct | 8 / 0 / 1 / 7 | 1 | .875 | .933 |
| Tiny dev acoustic gate alone | 8 / 0 / 8 / 0 | undefined | 0 | 0 |
| Tiny dev combined gate / end-to-end | 8 / 0 / 2 / 6 | 1 | .75 | .857 |
| Small dev direct | 8 / 0 / 0 / 8 | 1 | 1 | 1 |
| Small dev acoustic gate alone | 8 / 0 / 8 / 0 | undefined | 0 | 0 |
| Small dev combined gate / end-to-end | 8 / 0 / 0 / 8 | 1 | 1 | 1 |
| Small final direct | 8 / 0 / 0 / 8 | 1 | 1 | 1 |
| Small final acoustic gate alone | 8 / 0 / 8 / 0 | undefined | 0 | 0 |
| Small final combined gate / end-to-end | 8 / 0 / 0 / 8 | 1 | 1 | 1 |

Tiny missed both generated distress variants at edge; small detected both. Final small each of threat, call-for-help/distress, medical and bullying 2/2; each of neutral lesson, ordinary help, figurative speech and celebration wording 0/2 alerts. No technical errors recorded in completed runs. Zero false alerts over 43.88–44.29 seconds of negative speech per split does not support any false-alarms/hour claim. All results binary clip-level, not multiclass accuracy or emergency detection reliability. No confidence calibration. See JSON trials for precise values.

| CPU int8 model | Direct p50 / p95 | Edge ASR p50 / p95 | Peak process RSS |
|---|---:|---:|---:|
| Tiny dev | 0.747 / 1.042 s | 0.672 / 0.928 s | 328 MiB |
| Small dev | 2.729 / 4.312 s | 3.173 / 3.940 s | 866 MiB |
| Small final | 3.166 / 4.330 s | 3.075 / 4.803 s | 866 MiB |

CPU Xeon Platinum 8573C shared execution, 4 ASR threads, contention varied across runs. No GPU, Pi, real mic, WSL or physical phone tests. RSS includes process libraries and acoustic models. Files: `revision2-small-tuning.json`, `revision2-tiny-tuning.json`, `revision2-small-final.json`. In older Mizar/Qwen diagnostics below, four samples and different duration; compare as feasibility signals only.

### Real software integration

`revision2-operational-replay.json` records first operational speech demonstration. Actual local small ASR on both edge and server; two edge threads, contention with the final diagnostic. Generated lesson produced zero candidates, threat one candidate, no drops; real mutual TLS MQTT broker restart recovery, encrypted evidence, authenticated Chromium dashboard alert, teacher review and deletion. Known playback onset to DOM alert **15.870 s**; edge inference 6.371 s, server 5.794 s, candidate-end-to-store 12.271 s. This exceeds 10 s. A separate real replay with four edge ASR threads and no concurrent evaluation (`revision2-operational-repeat.json`) reached the visible browser alert in **8.823 s**; edge inference 2.143 s, server 3.034 s, candidate-end-to-store 5.236 s; neutral lesson zero candidates, threat one, no drops, review/deletion/recovery passed. Two runs are not enough for a dependable latency distribution, and load plus changed thread count are confounded. Separate historical fallback `revision2-fallback-replay.json` passed quiet/rejected/accepted exact WAV, broker restart and deletion. See README for reproduction. No user or classroom audio transmitted; no direct egress packet capture yet.

### Remaining acceptance gates

Run sustained real-time input with background noise, overlap, long lessons, category-balanced consented positives and disjoint real speakers; test long outages and dropped candidates, duplicate logical events across paths, hung native model worker isolation, latency distribution, real laptop/4GB GPU, Pi power/thermal/RAM, WSL2, phone and local-network TLS. Do not collect human audio without approval. See HARDWARE-HANDOFF.md. All prototype claims conditional on staff review.

---

# Test register · 22 December 2026

## Reproducing the checks

Start in the repository root on Linux x86-64. The clean run used Python 3.12, Node 24, an unprivileged account and OpenSSL. Run the first command once, then activate the environment. Use a local Chromium via CHROMIUM_PATH or install the Playwright browser before the browser tests.

```sh
sh deploy/quickstart.sh --check
. .venv/bin/activate
python -m pytest -q
npm --prefix dashboard run lint
npm --prefix dashboard run build
python -m playwright install chromium
python -m dashboard.tests.browser_smoke
python -m deploy.demo --check --browser --realtime --result data-run.json
python -m evaluation.score tuning.json --threshold .02 .1 .2 .3 .5
python -m evaluation.compare
```

The last two commands require the existing evaluation files and FFmpeg with Flite for generated speech. The demo creates temporary server identities and a SCRAM-protected PostgreSQL test cluster, performs a broker restart, and cleans up on normal exit. It uses a generated certificate with a verified CA for HTTPX and the WebSocket timing client. The isolated browser accepts the generated loopback certificate. This does not test the trust chain on a staff phone.

| Check | Actual result | Evidence |
|---|---|---|
| Baseline and expanded pytest | 31 before changes. 65 passed, zero skipped or failed, including 10 PostgreSQL tests. Clean install repeated all 65. | [Case list](evaluation/tests.json) |
| Capture and contract | Gap reset, bounded ring, VAD/sound selection, malformed and delayed packets, context length, duplicate and threshold handling passed. | [Tests](tests/test_split.py) |
| Privacy and roles | Encrypted readback, missing/wrong key handling, session and origin enforcement, review, deletion, expiry, audit protection and restricted PostgreSQL user tested. | [Tests](tests/test_secure.py) |
| Front end | ESLint and production build passed. Headless Chromium exercised two roles, responsive widths, live review, playback, audit, expiry, sign-out and SQLite fallback. | [Procedure](docs/DASHBOARD.md) |
| Split end to end | Three WAVs. Silence sent zero candidates. A synthetic tone sent one and was rejected. An impulse sent one and the rule accepted it. Browser review, exact 30 s WAV retrieval and deletion passed. | [Final run](evaluation/final_replay.json) |
| Mizar integration | Two generated candidates reached the Stage-3 model via MQTT. No record saved. Verification alone took 10.524 and 12.805 s on the final run. | [Final run](evaluation/final_mizar.json) |
| Clean installer | Fresh source export, new venv, both npm installs, build, PostgreSQL, MQTT, disposable credentials and three WAV smoke checks passed. | [Installer](deploy/quickstart.sh) |
| Pi dependency preflight | 14 wheels resolved for CPython 3.11 AArch64. No Pi execution. | [Wheel list](evaluation/arm64.json) |

The development environment emitted pytest/Starlette deprecation warnings. The clean run emitted one Starlette HTTPX deprecation warning. The Linux test database is a disposable pgserver 0.1.4 cluster using PostgreSQL 16.2. Deployment must use a maintained PostgreSQL installation.

## Timing evidence

| Milestone | First real-time rules run | Final rules run |
|---|---:|---:|
| Impulse onset to WebSocket refresh | 741.626 ms | 661.499 ms |
| Impulse onset to browser banner | 765.506 ms | 675.195 ms |
| Candidate creation to browser banner | 176.323 ms | 164.419 ms |

The onset is the start of the final half-second WAV block where the synthetic impulse begins. The replay waits the block duration before classification. Browser timing uses the DOM insertion of the alert banner. Both processes and the browser share a clock. The final trigger frame required 9.434 ms, candidate delivery 12.088 ms, queueing 0.077 ms, rules 1.802 ms, context return 89.962 ms and storage 43.842 ms. Scheduling and browser refresh account for additional time. This synthetic rule trigger was deliberately selected during development. Neither test measures microphone or Pi latency. [First real-time run](evaluation/realtime.json) · [Accelerated run](evaluation/split.json).

The first [Mizar transport run](evaluation/mizar_split.json) measured 9.792 and 8.618 seconds of verification. The repeat exceeded ten seconds on both clips. No AI alert was delivered in these probes, so AI onset-to-alert latency is unknown. To reproduce, provision [Mizar](docs/MODELS.md), install requirements-server.txt in its environment and pass its Python path to the demo.

```sh
python -m deploy.demo --check --probe-verifier mizar --server-python /path/to/modelenv/bin/python --result model-run.json
```

## Verification and screening must be reported separately

The same four synthetic English phrases were passed directly to each verifier without screening. Rows in the [matrices](evaluation/comparison.json) are actual negative, positive. Columns are predicted negative, positive. Abstentions produce no alert. Earlier failed Qwen attempts are excluded from the completed comparison and discussed in [model methods](docs/MODELS.md).

| Direct method | TN / FP / FN / TP | Precision | Recall | F1 | Median verifier time |
|---|---|---:|---:|---:|---:|
| Mizar agreement | 2 / 0 / 2 / 0 | Undefined | 0 | 0 | 6.758 s |
| Whisper and rules | 2 / 0 / 0 / 2 | 1 | 1 | 1 | 2.664 s |
| Whisper and Qwen3 | 2 / 0 / 0 / 2 | 1 | 1 | 1 | 15.551 s |
| Hybrid | 2 / 0 / 0 / 2 | 1 | 1 | 1 | 9.772 s |

Mizar abstained four times. The identical binary scores of the other methods describe only four scripted examples. In [the acoustic gate experiment](evaluation/gate.json), each phrase was replayed clean and with two levels of additive white noise. None of the 12 variants triggered at thresholds 0.02, 0.10, 0.20, 0.30 or 0.50. All six positive variants were missed at every setting. No negative alerts occurred during just 60 seconds of negative input per setting. These variants share one synthetic voice and the same base phrases.

## Environmental audio diagnostic

[ESC-50](https://github.com/karolpiczak/ESC-50/tree/33c8ce9eb2cf0b1c2f8bcf322eb349b6be34dbb6) by Karol J. Piczak, ACM Multimedia 2015, is used for noncommercial research. See the [license and individual attributions](https://github.com/karolpiczak/ESC-50/blob/33c8ce9eb2cf0b1c2f8bcf322eb349b6be34dbb6/LICENSE). No dataset audio is distributed here. The script converts each five-second source to mono 16 kHz PCM in memory. Glass breaking is the positive sound proxy. Clapping, laughing, keyboard typing, footsteps and wooden door knocks are negative controls. There are eight examples per class per fold. These labels cannot establish whether anyone is in danger.

The 0.20 gate forwarded seven glass clips and three laughs on fold 5. The original rules missed all glass clips and flagged one laugh. After inspecting that fold, we added a research-only comparator which requires Breaking or Shatter at 0.40 after the gate. We then evaluated the unchanged comparator on separate fold 4. No threshold was fitted on fold 4.

| Fold 4 · 48 clips | TN / FP / FN / TP | Precision | Recall | F1 | False events per hour |
|---|---|---:|---:|---:|---:|
| Edge candidate gate | 36 / 4 / 4 / 4 | 0.50 | 0.50 | 0.50 | 72 candidates |
| Gate then existing alert rules | 39 / 1 / 7 / 1 | 0.50 | 0.125 | 0.20 | 18 alerts |
| Gate then experimental breakage rule | 40 / 0 / 6 / 2 | 1.00 | 0.25 | 0.40 | 0 alerts |

Each rate divides false events by only 200 seconds of selected negative clips and multiplies by 3,600. One extra false event changes the result by 18 per hour. These figures cannot estimate the rate during an ordinary lesson. The experimental comparator missed six glass breaks and is excluded from the deployed policy.

```sh
python -m evaluation.environmental /path/to/ESC-50 dev.json --fold 5
python -m evaluation.environmental /path/to/ESC-50 heldout.json --fold 4
```

[Development results](evaluation/esc50_dev.json) · [Held-out results](evaluation/esc50_holdout.json)

## Future authorised trials

Keep the original WAVs and a JSON manifest outside Git. Each row must declare a private WAV path relative to the manifest, Boolean expected_alert, tuning or final split, group and explicit authorized flag. Group by speaker, source session and all derivatives to avoid leakage. Use one expected binary event label per clip. Never include names. A technical flag cannot substitute for consent.

```json
[
  {"file":"t01.wav","expected_alert":false,"split":"tuning","group":"a","authorized":true},
  {"file":"f01.wav","expected_alert":true,"split":"final","group":"b","authorized":true}
]
```

Use python -m evaluation.score /private/results.json --manifest /private/list.json --mode rules --split final --threshold .2 after freezing the threshold. The reader rejects duplicated PCM and cross-split groups. Precision is TP/(TP+FP), recall is TP/(TP+FN), and F1 is 2TP/(2TP+FP+FN). Empty denominators are null. Hourly rates count all false alert events over negative exposure. Keep development and final trials separate. Collect continuous negative exposure, staged high-energy positives, real ambient noise, simultaneous voices, different distances and accents, and actual end-to-end latency distributions. No field or multilingual validation has been completed.

# Dashboard release · 22 December 2026

The isolated PostgreSQL browser test uses 125 synthetic UI records and generated tones. It checks totals beyond the old 100-record feed, filtering and pagination, review attribution, five viewport widths, mobile playback, teacher permissions, multiple notifications, failed requests and recovery, and session expiry. Screenshots are in [docs/screenshots](docs/screenshots/). These fixtures do not measure detection accuracy.

```sh
npm --prefix dashboard run lint
npm --prefix dashboard run build
python -m pytest -q
python -m tests.dashboard_acceptance --screenshots docs/screenshots --result docs/screenshots/acceptance.json
python -m deploy.demo --check --browser --result /tmp/acoustic.json
# Provision the local model first and set CLASSGUARD_WHISPER to its directory.
python -m deploy.demo --check --browser --semantic-model "$CLASSGUARD_WHISPER" --semantic-threads 4 --result /tmp/semantic.json
```

The demo requires the Linux test dependencies, local broker runtime, synthetic speech generator and Playwright Chromium. The repository's prior [deployment instructions](HARDWARE-HANDOFF.md) describe the installation. Set `CHROMIUM_PATH` for an existing browser.

The real loopback acoustic and semantic demos passed broker restart, authenticated review and deletion. Acoustic candidate creation to browser notification was 386.805 ms with a generated impulse and accelerated input. This excludes onset and is not comparable with speech onset latency. The semantic run measured 12,334.207 ms from generated speech onset to visible browser notification, including 4,928.021 ms of server verification. These runs overlapped other tests and should not be treated as controlled latency benchmarks. Results are in [acoustic](evaluation/dashboard-acoustic.json) and [semantic](evaluation/dashboard-semantic.json). No Pi or classroom performance is inferred.

For sequential repeated measurements use `python -m evaluation.phase3_benchmark --model "$CLASSGUARD_WHISPER" --repeat 3 --browser --output /tmp/latency.json`. For a paced synthetic workload use `python -m deploy.measure_sustained --model "$CLASSGUARD_WHISPER" --seconds 1800 --output /tmp/sustained.json`. Child CPU and peak RSS are Linux process accounting, not total concurrent memory.

The final Python regression run passed 90 tests with one upstream Starlette deprecation warning. Dashboard lint and production build passed. Playwright passed all nine recorded checks at 1440 × 900, 1366 × 768, 768 × 1024, 360 × 740 and 390 × 844. The migration test exercises category and review attribution backfill on isolated PostgreSQL. The browser fixture includes synthetic UI data and does not establish model accuracy.

### Sequential browser benchmark and sustained replay

Three fresh sequential x86-64 synthetic speech runs reached the browser in 9.610, 9.970 and 11.046 seconds. The median was 9.970 seconds, p95 10.938 seconds and maximum 11.046 seconds. The under-ten-second target was not consistently met. Median server ASR was 2.887 seconds and median edge screening was 3.455 seconds. The complete stage, CPU and peak child RSS measurements are in [dashboard-latency.json](evaluation/dashboard-latency.json). These three runs have a small sample size.

The initial 1,800-second synthetic replay completed input processing but exited with edge status 2. The earlier demo did not retain the individual edge counters on failure, so the exact cause is unknown. It used 2,741 child user CPU seconds, 436 system CPU seconds and a maximum child RSS of 825,524 KiB. This is the largest child, not total concurrent memory. See [the failure record](evaluation/dashboard-sustained-30m-initial.json). Failure diagnostics now retain bounded reason counters and save metrics even when the edge fails.

The instrumented 1,800-second replay passed on the second attempt. It checked 305 speech windows with zero capture gaps, skipped windows, speech errors or dropped candidates. The subsequent synthetic threat produced an incident, with zero reported server failures or missed work. Child user CPU was 2,526.924 seconds and system CPU 408.785 seconds. Maximum child RSS was 825,040 KiB. See [resource record](evaluation/dashboard-sustained-30m.json) and [edge and server metrics](evaluation/dashboard-sustained-30m-demo.json). The first failed run remains relevant. One successful replay does not establish sustained reliability across environments. The repeated negative sample is synthetic and cannot establish a classroom false-alarm rate.
