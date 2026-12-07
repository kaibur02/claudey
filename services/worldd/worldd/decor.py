"""Changing his home safely.

A model only ever proposes a short list of operations. They are applied here to a copy of the room, one
at a time, and each result must pass every rule or that operation is left out. Models cannot write code,
name files, move walls, or change where he walks or what a piece of furniture is for; shapes they invent
are plain boxes, cylinders, balls and cones. Nothing changes until the owner approves it.

An arrangement is a complete map document, so deleting or applying one never affects another.
"""
from __future__ import annotations

import copy
import math
import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from . import room

MAX_OPS = 16
MAX_PROPS = 30
MAX_INVENTED = 8
MAX_PARTS = 24
MAX_BYTES = 64_000
TALL = 1.0          # anything taller than this must stay toward the back, so the view of him stays clear
TALL_MAX_Z = 1.3
HEX = r"^#[0-9a-fA-F]{6}$"

# Furniture that exists: how far it reaches from its centre, what he walks around, and whether it
# hangs on a wall. How each is drawn is in PROPS in apps/viewer/src/scene/room.ts.
KINDS = {
    "desk": {"reach": 0.35, "solid": 0.32, "height": 0.95},
    "easel": {"reach": 0.45, "solid": 0.32, "height": 1.3},
    "bookshelf": {"reach": 0.2, "solid": 0.3, "height": 1.35},
    "cushion": {"reach": 0.62, "solid": 0.0, "height": 0.2},
    "rug": {"reach": 1.35, "solid": 0.0, "height": 0.01},
    "plant": {"reach": 0.23, "solid": 0.27, "height": 0.85},
    "window": {"wall": 0.87},
    "picture": {"wall": 0.59},
}
ESSENTIAL = ("easel", "desk", "cushion", "window", "picture", "bookshelf")  # one of each, never removed
ADDABLE = ("rug", "plant")


class Problem(ValueError):
    """Why an operation was left out, in words he can repeat."""


class _Model(BaseModel):
    model_config = ConfigDict(extra="ignore", allow_inf_nan=False, str_strip_whitespace=True)


class Part(_Model):
    shape: Literal["box", "cylinder", "sphere", "cone"]
    size: tuple[float, float, float]   # width, height, depth
    at: tuple[float, float, float]     # centre, from the item's own origin on the floor
    color: str = Field(pattern=HEX)
    turn: float = 0.0
    glow: bool = False


class Item(_Model):
    name: str = Field(min_length=1, max_length=40)
    mount: Literal["floor", "wall"] = "floor"
    parts: list[Part] = Field(min_length=1, max_length=MAX_PARTS)


class Op(_Model):
    op: Literal["move", "remove", "recolor", "add", "new_item", "room"]
    id: str | None = Field(None, max_length=40)
    kind: str | None = Field(None, max_length=20)
    at: tuple[float, float] | None = None
    turn: float | None = None
    size: float | None = None
    color: str | None = Field(None, pattern=HEX)
    item: Item | None = None
    wall: str | None = Field(None, pattern=HEX)
    floor: str | None = Field(None, pattern=HEX)


def with_ids(doc: dict) -> dict:
    """Every piece gets a name that stays put, so an operation can refer to it."""
    doc = copy.deepcopy(doc)
    taken = {p["id"] for p in doc["props"] if "id" in p}
    for prop in doc["props"]:
        if "id" not in prop:
            base = prop["kind"]
            number = next(n for n in range(1, 99) if f"{base}-{n}" not in taken)
            prop["id"] = f"{base}-{number}"
            taken.add(prop["id"])
    return doc


def _clamp(value: float, low: float, high: float) -> float:
    return round(min(high, max(low, value)), 3)


def _invented(item: Item) -> dict:
    """The recipe with every number held within bounds, and how much room it takes."""
    parts = []
    for part in item.parts:
        size = [_clamp(v, 0.02, 1.5) for v in part.size]
        x, y, z = _clamp(part.at[0], -0.8, 0.8), _clamp(part.at[1], 0.0, 2.3), _clamp(part.at[2], -0.8, 0.8)
        y = round(min(max(y, size[1] / 2 if item.mount == "floor" else y), 2.4 - size[1] / 2), 3)  # not below the floor
        parts.append({"shape": part.shape, "size": size, "at": [x, y, z], "color": part.color,
                      "turn": _clamp(part.turn, -math.pi, math.pi), "glow": part.glow})
    return {"name": item.name, "mount": item.mount, "parts": parts}


