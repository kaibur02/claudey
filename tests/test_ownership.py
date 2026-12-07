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
