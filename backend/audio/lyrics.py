"""Import authorized lyrics without inventing words or trusted timestamps."""
from __future__ import annotations

import math
import re


def validate_segments(segments: list[dict], duration: float) -> list[dict]:
    """Validate phrase timing; clamp word timings only inside their parent phrase."""
    if not math.isfinite(duration) or duration <= 0:
        raise ValueError("A positive recording duration is required.")
    previous = 0.0
    result = []
    for item in sorted(segments, key=lambda x: float(x["start"])):
        start, end = float(item["start"]), float(item["end"])
        if not math.isfinite(start + end) or start < previous - 0.001 or start < 0 or end <= start or end > duration + 0.001:
            raise ValueError("Lyric timestamps must be finite, non-overlapping and inside the recording.")
        text = str(item.get("text", "")).strip()
        if not text or len(text) > 5000:
            raise ValueError("Each lyric phrase requires text of at most 5000 characters.")
        confidence = float(item.get("confidence", 1))
        if not math.isfinite(confidence) or not 0 <= confidence <= 1:
            raise ValueError("Lyric confidence must be between zero and one.")
        segment = {**item, "start": round(start, 3), "end": round(min(end, duration), 3), "text": text, "confidence": confidence}
        if "words" in item:
            words, last = [], start
            for word in item.get("words") or []:
                raw_start, raw_end = float(word["start"]), float(word["end"])
                if not math.isfinite(raw_start + raw_end):
                    continue
                ws = round(max(last, start, min(end, raw_start)), 3)
                we = round(max(ws, min(end, raw_end)), 3)
                if we <= ws:
                    continue
                words.append({**word, "start": ws, "end": we})
                last = we
            segment["words"] = words
        result.append(segment)
        previous = end
    return result


def _seconds(value: str) -> float:
    parts = value.replace(",", ".").split(":")
    if len(parts) == 2:
        minute, second = parts
        if not 0 <= float(second) < 60:
            raise ValueError("Lyric timestamp seconds must be below 60.")
        return int(minute) * 60 + float(second)
    if len(parts) == 3:
        hour, minute, second = parts
        if not 0 <= int(minute) < 60 or not 0 <= float(second) < 60:
            raise ValueError("Lyric timestamp minutes and seconds must be below 60.")
        return int(hour) * 3600 + int(minute) * 60 + float(second)
    raise ValueError("Invalid lyric timestamp.")


def import_lyrics(text: str, format: str, duration: float) -> list[dict]:
    """LRC/SRT preserve supplied times. TXT timings are explicitly unaligned estimates."""
    if len(text.encode("utf-8")) > 1_000_000:
        raise ValueError("Lyrics must be smaller than 1 MB.")
    text = text.lstrip("\ufeff").replace("\r\n", "\n").strip()
    format = format.lower().lstrip(".")
    segments: list[dict] = []
    if format == "txt":
        lines = [line.strip() for line in text.splitlines() if line.strip()]
        if not lines:
            raise ValueError("The lyrics file is empty.")
        step = duration / len(lines)
        segments = [{"start": i * step, "end": (i + 1) * step, "text": line, "confidence": 0.0, "alignment": "estimated"} for i, line in enumerate(lines)]
    elif format == "lrc":
        # Metadata and optional offset are handled separately from lyric lines.
        offset_match = re.search(r"\[offset:([+-]?\d+)\]", text, re.I)
        offset = int(offset_match.group(1)) / 1000 if offset_match else 0
        points: list[tuple[float, str]] = []
        for line in text.splitlines():
            tags = list(re.finditer(r"\[(\d{1,3}:\d{2}(?:\.\d{1,3})?)\]", line))
            content = re.sub(r"\[[^\]]*\]", "", line).strip()
            if content:
                points.extend((max(0.0, _seconds(tag.group(1)) + offset), content) for tag in tags)
        points.sort(key=lambda x: x[0])
        for i, (start, content) in enumerate(points):
            end = points[i + 1][0] if i + 1 < len(points) else duration
            segments.append({"start": start, "end": end, "text": content, "confidence": 1.0, "alignment": "provided"})
    elif format == "srt":
        for block in re.split(r"\n\s*\n", text):
            match = re.search(r"(\d{1,3}:\d{2}:\d{2}[,.]\d{1,3})\s*-->\s*(\d{1,3}:\d{2}:\d{2}[,.]\d{1,3})[^\n]*\n(.+)", block, re.S)
            if match:
                segments.append({"start": _seconds(match.group(1)), "end": _seconds(match.group(2)), "text": re.sub(r"<[^>]+>", "", match.group(3)).strip(), "confidence": 1.0, "alignment": "provided"})
    else:
        raise ValueError("Supported lyric formats are TXT, LRC and SRT.")
    if not segments:
        raise ValueError("No valid lyric phrases were found.")
    return validate_segments(segments, duration)
