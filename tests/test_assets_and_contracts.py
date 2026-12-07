import importlib.util
import json
import struct
from pathlib import Path

from worldd.contracts import CreaturePose

ROOT = Path(__file__).resolve().parents[1]
CHARACTER = ROOT / "assets" / "character"


def glb_json() -> dict:
    data = (CHARACTER / "claudey.glb").read_bytes()
    magic, version, _ = struct.unpack_from("<4sII", data, 0)
    length, kind = struct.unpack_from("<I4s", data, 12)
    assert magic == b"glTF" and version == 2 and kind == b"JSON"
    return json.loads(data[20:20 + length])


def test_rig_matches_its_manifest():
    gltf, manifest = glb_json(), json.loads((CHARACTER / "manifest.json").read_text())
    assert sorted(a["name"] for a in gltf["animations"]) == sorted(manifest["clips"])
    nodes = {n.get("name") for n in gltf["nodes"]}
    assert set(manifest["bones"]) | set(manifest["sockets"]) <= nodes
    materials = [m["name"] for m in gltf["materials"]]
    assert {manifest["faceMaterial"], *manifest["providerMaterials"].values()} <= set(materials)
    face = materials.index(manifest["faceMaterial"])
    primitives = [p for m in gltf["meshes"] for p in m["primitives"] if p.get("material") == face]
    assert primitives and all("TEXCOORD_0" in p["attributes"] for p in primitives)
    assert gltf.get("skins") and not gltf.get("extensionsRequired")


def test_every_pose_expression_and_clip_exists():
    manifest = json.loads((CHARACTER / "manifest.json").read_text())
    faces = json.loads((CHARACTER / "faces.json").read_text())["faces"]
    schema = CreaturePose.model_json_schema()["properties"]
    assert set(schema["expression"]["enum"]) | {"blink"} <= set(faces)
    clips = set(schema["activity"]["enum"]) | {"wave", "cheer", "think", "turn"}
    assert clips <= set(manifest["clips"])


def test_generated_contracts_are_current():
    spec = importlib.util.spec_from_file_location("gen_contracts", ROOT / "ops" / "gen_contracts.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    for filename, text in module.generate().items():
        assert (ROOT / "packages" / "contracts" / filename).read_text() == text, "run ops/gen_contracts.py"
