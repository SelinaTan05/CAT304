# ClassGuard handoff · 22 December 2026

**Ready for a controlled software demonstration. Unsuitable for classroom reliance.** From the repository root run **sh deploy/quickstart.sh** on Linux or WSL2. Present the synthetic noise burst as an intentionally triggered rule. Show staff review and deletion. Do not describe that path as Mizar detection.

| Work | State | What the team can use |
|---|---|---|
| A · Architecture | Implemented and tested locally | Two processes, separate broker, PostgreSQL and React. Original laptop fallback retained. |
| B · Edge | Implemented, performance pending | Real bundled Silero and YAMNet, RAM ring, WAV and microphone paths. No physical microphone tested. Balanced acoustic gate and optional local semantic screen implemented; real Pi throughput pending. |
| C · Models | Implemented and experimentally inconclusive | Selected Whisper small plus fixed rules for the controlled prototype. Mizar/Qwen retained only as comparators. |
| D · MQTT | Passed on loopback | Mutual TLS, retry, deduplication, broker restart and two-stage audio exchange. School Wi-Fi and Mosquitto untested. |
| E–F · Evidence and access | Passed on local PostgreSQL | Encrypted evidence, staff sessions, permissions, retention and attributed audit. Disaster recovery and independent audit integrity remain open. |
| G · Dashboard | Passed in Chromium | Login, alert, playback, review, admin settings, audit, expiry, deletion and fallback. Second physical device pending. |
| H · Evaluation | Partial | 70 automated tests passed. Previous four probes per mode; additional 32 small/tiny development variants and 16 selected small final variants, 96 environmental clips. No classroom study or AI latency acceptance. |
| I · Deployment | Prepared | Linux setup, services, ACL and Pi preflight. No physical deployment. |
| J · Report | Prepared separately | Editable diagrams, SVGs, raw JSON, limitations and PR draft. Shared Google Doc unchanged. |

## Milestones

1. Recovered and checked the upstream snapshot a641faad against the public archive. Read the proposal, report outline and laptop documentation. Ran all 31 original tests.
2. Added separate capture, verification, transport, access and storage components. Confirmed rejected triggers do not create incidents and accepted context round-trips exactly.
3. Tested browser behaviour against PostgreSQL and the original SQLite API. Repeated the demo from a fresh export and virtual environment. All 65 tests passed on both setups.
4. Initial prolonged tests were stopped by automatic approval review over attempted external Microsoft telemetry. Disabled telemetry before runtime import. Subsequent real-time generated-audio runs completed. No recording transfer to a cloud service was observed. Independent egress monitoring on deployment is still required.
5. Recorded direct model probes, two split Mizar runs and real-time rules measurements. The final rules run reached the browser in 675 ms. The other real-time run took 766 ms. These two observations do not establish classroom or AI performance.
6. Checked AArch64 wheel availability and measured the gate and rule failures on two disjoint ESC-50 folds. Produced ten diagrams and the [test register](TESTING.md).

## Delivery

Phase 2 was verified on remote `selina` at 5639b4203480e545aa3454d5e9aaccb41758bde6 (same source tree as local f713a52). Phase 3 continues from that tree; do not merge into main without approval. See [draft PR text](docs/PULL_REQUEST.md). Keep the shared report and main branch unchanged until review. Next steps are ordered in [TODO-LIST.md](TODO-LIST.md).

## Revision 2 verification milestones

- Baseline 65/65 rerun. Latest 70/70 tests including post-roll, utterance bounds, explicit semantic wire validation, no benign speech forwarding, failure status, in-flight retries, and PostgreSQL connection termination/recovery. Dashboard lint/build passed.
- ESC-50 comparison and independent generated speech model comparison completed. Small selected; see measured matrices and caveats in TESTING.md.
- Real local ASR → mutual TLS MQTT → local verification → encrypted PostgreSQL → authenticated Chromium browser speech alert, teacher review and deletion exercised. First run 15.87 s under concurrent CPU work; separate four-edge-thread replay 8.82 s, not a <10 s guarantee. Fallback exact-WAV and broker restart checks passed.
- No real classroom, physical Pi/mic/phone, RTX GPU or WSL deployment evidence. All pending. No live audio collected.


## Phase 3 implementation

Targeted hardening, not model replacement: exact semantic evidence slices, bounded contextual snapshots, cross-path deduplication, distinguish candidate/verification/storage times, isolated restartable model calls, PostgreSQL query deadlines, explicit deployment modes and fixed-cadence WAV replay. See phase-specific evaluation artifacts and acceptance checklist. Physical hardware unavailable; no real classroom recordings used.

Phase 3 measured evidence: 24 unseen synthetic final clips (12 positive): 70% precision, 58.3% recall and 63.6% F1. Additional 238.36 seconds repeated normal stream in serial evaluation, no candidates. Retrospective ESC-50 counts reproduced. Four actual browser runs ranged 9.925–10.933 s, one under target; an additional contended run took 14.160 s. No physical or classroom validation. Exact metrics, scripts and failed cases in TESTING.md and evaluation/phase3-*.json. Six affected report diagrams re-rendered.

Live 45-second normal stream: 90 frames, eight speech jobs, no candidates, gaps or dropped/skipped/error work; subsequent threat passed. Fallback browser exact evidence round trip passed.

## Dashboard polish and software validation · 22 December 2026

The staff workspace now provides six sections, responsive navigation, server-side incident and audit pagination, retained-record analytics, review attribution and revision checks. Notifications reconcile IDs after reconnect. Health distinguishes a completed replay from a live device and reports recent faults separately from cumulative counters.

The isolated browser fixture covers five viewport sizes, roles, review attribution, multiple notifications, audio playback, connection recovery and expiry. See [the screenshot set](docs/screenshots/) and [test register](TESTING.md). The acoustic and semantic loopback demonstrations both completed through Chromium. Physical deployment remains pending.

### Final dashboard validation

A sequential three-run browser benchmark measured 9.610–11.046 seconds from synthetic speech onset to visible alert. The ten-second target remains inconsistent. The initial 30-minute replay exited with an unrecorded edge failure. The instrumented repeat passed with 305 checked speech windows and zero skips, errors or drops. See [TESTING.md](TESTING.md) for the evidence and limitations.
