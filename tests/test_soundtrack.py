"""Which music is on offer (docs/sound-and-music.md)."""
import json
import re
from pathlib import Path

from worldd import soundtrack

ROOT = Path(__file__).resolve().parents[1]


def names(result):
    return [t["name"] for t in result["tracks"]]


def test_three_tracks_ship_and_the_folder_is_made(tmp_path):
    result = soundtrack.listing(tmp_path / "music")
    assert len(result["tracks"]) == 3 and not result["problems"]
    assert (tmp_path / "music").is_dir()


def test_songs_and_own_scores_are_added_and_bad_ones_reported(tmp_path):
    (tmp_path / "My_Song.mp3").write_bytes(b"x")
    (tmp_path / "notes.txt").write_text("no")
    good = {"id": "mine", "name": "Mine", "chords": [["C3"]], "scale": ["C5"]}
    (tmp_path / "tracks.json").write_text(json.dumps({"tracks": [good, {**good, "id": "bad", "chords": [["H9"]]}]}))
    result = soundtrack.listing(tmp_path)
    assert names(result)[3:] == ["Mine", "My Song"]
    assert len(result["problems"]) == 1 and "track 2" in result["problems"][0]


def test_built_in_tracks_can_be_hidden_but_never_leave_silence(tmp_path):
    (tmp_path / "tracks.json").write_text('{"builtIn": false}')
    assert len(soundtrack.listing(tmp_path)["tracks"]) == 3
    (tmp_path / "song.ogg").write_bytes(b"x")
    assert names(soundtrack.listing(tmp_path)) == ["song"]


def test_broken_json_keeps_the_built_in_tracks(tmp_path):
    (tmp_path / "tracks.json").write_text("{nope")
    result = soundtrack.listing(tmp_path)
    assert len(result["tracks"]) == 3 and result["problems"]


def test_the_example_in_the_guide_is_valid():
    guide = (ROOT / "docs" / "sound-and-music.md").read_text()
    for block in re.findall(r"```json\n(.*?)```", guide, re.S):
        for track in json.loads(block).get("tracks", []):
            soundtrack.Score.model_validate(track)


def test_only_listed_music_files_are_served(world, owner):
    folder = world.home / "music"
    assert len(owner.get("/v1/music").json()["tracks"]) == 3
    (folder / "song.mp3").write_bytes(b"abc")
    (folder / "secret.txt").write_text("no")
    assert owner.get("/v1/music/files/song.mp3").content == b"abc"
    for name in ("secret.txt", "..%2Fworld.db", "tracks.json"):
        assert owner.get(f"/v1/music/files/{name}").status_code == 404
    owner.client.cookies.clear()
    assert owner.get("/v1/music/files/song.mp3").status_code == 401
