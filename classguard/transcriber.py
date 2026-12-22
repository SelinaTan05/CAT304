"""Local speech-to-text with faster-whisper. Audio stays in memory."""


def require_model_directory(model):
    """Validate the pinned, fully local operational model layout before startup."""
    from pathlib import Path
    if not model:
        raise ValueError("Set a pre-provisioned local Whisper model directory")
    root = Path(model)
    required = ("config.json", "model.bin", "tokenizer.json", "vocabulary.txt")
    missing = [name for name in required if not (root/name).is_file()]
    if missing:
        raise ValueError("Local Whisper directory missing: " + ", ".join(missing))
    return str(root.resolve())


class Transcriber:
    def __init__(self, model="small", languages=("en",), threads=4, download=False):
        from faster_whisper import WhisperModel
        self.languages = tuple(languages)
        self.model = WhisperModel(model, device="cpu", compute_type="int8",
                                  cpu_threads=threads, local_files_only=not download)

    def _language(self, audio):
        if len(self.languages) == 1:
            return self.languages[0]
        # Pick among the classroom's languages only; short clips are often
        # mistaken for unrelated ones. Spoken Malay is often heard as Indonesian.
        _, _, ranked = self.model.detect_language(audio)
        scores = dict(ranked)
        if "ms" in self.languages:
            scores["ms"] = scores.get("ms", 0) + scores.get("id", 0)
        return max(self.languages, key=lambda code: scores.get(code, 0))

    def transcribe(self, audio):
        segments, _ = self.model.transcribe(
            audio, language=self._language(audio), beam_size=1, temperature=0.0,
            condition_on_previous_text=False, without_timestamps=True)
        # Whisper invents text for noise. Drop segments it doubts itself.
        return " ".join(s.text.strip() for s in segments
                        if not (s.no_speech_prob > 0.6 and s.avg_logprob < -0.7)
                        and s.avg_logprob > -1.2 and s.compression_ratio < 2.4).strip()
