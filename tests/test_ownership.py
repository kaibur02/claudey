from conftest import run, run_until

from worldd import world as world_module


def test_s09_forgotten_words_do_not_survive_in_derived_writing(world):
    world.post_message("my secret password is marmalade-octopus", [])
    run(world, 6)
    heard = world.memory.recent(1, "heard")[0]["id"]
    from worldd import writing
    _, steps, _ = writing.plan(world.rng("diary"), "diary", world._writing_context())
    world.memory.forget(heard)
    assert "marmalade" not in str(steps) and not world.memory.search("marmalade")


def test_low_disk_freezes_the_world_and_recovers(world, monkeypatch):
    run_until(world, lambda: world.state["projectId"])
    monkeypatch.setattr(world_module, "MIN_FREE_BYTES", 1 << 62)
    frozen = world.state["world_ms"]
    run(world, 60)
    assert world.degraded() == "disk_low" and world.state["world_ms"] == frozen
    world.store.degraded = "disk_full"
    monkeypatch.setattr(world_module, "MIN_FREE_BYTES", 0)
    run(world, 5)
    assert world.degraded() is None and world.state["world_ms"] > frozen


def test_old_memories_are_pruned_by_housekeeping(world, clock):
    world.memory.add("episode", "long ago")
    clock.advance(400 * 86400)
    world.housekeeping()
    assert not world.memory.search("long ago")


def test_a_granted_wish_stops_steering_every_later_choice(make_world):
    from conftest import done_projects, patch

    world = make_world(seed=3)
    patch(world, {"profile": "Creative"})
    world.post_message("please paint me the sea", [])
    run(world, 6)
    assert world.memory.preferences()["subject:sea"] >= 0.6
    run_until(world, lambda: any(p["subject"] == "sea" for p in done_projects(world)), limit=3 * 3600)
    taste = world.memory.preferences()
    assert taste["subject:sea"] <= 0.2 and taste["tool:paint"] <= 0.2


def test_backups_share_files_but_not_with_the_live_store(world):
    from worldd import backup

    run_until(world, lambda: world.artifacts())
    first = backup.create(world)
    world.clock.advance(1)
    second = backup.create(world)
    name = next((first / "objects").iterdir()).name
    assert (first / "objects" / name).stat().st_ino == (second / "objects" / name).stat().st_ino
    assert (first / "objects" / name).stat().st_ino != world.blobs.path(name).stat().st_ino
    for _ in range(8):
        world.clock.advance(1)
        backup.create(world)
    kept = {p.name for b in (world.home / "backups").glob("backup-*") for p in (b / "objects").iterdir()}
    assert {p.name for p in (world.home / "backups" / "pool").iterdir()} == kept
