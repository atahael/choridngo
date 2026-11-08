"""Offline chord baseline: harmonic pitch salience, chroma templates and Viterbi.

This is a transparent DSP baseline, not a claim of production benchmark accuracy.
Confidence scores are relative acoustic support, not calibrated probabilities.
"""
from __future__ import annotations

import os
from pathlib import Path
from functools import lru_cache

import numpy as np
from scipy import ndimage, signal

from backend.audio.decode import decode_audio
from backend.ml.transcription import transcribe_audio
from backend.ml.classification import classify_with_model

NOTES = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]
QUALITIES = {"": [0, 4, 7], "m": [0, 3, 7], "7": [0, 4, 7, 10], "maj7": [0, 4, 7, 11], "m7": [0, 3, 7, 10], "sus2": [0, 2, 7], "sus4": [0, 5, 7]}
HOP = 1024
FFT_SIZE = 8192


class NonMusicError(ValueError):
    def __init__(self, classification=None):
        super().__init__("This is not a song. Please provide a music track.")
        self.classification = classification or {}


@lru_cache(maxsize=2)
def _pitch_basis(sr: int) -> tuple[np.ndarray, np.ndarray]:
    frequencies = np.fft.rfftfreq(FFT_SIZE, 1 / sr)
    midi = np.arange(36, 96)
    basis = np.zeros((len(frequencies), len(midi)), dtype=np.float32)
    for column, pitch in enumerate(midi):
        fundamental = 440 * 2 ** ((pitch - 69) / 12)
        for harmonic in range(1, 10):
            center = fundamental * harmonic
            if center > min(6000, sr / 2):
                break
            width = max(sr / FFT_SIZE * 0.8, center * 0.004)
            basis[:, column] += np.exp(-0.5 * ((frequencies - center) / width) ** 2) / harmonic ** 1.15
    basis /= np.linalg.norm(basis, axis=0, keepdims=True) + 1e-8
    return basis, midi


def extract_features(audio: np.ndarray, sr: int) -> dict:
    """Chunked STFT keeps intermediate memory bounded for long recordings."""
    basis, midi = _pitch_basis(sr)
    gram = basis.T @ basis
    chromas, basses, energies, novelty, tonal, polyphony = [], [], [], [], [], []
    block_size = HOP * 256
    previous = None
    for begin in range(0, len(audio), block_size):
        # Frames begin at exact HOP multiples; right padding occurs only at EOF.
        block = audio[begin:min(len(audio), begin + block_size + FFT_SIZE - HOP)]
        if len(block) < FFT_SIZE:
            block = np.pad(block, (0, FFT_SIZE - len(block)))
        _, _, spectrum = signal.stft(block, fs=sr, window="hann", nperseg=FFT_SIZE, noverlap=FFT_SIZE-HOP, boundary=None, padded=False)
        count = min(256, int(np.ceil((len(audio) - begin) / HOP)))
        magnitude = np.abs(spectrum[:, :count]).astype(np.float32)
        if magnitude.shape[1] == 0:
            continue
        # Harmonic pitch decomposition suppresses upper partials that otherwise
        # masquerade as unrelated chord tones in a direct FFT chromagram.
        projection = basis.T @ magnitude
        activations = np.maximum(projection.copy(), 1e-7)
        for _ in range(30):
            activations *= np.maximum(projection - 0.00002, 0) / (gram @ activations + 1e-9)
        chroma = np.zeros((12, activations.shape[1]), dtype=np.float32)
        bass = np.zeros_like(chroma)
        for pitch, row in zip(midi, activations):
            chroma[pitch % 12] += row
            bass[pitch % 12] += row * 2 ** ((60-int(pitch))/12)
        reconstructed_norm = np.sum(activations * (gram @ activations), axis=0)
        residual = np.maximum(0, np.sum(magnitude ** 2, axis=0) - 2*np.sum(projection * activations, axis=0) + reconstructed_norm)
        tonal.append(np.clip(1 - residual / (np.sum(magnitude ** 2, axis=0) + 1e-10), 0, 1))
        normal = chroma / (chroma.max(axis=0, keepdims=True) + 1e-9)
        polyphony.append(np.sum(normal > 0.25, axis=0))
        flux = np.zeros(magnitude.shape[1])
        for i in range(magnitude.shape[1]):
            if previous is not None:
                flux[i] = np.maximum(0, magnitude[:, i] - previous).sum()
            previous = magnitude[:, i]
        novelty.extend(flux.tolist())
        energies.extend(np.sqrt(np.sum(magnitude ** 2, axis=0)).tolist())
        chromas.append(chroma)
        basses.append(bass)
    chroma = np.concatenate(chromas, axis=1)
    # Frame center timestamps compensate the STFT analysis window latency.
    times = (np.arange(chroma.shape[1]) * HOP + FFT_SIZE / 2) / sr
    times = np.minimum(times, len(audio) / sr)
    return {"chroma": chroma, "bass": np.concatenate(basses,axis=1), "energy": np.asarray(energies), "novelty": np.asarray(novelty), "tonal": np.concatenate(tonal), "polyphony": np.concatenate(polyphony), "times": times, "hop_seconds": HOP/sr}


