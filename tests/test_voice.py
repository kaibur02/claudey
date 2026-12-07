"""Speech to text stays on this computer and accepts only the one plain recording format."""
import asyncio
import io
import shutil
import wave
from pathlib import Path

import pytest

from worldd import speech
from worldd.errors import WorldError

CLIP = Path(__file__).parent / "fixtures" / "jfk.wav"
MODEL = Path.home() / ".local/share/claudey/models" / speech.MODEL


def wav(seconds=1.0, rate=16000, channels=1):
    out = io.BytesIO()
    with wave.open(out, "wb") as audio:
        audio.setnchannels(channels)
        audio.setsampwidth(2)
        audio.setframerate(rate)
        audio.writeframes(bytes(int(seconds * rate) * 2 * channels))
    return out.getvalue()


def test_only_short_16khz_mono_wav_is_accepted():
    assert speech.check(wav(2)) == 2
    for bad in (b"not audio", wav(rate=44100), wav(channels=2), wav(90), wav(0.05)):
        with pytest.raises(WorldError):
            speech.check(bad)


def test_progress_lines_and_silence_markers_are_not_words():
    printed = 'Loading audio file: "a"\nAudio format: 16000 Hz\nProcessing 1 samples (1s)...\n\n'
    assert speech.clean(printed + "Paint me a sunset.\n") == "Paint me a sunset."
    assert speech.clean(printed + " [BLANK_AUDIO]\n") == "" and speech.clean(printed + "(wind blowing)") == ""
    assert speech.clean("something unexpected") == ""


def test_it_says_when_voice_is_not_set_up(tmp_path):
    assert speech.state(tmp_path)["available"] is False
    with pytest.raises(WorldError, match="not set up"):
        asyncio.run(speech.transcribe(tmp_path, wav()))


def test_only_the_voice_route_takes_a_large_upload(owner):
    def post(path, data):
        return owner.client.post(path, content=data, headers=owner.headers(**{"Content-Type": "audio/wav"})).status_code

    big = wav(5)  # 160 KB, over the ordinary 64 KB cap
    assert post("/v1/voice", big) != 413
    assert post("/v1/messages", big) == 413
    assert post("/v1/voice", bytes(speech.MAX_UPLOAD + 1)) == 413


@pytest.mark.skipif(not (shutil.which("voxtype") and MODEL.is_file()), reason="Voxtype or the speech model is missing")
def test_a_real_recording_becomes_words(tmp_path):
    (tmp_path / "models").mkdir()
    (tmp_path / "models" / speech.MODEL).symlink_to(MODEL)
    text = asyncio.run(speech.transcribe(tmp_path, CLIP.read_bytes()))
    assert "ask not what your country can do for you" in text.lower()