def measure(prop: dict) -> dict:
    """reach, solid, height, wall (half-width, if it hangs) of any piece, worked out here and never taken on trust."""
    if prop["kind"] != "custom":
        spec, scale = KINDS[prop["kind"]], prop.get("size", 1.0)
        return {key: value * scale for key, value in spec.items()}
    item = prop["item"]
    parts = item["parts"]
    if item["mount"] == "wall":
        return {"wall": max(abs(p["at"][0]) + p["size"][0] / 2 for p in parts)}
    reach = max(math.hypot(p["at"][0], p["at"][2]) + max(p["size"][0], p["size"][2]) / 2 for p in parts)
    height = max(p["at"][1] + p["size"][1] / 2 for p in parts)
    solid = 0.0 if height <= 0.12 else min(reach, 0.9)
    return {"reach": reach, "solid": solid, "height": height}


def _wall_of(prop: dict, area: dict) -> str:
    return "left" if abs(prop["at"][0] - area["rect"][0]) < 0.01 and abs(prop.get("turn", 0) - math.pi / 2) < 0.01 else "back"


def check(doc: dict, radius: float) -> None:
    """Every rule an arrangement must keep. Raises Problem."""
    area = doc["areas"][0]
    x0, z0, x1, z1 = area["rect"]
    props = doc["props"]
    if len(props) > MAX_PROPS:
        raise Problem("the room would be too crowded")
    if sum(p["kind"] == "custom" for p in props) > MAX_INVENTED:
        raise Problem("there are already as many invented things as will fit")
    for kind in ESSENTIAL:
        if sum(p["kind"] == kind for p in props) != 1:
            raise Problem(f"the room needs exactly one {kind}")
    if len({p["id"] for p in props}) != len(props):
        raise Problem("two things share a name")
    solids, hung = [], []
    for prop in props:
        what = prop["item"]["name"] if prop["kind"] == "custom" else prop["kind"]
        size = measure(prop)
        x, z = prop["at"]
        if "wall" in size:
            wall = _wall_of(prop, area)
            along, low, high = (z, z0, z1) if wall == "left" else (x, x0, x1)
            if wall == "back" and abs(z - z0) > 0.01:
                raise Problem(f"the {what} has to hang on a wall")
            if wall not in area.get("walls", []) or not low + size["wall"] <= along <= high - size["wall"]:
                raise Problem(f"the {what} would not fit on that wall")
            for other_wall, other_along, half, name in hung:
                if other_wall == wall and abs(other_along - along) < half + size["wall"]:
                    raise Problem(f"the {what} would cover the {name}")
            hung.append((wall, along, size["wall"], what))
            continue
        edge = size["reach"] - 0.005
        if not (x0 + edge <= x <= x1 - edge and z0 + edge <= z <= z1 - edge):
            raise Problem(f"the {what} would stick out of the room")
        if size["height"] > TALL and z > TALL_MAX_Z:
            raise Problem(f"the {what} is too tall to stand at the front")
        if size["solid"]:
            sx, sz = prop.get("solidAt", prop["at"])
            for ox, oz, other, name in solids:
                if math.hypot(sx - ox, sz - oz) < size["solid"] + other - 0.005:
                    raise Problem(f"the {what} would bump into the {name}")
            solids.append((sx, sz, size["solid"], what))
    if len(room.dumps(doc)) > MAX_BYTES:
        raise Problem("the plan is too detailed")
    try:
        room.Map(doc, radius)  # he can still reach everything
    except room.MapError:
        raise Problem("it would block his way") from None


def _find(doc: dict, prop_id: str | None) -> dict:
    prop = next((p for p in doc["props"] if p["id"] == prop_id), None)
    if not prop:
        raise Problem("it refers to something that is not there")
    return prop


def _name(prop: dict) -> str:
    return prop["item"]["name"].lower() if prop["kind"] == "custom" else prop["kind"]


def _rotate(dx: float, dz: float, turn: float) -> tuple[float, float]:
    return dx * math.cos(turn) + dz * math.sin(turn), -dx * math.sin(turn) + dz * math.cos(turn)


def _place(doc: dict, prop: dict, at, turn: float | None) -> None:
    """Move a piece. A wall piece snaps to its wall; where he stands to use a piece moves with it."""
    area = doc["areas"][0]
    x0, z0, _, _ = area["rect"]
    old_at, old_turn = list(prop["at"]), prop.get("turn", 0.0)
    if "wall" in measure(prop):
        left = prop["kind"] != "window" and "left" in area.get("walls", []) and at[0] - x0 < at[1] - z0
        new_at, new_turn = ([x0, round(at[1], 3)], round(math.pi / 2, 5)) if left else ([round(at[0], 3), z0], 0.0)
    else:
        new_at = [round(at[0], 3), round(at[1], 3)]
        new_turn = old_turn if turn is None else _clamp(turn, -math.pi, math.pi)
        if prop["kind"] == "easel":
            new_turn = _clamp(new_turn, -1.2, 1.2)  # the painting stays visible to you
    swing = new_turn - old_turn
    prop["at"], prop["turn"] = new_at, new_turn
    if "solidAt" in prop:
        dx, dz = _rotate(prop["solidAt"][0] - old_at[0], prop["solidAt"][1] - old_at[1], swing)
        prop["solidAt"] = [round(new_at[0] + dx, 3), round(new_at[1] + dz, 3)]
    station = doc["stations"].get(prop.get("spot"))
    if station:
        dx, dz = _rotate(station["stand"][0] - old_at[0], station["stand"][1] - old_at[1], swing)
        station["stand"] = [round(new_at[0] + dx, 3), round(new_at[1] + dz, 3)]
        station["facing"] = round(station["facing"] + swing, 5)