def _chord_scores(chroma: np.ndarray, bass: np.ndarray | None = None) -> tuple[np.ndarray, list[str]]:
    labels, templates = [], []
    for root, note in enumerate(NOTES):
        for quality, intervals in QUALITIES.items():
            vector = np.zeros(12)
            vector[[(root + interval) % 12 for interval in intervals]] = 1
            labels.append(note + quality)
            templates.append(vector)
    templates = np.asarray(templates)
    normalized = chroma / (np.linalg.norm(chroma, axis=0, keepdims=True) + 1e-9)
    cosine = templates / np.linalg.norm(templates, axis=1, keepdims=True) @ normalized
    # A seventh must have acoustic support; complexity gets a small penalty.
    presence = chroma / (chroma.max(axis=0, keepdims=True) + 1e-9)
    for index, template in enumerate(templates):
        members = presence[template > 0]
        cosine[index] -= 0.10 * np.maximum(0, 0.20 - members.min(axis=0)) / 0.20
        if template.sum() == 4:
            cosine[index] -= 0.018
        if bass is not None:
            # Suspended chords can contain exactly the same pitch classes as a
            # different root's suspended chord. Lower-register support helps
            # resolve that real ambiguity without assuming an expected song.
            root = index // len(QUALITIES)
            cosine[index] += .065 * bass[root] / (bass.max(axis=0)+1e-9)
    return cosine, labels


def classify_music(features: dict, audio: np.ndarray, sr: int) -> dict:
    rms = float(np.sqrt(np.mean(audio ** 2)))
    energy = features["energy"]
    active = energy > max(float(np.max(energy)) * 0.025, 1e-5)
    silence = float(np.mean(~active))
    scores, _ = _chord_scores(features["chroma"],features.get("bass"))
    tonal = float(np.median(features["tonal"][active])) if active.any() else 0
    poly = float(np.median(features["polyphony"][active])) if active.any() else 0
    chord_support = float(np.median(scores.max(axis=0)[active])) if active.any() else 0
    details = {"rms": round(rms, 4), "tonal_support": round(tonal, 3), "chord_support": round(chord_support, 3), "active_pitch_classes": round(poly, 2), "silence_fraction": round(silence, 3)}
    base = {"method": "harmonic-spectral baseline (experimental)", "features": details}
    if rms < 0.0002 or silence > 0.97:
        return {**base, "label": "non_music", "confidence": 0.99, "message": "Silence or near-silence detected."}
    if tonal < 0.26 and chord_support < 0.73:
        return {**base, "label": "non_music", "confidence": 0.90, "message": "Broadband sound with little harmonic musical structure was detected."}
    # Polyphonic pitched recordings are accepted, including instrumental guitar.
    # Voice-only, solo melodic and heavily distorted material remains uncertain:
    # the baseline cannot reliably distinguish all speech from monophonic music.
    if tonal > 0.56 and chord_support > 0.76 and poly >= 2:
        return {**base, "label": "music", "confidence": round(min(0.95, 0.55 + 0.35*tonal), 3), "message": "Polyphonic tonal musical content detected. Vocal presence has not been established."}
    return {**base, "label": "uncertain", "confidence": 0.5, "message": "Music classification is uncertain. This could be speech, a solo melody, or a difficult musical mix; analysis is provisional."}


