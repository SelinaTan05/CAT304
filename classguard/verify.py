"""Candidate-only, local verifiers. No persistence or implicit model substitution."""

import os
import sys
import time
import urllib.request
from pathlib import Path

import numpy as np

from . import notes
from .listener import RATE, Moment
from .detection import acoustic_note

LABELS = ("none", "threat", "bullying", "fight")
DESCRIPTIONS = {
    "none": "ordinary classroom activity or excited cheering",
    "threat": "a person threatening to harm someone",
    "bullying": "a person intimidating or bullying someone",
    "fight": "the sound of a physical fight",
}
QUESTION = "Which situation is best supported by the sound?"


def _result(moment, note, transcript=""):
    if note is None:
        return None
    return dict(
        note,
        transcript=transcript,
        sounds=moment.sounds,
        loudness=float(moment.loudness_dbfs),
        confidence_score=None,
        uncertainty="Uncalibrated. Staff review required.",
    )


def _choice(answer, order):
    """Reject unsupported answers rather than searching for an incident keyword."""
    value = answer.strip().lower().rstrip(".")
    for letter, label in zip("abcd", order):
        if value in (
            letter,
            letter + ")",
            DESCRIPTIONS[label],
            f"{letter}) {DESCRIPTIONS[label]}",
            f"{letter}. {DESCRIPTIONS[label]}",
        ):
            return label
    return "abstain"


class MizarCPU:
    """Use the published Stage-3 model loader with in-memory CPU inference."""

    def __init__(self):
        root = Path(os.environ.get("CLASSGUARD_MIZAR_ROOT", "")).resolve()
        checkpoint = root / "checkpoints/final/stage3_q4_seed20260905.ckpt"
        if not checkpoint.is_file() or not (root / "pipeline/model_io.py").is_file():
            raise RuntimeError("Set CLASSGUARD_MIZAR_ROOT to the verified Mizar checkout")
        os.environ["HF_HUB_OFFLINE"] = os.environ["TRANSFORMERS_OFFLINE"] = "1"
        import torch
        from torchaudio.transforms import Resample

        sys.path.insert(0, str(root / "pipeline"))
        from model_io import load_model

        torch.set_num_threads(4)
        self.torch = torch
        self.model, self.tokenizer = load_model(checkpoint, "cpu")
        self.decoder = self.model.caption_decoder.lm
        self.resample = Resample(RATE, 32000)

    def _prefix(self, audio, prompt):
        torch = self.torch
        wav = self.resample(torch.as_tensor(audio, dtype=torch.float32))[:640000]
        wav = torch.nn.functional.pad(wav, (0, 640000 - wav.numel()))
        text = self.tokenizer(
            [prompt.lower()],
            return_tensors="pt",
            padding="max_length",
            truncation=True,
            max_length=256,
        )
        prefix, _, _ = self.model.generate_prefix_inference(
            {"audio1": wav.unsqueeze(0), "audio2": torch.empty(1, 0), "input": text}
        )
        if tuple(prefix.shape) != (1, 383, 576) or not torch.isfinite(prefix).all():
            raise ValueError("Bad Mizar prefix")
        return prefix

    def ask(self, audio, order):
        prompt = (
            QUESTION
            + " "
            + " ".join(f"{letter}) {DESCRIPTIONS[k]}" for letter, k in zip("abcd", order))
        )
        with self.torch.inference_mode():
            prefix = self._prefix(audio, prompt)
            ids = self.decoder.generate(
                inputs_embeds=prefix,
                do_sample=False,
                max_new_tokens=32,
                pad_token_id=17,
                eos_token_id=0,
            )
            answer = self.tokenizer.decode(ids[0], skip_special_tokens=True)
        return _choice(answer, order)

    def rank(self, audio):
        """Compare mean next-token log likelihoods without option letters."""
        torch = self.torch
        with torch.inference_mode():
            prefix = self._prefix(audio, QUESTION)
            answers = ["the recording contains " + DESCRIPTIONS[k] + "." for k in LABELS]
            enc = self.tokenizer(
                answers, add_special_tokens=False, padding=True, return_tensors="pt"
            )
            tokens = enc.input_ids
            parts = self.decoder.get_input_embeddings()(tokens)
            embeddings = torch.cat((prefix.expand(len(answers), -1, -1), parts), dim=1)
            logits = self.decoder(inputs_embeds=embeddings, use_cache=False).logits[
                :, prefix.size(1) - 1 : -1
            ]
            lp = logits.log_softmax(-1).gather(-1, tokens.unsqueeze(-1)).squeeze(-1)
            scores = (lp * enc.attention_mask).sum(1) / enc.attention_mask.sum(1)
            if not torch.isfinite(scores).all():
                raise ValueError("Bad Mizar scores")
            return LABELS[scores.argmax().item()]


