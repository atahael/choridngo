"""Reproducible CC0 synthetic evaluation; never claims real-song accuracy."""
from __future__ import annotations

import argparse
import importlib.util
import json
from pathlib import Path
import sys
import time

import numpy as np
import soundfile as sf

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from backend.audio.pipeline import analyze_audio

spec = importlib.util.spec_from_file_location("synth", ROOT/"sample-data"/"generate_demo.py")
synth = importlib.util.module_from_spec(spec)
spec.loader.exec_module(synth)


def time_weighted_accuracy(reference, predicted, duration, tolerance=0.0):
    correct = total = 0.0
    for truth in reference:
        a, b = truth["start"]+tolerance, truth["end"]-tolerance
        if b <= a:
            continue
        total += b-a
        for event in predicted:
            if event["chord"] == truth["chord"]:
                correct += max(0, min(b,event["end"]) - max(a,event["start"]))
    return correct / total if total else 0.0


def run(output: Path):
    output.mkdir(parents=True, exist_ok=True)
    labels = ["D", "Bm", "G", "A7", "Emaj7", "C#m7", "Asus2", "Bsus4", "F#", "D#m", "B", "C#7", "Fmaj7", "Dm7", "Gsus4", "Csus2"]
    audio, reference = synth.render_progression(labels, seconds_per_chord=3.0, seed=407, noise=.0015, brightness=.87)
    source = output/"heldout.wav"
    sf.write(source,audio,synth.SR)
    begun = time.perf_counter()
    detected = analyze_audio(source)
    elapsed = time.perf_counter()-begun
    boundaries = [item["start"] for item in reference[1:]]
    predictions = [item["start"] for item in detected["chords"][1:]]
    errors = [min(abs(t-p) for p in predictions) for t in boundaries] if predictions else []
    results = {"dataset": "Choridngo generated guitar evaluation v1 (CC0-1.0)", "evaluation_scope": "A synthetic functional benchmark only. Its results were inspected during baseline development; this is not an untouched research test set. It does not establish accuracy on real commercial recordings, vocals, distorted guitars, or unseen instruments.", "duration_seconds": len(audio)/synth.SR, "reference_segments": len(reference), "chord_vocabulary": sorted(set(labels)), "weighted_chord_accuracy": round(time_weighted_accuracy(reference,detected["chords"],len(audio)/synth.SR),4), "weighted_chord_accuracy_excluding_250ms_boundaries": round(time_weighted_accuracy(reference,detected["chords"],len(audio)/synth.SR,.25),4), "boundary_tolerance_seconds": .25, "reference_boundary_recall_within_250ms": round(float(np.mean(np.asarray(errors)<=.25)),4) if errors else 0.0, "median_nearest_boundary_error_seconds": round(float(np.median(errors)),4) if errors else None, "processing_seconds": round(elapsed,3), "classification": detected["classification"], "method": detected["method"]}
    (output/"reference.json").write_text(json.dumps(reference,indent=2),encoding="utf-8")
    (output/"detected.json").write_text(json.dumps(detected,indent=2),encoding="utf-8")
    (output/"results.json").write_text(json.dumps(results,indent=2),encoding="utf-8")
    print(json.dumps(results,indent=2))


if __name__ == "__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--output",type=Path,default=ROOT/"sample-data"/"benchmark")
    run(parser.parse_args().output)
