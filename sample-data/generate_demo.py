"""Generate 'Afterglow', an original synthesized guitar study (CC0).

No sampled recordings or third-party compositions are used.
Run from the repository root: python sample-data/generate_demo.py
"""
from __future__ import annotations

import json
from pathlib import Path
import sys

import numpy as np
import soundfile as sf

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from backend.audio.pipeline import NOTES, QUALITIES

SR = 22050


def guitar_note(midi: int, duration: float, sr: int = SR, seed: int = 0, brightness: float = 1.0) -> np.ndarray:
    """Deterministic additive pluck, with string stiffness and pick transient."""
    rng = np.random.default_rng(seed)
    t = np.arange(int(duration * sr)) / sr
    fundamental = 440 * 2 ** ((midi - 69) / 12)
    note = np.zeros(len(t), dtype=np.float64)
    for harmonic in range(1, 10):
        frequency = fundamental * harmonic * (1 + 0.00001*harmonic**2)
        if frequency >= sr*.46:
            break
        phase = rng.uniform(-.15, .15)
        note += np.sin(2*np.pi*frequency*t + phase) * np.exp(-(1.4+harmonic*.38)*t) / harmonic**(1.1/brightness)
    attack = np.minimum(1, t/.004)
    release = np.minimum(1, (duration-t)/.07)
    note = note * attack * release
    note += rng.normal(0, .006, len(t)) * np.exp(-t*65)
    return note.astype(np.float32) * .15


def chord_notes(label: str, octave: int = 3) -> list[int]:
    import re
    match = re.fullmatch(r"([A-G]#?)(maj7|m7|sus2|sus4|m|7)?", label)
    if not match:
        raise ValueError(label)
    root = NOTES.index(match.group(1)) + 12*(octave+1)
    intervals = QUALITIES[match.group(2) or ""]
    return [root + interval for interval in intervals] + [root+12, root+19]


def render_progression(labels: list[str], seconds_per_chord: float = 8/3, sr: int = SR, seed: int = 0, noise: float = 0.0, brightness: float = 1.0) -> tuple[np.ndarray, list[dict]]:
    duration = len(labels)*seconds_per_chord
    audio = np.zeros(int(duration*sr), dtype=np.float32)
    events = []
    for i, label in enumerate(labels):
        start, end = i*seconds_per_chord, (i+1)*seconds_per_chord
        events.append({"start": round(start, 3), "end": round(end, 3), "chord": label, "confidence": 1.0})
        notes = chord_notes(label, octave=2 if i % 3 == 0 else 3)
        for stroke in range(4):
            # Full strums on beats 1 and 3, quieter partial strums in between.
            selected = notes if stroke % 2 == 0 else notes[1:]
            if stroke % 2:
                selected = list(reversed(selected))
            for string, midi in enumerate(selected):
                onset = start + stroke*seconds_per_chord/4 + string*.011
                available = min(2.1, end-onset)
                if available < .08:
                    continue
                sound = guitar_note(midi, available, sr, seed+i*100+stroke*10+string, brightness)
                index = int(onset*sr)
                stop = min(len(audio), index+len(sound))
                audio[index:stop] += sound[:stop-index] * (1 if stroke % 2 == 0 else .55)
    if noise:
        audio += np.random.default_rng(seed).normal(0, noise, len(audio)).astype(np.float32)
    audio /= max(1.0, float(np.abs(audio).max()) / .88)
    return audio, events


def generate():
    labels = ["C", "G", "Am", "F", "C", "G", "Am", "F", "Dm7", "G7", "Cmaj7", "C"]
    audio, events = render_progression(labels)
    location = Path(__file__).parent
    sf.write(location / "demo.wav", audio, SR, subtype="PCM_16")
    data = {"id": "demo", "title": "Afterglow", "artist": "The Choridngo Sessions", "source": "demo", "description": "An original guitar study · Known score, not an AI analysis", "duration": round(len(audio)/SR, 3), "sample_rate": SR, "created_at": "2026-11-08T00:00:00Z", "audio_url": "/api/demo/audio", "youtube_video_id": None, "settings": {"transpose": 0, "capo": 0, "offset_ms": 0}, "classification": {"label": "instrumental_music", "confidence": 1.0, "method": "known original composition", "message": "This demo was synthesized without vocals."}, "chords": events, "beats": [round(i*2/3, 3) for i in range(48)], "tempo": {"bpm": 90, "confidence": 1.0}, "key": {"label": "C major", "confidence": 1.0}, "lyrics": {"status": "instrumental", "language": None, "segments": [], "message": "Instrumental track — no vocals detected."}, "waveform": [round(float(np.sqrt(np.mean(chunk**2))), 4) for chunk in np.array_split(audio, 640)], "warnings": [], "method": "Original score annotation (demo). Upload this recording to run actual chord detection.", "license": "CC0-1.0"}
    (location / "demo.json").write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    (location / "demo.chords.json").write_text(json.dumps({"duration": data["duration"], "chords": events}, indent=2), encoding="utf-8")
    print(f"Generated {location / 'demo.wav'} ({data['duration']} seconds)")


if __name__ == "__main__":
    generate()
