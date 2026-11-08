"""Optional AudioSet AST classifier; never infer music from video metadata.

The adapter uses local inference. Model weights require a one-time download;
the default lightweight installation continues to use conservative DSP.
"""
from __future__ import annotations

from functools import lru_cache
from math import gcd

import numpy as np
from scipy import signal


@lru_cache(maxsize=1)
def _classifier(name: str, device: str, local_only: bool):
    from transformers import AutoFeatureExtractor, AutoModelForAudioClassification, pipeline
    from backend.config import Settings
    cache = Settings().model_cache_dir or None
    extractor = AutoFeatureExtractor.from_pretrained(name, local_files_only=local_only, cache_dir=cache)
    model = AutoModelForAudioClassification.from_pretrained(name, local_files_only=local_only, cache_dir=cache, use_safetensors=True)
    return pipeline("audio-classification", model=model, feature_extractor=extractor, device=device, function_to_apply="sigmoid")


def summarize_predictions(predictions: list[list[dict]]) -> dict:
    """Conservative gate over sampled windows; thresholds are deliberately strict."""
    music, speech, singing = [], [], []
    for window in predictions:
        scores = {entry["label"].lower(): float(entry["score"]) for entry in window}
        music.append(max(scores.get(key,0.0) for key in ["music", "musical instrument", "guitar", "piano", "orchestra", "singing"]))
        speech.append(max(scores.get(key,0.0) for key in ["speech", "narration, monologue", "conversation", "speech synthesizer"]))
        singing.append(max(scores.get(key,0.0) for key in ["singing", "choir", "vocal music"]))
    if not music:
        raise ValueError("The classifier returned no windows.")
    m,s,v = float(np.mean(music)), float(np.mean(speech)), float(np.mean(singing))
    details = {"sampled_windows": len(music), "music_score": round(m,3), "speech_score":round(s,3), "singing_score":round(v,3)}
    if s >= .82 and m < .20 and v < .15 and min(speech) > .65:
        return {"label":"speech", "confidence":round(s,3), "message":"The audio classifier detected speech with little musical content in the sampled windows.", "features":details}
    if m >= .60 and s < .65:
        return {"label":"music_with_vocals" if v>=.60 else "music", "confidence":round(m,3), "message":"Musical content detected by the AudioSet classifier.", "features":details}
    return {"label":"mixed_or_uncertain", "confidence":round(max(m,s),3), "message":"The audio classifier found mixed or uncertain content. Analysis is provisional.", "features":details}


def classify_with_model(audio: np.ndarray, sr: int) -> tuple[dict | None, str | None]:
    from backend.config import Settings
    config=Settings()
    name=getattr(config,"audio_classifier_model","").strip()
    if not name:
        return None,None
    try:
        model=_classifier(name,getattr(config,"audio_classifier_device","cpu"),getattr(config,"audio_classifier_local_files_only",False))
        divisor=gcd(sr,16000)
        resampled=signal.resample_poly(audio,16000//divisor,sr//divisor).astype(np.float32)
        width=16000*10
        count=min(6,max(1,len(resampled)//width))
        starts=np.linspace(0,max(0,len(resampled)-width),count,dtype=int)
        predictions=[]
        for start in starts:
            chunk=resampled[start:start+width]
            if len(chunk)<width:
                chunk=np.pad(chunk,(0,width-len(chunk)))
            predictions.append(model({"raw":chunk,"sampling_rate":16000},top_k=None))
        result=summarize_predictions(predictions)
        result["method"]="AudioSet AST sampled-window classification (experimental)"
        from pathlib import Path
        result["model"]="configured local AST model" if Path(name).exists() else name
        return result,None
    except ImportError:
        return None,"Optional music/speech classifier dependencies are not installed. The conservative signal classifier was used."
    except Exception:
        return None,"The optional music/speech classifier failed. The conservative signal classifier was used; content classification may be uncertain."