class MizarVerifier:
    def __init__(self, backend):
        self.backend = backend

    def predict(self, moment):
        audio = moment.audio
        if audio.ndim != 1 or not 0 < len(audio) <= 10 * RATE or not np.isfinite(audio).all():
            raise ValueError("Expected a valid candidate clip")
        forward = self.backend.ask(audio, LABELS)
        reverse = self.backend.ask(audio, LABELS[::-1])
        ranked = self.backend.rank(audio)
        return {
            "forward": forward,
            "reverse": reverse,
            "ranked": ranked,
            "consensus": forward if forward == reverse == ranked else "abstain",
        }

    def __call__(self, moment: Moment):
        label = self.predict(moment)["consensus"]
        if label in ("none", "abstain"):
            return None
        return _result(
            moment,
            {
                "level": "review",
                "category": notes.CATEGORIES[label],
                "quote": "",
                "summary": f"{notes.CATEGORIES[label]}. Check the recording.",
                "reason": "Both choice orders and sentence ranking agreed. No verified transcript.",
                "source": "Mizar-159M (experimental)",
            },
        )


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def make_verifier(mode, *, transcriber=None, model=None):
    """Return a candidate -> note or None callable. Errors are distinct from rejections."""
    if mode == "mizar":
        return MizarVerifier(MizarCPU())
    if mode in ("acoustic", "local"):
        if mode == "local" and transcriber is None:
            from .transcriber import Transcriber
            threads = int(os.getenv("CG_SERVER_ASR_THREADS", "4"))
            if not 1 <= threads <= 4:
                raise ValueError("CG_SERVER_ASR_THREADS must be 1..4")
            transcriber = Transcriber(os.getenv("CLASSGUARD_WHISPER", "small"), threads=threads)

        def local(moment):
            note = acoustic_note(moment)
            asr_ms = None
            if transcriber is not None and moment.speech >= .5:
                try:
                    started = time.perf_counter()
                    text = transcriber.transcribe(moment.audio)
                    asr_ms = (time.perf_counter() - started) * 1000
                except Exception:
                    if note is None:
                        raise
                    note["degraded"] = True
                    note["reason"] += " Local speech verification failed."
                    return _result(moment, note)
                speech, _ = notes.assess(text, {}, moment.loudness_dbfs, [], None)
                if speech and (not note or notes.LEVELS.index(speech["level"]) >= notes.LEVELS.index(note["level"])):
                    return _result(moment, dict(speech, asr_ms=asr_ms), text)
            return _result(moment, dict(note, asr_ms=asr_ms) if note else None)

        return local
    if mode == "whisper-rules":
        if transcriber is None:
            from .transcriber import Transcriber

            transcriber = Transcriber(os.getenv("CLASSGUARD_WHISPER", "small"))
        return make_verifier("rules", transcriber=transcriber)
    if mode not in ("rules", "ai", "hybrid"):
        raise ValueError("Unknown verifier")
    if mode != "rules":
        if transcriber is None:
            from .transcriber import Transcriber

            transcriber = Transcriber(os.getenv("CLASSGUARD_WHISPER", "small"))
        if model is None:
            model = notes.LocalModel("qwen3:4b")
            model.opener = urllib.request.build_opener(
                urllib.request.ProxyHandler({}), NoRedirect()
            )
            model.warm_up()  # Charge model loading to startup, before candidate processing.

    def verify(moment: Moment):
        transcript = transcriber.transcribe(moment.audio) if transcriber is not None else ""
        if mode == "rules":
            note, _ = notes.assess(transcript, moment.sounds, moment.loudness_dbfs, [], None)
            return _result(moment, note, transcript)
        if not transcript and not moment.sounds:
            return None
        answer = model.ask(notes.build_prompt(transcript, moment.sounds, moment.loudness_dbfs, []))
        if (
            not isinstance(answer, dict)
            or answer.get("category") not in notes.CATEGORIES
            or answer.get("level") not in notes.LEVELS
            or (answer["level"] == "none") != (answer["category"] == "none")
            or not all(isinstance(answer.get(k), str) for k in ("quote", "summary"))
        ):
            raise ValueError("Invalid local model response")
        category, level = answer["category"], answer["level"]
        rule = notes.check_rules(transcript, moment.sounds) if mode == "hybrid" else None
        if rule and notes.LEVELS.index(rule[0]) >= notes.LEVELS.index(level):
            note, _ = notes.assess(transcript, moment.sounds, moment.loudness_dbfs, [], None)
            note["reason"] += "\nLocal model suggested " + notes.CATEGORIES[category].lower() + "."
            note["source"] = "hybrid (rule)"
            return _result(moment, note, transcript)
        if category == "none":
            return None
        quote = answer["quote"].strip(" \"'“”")
        if not quote or quote not in transcript:
            quote = ""
        return _result(
            moment,
            {
                "level": level,
                "category": notes.CATEGORIES[category],
                "quote": quote,
                "summary": answer["summary"].strip()[:300],
                "reason": "Local model assessed the candidate transcript and sound labels.",
                "source": "Whisper + Qwen3" if mode == "ai" else "hybrid (AI)",
            },
            transcript,
        )

    return verify
