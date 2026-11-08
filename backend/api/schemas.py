import math
import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

CHORD_PATTERN = re.compile(r"^(N|[A-G](?:#|b)?(?:m|7|maj7|m7|sus2|sus4)?)$")


class ResolveRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    url: str = Field(min_length=1, max_length=2048)


class UploadPrepare(BaseModel):
    model_config = ConfigDict(extra="forbid")
    filename: str = Field(min_length=1,max_length=255)
    size: int = Field(gt=0)
    title: str = Field(default="",max_length=200)
    rights_confirmed: bool = False
    youtube_video_id: str | None = None
    transcribe: bool = False
    language: str | None = None

class TransferCancel(BaseModel):
    model_config=ConfigDict(extra="forbid")
    token:str=Field(pattern=r"^[a-f0-9]{64}$")


class TimingPatch(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    offset_ms: int | None = Field(default=None, ge=-600000, le=600000)
    transpose: int | None = Field(default=None, ge=-12, le=12)
    capo: int | None = Field(default=None, ge=0, le=12)


class ChordEvent(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    start: float = Field(ge=0)
    end: float = Field(gt=0)
    chord: str
    confidence: float = Field(default=1, ge=0, le=1)

    @field_validator("chord")
    @classmethod
    def valid_chord(cls, value):
        if not CHORD_PATTERN.fullmatch(value):
            raise ValueError("Unsupported chord label. Use N or a supported root and quality.")
        return value

    @model_validator(mode="after")
    def valid_times(self):
        if self.end <= self.start:
            raise ValueError("Chord end must be after start.")
        return self


class Word(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    start: float = Field(ge=0)
    end: float = Field(gt=0)
    word: str = Field(min_length=1, max_length=500)
    confidence: float = Field(default=1, ge=0, le=1)

    @model_validator(mode="after")
    def times(self):
        if self.end <= self.start:
            raise ValueError("Word end must be after start.")
        return self


class LyricSegment(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    start: float = Field(ge=0)
    end: float = Field(gt=0)
    text: str = Field(min_length=1, max_length=5000)
    confidence: float = Field(default=1, ge=0, le=1)
    alignment: Literal["estimated", "provided", "model", "user"] | None = None
    words: list[Word] = Field(default_factory=list, max_length=1000)

    @field_validator("text")
    @classmethod
    def nonempty_text(cls, value):
        if not value.strip():
            raise ValueError("A lyric phrase must contain text.")
        return value.strip()

    @model_validator(mode="after")
    def valid_times(self):
        if self.end <= self.start:
            raise ValueError("Lyric end must be after start.")
        previous = self.start
        for word in self.words:
            if word.start < previous or word.end > self.end + 0.001:
                raise ValueError("Word timestamps must be ordered and inside their lyric segment.")
            previous = word.end
        return self


class CorrectionPatch(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    chords: list[ChordEvent] | None = Field(default=None, max_length=30000)
    lyrics: list[LyricSegment] | None = Field(default=None, max_length=10000)


def validate_segments(events: list, duration: float) -> None:
    previous_end = 0.0
    for event in events:
        start = event.start if hasattr(event, "start") else event["start"]
        end = event.end if hasattr(event, "end") else event["end"]
        if not math.isfinite(start) or not math.isfinite(end) or start < previous_end - 0.001 or end > duration + 0.001:
            raise ValueError("Timestamps must be finite, ordered, non-overlapping, and within the recording.")
        previous_end = end
