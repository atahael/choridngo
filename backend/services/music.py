"""Pitch-label arithmetic shared by server-side exports.

Capo positions express frets above standard tuning: a shape sounds that many
semitones higher. Transposition changes the sounding chord; a capo changes shape.
"""
import re

NOTES = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]
PITCHES = {"C": 0, "B#": 0, "C#": 1, "Db": 1, "D": 2, "D#": 3, "Eb": 3,
           "E": 4, "Fb": 4, "E#": 5, "F": 5, "F#": 6, "Gb": 6, "G": 7,
           "G#": 8, "Ab": 8, "A": 9, "A#": 10, "Bb": 10, "B": 11, "Cb": 11}


def transpose_chord(chord: str, semitones: int) -> str:
    if chord == "N":
        return chord
    match = re.fullmatch(r"([A-G](?:#|b)?)(m|7|maj7|m7|sus2|sus4)?", chord)
    if not match:
        raise ValueError("Unsupported chord label.")
    return NOTES[(PITCHES[match[1]] + semitones) % 12] + (match[2] or "")


def display_chords(events: list[dict], settings: dict) -> list[dict]:
    transpose, capo = settings.get("transpose", 0), settings.get("capo", 0)
    offset = settings.get("offset_ms", 0) / 1000
    return [{**event,
             "sounding_chord": transpose_chord(event["chord"], transpose),
             "shape_chord": transpose_chord(event["chord"], transpose - capo),
             # Studio uses analysisTime = playerTime - offset.
             "playback_start": round(event["start"] + offset, 3),
             "playback_end": round(event["end"] + offset, 3)} for event in events]
