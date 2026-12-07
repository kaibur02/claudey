"""What he builds on his computer: asked for, written by a helper, run only in a sandbox."""
import pytest

from conftest import patch, run, run_until
from mocks import ENABLE, adapters
from worldd import webapp

OFFICE = "i wonder, would you be able to make a little cozy office space in three.js on your computer?"
PAGE = "<!doctype html><body><script>new THREE.Scene()</script></body>"


def asked(make_world, launched, **limits):
    world = make_world(adapters=adapters(launched))
    patch(world, {**ENABLE, "limits": {**ENABLE["limits"], **limits}})
    world.post_message(OFFICE, [])
    return world


def apps(world):
    return [a for a in world.artifacts() if a["kind"] == "app"]


def test_he_goes_to_the_desk_and_hands_over_what_was_built(make_world):
    launched = []
    world = asked(make_world, launched)
    run_until(world, lambda: launched, limit=120)
    assert not world.memory.preferences().get("subject:night")  # "office space" is not a wish for stars
    assert world.state["creature"]["station"] == "desk"
    assert launched[0].request["context"]["tool"] == "build"
    assert "office" in launched[0].request["context"]["request"]
    launched[0].succeed([{"type": "computer.new", "args": {"title": "Cosy Office", "html": PAGE}}])
    run_until(world, lambda: not world.open_requests(), limit=120)
    note = world.messages()["messages"][-1]
    assert "Open it" in note["body"] and note["artifactIds"] == [apps(world)[0]["id"]]


def test_a_failed_build_is_admitted(make_world):
    launched = []
    world = asked(make_world, launched)
    run_until(world, lambda: launched, limit=120)
    launched[0].result = {"status": "failed", "reason": "malformed_output"}
    run_until(world, lambda: not world.open_requests(), limit=120)
    assert "wasn't a working page" in world.messages()["messages"][-1]["body"]
    assert not apps(world)


def test_it_waits_for_the_allowance_without_blocking_other_things(make_world):
    launched = []
    world = asked(make_world, launched, maxCloudAttempts=1)
    run_until(world, lambda: launched, limit=120)
    launched[0].succeed([{"type": "computer.new", "args": {"title": "One", "html": PAGE}}])
    run_until(world, lambda: not world.open_requests(), limit=120)
    world.post_message("can you build me a little snake game", [])
    run(world, 20)
    assert [r["status"] for r in world.open_requests()] == ["waiting"]
    assert "when there's room" in [m for m in world.messages()["messages"] if m["role"] == "creature"][-1]["body"]
    world.post_message("paint me the sea please", [])
    run_until(world, lambda: any(r["status"] == "started" for r in world.open_requests()), limit=1200)


def test_without_a_helper_he_says_so_and_promises_nothing(make_world):
    world = make_world()
    world.post_message(OFFICE, [])
    run(world, 6)
    assert "none is ready" in world.messages()["messages"][-1]["body"]
    assert not world.open_requests()


def test_the_offline_rules_admit_when_they_are_unsure(make_world):
    world = make_world()
    world.post_message("could you do something about the stars in my office space", [])
    run(world, 6)
    reply = world.messages()["messages"][-1]["body"]
    assert "not sure" in reply and "list" not in reply
    assert not world.open_requests()


def test_pages_are_adapted_and_dangerous_ones_refused():
    page = webapp.tidy("""<html><script src="https://cdn.example/three.js"></script><script type="module">
import * as THREE from 'three';
import { OrbitControls as Orbit } from 'three/addons/controls/OrbitControls.js';
new THREE.Scene();
</script></html>""")
    assert "cdn.example" not in page and "import" not in page and "const { OrbitControls: Orbit } = THREE;" in page
    for bad in ("just words", "<body><iframe src=x></iframe></body>", '<meta http-equiv="refresh" content="0;url=//x">',
                "<div>" + "x" * 300_000):
        with pytest.raises(ValueError):
            webapp.tidy(bad)


def test_a_built_page_carries_its_own_policy_before_any_of_its_code():
    page = webapp.page("<!DOCTYPE html><script>mine()</script>", None)
    assert page.index("Content-Security-Policy") < page.index("mine()") and page.count("<!doctype") == 1
