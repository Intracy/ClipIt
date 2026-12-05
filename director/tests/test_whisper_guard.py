"""Schutz gegen Whisper-Halluzinationen bei stummen Spuren (Regression: „Das ist ein sehr guter Film.“ in Schleife)."""
import math
import wave

import numpy as np

from clipit.transcribe import whisper as wh


def _wav(path, samples):
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(16000)
        w.writeframes(np.asarray(samples, dtype=np.int16).tobytes())
    return path


def test_silent_audio_is_not_sent_to_whisper(tmp_path, monkeypatch):
    calls = []
    monkeypatch.setattr(wh, "_mlx", lambda *a: calls.append(a) or [wh.RawWord(0, 1, "Film.")])
    t = wh.Transcriber("mlx", "m")
    silent = _wav(tmp_path / "s.wav", np.zeros(16000 * 10))
    assert wh.peak_dbfs(silent) == -math.inf
    assert t.transcribe(silent) == [] and not calls
    voice = _wav(tmp_path / "v.wav", (np.sin(np.arange(16000) / 5) * 8000))
    assert wh.peak_dbfs(voice) > -20
    assert t.transcribe(voice) and calls


def test_clean_segments_drops_hallucinations():
    seg = lambda text, **kw: {"text": text, "no_speech_prob": 0.1, "avg_logprob": -0.3, "compression_ratio": 1.2, **kw}
    segs = [
        seg(" Das ist ein sehr guter Film."),
        seg(" Ich habe es schon mal gesehen."),
        seg(" Ich habe es schon mal gesehen."),            # Wiederholschleife
        seg(" Untertitel im Auftrag des ZDF, 2021"),        # Abspann-Floskel
        seg(" hmm", no_speech_prob=0.9, avg_logprob=-1.2),  # keine Sprache
        seg(" ha ha ha ha ha ha ha ha", compression_ratio=3.1),
        seg(" ja"), seg(" ja"),                             # kurze echte Wiederholung bleibt
    ]
    assert [s["text"].strip() for s in wh.clean_segments(segs)] == [
        "Das ist ein sehr guter Film.", "Ich habe es schon mal gesehen.", "ja", "ja"]
