# Phase 3 draft (selina, do not merge yet)

Targeted hardening on the verified Phase 2 source tree. Keep Whisper Small and the existing two-tier architecture. Changes: frozen semantic utterance/context offset protocol, pre-context only after confirmation, same-category cross-path deduplication, explicit timestamps, restartable isolated inference with bounded deadlines, database deadlines, accurate degraded state, deployment profiles and repeatable synthetic diagnostics. 85 automated tests passed; dashboard lint/build succeeded. Concurrent real browser replay passed end-to-end but exceeded 10 seconds. Frozen wider synthetic challenge: 7/12 positive detections and 3/12 false-positive clips; 63.6% F1. Four repeated browser measurements 9.925–10.933 s. Target unmet consistently. Indirect threats, quotation and overlapping speech remain limitations. See TESTING.md for measured results.

Required review: coordinated edge/server upgrade; inspect privacy implications of additional confirmed-event context; repeat hardware acceptance on real Pi/laptop; no human capture without approval. Do not merge main until team reviews. No shared report edits.

---

# Draft PR · Separate ClassGuard acoustic screening from local verification

Target branch `main`. Proposed branch `selina`. Based on `a641faad70a07ef51fd701535ed0a8c671f81ac7`.

## Scope

- Introduce candidate-only edge processing, a private MQTT exchange and a local verifier with explicit model selection.
- Protect evidence with PostgreSQL, AES-GCM, retention controls and accountable staff access. Keep the SQLite laptop comparison.
- Extend the React dashboard with sign-in, review, audit, settings, live refresh and responsive layouts.
- Add reproducible demonstrations, model and acoustic diagnostics, deployment templates and report figures.

## Verification

Revision 2: 70 tests passed; earlier 65 tests passed, including the original 31. Dashboard lint, build, Chromium role and fallback checks, fresh installation, broker restart, end-to-end WAV round-trip and deletion passed. See [TESTING.md](../TESTING.md) for results and reproduction.

## Review required

This is a controlled prototype. Two demos: historical rules fallback and actual local Whisper/phrase gate with server confirmation. Mizar did not distinguish the four original spoken probes; optional bounded local speech processing addresses some calm explicit phrases. Revised acoustic proxy and speech evaluations are documented. Physical Pi, phone, Wi-Fi, operational privacy and field validation are pending. Model substitution is documented for a controlled prototype; no institutional consent for real classroom deployment is implied.

## Rollback

Stop the new services. Use the retained single-process laptop comparison only with synthetic material on loopback. Preserve any existing evidence under the approved retention and key custody process. No automatic SQLite migration is performed.
