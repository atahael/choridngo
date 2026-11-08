"""Evaluate optional local models against permitted speech, never as singing.

Example (after installing/configuring model dependencies):
  python scripts/evaluate_speech.py

Generate the default original fixture with generate_speech_fixture.ps1 first.
Results stay in the ignored sample-data/evaluation directory by default.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import sys
import time

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))

from backend.audio.decode import decode_audio
from backend.ml.classification import classify_with_model
from backend.ml.transcription import transcribe_audio


def word_error_rate(reference: str, hypothesis: str) -> float | None:
    def tokenize(text):
        return re.findall(r"\w+(?:['’]\w+)?",text.casefold(),flags=re.UNICODE)
    truth,predicted=tokenize(reference),tokenize(hypothesis)
    if not truth:
        return None
    previous=list(range(len(predicted)+1))
    for index,word in enumerate(truth,1):
        current=[index]
        for column,other in enumerate(predicted,1):
            current.append(min(current[-1]+1,previous[column]+1,previous[column-1]+int(word!=other)))
        previous=current
    return previous[-1]/len(truth)


def evaluate(audio_path: Path, reference_path: Path, output: Path):
    if not audio_path.is_file() or not reference_path.is_file():
        raise SystemExit("Generate the offline original fixture first, or pass --audio and --reference for a recording you have permission to process.")
    audio,sr=decode_audio(audio_path)
    duration=len(audio)/sr
    started=time.perf_counter()
    classification,classifier_warning=classify_with_model(audio,sr)
    classifier_seconds=time.perf_counter()-started
    started=time.perf_counter()
    transcription=transcribe_audio(audio_path,duration,True,"en",audio=audio,sample_rate=sr)
    transcription_seconds=time.perf_counter()-started
    completed=transcription["status"]=="completed"
    reference=reference_path.read_text(encoding="utf-8-sig")
    text=" ".join(segment["text"] for segment in transcription["segments"])
    results={"evaluation_scope":"Spoken-word evaluation on an original permitted recording. This does not evaluate singing accuracy or alignment against hand-annotated vocal timings.","duration_seconds":round(duration,3),"classifier":classification,"classifier_warning":classifier_warning,"classifier_seconds":round(classifier_seconds,3),"transcription_status":transcription["status"],"transcription_message":transcription["message"],"transcription_seconds":round(transcription_seconds,3),"word_error_rate":round(word_error_rate(reference,text),4) if completed else None,"phrase_count":len(transcription["segments"]),"timestamped_word_count":sum(len(segment.get("words",[])) for segment in transcription["segments"]),"transcription":transcription}
    output.parent.mkdir(parents=True,exist_ok=True)
    output.write_text(json.dumps(results,indent=2,ensure_ascii=False),encoding="utf-8")
    print(json.dumps({key:value for key,value in results.items() if key!="transcription"},indent=2,ensure_ascii=False))


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--audio",type=Path,default=ROOT/"sample-data"/"evaluation"/"speech.wav")
    parser.add_argument("--reference",type=Path,default=ROOT/"sample-data"/"evaluation"/"speech.txt")
    parser.add_argument("--output",type=Path,default=ROOT/"sample-data"/"evaluation"/"speech-model-results.json")
    args=parser.parse_args()
    evaluate(args.audio,args.reference,args.output)
