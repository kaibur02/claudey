# Changing or replacing the character

Appearance is presentation only. Swapping it keeps his identity, name, memories, projects and artwork.

## A character pack

One folder per character, `assets/characters/<id>/`:

| File | Purpose |
|---|---|
| `manifest.json` | The contract below |
| the model (`.glb`) | Rigged mesh with named animation clips |
| `faces.json` | Optional drawn expressions |
| anything else | Source files and previews |

Manifest fields the app reads (`schemaVersion` 2):

| Field | Meaning |
|---|---|
| `name` | Must equal the folder name |
| `model` | Model file name |
| `viewScale` | Size multiplier in the room |
| `navRadius` | Room he needs when walking around furniture, metres |
| `clips` | Clip name to length in seconds, matching the model |
| `clipNames` | Only if the model uses other names, e.g. `{"walk": "Walking"}` |
| `stillTimes` | Pose to hold per clip when motion is reduced |
| `faceMaterial`, `faceControls`, `faceBackground` | Material that receives the drawn face. Omit all three for a model without one |
| `providerMaterials` | `claude` / `openai` / `gemini` to the material that glows while that provider works |
| `bones`, `sockets` | Names the model must contain |

Model conventions: glTF 2.0 binary, +Y up, facing +Z, feet at the origin, no required extensions.

Clips: `idle walk turn sit work look wave cheer think rest`. A missing clip falls back to `idle` in the
viewer, but the tests require all of them so that nothing is lost by accident.

Expressions: `happy surprised excited thoughtful curious proud sleepy content wink blink`.

## The looks that exist

| Id | Name | Made by |
|---|---|---|
| `claudey` | Classic | `build_claudey.py` |
| `claudey-astra` | Wick, a lantern moth with three provider lamps | `build_model.py`, designed with Codex (GPT-6.2-Astra) |

Switch at the top of the **Home** tab. To rebuild Wick: `blender -b -P assets/characters/claudey-astra/build_model.py`.

## Adjust Claudey

- Shape, colours, rig, animations: edit `assets/characters/claudey/build_claudey.py`, then
  `blender -b -P assets/characters/claudey/build_claudey.py` (writes the model, manifest and previews).
- Expressions: edit `make_faces.py`, then `uv run python assets/characters/claudey/make_faces.py`.

Do not hand-edit `claudey.glb` or his `manifest.json`; the scripts overwrite them.

## Add another character

1. Create `assets/characters/<id>/` with a manifest and model.
2. Add its manifest to `[tool.hatch.build.targets.wheel.force-include]` in `pyproject.toml`, so the
   installed daemon knows its size:
   `"assets/characters/<id>/manifest.json" = "worldd/characters/<id>.json"`.
3. `ops/check.sh`, then `ops/install.sh`.
4. Pick it at the top of the Home tab (it needs `previews/front.png` and a `label` in the manifest).

A character too wide to reach every station on the current map is refused with the reason.

## Limits

- The face is drawn flat onto one material. A model with face bones or blend shapes needs new viewer code.
- Replies and diary text speak as Claudey; a very different personality means editing `dialogue.py` and
  `writing.py`. A few interface lines say "his".
- The default pack is `claudey` (`characters.DEFAULT`); keep it, or change that and the viewer fallback.

## His voice

The chatter is synthesized in `apps/viewer/src/babble.ts`; there are no recordings. A pack can set its own
in `manifest.json`: `"voice": {"pitch": 330, "speed": 1, "wave": "sawtooth"}` (pitch in Hz; wave is
`sawtooth`, `square` or `triangle`). Packs without it get these defaults. For Claudey, edit
`build_claudey.py` too, which writes the manifest.
