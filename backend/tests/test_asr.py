import os
import shutil
import wave
from types import SimpleNamespace

import pytest

from app import asr


class FakeModel:
    def transcribe(self, wav, **kwargs):
        self.kwargs = kwargs
        segs = [
            SimpleNamespace(start=0.0, end=1.5, text=" 20 peti basmati chawal "),
            SimpleNamespace(start=1.5, end=3.0, text=" Friday tak chahiye "),
        ]
        info = SimpleNamespace(language="hi", language_probability=0.91234, duration=3.0)
        return iter(segs), info


@pytest.fixture()
def fake(monkeypatch):
    model = FakeModel()
    made = []

    def fake_to_wav(path):
        fd, out = __import__("tempfile").mkstemp(suffix=".wav")
        os.close(fd)
        with wave.open(out, "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(16000)
            w.writeframes(b"\x00\x00" * 1600)
        made.append(out)
        return out

    monkeypatch.setattr(asr, "get_model", lambda size=None: model)
    monkeypatch.setattr(asr, "to_wav", fake_to_wav)
    return model, made


def test_transcribe_joins_segments_and_cleans_up(fake):
    model, made = fake
    r = asr.transcribe("whatever.ogg", hint_terms=["Basmati Rice 5kg"], language="auto")
    assert r.text == "20 peti basmati chawal Friday tak chahiye"
    assert r.language == "hi" and r.language_probability == 0.912
    assert model.kwargs["language"] is None          # "auto" becomes None
    assert "Basmati Rice 5kg" in model.kwargs["initial_prompt"]
    assert not os.path.exists(made[0])                # temp wav removed


def test_invalid_language_rejected(fake):
    with pytest.raises(asr.ASRError):
        asr.transcribe("x.ogg", language="fr")


def test_build_hint_respects_limit():
    assert asr.build_hint(None) is None
    hint = asr.build_hint([f"Product number {i}" for i in range(200)], max_chars=120)
    assert len(hint) <= 120


@pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg not installed")
def test_to_wav_makes_16k_mono(tmp_path):
    src = tmp_path / "stereo.wav"
    with wave.open(str(src), "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(44100)
        w.writeframes(b"\x00\x00\x00\x00" * 44100)  # 1 second of silence
    out = asr.to_wav(str(src))
    try:
        with wave.open(out, "rb") as w:
            assert w.getframerate() == 16000
            assert w.getnchannels() == 1
    finally:
        os.remove(out)


@pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg not installed")
def test_to_wav_rejects_garbage(tmp_path):
    bad = tmp_path / "bad.mp3"
    bad.write_bytes(b"this is not audio")
    with pytest.raises(asr.ASRError):
        asr.to_wav(str(bad))


def test_load_wav_returns_float_array(tmp_path):
    f = tmp_path / "a.wav"
    with wave.open(str(f), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(16000)
        w.writeframes((16384).to_bytes(2, "little", signed=True) * 100)
    audio = asr.load_wav(str(f))
    assert audio.dtype.name == "float32" and len(audio) == 100
    assert abs(float(audio[0]) - 0.5) < 1e-6


def test_load_wav_rejects_wrong_format(tmp_path):
    f = tmp_path / "bad.wav"
    with wave.open(str(f), "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(44100)
        w.writeframes(b"\x00\x00\x00\x00" * 10)
    with pytest.raises(asr.ASRError):
        asr.load_wav(str(f))
