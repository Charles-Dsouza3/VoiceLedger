"""Speech to text with faster-whisper.

Flow: any audio file -> FFmpeg converts to 16 kHz mono WAV -> Whisper -> text.
The model is loaded the first time it is needed (not at import), so the API
starts fast and tests do not need the model.
"""
from __future__ import annotations

import os
import subprocess
import tempfile
import threading
import time
import wave
from dataclasses import asdict, dataclass

from .config import settings

# WhatsApp voice notes are .ogg / .opus. Phone recorders use .m4a / .amr / .3gp.
ALLOWED_EXTENSIONS = {
    ".wav", ".mp3", ".m4a", ".ogg", ".opus", ".aac",
    ".flac", ".webm", ".mp4", ".amr", ".3gp",
}
SUPPORTED_LANGUAGES = {"en", "hi"}  # None = let Whisper detect


class ASRError(Exception):
    """Raised for problems the user can understand (bad file, ffmpeg missing...)."""


@dataclass
class TranscriptResult:
    text: str
    language: str
    language_probability: float
    audio_seconds: float
    processing_seconds: float
    model: str
    segments: list[dict]

    def to_dict(self) -> dict:
        return asdict(self)


_models: dict[str, object] = {}
_lock = threading.Lock()


def get_model(size: str | None = None):
    """Load a Whisper model once and reuse it."""
    size = size or settings.whisper_model_size
    if size not in _models:
        with _lock:
            if size not in _models:
                from faster_whisper import WhisperModel  # imported late on purpose

                _models[size] = WhisperModel(
                    size,
                    device=settings.whisper_device,
                    compute_type=settings.whisper_compute_type,
                )
    return _models[size]


def to_wav(path: str) -> str:
    """Convert any audio/video file to 16 kHz mono WAV. Returns the new file path."""
    fd, out = tempfile.mkstemp(suffix=".wav")
    os.close(fd)
    try:
        subprocess.run(
            ["ffmpeg", "-nostdin", "-y", "-i", path, "-vn", "-ar", "16000", "-ac", "1", out],
            check=True,
            capture_output=True,
        )
    except FileNotFoundError:
        os.remove(out)
        raise ASRError("FFmpeg is not installed. Run: sudo apt install -y ffmpeg")
    except subprocess.CalledProcessError as e:
        os.remove(out)
        tail = e.stderr.decode(errors="ignore").strip().splitlines()[-1:]
        raise ASRError(f"Could not read this audio file ({' '.join(tail)})")
    return out


def load_wav(path: str):
    """Read the 16 kHz mono WAV made by to_wav() into the float array Whisper expects.

    We pass the array directly so faster-whisper never has to open the file itself
    (its built-in decoder depends on the PyAV package, which breaks on some versions).
    """
    import numpy as np

    with wave.open(path, "rb") as w:
        if w.getframerate() != 16000 or w.getnchannels() != 1 or w.getsampwidth() != 2:
            raise ASRError("Internal error: audio was not converted to 16 kHz mono 16-bit WAV")
        frames = w.readframes(w.getnframes())
    return np.frombuffer(frames, dtype=np.int16).astype(np.float32) / 32768.0


def build_hint(terms: list[str] | None, max_chars: int = 600) -> str | None:
    """Short text that nudges Whisper towards your product names and spelling style."""
    if not terms:
        return None
    hint = "Customer order call in Hindi and English. Products: "
    for term in terms:
        piece = term.strip() + ", "
        if len(hint) + len(piece) > max_chars:
            break
        hint += piece
    return hint.rstrip(", ")


def transcribe(
    path: str,
    hint_terms: list[str] | None = None,
    language: str | None = None,
    model_size: str | None = None,
) -> TranscriptResult:
    if language in ("", "auto"):
        language = None
    if language is not None and language not in SUPPORTED_LANGUAGES:
        raise ASRError(f"language must be one of: auto, {', '.join(sorted(SUPPORTED_LANGUAGES))}")

    started = time.perf_counter()
    wav = to_wav(path)
    try:
        audio = load_wav(wav)
        model = get_model(model_size)
        segments, info = model.transcribe(
            audio,
            language=language,
            initial_prompt=build_hint(hint_terms),
            vad_filter=True,                  # skips silence, avoids made-up text
            beam_size=5,
            condition_on_previous_text=False,  # stops repeated-loop errors on long clips
        )
        # Hindi speech sometimes triggers Urdu script. This workspace targets Hindi and English.
        if language is None and info.language == "ur":
            segments, info = model.transcribe(
                audio, language="hi", initial_prompt=build_hint(hint_terms), vad_filter=True,
                beam_size=5, condition_on_previous_text=False)
        # `segments` is a generator: the real work happens while we loop over it.
        seg_list = [
            {"start": round(s.start, 2), "end": round(s.end, 2), "text": s.text.strip()}
            for s in segments
        ]
    finally:
        os.remove(wav)

    text = " ".join(s["text"] for s in seg_list if s["text"]).strip()
    return TranscriptResult(
        text=text,
        language=info.language,
        language_probability=round(float(info.language_probability), 3),
        audio_seconds=round(float(info.duration), 2),
        processing_seconds=round(time.perf_counter() - started, 2),
        model=model_size or settings.whisper_model_size,
        segments=seg_list,
    )
