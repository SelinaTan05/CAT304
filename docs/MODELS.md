# Local verification experiments

## Decision for the prototype

**Selected operational architecture:** YAMNet + Silero with category-specific acoustic screening; optional edge-local Whisper small and fixed phrase matching; server-local Whisper small (CPU int8) and deterministic acoustic/semantic rules. No ALM/LLM in the operational path. The model substitution is an engineering decision for a controlled prototype, not permission for human audio capture. Mizar, Qwen and old rules remain explicitly historical comparators. A teacher must review every alert. No alert does not establish safety.

### Model selection and provenance

- Systran Faster-Whisper small (multilingual CT2, MIT repository license; [model card](https://huggingface.co/Systran/faster-whisper-small), revision `536b0662742c02347bc0e980a01041f333bce120`) and tiny (MIT; [model card](https://huggingface.co/Systran/faster-whisper-tiny), revision `d90ca5fe260221311c53c58e660288d3deb8d356`) were actually executed CPU int8. `deploy/provision_asr.py` pins four file hashes; `requirements-asr.txt` installs Faster-Whisper 1.2.1 / CTranslate2 4.9.4. Models remain outside Git. Small weights ~484 MB; tiny ~75 MB. Measured process peak RSS includes acoustic models and Python, not isolated model memory. GPU not used; RTX 3050 4GB GPU feasibility unverified.
- Frozen 16-variant development suite: small direct 8 TP/8 TN, edge+server 8 TP/8 TN; tiny direct 7 TP/8 TN/1 FN, edge+server 6 TP/8 TN/2 FN. Small selected for laptop controlled review; tiny remains a lower-resource comparator, not a proven Pi replacement. CPU direct p50 small 2.73 s vs tiny 0.75 s; ASR window p95 small 3.94 s vs tiny 0.93 s, under shared load; peak RSS 887,072 vs 335,452 KiB respectively. Both support offline inference; English phrase policy, not multilingual incident validation.
- Existing Mizar abstained on all four controlled wording probes; three-way agreement inefficient and uninformative. Qwen3 4B with Whisper reached identical four-example binary scores to Whisper rules but incurred much greater CPU latency and generative uncertainty. It remains an optional experimental comparator, not a required model or license assumption. Larger audio LMs are not benchmarked and would add installation/resources and unconstrained outputs without evidence of improved application accuracy. No 4GB GPU model fit claims.
- `local` prioritises high-severity acoustic or transcript rule, saves only accepted candidate text, and if ASR fails with a valid acoustic note explicitly marks degraded; otherwise raises. `acoustic` is the no-ASR operational subset. Local edge ASR (off unless configured) scans bounded utterances in volatile RAM; speech classified as ordinary is discarded, neither audio nor text is forwarded merely for being speech. No text is forwarded even for positive candidates; server rechecks the audio independently. The fixed phrases can miss indirect or unfamiliar threats, negation, quotations, sarcasm, other languages, overlapping voices and accent variation. No calibrated probability.

### Reproduce revision 2

```sh
python3 -m deploy.provision_asr small /outside/repo/whisper-small
python3 -m deploy.provision_asr tiny /outside/repo/whisper-tiny
python -m evaluation.revision2 small-dev.json --model /outside/repo/whisper-small --split tuning
python -m evaluation.revision2 tiny-dev.json --model /outside/repo/whisper-tiny --split tuning
python -m evaluation.revision2 small-final.json --model /outside/repo/whisper-small --split final
python -m evaluation.revision2 acoustic.json --esc /outside/repo/ESC-50
```

Keep final synthetic phrases and voice fixed after selecting model with the development set. Fold 4 ESC-50 was already inspected in the earlier implementation: this is retrospective comparison, not a fresh holdout. The synthetic split is independently generated but not a statistical classroom holdout. See TESTING.md for results and latency.

## Phase 3 controlled validation

Keep the pinned Whisper Small model; no new operational model introduced. A process-isolated inference deadline prevents a stuck native model from indefinitely blocking the queue. A restart must warm a local model before accepting work. Acoustic-only remains a lower-resource deployment, not a semantic-equivalent alternative. Whisper Tiny is an experimental Pi option pending physical testing; Phase 2 dev data did not justify replacing Small.

The phase3 evaluation freezes new development/final phrases, distinct synthetic voices, clean/overlap-noise-tempo conditions and negative exposure. The final challenge obtained 7/12 positive detections and 3/12 false positives (F1 63.6%); direct verifier missed four of those five positive misses. Four-thread laptop replay was modestly faster than two threads, but neither meets the target consistently. See TESTING.md and evaluation/phase3*.json; phrase/context rules are inherently limited and cannot understand indirect intimidation or quotation reliably.

## Historical Mizar investigation (retained for reproducibility)

[Li, Han, Tian and Ji (2026)](https://arxiv.org/abs/2609.28344) introduce the model. The [official card](https://huggingface.co/KaiyangLi/Mizar-159M) specifies one recording, English question and optional choices. The [released code](https://github.com/KaiyangLi1992/Mizar_159M/blob/d6341ca2243b2bb702a5ea619054c50834b384db/pipeline/prepare_inference.py) constructs a prefix from 32 kHz mono audio, trimmed or zero-padded to 20 seconds. The decoder generates free text. No calibrated classroom incident probability or JSON schema is supplied. Published benchmark scores do not describe this application.

## Application contract

`make_verifier(mode)(moment)` consumes only the candidate. Accepted notes contain category, level, reason, source, summary, quote, transcript, acoustic scores, loudness, uncertainty and a null confidence score. The dashboard severity setting filters notes. It cannot substitute for probability calibration. A rejection or abstention returns `None` and saves nothing. Inference errors propagate to the caller. A candidate cannot recover an incident missed at the edge.

| Mode | Evidence and decision |
| --- | --- |
| mizar | Resample in RAM, prepare the original prefix and run the trained decoder on CPU. Greedy decoding permits up to 32 new tokens. Ask twice with reversed choices, accepting exact answers. Separately rank four sentence completions by mean token log likelihood without letters. Require all three to agree. A positive yields review severity only. No transcript. |
| rules | Acoustic rules only. |
| whisper-rules | Whisper small plus fixed rules. The direct experiment injects the same local transcriber into rules. |
| ai | Local Whisper small CPU int8 transcribes only the candidate. Local Qwen3 4B classifies transcript and labels. |
| hybrid | Same model input. A fixed rule can override a lower or equal severity suggestion. Qwen failure raises an error, with no implicit switch to the rules-only comparator. |

The three-way Mizar check tests prompt sensitivity. It is a project heuristic, distinct from the authors' benchmark decoder. Agreement can still be wrong. Staff must check the recording before acting. Both transcription modes introduce a privacy cost. Candidate text is processed in RAM and included in accepted encrypted notes. Quotes require literal transcript matches. A literal transcription can itself be wrong. The app uses local-only Whisper files and a loopback Ollama endpoint with proxies and redirects disabled. Use locally provisioned models, disable Ollama cloud features, block outbound traffic after setup, disable debug logging and swap, and restrict the host and model directories. Network capture and independent privacy review remain outstanding.

## Controlled diagnostic, 22 December 2026

The script synthesises a lesson instruction, a spoken celebration, an explicit threat and a plea for help with FFmpeg Flite's single English slt voice. Each phrase ends a ten-second zero-filled candidate. These are wording probes. There is no real cheering, impact, classroom noise, accent diversity or overlap. The synthetic examples are for development only. No acoustic gate or sound-label hints are applied. Neither training nor final evaluation should reuse these cases. Durations measure one verifier call on a shared Linux CPU, including the first call, excluding setup and synthesis. They do not measure event-to-dashboard latency.

Mizar's released checkpoint passed the upstream bundle integrity check on 16 files. The handoff reported choice-order bias and many excited false positives on other audio. Those recordings and exact prompts were unavailable. Here the two orders both returned bullying for every example. Sentence ranking returned fight for every example. Neither method discriminated the clips. Agreement abstained on all four, suppressing both expected alerts. This did not reproduce the earlier order effect and does not establish its absence on other material.

The local Qwen3 run used Ollama 0.40.25 with qwen3:4b manifest ID `359d7dd4bcda`. An initial cold request hit the 25-second timeout during loading. The verifier now calls the existing model warm-up on startup before accepting candidates. Its startup budget is 180 seconds and its per-request budget remains 25 seconds. Either can exceed the proposed ten-second alert target. Loading errors must be visible during setup.

## Reproduction

Use a separate Python 3.12 environment, FFmpeg with the flite filter, and an audited local copy of upstream code. Review the upstream runtime and bundled CED Python files before loading model assets, since loading executes them. Only setup downloads public dependencies. Keep model files outside the ClassGuard repository.

```sh
python -m pip install --index-url https://download.pytorch.org/whl/cpu torch==2.5.1+cpu torchaudio==2.5.1+cpu
python -m pip install -r requirements-models.txt
git clone https://github.com/KaiyangLi1992/Mizar_159M.git ../Mizar_159M
export CLASSGUARD_MIZAR_ROOT="$(cd ../Mizar_159M && pwd)"
(
  cd "$CLASSGUARD_MIZAR_ROOT"
  git checkout d6341ca2243b2bb702a5ea619054c50834b384db
  python pipeline/download_assets.py --revision c2bf5a2c16a0078e27ee52bce86e0cdc176b448e
  python pipeline/verify_bundle.py
)
# CED also resolves this label map at startup. Cache it before switching offline.
python -c 'from huggingface_hub import hf_hub_download; hf_hub_download("topel/ConvNeXt-Tiny-AT", "class_labels_indices.csv")'
# For the three Whisper comparisons
python -c 'from faster_whisper import WhisperModel; WhisperModel("small", device="cpu", compute_type="int8")'
# Start Ollama locally with OLLAMA_NO_CLOUD=1 and install its local model.
ollama pull qwen3:4b
export HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1
mkdir -p data/probes
for mode in mizar rules ai hybrid; do
  python -m evaluation.mizar_probe "$mode" "data/probes/$mode.json"
done
```

Alternatively set `CLASSGUARD_WHISPER` to an existing local Faster-Whisper small directory. Pin and record the Ollama model digest before comparing runs. A tag can move. Checkpoint SHA-256 for the tested Mizar release is `0c542f63e11ed55d360feb0d66e7be0e8c6a878f44cffd302a92388f915388a2`.

Before selecting a verifier, lock the thresholds, prompts and software versions on a separate tuning set. Test consented held-out English speakers with real cheering, shouting, help calls, impacts and neutral lessons under varied noise. Track abstentions, missed triggers, false alarms per hour, latency percentiles and review outcomes separately. Do not infer hourly false alarm rates from this short scripted diagnostic.

## Interpretation of completed runs

The controlled outcomes and timings are in [TESTING.md](../TESTING.md). An earlier Qwen request also ended unexpectedly. The completed four-item runs represent successful reruns after startup warm-up, excluding prior failures. The CPU timings are sensitive to concurrent load. The comparison script reports failures separately and leaves precision undefined when no positive predictions exist. These early trials alone were insufficient; revision 2 selection above adds a broader direct and end-to-end comparison.
