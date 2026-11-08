"""Decode only uploaded local files with duration and process limits."""
from __future__ import annotations

import os
from pathlib import Path
import shutil
import subprocess
import tempfile
from uuid import uuid4

import numpy as np
import soundfile as sf

SAMPLE_RATE = 22050
SUPPORTED_FORMATS = {".wav", ".mp3", ".flac", ".m4a", ".ogg", ".aac"}


class AudioValidationError(ValueError):
    pass


def _ffmpeg_executable() -> str:
    ffmpeg = os.getenv("FFMPEG_PATH") or shutil.which("ffmpeg")
    if not ffmpeg:
        try:
            import imageio_ffmpeg
            ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
        except (ImportError, RuntimeError) as exc:
            raise AudioValidationError("FFmpeg is unavailable. Install imageio-ffmpeg or set FFMPEG_PATH.") from exc
    return ffmpeg


def decode_audio(path: str | Path, max_duration: float | None = None) -> tuple[np.ndarray, int]:
    path = Path(path).resolve()
    from backend.config import Settings
    config = Settings()
    max_duration = max_duration or config.max_duration_seconds
    if path.suffix.lower() not in SUPPORTED_FORMATS or not path.is_file():
        raise AudioValidationError("Upload an MP3, WAV, FLAC, M4A, OGG or AAC audio file.")
    if not 0 < path.stat().st_size <= config.max_upload_mb * 1024 * 1024:
        raise AudioValidationError("The audio file is empty or exceeds the upload limit.")
    ffmpeg = _ffmpeg_executable()
    with tempfile.TemporaryDirectory(prefix="choridngo-decode-") as directory:
        decoded = Path(directory) / "decoded.wav"
        # A bounded PCM output prevents decompression bombs; never process network protocols.
        args = [ffmpeg, "-nostdin", "-hide_banner", "-loglevel", "error", "-protocol_whitelist", "file,pipe", "-i", str(path), "-map", "0:a:0", "-vn", "-t", str(max_duration + 1), "-ac", "1", "-ar", str(SAMPLE_RATE), "-c:a", "pcm_s16le", "-y", str(decoded)]
        try:
            completed = subprocess.run(args, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, timeout=min(180, max_duration + 30), check=False, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except (subprocess.TimeoutExpired, OSError) as exc:
            raise AudioValidationError("Audio decoding failed or exceeded the time limit.") from exc
        if completed.returncode or not decoded.exists():
            raise AudioValidationError("The file could not be decoded as audio. Check its format and contents.")
        audio, sr = sf.read(decoded, dtype="float32", always_2d=False, frames=int((max_duration + 1) * SAMPLE_RATE))
    if audio.size / sr > max_duration:
        raise AudioValidationError(f"Audio exceeds the {int(max_duration)} second duration limit.")
    if audio.size / sr < 1:
        raise AudioValidationError("Upload at least one second of audio.")
    if not np.isfinite(audio).all():
        raise AudioValidationError("Audio contains invalid samples.")
    return audio, sr


def prepare_playback(path: str | Path, destination: str | Path) -> Path:
    """Create a private, browser-compatible WAV, preserving the uploaded source.

    Decode/transcode through a bounded local FFmpeg process and atomically
    replace the output only after validating its PCM duration. Stereo 44.1 kHz
    playback is independent of the mono 22.05 kHz analysis representation.
    """
    from backend.config import Settings
    config = Settings()
    source, target = Path(path).resolve(), Path(destination).resolve()
    if not source.is_file() or source.suffix.lower() not in SUPPORTED_FORMATS:
        raise AudioValidationError("A supported local audio upload is required for playback.")
    if source == target or target.suffix.lower() != ".wav":
        raise AudioValidationError("Playback output must be a separate WAV file.")
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.parent / f".{target.stem}.{uuid4().hex}.tmp.wav"
    descriptor = os.open(temporary, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    os.close(descriptor)
    try:
        args = [_ffmpeg_executable(), "-nostdin", "-hide_banner", "-loglevel", "error", "-protocol_whitelist", "file,pipe", "-i", str(source), "-map", "0:a:0", "-vn", "-t", str(config.max_duration_seconds+1), "-ac", "2", "-ar", "44100", "-c:a", "pcm_s16le", "-y", str(temporary)]
        try:
            completed = subprocess.run(args, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, timeout=180, check=False, creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
        except (subprocess.TimeoutExpired,OSError) as exc:
            raise AudioValidationError("Playback conversion failed or exceeded the time limit.") from exc
        if completed.returncode:
            raise AudioValidationError("The recording could not be converted for browser playback.")
        info = sf.info(temporary)
        if info.duration > config.max_duration_seconds or info.duration < 1:
            raise AudioValidationError("The playback recording is outside the allowed duration limits.")
        temporary.chmod(0o600)
        temporary.replace(target)
        return target
    finally:
        temporary.unlink(missing_ok=True)
