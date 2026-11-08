import importlib.util
from pathlib import Path

import numpy as np
import pytest
import soundfile as sf

from backend.audio.decode import AudioValidationError, decode_audio, prepare_playback
from backend.audio.lyrics import import_lyrics, validate_segments
from backend.audio.pipeline import NonMusicError, analyze_audio

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("synth", ROOT / "sample-data" / "generate_demo.py")
synth = importlib.util.module_from_spec(spec)
spec.loader.exec_module(synth)


@pytest.fixture(scope="module")
def detected(tmp_path_factory):
    path = tmp_path_factory.mktemp("audio") / "original.wav"
    audio, reference = synth.render_progression(["C", "G", "Am", "F"], seconds_per_chord=2.5)
    sf.write(path, audio, synth.SR)
    progress=[]
    result=analyze_audio(path, progress=lambda stage, percent: progress.append((stage,percent)))
    return result, reference, progress


def test_instrumental_guitar_is_accepted_with_valid_timeline(detected):
    result, reference, progress = detected
    assert result["classification"]["label"] == "music"
    chords=result["chords"]
    assert chords[0]["start"] == 0
    assert chords[-1]["end"] == result["duration"]
    for index,event in enumerate(chords):
        assert event["end"] > event["start"] >= 0
        assert 0 <= event["confidence"] <= 1
        if index:
            assert event["start"] >= chords[index-1]["end"]
    # Actual waveform detections must agree at the interior of every chord.
    for truth in reference:
        midpoint=(truth["start"]+truth["end"])/2
        assert next(c["chord"] for c in chords if c["start"]<=midpoint<c["end"]) == truth["chord"]
    assert [p[1] for p in progress] == sorted(p[1] for p in progress)
    assert result["lyrics"]["status"] == "not_requested"


def test_silence_is_rejected(tmp_path):
    path=tmp_path/"silence.wav"
    sf.write(path,np.zeros(synth.SR*2),synth.SR)
    with pytest.raises(NonMusicError, match="This is not a song"):
        analyze_audio(path)


def test_broadband_noise_is_rejected(tmp_path):
    path=tmp_path/"noise.wav"
    sf.write(path,np.random.default_rng(8).normal(0,.1,synth.SR*3),synth.SR)
    with pytest.raises(NonMusicError):
        analyze_audio(path)


def test_invalid_audio_and_duration_are_bounded(tmp_path):
    fake=tmp_path/"fake.mp3"
    fake.write_text("not audio")
    with pytest.raises(AudioValidationError):
        decode_audio(fake)
    long=tmp_path/"long.wav"
    sf.write(long,np.zeros(synth.SR*3),synth.SR)
    with pytest.raises(AudioValidationError,match="duration limit"):
        decode_audio(long,max_duration=2)


def test_lrc_preserves_real_times_and_srt_is_parsed():
    lrc=import_lyrics("[00:01.50]First original line\n[00:03.25]Second line", "lrc", 6)
    assert lrc[0]["start"] == 1.5
    assert lrc[0]["end"] == 3.25
    assert lrc[1]["end"] == 6
    srt=import_lyrics("1\n00:00:01,000 --> 00:00:02,000\nOriginal words\n\n2\n00:00:03,000 --> 00:00:04,000\nA second phrase", "srt", 5)
    assert len(srt)==2
    assert srt[0]["text"] == "Original words"


def test_txt_alignment_is_explicitly_estimated():
    phrases=import_lyrics("My original lyric\nAnother line", "txt", 10)
    assert phrases[0]["confidence"] == 0
    assert phrases[0]["alignment"] == "estimated"
    assert phrases[-1]["end"] == 10


def test_invalid_lyrics_and_word_timestamp_correction():
    with pytest.raises(ValueError):
        validate_segments([{"start":0,"end":3,"text":"a"},{"start":2,"end":4,"text":"b"}],5)
    with pytest.raises(ValueError):
        import_lyrics("[00:20.00]Outside the recording", "lrc", 5)
    fixed=validate_segments([{"start":1,"end":3,"text":"Original lyric", "words":[{"start":.5,"end":2,"word":"Original"},{"start":1.8,"end":3.5,"word":"lyric"}]}],4)
    assert fixed[0]["words"][0]["start"]==1
    assert fixed[0]["words"][1]["start"]==2
    assert fixed[0]["words"][1]["end"]==3


