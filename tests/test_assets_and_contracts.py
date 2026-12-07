import importlib.util
import json
import struct
from pathlib import Path

import pytest

from worldd.contracts import CreaturePose

ROOT = Path(__file__).resolve().parents[1]
PACKS = sorted((ROOT / "assets" / "characters").iterdir())


def glb_json(path: Path) -> dict:
    data = path.read_bytes()
    magic, version, _ = struct.unpack_from("<4sII", data, 0)
    length, kind = struct.unpack_from("<I4s", data, 12)
    assert magic == b"glTF" and version == 2 and kind == b"JSON"
    return json.loads(data[20:20 + length])


@pytest.mark.parametrize("pack", PACKS, ids=lambda p: p.name)
def test_rig_matches_its_manifest(pack):
    manifest = json.loads((pack / "manifest.json").read_text())
    assert manifest["schemaVersion"] == 2 and manifest["name"] == pack.name
    assert manifest["navRadius"] > 0 and manifest["viewScale"] > 0
    gltf = glb_json(pack / manifest["model"])
    assert sorted(a["name"] for a in gltf["animations"]) == sorted(manifest["clips"])
    nodes = {n.get("name") for n in gltf["nodes"]}
    assert set(manifest["bones"]) | set(manifest["sockets"]) <= nodes
    materials = [m["name"] for m in gltf["materials"]]
    assert {manifest["faceMaterial"], *manifest["providerMaterials"].values()} <= set(materials)
    face = materials.index(manifest["faceMaterial"])
    primitives = [p for m in gltf["meshes"] for p in m["primitives"] if p.get("material") == face]
    assert primitives and all("TEXCOORD_0" in p["attributes"] for p in primitives)
    assert gltf.get("skins") and not gltf.get("extensionsRequired")


@pytest.mark.parametrize("pack", PACKS, ids=lambda p: p.name)
def test_every_pose_expression_and_clip_exists(pack):
    manifest = json.loads((pack / "manifest.json").read_text())
    faces = json.loads((pack / manifest["faceControls"]).read_text())["faces"]
    schema = CreaturePose.model_json_schema()["properties"]
    assert set(schema["expression"]["enum"]) | {"blink"} <= set(faces)
    clips = set(schema["activity"]["enum"]) | {"wave", "cheer", "think", "turn"}
    assert {manifest["clipNames"].get(c, c) for c in clips} <= set(manifest["clips"])


def test_generated_contracts_are_current():
    spec = importlib.util.spec_from_file_location("gen_contracts", ROOT / "ops" / "gen_contracts.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    for filename, text in module.generate().items():
        assert (ROOT / "packages" / "contracts" / filename).read_text() == text, "run ops/gen_contracts.py"
