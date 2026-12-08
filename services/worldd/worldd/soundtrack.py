"""The background music on offer. The daemon only lists it; the viewer plays it.
See docs/sound-and-music.md.

Two sources, both read afresh each time so edits need no restart:
the tracks shipped with the project, and whatever the owner puts in the world's `music` folder.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

AUDIO = {".mp3": "audio/mpeg", ".ogg": "audio/ogg", ".opus": "audio/ogg", ".wav": "audio/wav",
         ".m4a": "audio/mp4", ".flac": "audio/flac"}
Note = Annotated[str, Field(pattern=r"^[A-G][#b]?[1-7]$")]
Wave = Literal["sine", "triangle", "square", "sawtooth"]


class Score(BaseModel):
    """A tune the viewer plays itself: slow chords with a wandering melody over them."""
    model_config = ConfigDict(extra="forbid")

    id: str = Field(pattern=r"^[a-z0-9-]{1,40}$")
    name: str = Field(min_length=1, max_length=60)
    bpm: Annotated[float, Field(ge=30, le=180)] = 66
    beatsPerChord: Annotated[int, Field(ge=1, le=32)] = 8
    chords: Annotated[list[Annotated[list[Note], Field(min_length=1, max_length=6)]], Field(min_length=1, max_length=32)]
    scale: Annotated[list[Note], Field(min_length=1, max_length=24)]
    melodyChance: Annotated[float, Field(ge=0, le=1)] = 0.3
    pad: Wave = "sine"
    lead: Wave = "triangle"
    rain: Annotated[float, Field(ge=0, le=1)] = 0


def _shipped() -> Path:
    installed = Path(__file__).with_name("tracks.json")
    return installed if installed.is_file() else Path(__file__).resolve().parents[3] / "assets" / "music" / "tracks.json"


def _read(path: Path, problems: list[str]) -> tuple[dict[str, dict], bool]:
    """Scores by id, and whether the shipped ones are still wanted. A bad entry is reported and skipped."""
    try:
        doc = json.loads(path.read_text())
        entries, keep = list(doc.get("tracks", [])), doc.get("builtIn", True) is not False
    except FileNotFoundError:
        return {}, True
    except (OSError, ValueError, AttributeError, TypeError) as error:
        problems.append(f"{path.name}: {error}")
        return {}, True
    scores = {}
    for number, entry in enumerate(entries, 1):
        try:
            score = Score.model_validate(entry)
        except ValidationError as error:
            first = error.errors()[0]
            problems.append(f"{path.name}, track {number}: {'.'.join(map(str, first['loc']))}: {first['msg']}")
            continue
        scores[score.id] = score.model_dump()
    return scores, keep


def audio_files(folder: Path) -> dict[str, Path]:
    if not folder.is_dir():
        return {}
    return {path.name: path for path in sorted(folder.iterdir())
            if path.suffix.lower() in AUDIO and path.is_file() and not path.name.startswith(".")
            and len(path.name) <= 130}


def listing(folder: Path | None) -> dict:
    problems: list[str] = []
    tracks, _ = _read(_shipped(), problems)
    files: dict[str, Path] = {}
    if folder:
        folder.mkdir(parents=True, exist_ok=True, mode=0o700)  # so there is somewhere obvious to drop songs
        own, keep = _read(folder / "tracks.json", problems)
        files = audio_files(folder)
        if not keep and (own or files):  # never leave the house with nothing to play
            tracks = {}
        tracks.update(own)
    songs = [{"id": f"file:{name}", "name": path.stem.replace("_", " "), "file": name} for name, path in files.items()]
    return {"tracks": [*tracks.values(), *songs], "folder": str(folder) if folder else None, "problems": problems}
