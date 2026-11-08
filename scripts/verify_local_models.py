"""Optional real-model smoke evaluation using already installed local weights.

Configure AUDIO_CLASSIFIER_MODEL and WHISPER_MODEL first. This script never
installs dependencies. Set the *_LOCAL_FILES_ONLY flags to prevent downloads.
The original offline speech fixture is generated separately on Windows.
"""
from __future__ import annotations

import json
from pathlib import Path
import sys
import time

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from backend.audio.pipeline import NonMusicError,analyze_audio
from backend.api.schemas import ChordEvent,LyricSegment,validate_segments
from backend.config import Settings


def main():
    config=Settings()
    if not config.audio_classifier_model or not config.whisper_model:
        raise SystemExit("Configure local AUDIO_CLASSIFIER_MODEL and WHISPER_MODEL weights before this optional smoke evaluation.")
    speech=ROOT/"sample-data"/"evaluation"/"speech.wav"
    if not speech.is_file():
        raise SystemExit("Generate the original permitted speech fixture first.")
    started=time.perf_counter()
    try:
        analyze_audio(speech,transcribe=False)
        speech_result={"rejected":False}
    except NonMusicError as error:
        speech_result={"rejected":True,"message":str(error),"label":error.classification.get("label"),"confidence":error.classification.get("confidence")}
    speech_seconds=time.perf_counter()-started
    started=time.perf_counter()
    demo=analyze_audio(ROOT/"sample-data"/"demo.wav",transcribe=True)
    chords=[ChordEvent.model_validate(event) for event in demo["chords"]]
    phrases=[LyricSegment.model_validate(event) for event in demo["lyrics"]["segments"]]
    validate_segments(chords,demo["duration"])
    validate_segments(phrases,demo["duration"])
    demo_result={"duration":demo["duration"],"classification":{key:demo["classification"].get(key) for key in ["label","confidence","method","features"]},"chord_count":len(chords),"lyrics_status":demo["lyrics"]["status"],"lyric_phrase_count":len(phrases),"valid_chord_and_lyric_timestamps":True,"tempo":demo["tempo"],"key":demo["key"]}
    results={"scope":"Actual local AST and Whisper inference on one original synthesized speech fixture and one original instrumental recording. No singing accuracy evaluation.","speech":speech_result,"speech_pipeline_seconds":round(speech_seconds,3),"instrumental":demo_result,"instrumental_pipeline_seconds":round(time.perf_counter()-started,3)}
    output=ROOT/"sample-data"/"evaluation"/"full-pipeline-model-results.json"
    output.write_text(json.dumps(results,indent=2,allow_nan=False),encoding="utf-8")
    print(json.dumps(results,indent=2,allow_nan=False))


if __name__=="__main__":
    main()