def test_missing_transcription_model_never_fabricates_lyrics(tmp_path, monkeypatch):
    from backend.ml.transcription import transcribe_audio
    monkeypatch.delenv("WHISPER_MODEL",raising=False)
    result=transcribe_audio(tmp_path/"irrelevant.wav",10,True)
    assert result["status"]=="unavailable"
    assert result["segments"]==[]


def test_confident_speech_model_gate_rejects_lecture_without_rejecting_instrumental():
    # Tests decision logic only; this is not an accuracy claim on real speech.
    from backend.ml.classification import summarize_predictions
    speech=[[{"label":"Speech","score":.96},{"label":"Music","score":.03},{"label":"Singing","score":.01}]]*3
    assert summarize_predictions(speech)["label"]=="speech"
    music=[[{"label":"Music","score":.86},{"label":"Guitar","score":.94},{"label":"Speech","score":.02}]]*3
    assert summarize_predictions(music)["label"]=="music"
    mixed=[[{"label":"Music","score":.77},{"label":"Speech","score":.84},{"label":"Singing","score":.01}]]*3
    assert summarize_predictions(mixed)["label"]=="mixed_or_uncertain"


def test_browser_playback_conversion_preserves_source_and_audio_duration(tmp_path):
    source=tmp_path/"original.flac"
    target=tmp_path/"private.playback.wav"
    original=synth.guitar_note(60,2.0)
    sf.write(source,original,synth.SR)
    before=source.read_bytes()
    assert prepare_playback(source,target)==target
    assert source.read_bytes()==before
    info=sf.info(target)
    assert info.samplerate==44100
    assert info.channels==2
    assert info.subtype=="PCM_16"
    assert abs(info.duration-2.0)<.01


def test_no_chord_silence_regions_and_json_are_valid(tmp_path):
    import json
    audio=np.concatenate([np.zeros(synth.SR*2),synth.render_progression(["C"],3)[0],np.zeros(synth.SR*2)])
    path=tmp_path/"with-silence.wav"
    sf.write(path,audio,synth.SR)
    result=analyze_audio(path)
    assert result["chords"][0]["chord"]=="N"
    assert result["chords"][-1]["chord"]=="N"
    json.dumps(result,allow_nan=False)


def test_model_timestamps_are_corrected_and_unreliable_segments_are_omitted(monkeypatch):
    from types import SimpleNamespace as NS
    from backend.ml import transcription
    monkeypatch.setenv("WHISPER_MODEL","test-model")
    words=[NS(start=-1,end=1.1,word="Original",probability=.9), NS(start=.8,end=3.1,word="words",probability=.7), NS(start=float("nan"),end=3.2,word="invalid",probability=.8)]
    segments=[NS(start=-.3,end=3, text="Original words", no_speech_prob=.1,avg_logprob=-.2,compression_ratio=1,words=words),NS(start=3,end=4,text="Unreliable",no_speech_prob=.95,avg_logprob=-.2,compression_ratio=1,words=[]),NS(start=float("nan"),end=5,text="Invalid timestamp",no_speech_prob=.1,avg_logprob=-.2,compression_ratio=1,words=[])]
    class FakeModel:
        def transcribe(self,*args,**kwargs):
            return iter(segments),NS(language="en")
    monkeypatch.setattr(transcription,"_model",lambda *args:FakeModel())
    result=transcription.transcribe_audio("authorized-original.wav",5,True,audio=np.zeros(16000*5,dtype=np.float32),sample_rate=16000)
    assert result["status"]=="completed"
    assert len(result["segments"])==1
    phrase=result["segments"][0]
    assert phrase["start"]==0
    assert phrase["words"][1]["start"]==1.1
    assert phrase["words"][1]["end"]==3
    assert len(phrase["words"])==2


def test_pretrained_music_can_rescue_noisy_audio_but_not_definitive_silence(tmp_path,monkeypatch):
    from backend.audio import pipeline
    # Actual broadband waveform triggers the baseline's non-music rejection.
    # An optional trained model may recognize a difficult musical mix instead.
    monkeypatch.setattr(pipeline,"classify_with_model",lambda *args:({"label":"music","confidence":.94,"method":"test music model","message":"Musical content detected."},None))
    noisy=tmp_path/"difficult-mix.wav"
    sf.write(noisy,np.random.default_rng(31).normal(0,.1,synth.SR*3),synth.SR)
    rescued=pipeline.analyze_audio(noisy)
    assert rescued["classification"]["method"]=="test music model"
    silent=tmp_path/"definite-silence.wav"
    sf.write(silent,np.zeros(synth.SR*2),synth.SR)
    with pytest.raises(NonMusicError):
        pipeline.analyze_audio(silent)
