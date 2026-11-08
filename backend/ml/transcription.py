"""Optional local faster-whisper integration with honest model failures."""
from __future__ import annotations

from functools import lru_cache
import math

import numpy as np
from scipy import signal
from math import gcd

from backend.audio.lyrics import validate_segments
from backend.audio.decode import decode_audio


@lru_cache(maxsize=1)
def _model(name: str, device: str, compute_type: str):
    from faster_whisper import WhisperModel
    from backend.config import Settings
    config=Settings()
    return WhisperModel(name, device=device, compute_type=compute_type, cpu_threads=getattr(config,"whisper_cpu_threads",4), download_root=getattr(config,"model_cache_dir","") or None, local_files_only=getattr(config,"whisper_local_files_only",False))


def transcribe_audio(path, duration: float, requested: bool, language: str | None = None,
                     audio: np.ndarray | None = None, sample_rate: int | None = None) -> dict:
    empty = {"language": None, "segments": []}
    if not requested:
        return {**empty, "status": "not_requested", "message": "Lyric transcription was not requested. Import authorized TXT, LRC or SRT lyrics to add your own."}
    from backend.config import Settings
    config=Settings()
    name = config.whisper_model.strip()
    if not name:
        return {**empty, "status": "unavailable", "message": "Automatic lyrics require a configured local Whisper model. You can import your own authorized lyrics."}
    try:
        model = _model(name, getattr(config,"whisper_device","cpu"), getattr(config,"whisper_compute_type","int8"))
        # Use our bounded local decoder rather than a second codec path. In
        # particular, PyAV releases differ in accepted av.open keywords.
        # faster-whisper supports mono 16 kHz float32 NumPy audio directly.
        if audio is None:
            audio, sample_rate = decode_audio(path)
        if not sample_rate or audio.ndim != 1 or not np.isfinite(audio).all():
            raise ValueError("A finite mono recording is required for transcription.")
        if sample_rate != 16000:
            divisor=gcd(sample_rate,16000)
            vocal_audio=signal.resample_poly(audio,16000//divisor,sample_rate//divisor).astype(np.float32)
        else:
            vocal_audio=audio.astype(np.float32,copy=False)
        generated, info = model.transcribe(vocal_audio, language=language or None, beam_size=5, word_timestamps=True, vad_filter=True, condition_on_previous_text=False, hallucination_silence_threshold=2.0)
        phrases, previous = [], 0.0
        for segment in generated:
            numbers=[float(segment.start),float(segment.end),float(segment.no_speech_prob),float(segment.avg_logprob),float(segment.compression_ratio)]
            if not all(math.isfinite(value) for value in numbers):
                continue
            if segment.no_speech_prob > 0.6 or segment.avg_logprob < -1.0 or segment.compression_ratio > 2.4:
                continue
            start, end = round(max(previous, 0.0, float(segment.start)),3), round(min(duration, float(segment.end)),3)
            text = segment.text.strip()
            if not text or end <= start:
                continue
            words = []
            last = start
            for word in segment.words or []:
                if not all(math.isfinite(float(value)) for value in [word.start,word.end,word.probability]):
                    continue
                ws, we = max(last, start, float(word.start)), min(end, float(word.end))
                if we > ws and math.isfinite(ws + we):
                    words.append({"start": ws, "end": we, "word": word.word, "confidence": max(0.0, min(1.0, float(word.probability)))})
                    last = we
            phrases.append({"start": start, "end": end, "text": text, "confidence": round(max(0.0, min(1.0, math.exp(segment.avg_logprob))), 3), "words": words, "alignment": "model"})
            previous = end
        phrases = validate_segments(phrases, duration)
        if not phrases:
            return {**empty, "status": "no_vocals_detected", "message": "No reliable vocal transcription was found. This may be instrumental, or vocals may be obscured by the mix."}
        return {"status": "completed", "language": info.language, "segments": phrases, "message": "Estimated sung words and timing. Review and correct the transcript; singing and overlapping voices reduce accuracy."}
    except ImportError:
        return {**empty, "status": "unavailable", "message": "faster-whisper is not installed. Install backend/requirements-transcription.txt to enable automatic lyrics."}
    except Exception:
        # Do not leak filesystem locations, auth tokens or downloaded-model exception data.
        return {**empty, "status": "failed", "message": "The transcription model failed. Chord analysis remains available; retry after checking the model configuration or import your own lyrics."}
