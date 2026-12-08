# Sound and music

The 🔊 button at the top of the room opens the sound menu:

- **Music**: on or off, volume, and **Switch track** to move to the next one.
- **His sounds**: his chatter, footsteps, brush strokes and typing, on or off, with their own volume.

The choice is saved with the world, so your phone and computer share it. Browsers only allow sound
after you have clicked or tapped the page once. Sound stops while the page is out of sight and while
the microphone is open.

## Adding your own songs

Put audio files in the world's music folder:

    ~/.local/share/claudey/music/

`.mp3`, `.ogg`, `.opus`, `.wav`, `.m4a` and `.flac` work (what plays also depends on your browser).
Each file becomes a track named after the file (`_` shows as a space) and loops while chosen.
Open the sound menu again to see it. No restart or rebuild is needed.

To play only your own tracks, add `tracks.json` to that folder:

```json
{ "builtIn": false }
```

## Writing a tune

The three built-in tracks are not recordings. They are short scores in
[`assets/music/tracks.json`](../assets/music/tracks.json) that the page plays itself, so they never
repeat exactly. To add or change one without rebuilding, put a `tracks.json` in your music folder:

```json
{
  "tracks": [
    {
      "id": "tea-time",
      "name": "Tea time",
      "bpm": 68,
      "beatsPerChord": 8,
      "chords": [["F3", "C4", "A4"], ["D3", "A3", "F4"], ["Bb2", "F3", "D4"], ["C3", "G3", "E4"]],
      "scale": ["F5", "G5", "A5", "C6", "D6"],
      "melodyChance": 0.35,
      "pad": "sine",
      "lead": "triangle",
      "rain": 0
    }
  ]
}
```

| Field | Meaning | Allowed |
|---|---|---|
| `id` | Unique name. Reusing a built-in id replaces that track. | `a-z`, `0-9`, `-` |
| `name` | Shown in the sound menu | up to 60 characters |
| `bpm` | Speed | 30 to 180 (default 66) |
| `beatsPerChord` | How long each chord is held | 1 to 32 (default 8) |
| `chords` | Played in order, then again. The first note of each is the bass. | 1 to 32 chords of 1 to 6 notes |
| `scale` | Notes the melody picks from | 1 to 24 notes |
| `melodyChance` | How busy the melody is | 0 (none) to 1 (every beat) |
| `pad`, `lead` | Tone of the chords and the melody | `sine`, `triangle`, `square`, `sawtooth` |
| `rain` | Rain behind the music | 0 to 1 |

Notes are a letter, an optional `#` or `b`, and an octave from 1 to 7: `C4` is middle C.
If a track has a mistake, the sound menu says which one and why, and the others still play.

The shipped file in `assets/music/` is read by an installed copy only after `ops/install.sh` runs again.

## His noises

Footsteps, brush strokes and typing are made from tones and noise in
[`apps/viewer/src/sound.ts`](../apps/viewer/src/sound.ts). The `NOISES` table there sets how loud
and how often each one is, and `noiseOf` how it sounds. Rebuild and install after changing it.

His voice is set per character: see [character-pipeline.md](character-pipeline.md).
