"""Turning what the owner says into text, on this computer.

Uses Voxtype (installed with Omarchy) and a Whisper model kept in Claudey's data folder. The audio is
written to a private temporary file, read once and deleted; neither it nor the text is stored here.
The text only becomes a message if the owner sends it.
"""
from __future__ import annotations

import asyncio
import hashlib
import io
import os
import re
import shutil
import tempfile
import urllib.request
import wave
from pathlib import Path

from .errors import WorldError

MODEL = "ggml-base.en.bin"
MODEL_URL = f"https://huggingface.co/ggerganov/whisper.cpp/resolve/main/{MODEL}"
MODEL_SHA256 = "a03779c86df3323075f5e796cb2ce5029f00ec8869eee3fdfb897afe36c6d002"
RATE = 16000
MAX_SECONDS = 60
MAX_UPLOAD = RATE * 2 * MAX_SECONDS + 1024
TIMEOUT = 45


def model_path(home: Path) -> Path:
    return Path(home) / "models" / MODEL


def program() -> str | None:
    return shutil.which("voxtype", path="/usr/bin:/usr/local/bin")


def state(home: Path) -> dict:
    reason = "no_voxtype" if not program() else "no_model" if not model_path(home).is_file() else None
    return {"available": reason is None, "reason": reason}


def check(data: bytes) -> float:
    """Only the one plain format the viewer sends is accepted. Returns the length in seconds."""
    try:
        with wave.open(io.BytesIO(data)) as audio:
            if (audio.getnchannels(), audio.getsampwidth(), audio.getframerate(), audio.getcomptype()) != (1, 2, RATE, "NONE"):
                raise WorldError("bad_audio", "Expected 16 kHz mono 16-bit WAV")
            seconds = audio.getnframes() / RATE
    except (wave.Error, EOFError):
        raise WorldError("bad_audio", "That is not a WAV recording") from None
    if not 0.2 <= seconds <= MAX_SECONDS + 1:
        raise WorldError("bad_audio", f"Recordings must be under {MAX_SECONDS} seconds")
    return seconds


def clean(output: str) -> str:
    """Voxtype prints its progress and then the words. Noise markers such as [BLANK_AUDIO] are not words."""
    lines = output.splitlines()
    start = next((i + 1 for i, line in enumerate(lines) if line.startswith("Processing ")), len(lines))
    text = " ".join(line.strip() for line in lines[start:])
    return " ".join(re.sub(r"\[[^\]]*\]|\([^)]*\)|\*[^*]*\*", " ", text).split())[:2000]


_busy = asyncio.Lock()


async def transcribe(home: Path, data: bytes) -> str:
    check(data)
    if not state(home)["available"]:
        raise WorldError("voice_unavailable", "Voice is not set up. Run: claudey voice setup", 409)
    if _busy.locked():
        raise WorldError("voice_busy", "Still listening to the last one", 429)
    async with _busy:
        with tempfile.TemporaryDirectory(prefix="claudey-voice-") as folder:
            root = Path(folder)  # private (0700); Voxtype's own settings and history stay untouched
            (root / "say.wav").write_bytes(data)
            (root / "voxtype.toml").write_text(f'[whisper]\nmodel = "{model_path(home)}"\nlanguage = "en"\n')
            env = {"PATH": "/usr/bin:/bin", "LANG": "C.UTF-8", "HOME": folder, "XDG_CONFIG_HOME": folder,
                   "XDG_DATA_HOME": folder, "XDG_STATE_HOME": folder, "XDG_CACHE_HOME": folder}
            process = await asyncio.create_subprocess_exec(
                program(), "-q", "-c", str(root / "voxtype.toml"), "transcribe", str(root / "say.wav"),
                env=env, cwd=folder, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL)
            try:
                output, _ = await asyncio.wait_for(process.communicate(), TIMEOUT)
            except TimeoutError:
                raise WorldError("voice_slow", "That took too long to work out", 504) from None
            finally:
                if process.returncode is None:
                    process.kill()
                    await process.wait()
    if process.returncode != 0:
        raise WorldError("voice_failed", "Voxtype could not read that recording", 502)
    return clean(output.decode(errors="replace"))


def setup(home: Path) -> str:
    """Download the speech model (about 148 MB) and check it is the file expected."""
    target = model_path(home)
    if target.is_file() and _sha(target) == MODEL_SHA256:
        return f"Already set up: {target}"
    target.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    partial = target.with_suffix(".part")
    with urllib.request.urlopen(MODEL_URL, timeout=60) as response, open(partial, "wb") as out:
        shutil.copyfileobj(response, out)
    if _sha(partial) != MODEL_SHA256:
        partial.unlink()
        raise WorldError("bad_download", "The downloaded model did not match its checksum")
    os.replace(partial, target)
    return f"Speech model ready: {target}" + ("" if program() else "\nInstall Voxtype to use it (voxtype-bin).")


def _sha(path: Path) -> str:
    with open(path, "rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()