def detect_chords(features: dict, duration: float, trusted_music: bool = False) -> list[dict]:
    scores, labels = _chord_scores(features["chroma"],features.get("bass"))
    # A relative chroma match alone can spuriously label speech formants. Only
    # trust it when pitched-harmonic reconstruction also explains the spectrum.
    # Plucked instruments have attack/room energy outside an ideal harmonic
    # basis. Independent strong music evidence relaxes the speech-formant guard.
    threshold=.40 if trusted_music else .60
    scores *= np.clip(features["tonal"]/threshold, 0, 1)[None, :]
    energy = features["energy"]
    active = energy > max(float(energy.max()) * 0.025, 1e-5)
    support = scores.max(axis=0)
    # N is an explicit candidate for quiet or unsupported acoustic regions.
    no_chord = np.where(active, 0.64, 1.2)
    emissions = np.vstack([scores, no_chord]) * 7
    emissions[:-1, ~active] = -5
    labels.append("N")
    count, frames = emissions.shape
    values = emissions[:, 0].copy()
    back = np.zeros((frames, count), dtype=np.uint8)
    penalty = 3.8
    for frame in range(1, frames):
        best = int(values.argmax())
        jump = values[best] - penalty
        stay = values
        choose_stay = stay >= jump
        back[frame] = np.where(choose_stay, np.arange(count), best)
        values = emissions[:, frame] + np.maximum(stay, jump)
    path = np.zeros(frames, dtype=int)
    path[-1] = int(values.argmax())
    for frame in range(frames - 1, 0, -1):
        path[frame-1] = back[frame, path[frame]]
    times = features["times"]
    boundaries = np.r_[0, np.flatnonzero(np.diff(path)) + 1, frames]
    events = []
    for a, b in zip(boundaries[:-1], boundaries[1:]):
        start = 0.0 if a == 0 else float((times[a-1] + times[a]) / 2)
        end = duration if b == frames else float((times[b-1] + times[b]) / 2)
        if end <= start:
            continue
        label = labels[path[a]]
        confidence = float(np.mean(scores[path[a], a:b])) if label != "N" else float(np.mean(np.where(active[a:b], 1-support[a:b], 1.0)))
        event = {"start": round(start, 3), "end": round(end, 3), "chord": label, "confidence": round(float(np.clip(confidence, 0, 1)), 3)}
        # Tiny uncertain fragments become N, never an invented expected chord.
        if end-start < 0.12 and confidence < 0.72:
            event["chord"] = "N"
        if events and events[-1]["chord"] == event["chord"]:
            old = events[-1]
            combined = end-old["start"]
            old["confidence"] = round((old["confidence"]*(old["end"]-old["start"]) + event["confidence"]*(end-start))/combined, 3)
            old["end"] = event["end"]
        else:
            events.append(event)
    return events


def detect_key(chroma: np.ndarray) -> dict:
    profile = np.mean(chroma, axis=1)
    if np.linalg.norm(profile) < 1e-6:
        return {"label": None, "confidence": 0.0}
    major = np.asarray([6.35, 2.23, 3.48, 2.33, 4.38, 4.09, 2.52, 5.19, 2.39, 3.66, 2.29, 2.88])
    minor = np.asarray([6.33, 2.68, 3.52, 5.38, 2.60, 3.53, 2.54, 4.75, 3.98, 2.69, 3.34, 3.17])
    candidates = []
    for root, note in enumerate(NOTES):
        for suffix, template in [(" major", major), (" minor", minor)]:
            correlation = float(np.corrcoef(profile, np.roll(template, root))[0, 1])
            candidates.append((correlation if np.isfinite(correlation) else 0, note+suffix))
    candidates.sort(reverse=True)
    confidence = max(0.0, candidates[0][0]) * min(1.0, (candidates[0][0]-candidates[1][0])*5 + .2)
    return {"label": candidates[0][1] if candidates[0][0] > .35 else None, "confidence": round(confidence, 3)}


