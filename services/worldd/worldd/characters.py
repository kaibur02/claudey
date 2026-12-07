"""Installed character packs. The daemon reads only their manifests (size and name); the viewer
draws them. See docs/character-pipeline.md."""
from __future__ import annotations

import json
from pathlib import Path

DEFAULT = "claudey"


def packs() -> dict[str, dict]:
    """Character id to manifest. An installed release carries copies inside the package."""
    shipped = Path(__file__).with_name("characters")
    if shipped.is_dir():
        files = {p.stem: p for p in shipped.glob("*.json")}
    else:  # running from the repository
        root = Path(__file__).resolve().parents[3] / "assets" / "characters"
        files = {p.parent.name: p for p in root.glob("*/manifest.json")}
    return {name: json.loads(path.read_text()) for name, path in sorted(files.items())}
