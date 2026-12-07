"""Spec section 18, "First runnable slice"."""
import hashlib
import os
import signal
import subprocess
import sys
from pathlib import Path

from conftest import done_projects, run, run_until

CHILD = Path(__file__).parent / "fixtures" / "slice_child.py"


def finished(world):
    run_until(world, lambda: done_projects(world))
    return done_projects(world)[0]


def test_headless_goal_tool_actions_revision_and_digest(world):
    project = finished(world)
    artifact = next(a for a in world.artifacts() if a["id"] == project["artifact_id"])
    content, info = world.tools.document(artifact["id"])
    assert hashlib.sha256(content).hexdigest() == artifact["digest"]
    assert info["revision"] > 1
    assert world.store.one("SELECT COUNT(*) AS n FROM actions WHERE project_id=?", (project["id"],))["n"] == project["cursor"]
    assert all(r["route"] == "local.rules" for r in world.runs(200))
    assert world.store.one("SELECT COUNT(*) AS n FROM reservations")["n"] == 0


def test_kill_between_save_and_delivery_then_one_arrival(tmp_path, make_world):
    home = tmp_path / "crash"
    env = {**os.environ, "CLAUDEY_FAULT": "kill_after_commit:artifact.saved"}
    child = subprocess.run([sys.executable, str(CHILD), str(home), "7"], env=env, timeout=120)
    assert child.returncode == -signal.SIGKILL

    world = make_world(home=home)
    identity, project_id = world.creature["id"], world.state["projectId"]
    saved = world.artifacts()
    assert len(saved) == 1 and saved[0]["revision"] == 1
    assert world.project(project_id)["cursor"] == 1, "cursor advanced in the same transaction as the action"

    run_until(world, lambda: done_projects(world))
    assert done_projects(world)[0]["id"] == project_id
    assert len([a for a in world.artifacts() if a["projectId"] == project_id]) == 1

    cursor = world.snapshot()
    world.presence.heartbeat("tab-one", True)
    world.presence.heartbeat("tab-two", True)
    run(world, 2)
    events = world.events_after(cursor["epoch"], cursor["seq"])["events"]
    assert [e["type"] for e in events].count("visit.arrived") == 1
    assert world.creature["id"] == identity


def test_kill_after_publishing_the_file_leaves_no_half_commit(tmp_path, make_world):
    home = tmp_path / "publish"
    env = {**os.environ, "CLAUDEY_FAULT": "kill_after_publish"}
    child = subprocess.run([sys.executable, str(CHILD), str(home), "7"], env=env, timeout=120)
    assert child.returncode == -signal.SIGKILL
    world = make_world(home=home)
    assert world.artifacts() == []
    assert world.project()["cursor"] == 0
    run_until(world, lambda: done_projects(world))


def test_unread_note_when_he_chose_to_share(make_world):
    world = make_world(seed=7)
    run(world, 3 * 3600)
    notes = [m for m in world.messages()["messages"] if m["role"] == "creature" and m["artifactIds"]]
    assert notes and notes[0]["readAt"] is None
    assert any(a["id"] == notes[0]["artifactIds"][0] for a in world.artifacts())


def test_same_seed_repeats_and_other_seed_differs(make_world):
    def choices(seed):
        world = make_world(seed=seed)
        run(world, 2 * 3600)
        return [(p["tool"], p["subject"], p["title"]) for p in done_projects(world)]

    first = choices(7)
    assert choices(7) == first
    assert choices(8) != first


def test_a_prior_experience_changes_the_choice(make_world):
    plain = make_world(seed=7)
    first = finished(plain)
    other = "notebook" if first["tool"] == "paint" else "paint"

    nudged = make_world(seed=7)
    nudged.memory.add("heard", f"I really love your {other} work", preferences={f"tool:{other}": 1.0})
    identity = nudged.creature["id"]
    second = finished(nudged)
    assert second["tool"] == other
    assert nudged.project(second["id"])["evidence"]["memories"]
    assert nudged.creature["id"] == identity


def test_a_visit_resumes_the_same_step(world):
    run_until(world, lambda: world.state["creature"]["activity"] in ("work", "sit"))
    run(world, 5)
    project = world.project()
    world.presence.heartbeat("tab", True)
    run(world, 1)
    assert world.pose()["gesture"] == "wave"
    run(world, 4)
    assert world.pose()["gesture"] is None
    assert world.project()["id"] == project["id"]
    assert world.pose()["activity"] in ("work", "sit")
    run_until(world, lambda: done_projects(world))
    assert done_projects(world)[0]["id"] == project["id"]
