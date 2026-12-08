"""Waits between projects (fixed or a random range) and the things he does of his own accord."""
import random

from worldd import art, habits, providers, writing

from conftest import patch, run, run_until
from mocks import ENABLE, adapters


def waits(world, count=40):
    out = []
    for _ in range(count):
        before = world.state["world_ms"]
        world.state["projectId"] = None
        world._decide()
        out.append((world.state["nextGoalAt"] - before) / 60_000)
    return out


def test_a_set_time_is_exact_and_a_range_is_random_within_it(world):
    patch(world, {"activity": {"goalIntervalSec": 900}})
    assert set(waits(world, 5)) == {15.0}
    patch(world, {"activity": {"goalIntervalSec": 45 * 60, "goalIntervalMaxSec": 85 * 60}})
    seen = waits(world)
    assert all(45 <= m <= 85 for m in seen) and max(seen) - min(seen) > 20


def test_choosing_a_profile_drops_the_range_and_a_backwards_range_is_refused(world):
    patch(world, {"activity": {"goalIntervalSec": 2700, "goalIntervalMaxSec": 5100}})
    patch(world, {"profile": "Creative"})
    assert world.settings.doc.activity.goalIntervalMaxSec == 0
    try:
        patch(world, {"activity": {"goalIntervalSec": 3600, "goalIntervalMaxSec": 600}})
    except Exception as error:
        assert "shorter" in str(error)
    else:
        raise AssertionError("accepted a backwards range")
    assert world.settings.doc.activity.goalIntervalSec != 3600


def test_shortening_the_range_pulls_in_the_current_wait(world):
    world.state["nextGoalAt"] = world.state["world_ms"] + 80 * 60_000
    patch(world, {"activity": {"goalIntervalSec": 900, "goalIntervalMaxSec": 2100}})
    assert world.state["nextGoalAt"] - world.state["world_ms"] <= 2100 * 1000


def test_every_picture_and_kind_of_writing_can_be_made(world):
    for subject in art.SUBJECTS:
        for seed in range(6):
            title, steps, _ = art.plan(random.Random(seed), subject, {})
            for index, step in enumerate(steps):
                if index == 0:
                    made = world.tools.apply({"type": step["type"], "args": step["args"], "actionId": f"{subject}{seed}:0",
                                              "targetId": None, "expectedRevision": 0})
                else:
                    made = world.tools.apply({"type": step["type"], "args": step["args"], "actionId": f"{subject}{seed}:{index}",
                                              "targetId": made["artifactId"], "expectedRevision": made["version"]})
    for kind in writing.KINDS:
        title, steps, _ = writing.plan(random.Random(1), kind, {})
        assert title and len(steps) > 2


def test_no_toy_without_a_helper(world):
    assert not world._may_invent()
    assert all(c["tool"] != "build" for c in world.candidates())


def test_a_toy_prompt_does_not_claim_the_owner_asked():
    text = providers.prompt_for({"context": {"tool": "build", "title": habits.TOYS[0][0], "idea": habits.TOYS[0][1]}})
    assert "your own idea" in text and "owner asked" not in text


def test_he_invents_a_toy_and_a_failed_one_is_dropped_quietly(make_world):
    launched = []
    world = make_world(adapters=adapters(launched))
    patch(world, ENABLE)
    assert world._may_invent()
    toy = next(c for c in world.candidates() if c["tool"] == "build")
    world.candidates = lambda: [toy]
    run_until(world, lambda: launched, limit=600)
    context = launched[0].request["context"]
    assert context["idea"] == dict(habits.TOYS)[context["title"]] and "request" not in context
    said = len(world.messages()["messages"])
    launched[0].result = {"status": "failed", "reason": "malformed_output"}
    run(world, 120)
    assert not world.state["projectId"] and len(world.messages()["messages"]) == said
    assert not world._may_invent()  # not again for hours


def test_a_finished_toy_is_kept(make_world):
    launched = []
    world = make_world(adapters=adapters(launched))
    patch(world, ENABLE)
    toy = next(c for c in world.candidates() if c["tool"] == "build")
    world.candidates = lambda: [toy]
    run_until(world, lambda: launched, limit=600)
    page = "<!doctype html><html><body><canvas></canvas></body></html>"
    launched[0].succeed([{"type": "computer.new", "args": {"title": "Toy", "html": page}}])
    run_until(world, lambda: world.store.one("SELECT 1 FROM projects WHERE subject='toy' AND status='done'"), limit=600)
    assert world.store.one("SELECT 1 FROM artifacts WHERE kind='app'")
