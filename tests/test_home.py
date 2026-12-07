"""He may suggest changes to his room; only the owner makes them, and none can break the world."""
import json
import math
import time

import pytest

from conftest import ORIGIN, patch, run, run_until
from mocks import ENABLE, adapters
from worldd import decor, room
from worldd.world import World

RADIUS = 0.3
ORIGINAL = decor.with_ids(room.document())
CAT_BED = {"op": "new_item", "at": [0.2, 1.9], "item": {"name": "Cat bed", "parts": [
    {"shape": "cylinder", "size": [0.5, 0.12, 0.5], "at": [0, 0.06, 0], "color": "#E48BA0"},
    {"shape": "sphere", "size": [0.3, 0.2, 0.25], "at": [0, 0.18, 0], "color": "#FFB45E"}]}}


def refused(op):
    with pytest.raises(decor.Problem):
        decor.propose(ORIGINAL, [op], RADIUS)


def test_the_original_room_passes_its_own_rules():
    decor.check(ORIGINAL, RADIUS)


@pytest.mark.parametrize("op", [
    {"op": "remove", "id": "easel-1"},
    {"op": "remove", "id": "cushion-1"},
    {"op": "move", "id": "desk-1", "at": [40, 40]},
    {"op": "move", "id": "bookshelf-1", "at": [0.0, 2.5]},          # tall, at the front
    {"op": "move", "id": "plant-1", "at": [-3.35, -0.5]},           # inside the desk
    {"op": "move", "id": "picture-1", "at": [0.0, -3.0]},           # over the window
    {"op": "add", "kind": "easel", "at": [0, 0]},
    {"op": "add", "kind": "model", "at": [0, 0], "file": "../../x.glb"},
    {"op": "move", "id": "nothing-9", "at": [0, 0]},
    {"op": "recolor", "id": "desk-1", "color": "url(x)"},
    {"op": "new_item", "at": [1.68, -1.35], "item": {"name": "Wall", "parts": [        # where he stands to paint
        {"shape": "box", "size": [0.6, 0.6, 0.6], "at": [0, 0.3, 0], "color": "#000000"}]}},
    {"op": "run", "code": "alert(1)"},
    {"op": "move", "id": "desk-1", "at": [float("nan"), 0]},
])
def test_harmful_or_silly_changes_are_refused(op):
    refused(op)


def test_good_changes_are_kept_and_bad_ones_left_out():
    doc, changes, skipped = decor.propose(ORIGINAL, [
        CAT_BED, {"op": "room", "wall": "#9DBF9E"}, {"op": "remove", "id": "desk-1"},
        {"op": "move", "id": "easel-1", "at": [1.4, -2.0]}], RADIUS)
    assert changes == ["added cat bed", "new wall colour", "moved the easel"] and skipped == ["I need my desk"]
    # where he stands to paint went with the easel
    moved = next(p for p in doc["props"] if p["id"] == "easel-1")
    was = next(p for p in ORIGINAL["props"] if p["id"] == "easel-1")
    for axis in (0, 1):
        assert math.isclose(doc["stations"]["easel"]["stand"][axis] - moved["at"][axis],
                            ORIGINAL["stations"]["easel"]["stand"][axis] - was["at"][axis], abs_tol=1e-6)
    assert room.Map(doc, RADIUS).path(room.Map(doc, RADIUS).stand("rug"), "easel")
    assert ORIGINAL["stations"]["easel"]["stand"] == [1.68, -1.35]  # the original is untouched


def test_a_model_cannot_smuggle_in_files_or_walls():
    sneaky = dict(CAT_BED, file="x.glb", spot="easel", solid=0, item=dict(CAT_BED["item"], onload="x"))
    doc, _, _ = decor.propose(ORIGINAL, [sneaky], RADIUS)
    added = doc["props"][-1]
    assert set(added) == {"id", "kind", "at", "turn", "item", "solid"} and added["solid"] > 0
    assert "onload" not in added["item"]


def test_checking_a_room_is_quick():
    started = time.monotonic()
    room.Map(ORIGINAL, RADIUS)
    assert time.monotonic() - started < 0.25


def renovated(make_world, ops, say="put a cat bed by the window"):
    launched = []
    world = make_world(adapters=adapters(launched))
    patch(world, ENABLE)
    world.post_message(say, [])
    run_until(world, lambda: launched, limit=900)
    assert launched[0].request["context"]["layout"]["pieces"]
    launched[0].succeed([{"type": "home.propose", "args": {"name": "Cat Corner", "ops": ops}}])
    run_until(world, lambda: not world.open_requests(), limit=120)
    return world


def current(world):
    return next(a for a in world.arrangements()["arrangements"] if a["current"])


def test_a_proposal_changes_nothing_until_you_approve_it_and_can_be_undone(make_world):
    world = renovated(make_world, [CAT_BED])
    before = world.map.version
    idea = world.arrangements()["arrangements"][0]
    assert idea["status"] == "proposed" and idea["changes"] == ["added cat bed"] and not idea["current"]
    assert current(world)["id"] == "original"
    note = world.messages()["messages"][-1]
    assert note["artifactIds"] == [idea["id"]] and "until you say so" in note["body"]

    world.apply_arrangement(idea["id"])
    assert current(world)["id"] == idea["id"] and world.map.version != before
    assert world.snapshot()["room"]["props"][-1]["item"]["name"] == "Cat bed"
    with pytest.raises(Exception, match="living|in now"):
        world.delete_arrangement(idea["id"])

    world.apply_arrangement("original")  # revert, and the idea is still there to go back to
    assert world.map.version == before
    world.archive_arrangement(idea["id"], True)
    assert world.arrangements()["arrangements"][0]["status"] == "archived"
    world.archive_arrangement(idea["id"], False)
    world.delete_arrangement(idea["id"])
    assert [a["id"] for a in world.arrangements()["arrangements"]] == ["original"]
    with pytest.raises(Exception, match="No such"):
        world.delete_arrangement("original")


def test_changing_the_room_while_he_paints_does_not_lose_the_painting(make_world):
    world = renovated(make_world, [{"op": "move", "id": "easel-1", "at": [1.4, -2.0]}], say="move the easel a bit")
    world.post_message("paint me the sea please", [])
    run_until(world, lambda: world.state["projectId"] and world.state["creature"]["activity"] == "work", limit=900)
    project = world.state["projectId"]
    world.apply_arrangement(world.arrangements()["arrangements"][0]["id"])
    assert world.state["projectId"] == project
    run_until(world, lambda: world.project(project)["status"] == "done", limit=900)


def test_a_broken_saved_room_never_stops_him_starting(tmp_path):
    world = World(tmp_path, seed=1)
    with world.store.write() as tx:
        tx.execute("INSERT INTO arrangements VALUES('h_bad','Bad','{\\\"id\\\": 1}','[]','saved',0,'2026-01-01',NULL)")
        tx.execute("INSERT INTO meta VALUES('arrangement','h_bad')")
    world.close()
    world = World(tmp_path)
    assert current(world)["id"] == "original"
    assert world.arrangements()["arrangements"][0]["broken"]
    with pytest.raises(Exception, match="no longer fits"):
        world.apply_arrangement("h_bad")
    world.close()


def test_only_a_signed_in_owner_can_apply(api):
    _, client, _ = api
    assert client.post("/v1/home/original/apply", headers={"Origin": ORIGIN}).status_code == 401
