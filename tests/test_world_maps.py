"""Renovations and character swaps: the map is data, and a saved world survives changes to it."""
import copy

import pytest

from worldd import characters, room
from worldd.world import World

RADIUS = characters.packs()["claudey"]["navRadius"]


def garden() -> dict:
    """The shipped house with an outdoor area added behind a doorway on the right."""
    doc = copy.deepcopy(room.document())
    doc["areas"].append({"id": "garden", "label": "the garden", "rect": [4, -3, 9, 3], "inset": 0.3, "ground": "grass"})
    doc["areas"][0]["inset"] = 0.3
    doc["portals"] = [{"between": ["room", "garden"], "at": [4.0, 1.9]}]
    doc["hubs"].append([3.4, 1.7])
    doc["hubs"].append([4.6, 1.9])
    doc["stations"]["bench"] = {"label": "bench", "stand": [7.0, 0.0], "facing": 0.0, "offers": ["look"],
                                "potter": {"weight": 2, "going": "off to the bench", "doing": "sitting outside"}}
    return doc


def test_the_shipped_map_is_valid_and_drawn_from_one_file():
    home = room.Map(room.document(), RADIUS)
    assert home.offering("paint") == "easel" and home.offering("write") == "desk"
    assert {p["kind"] for p in home.describe()["props"]} >= {"easel", "desk", "window"}


def test_a_new_area_is_reached_only_through_its_doorway():
    grown = room.Map(garden(), RADIUS)
    route = grown.path(grown.stand("easel"), "bench")
    assert (4.0, 1.9) in route
    sealed = garden()
    sealed["portals"] = []
    with pytest.raises(room.MapError, match="no way"):
        room.Map(sealed, RADIUS)


@pytest.mark.parametrize("spoil, message", [
    (lambda d: d["stations"].pop("easel"), "offers 'paint'"),
    (lambda d: d["stations"]["rug"].update(stand=[20, 0]), "outside the floor"),
    (lambda d: d["stations"]["rug"].update(stand=[2.6, -1.35]), "inside a solid prop"),
])
def test_a_broken_map_is_refused(spoil, message):
    doc = room.document()
    spoil(doc)
    with pytest.raises(room.MapError, match=message):
        room.Map(doc, RADIUS)


def test_a_saved_world_survives_a_renovation(tmp_path):
    world = World(tmp_path, seed=1)
    before = world.creature["id"]
    creature = world.state["creature"]
    x, z = world.map.stand("cushion")
    creature.update(x=x, z=z, station="cushion", activity="rest", path=[])
    world.close()

    doc = room.document()  # an unrelated change: he stays put
    doc["props"].append({"kind": "plant", "at": [0.0, 2.6], "size": 0.5})
    world = World(tmp_path, map_doc=doc)
    assert world.state["creature"]["station"] == "cushion" and world.state["creature"]["activity"] == "rest"
    world.close()

    del doc["stations"]["cushion"]  # his spot is removed
    doc["stations"]["rug"]["offers"] = ["rest"]
    world = World(tmp_path, map_doc=doc)
    pose = world.pose()
    assert pose["station"] == "rug" and pose["activity"] == "idle"
    assert (pose["x"], pose["z"]) == world.map.stand("rug")
    assert world.creature["id"] == before
    world.close()


def test_an_unknown_character_is_refused(tmp_path):
    world = World(tmp_path, seed=1)
    with pytest.raises(Exception, match="No character pack"):
        with world.store.write() as tx:
            world.patch_settings(tx, {"display": {"character": "nobody"}}, f'"{world.settings.rev}"')
    assert world.creature["appearance"] == "claudey"
    world.close()
