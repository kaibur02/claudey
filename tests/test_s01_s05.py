import json

from PIL import Image
import io

from conftest import ORIGIN, done_projects, patch, run, run_until


def types(world, since):
    return [e["type"] for e in world.events_after(since["epoch"], since["seq"], 5000)["events"]]


def visit(world, seconds, *tabs):
    for _ in range(int(seconds)):
        for tab in tabs:
            world.presence.heartbeat(tab, True)
        run(world, 1)


def test_s01_progress_while_closed_and_one_greeting_on_return(world):
    visit(world, 20, "a")
    before = world.snapshot()
    world.presence.release("a")
    run(world, 30 * 60)
    assert not world.presence.observed
    assert "artifact.saved" in types(world, before)
    back = world.snapshot()
    visit(world, 10, "a", "b", "c")
    assert types(world, back).count("visit.arrived") == 1
    assert world.snapshot()["seq"] > back["seq"]


def test_s01_hidden_tabs_abrupt_close_and_suspend_release_the_lease(world, clock):
    world.presence.heartbeat("a", True)
    run(world, 1)
    assert world.presence.observed
    world.presence.heartbeat("a", False)  # hidden
    run(world, 6)
    assert not world.presence.observed
    world.presence.heartbeat("a", True)
    run(world, 25)  # no more heartbeats: abrupt close
    assert not world.presence.observed
    world.presence.heartbeat("a", True)
    run(world, 1)
    clock.suspend(3600)
    run(world, 6)
    assert not world.presence.observed


def test_s01_a_quick_reconnect_is_not_a_new_visit(world):
    visit(world, 5, "a")
    since = world.snapshot()
    world.presence.release("a")
    run(world, 2)
    visit(world, 5, "a")
    assert "visit.arrived" not in types(world, since) and "visit.left" not in types(world, since)


def test_s02_restart_keeps_everything_and_off_time_is_skipped(make_world, clock):
    world = make_world()
    run_until(world, lambda: done_projects(world))
    run_until(world, lambda: world.state["projectId"])
    run(world, 30)
    message = world.post_message("hello there", [])
    run(world, 5)
    before = (world.creature, world.artifacts(), world.messages(), world.project(), world.state["decor"])
    ticks, world_ms, home = world.store.tick, world.state["world_ms"], world.home
    world.close()
    clock.advance(10 * 24 * 3600)

    again = make_world(home=home)
    assert (again.creature, again.artifacts(), again.messages(), again.project(), again.state["decor"]) == before
    assert (again.store.tick, again.state["world_ms"]) == (ticks, world_ms)
    assert any(m["id"] == message["id"] for m in again.messages()["messages"])
    assert again.store.one("SELECT COUNT(*) AS n FROM reservations")["n"] == 0


def test_s03_walks_to_the_station_then_visibly_works(world):
    seen = []
    for _ in range(120):
        run(world, 0.5, 0.5)
        pose = world.pose()
        if not seen or seen[-1] != pose["activity"]:
            seen.append(pose["activity"])
        if pose["activity"] in ("work", "sit"):
            break
    assert seen[-2:] == ["walk", pose["activity"]]
    assert pose["station"] == {"work": "easel", "sit": "desk"}[pose["activity"]]
    run(world, 10)
    assert world.artifacts()


def test_s04_two_distinct_projects_with_valid_files(make_world):
    kinds, subjects = set(), set()
    for seed in (1, 2, 3):
        world = make_world(seed=seed)
        run(world, 3 * 3600, 2)
        for project in done_projects(world):
            subjects.add((project["tool"], project["subject"]))
            content, info = world.tools.document(project["artifact_id"])
            kinds.add(info["kind"])
            assert info["project_id"] == project["id"]
            if info["kind"] == "drawing":
                doc = json.loads(content)
                assert sum(len(layer["ops"]) for layer in doc["layers"]) > 5
                image = Image.open(io.BytesIO(world.blobs.read(info["render_digest"])))
                assert image.format == "PNG" and image.size == (800, 600)
            else:
                assert content.decode().startswith("# ") and len(content) > 60
    assert kinds == {"drawing", "note"} and len(subjects) >= 4


def test_s05_a_typed_message_appears_once_and_is_answered(owner, world):
    body = {"body": "I love the stars, could you paint me a night sky?"}
    first = owner.post("/v1/messages", body, key="m1")
    retry = owner.post("/v1/messages", body, key="m1")
    assert first.status_code == retry.status_code == 201 and first.json() == retry.json()
    assert first.json()["status"] == "queued"
    assert owner.post("/v1/messages", {"body": "something else"}, key="m1").status_code == 409
    run(world, 6)
    messages = owner.get("/v1/messages").json()["messages"]
    assert [m["role"] for m in messages] == ["owner", "creature"]
    assert messages[0]["status"] == "answered" and messages[1]["replyTo"] == messages[0]["id"]
    assert owner.get("/v1/world").json()["unread"] == 1
    assert owner.post(f"/v1/messages/{messages[1]['id']}/read").status_code == 200
    assert owner.get("/v1/world").json()["unread"] == 0


def test_s05_feedback_and_wishes_carry_into_later_work(make_world):
    world = make_world(seed=3)
    patch(world, {"profile": "Creative"})
    run_until(world, lambda: done_projects(world))
    world.post_message("please paint me the sea with dots!", [])
    run(world, 10)
    assert world.memory.preferences()["subject:sea"] > 0 and world.memory.preferences()["technique:dots"] > 0
    run_until(world, lambda: any(p["subject"] == "sea" for p in done_projects(world)), limit=3 * 3600)


def test_s05_messages_sent_while_paused_are_deferred_then_answered(world):
    world.pause()
    message = world.post_message("hi", [])
    assert message["status"] == "deferred"
    run(world, 60)
    assert len(world.messages()["messages"]) == 1
    world.resume()
    run(world, 5)
    assert [m["role"] for m in world.messages()["messages"]][:2] == ["owner", "creature"]