def _apply(doc: dict, op: Op) -> str:
    """Change `doc` and say what changed."""
    if op.op == "room":
        if not (op.wall or op.floor):
            raise Problem("it names no colour")
        for area in doc["areas"]:
            if op.wall:
                area["wallColor"] = op.wall
            if op.floor:
                area["floorColor"] = op.floor
        return " and ".join(w for w in ("new wall colour" if op.wall else "", "new floor colour" if op.floor else "") if w)
    if op.op in ("add", "new_item"):
        if op.at is None:
            raise Problem("it does not say where")
        if op.op == "add":
            if op.kind not in ADDABLE:
                raise Problem(f"I can't add a {op.kind}")
            prop = {"kind": op.kind, "at": [0.0, 0.0], "size": _clamp(op.size or 1.0, 0.5, 1.2)}
            if op.color:
                prop["color"] = op.color
        else:
            if op.item is None:
                raise Problem("it has no design")
            prop = {"kind": "custom", "at": [0.0, 0.0], "item": _invented(op.item)}
        _place(doc, prop, op.at, op.turn or 0.0)
        if prop["kind"] == "custom":
            solid = measure(prop).get("solid")
            if solid:
                prop["solid"] = round(solid, 3)
        elif KINDS[prop["kind"]]["solid"]:
            prop["solid"] = round(KINDS[prop["kind"]]["solid"] * prop["size"], 3)
        doc["props"].append(prop)
        doc.update(with_ids(doc))
        return f"added {'a ' if prop['kind'] != 'custom' else ''}{_name(prop)}"
    prop = _find(doc, op.id)
    if op.op == "remove":
        if prop["kind"] in ESSENTIAL:
            raise Problem(f"I need my {prop['kind']}")
        doc["props"].remove(prop)
        return f"took away the {_name(prop)}"
    if op.op == "recolor":
        if not op.color:
            raise Problem("it names no colour")
        if prop["kind"] == "custom":
            main = prop["item"]["parts"][0]["color"]
            for part in prop["item"]["parts"]:
                if part["color"] == main:
                    part["color"] = op.color
        else:
            prop["color"] = op.color
        return f"recoloured the {_name(prop)}"
    if op.at is None and op.turn is None:
        raise Problem("it does not say where")
    _place(doc, prop, op.at or prop["at"], op.turn)
    return f"moved the {_name(prop)}"


def propose(doc: dict, operations: list, radius: float) -> tuple[dict, list[str], list[str]]:
    """(new room, what changed, what had to be left out). Raises Problem if nothing could be done."""
    current = with_ids(doc)
    changes, skipped = [], []
    if not isinstance(operations, list):
        raise Problem("there was no plan in it")
    for raw in operations[:MAX_OPS]:
        candidate = copy.deepcopy(current)
        try:
            line = _apply(candidate, Op.model_validate({k: v for k, v in raw.items() if v is not None}))
            check(candidate, radius)
        except Problem as problem:
            skipped.append(str(problem))
        except (ValidationError, AttributeError, TypeError, KeyError, ValueError):
            skipped.append("part of the plan made no sense")
        else:
            current = candidate
            changes.append(line)
    if not changes:
        raise Problem("; ".join(dict.fromkeys(skipped)) or "the plan was empty")
    return current, changes, list(dict.fromkeys(skipped))


def describe(doc: dict) -> dict:
    """What a designing model is told about the room. Nothing about him or the owner."""
    doc = with_ids(doc)
    area = doc["areas"][0]
    pieces = []
    for prop in doc["props"]:
        size = measure(prop)
        pieces.append({"id": prop["id"], "what": _name(prop), "at": prop["at"], "turn": round(prop.get("turn", 0.0), 2),
                       "takes": round(size.get("wall", size.get("reach", 0)), 2), "onWall": "wall" in size,
                       "mustKeep": prop["kind"] in ESSENTIAL})
    return {"floor": {"minX": area["rect"][0], "minZ": area["rect"][1], "maxX": area["rect"][2], "maxZ": area["rect"][3]},
            "walls": area.get("walls", []), "pieces": pieces,
            "whereHeStands": [s["stand"] for s in doc["stations"].values()]}


def safe_title(text: str | None, fallback: str) -> str:
    cleaned = " ".join(re.sub(r"[\x00-\x1f]", " ", str(text or "")).split())[:60]
    return cleaned or fallback