def detect_tempo(features: dict, duration: float) -> tuple[dict, list[float]]:
    flux = features["novelty"].astype(float)
    flux = np.maximum(0, flux - ndimage.median_filter(flux, size=17))
    if len(flux) < 50 or flux.max() < 1e-6:
        return {"bpm": None, "confidence": 0}, []
    hop = features["hop_seconds"]
    autocorr = signal.correlate(flux, flux, mode="full", method="fft")[len(flux)-1:]
    low, high = max(1, int(60/200/hop)), min(len(flux)-1, int(60/45/hop))
    candidates = np.arange(low, high+1)
    # A mild prior favors useful guitar-practice tempos without asserting meter.
    bpms = 60 / (candidates*hop)
    prior = np.exp(-0.5*(np.log2(bpms/100)/.9)**2)
    lag = int(candidates[np.argmax(autocorr[candidates]*prior)])
    confidence = float(np.clip(autocorr[lag]/(autocorr[0]+1e-9), 0, 1))
    if confidence < .12:
        return {"bpm": None, "confidence": round(confidence, 3)}, []
    peaks, _ = signal.find_peaks(flux, distance=max(1, int(lag*.65)), prominence=flux.max()*.12)
    times = features["times"]
    beats = [round(float(times[p]), 3) for p in peaks if times[p] < duration]
    refined_lag=float(lag)
    if 0 < lag < len(autocorr)-1:
        left, center, right = autocorr[lag-1], autocorr[lag], autocorr[lag+1]
        denominator=left-2*center+right
        if abs(denominator)>1e-12:
            refined_lag += float(np.clip(.5*(left-right)/denominator,-.5,.5))
    return {"bpm": round(60/(refined_lag*hop), 1), "confidence": round(confidence, 3)}, beats


def analyze_audio(path: str | Path, progress=None, transcribe: bool = False, language: str | None = None) -> dict:
    report = progress or (lambda stage, percent: None)
    report("Validating audio", 8)
    audio, sr = decode_audio(path)
    duration = len(audio) / sr
    report("Checking music content", 20)
    # Preserve silence for detection, normalize only healthy signal levels.
    peak = float(np.max(np.abs(audio)))
    original_rms = float(np.sqrt(np.mean(audio**2)))
    normalized = audio / peak * 0.9 if peak > .001 else audio
    features = extract_features(normalized, sr)
    classification = classify_music(features, audio, sr)
    model_classification, classifier_warning = classify_with_model(audio, sr)
    definite_silence = classification["label"] == "non_music" and classification["confidence"] >= .99
    if model_classification is not None and not definite_silence:
        classification = model_classification
    if classification["label"] in {"non_music", "speech"} and classification["confidence"] >= .82:
        raise NonMusicError(classification)
    report("Detecting beats and key", 43)
    tempo, beats = detect_tempo(features, duration)
    key = detect_key(features["chroma"])
    report("Detecting chords", 60)
    trusted_music=classification["label"] in {"music","music_with_vocals"} and classification["confidence"]>=.75
    chords = detect_chords(features, duration, trusted_music=trusted_music)
    report("Transcribing vocals", 76)
    lyrics = transcribe_audio(path, duration, transcribe, language, audio=audio, sample_rate=sr)
    report("Aligning lyrics", 90)
    warnings = ["Chord recognition uses an experimental harmonic-template baseline. Confidence is acoustic support, not a calibrated probability. Review chords, key and beat estimates."]
    if classification["label"] in {"uncertain", "mixed_or_uncertain"}:
        warnings.append(classification["message"])
    if classifier_warning:
        warnings.append(classifier_warning)
    if original_rms < .005:
        warnings.append("The recording level is low; background noise may reduce recognition accuracy.")
    if lyrics["status"] == "completed":
        classification["label"] = "music_with_vocals" if classification["label"] in {"music", "music_with_vocals"} else "mixed_or_uncertain"
    if lyrics["status"] in {"failed", "unavailable"}:
        warnings.append(lyrics["message"])
    bins = min(800, max(1, len(audio)//512))
    waveform = [round(float(np.sqrt(np.mean(chunk**2)))/(peak+1e-9), 4) for chunk in np.array_split(audio, bins)]
    report("Finalizing analysis", 96)
    return {"duration": round(duration, 3), "sample_rate": sr, "classification": classification, "chords": chords, "beats": beats, "tempo": tempo, "key": key, "lyrics": lyrics, "waveform": waveform, "warnings": warnings, "method": "harmonic-NNLS-chroma + music-conditioned chord-template Viterbi v1.1"}
