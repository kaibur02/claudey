import os
import sys

import pytest

from conftest import patch, run, run_until
from mocks import ENABLE, adapters
from worldd.broker import ProcessHandle
from worldd.errors import WorldError


def working(world):
    return world.state["creature"]["activity"] in ("work", "sit") and world.project() and world.project()["cursor"] >= 1


def ledger(world):
    return world.store.one("SELECT COUNT(*) AS n FROM reservations")["n"]


def delegated(make_world, launched, **overrides):
    world = make_world(adapters=adapters(launched, **overrides))
    run_until(world, lambda: working(world))
    patch(world, ENABLE)
    return world


def test_s06_route_change_applies_to_the_next_dispatch_with_the_new_revision(make_world):
    launched = []
    world = make_world(adapters=adapters(launched))
    run_until(world, lambda: working(world))
    identity, project = world.creature["id"], world.project()["id"]
    assert not launched
    revision = patch(world, ENABLE)["revision"]
    run_until(world, lambda: launched, limit=60)
    assert world.store.one("SELECT settings_rev FROM jobs")["settings_rev"] == revision
    assert world.pose()["activeRoute"] == "claude"
    patch(world, {"routes": {"creative_design": "local.rules"}})  # a route change lets the job finish
    launched[0].succeed()
    run(world, 1)
    finished = world.project(project)
    assert finished["cursor"] == finished["steps"]  # the delegated answer completes the piece
    assert world.creature["id"] == identity
    assert world.runs(1)[0]["route"] == "mock.task" and world.runs(1)[0]["status"] == "succeeded"


def test_s06_caps_deny_reservations_and_work_carries_on_locally(make_world):
    launched = []
    world = delegated(make_world, launched)
    patch(world, {"limits": {"maxCloudAttempts": 1}})
    run_until(world, lambda: launched, limit=60)
    launched[0].succeed()
    run_until(world, lambda: any("cap_attempts" in r["reason"] for r in world.runs(20)))
    assert len(launched) == 1 and ledger(world) == 1


def test_s06_admission_one_slot_two_contenders_and_uncertain_keeps_it(make_world):
    world = make_world(adapters=adapters([]))
    patch(world, {**ENABLE, "limits": {**ENABLE["limits"], "maxCloudAttempts": 3, "maxConcurrentCloud": 4}})
    adapter = world.broker.adapters["mock.task"]
    for _ in range(2):
        job = world.broker.admit(adapter, "creative_design")
        world.broker.settle(job, {"status": "succeeded"}, 10)
        world.broker.finish(job, "succeeded", "ok")
    third = world.broker.admit(adapter, "creative_design")
    with pytest.raises(WorldError, match="cap"):
        world.broker.admit(adapter, "creative_design")
    world.broker.reconcile()  # lost contact
    assert world.store.one("SELECT state FROM reservations WHERE attempt_id=?", (third["attemptId"],))["state"] == "uncertain"
    assert world.broker.usage_window()["attempts"] == 3
    world.clock.advance(-7200)  # a backwards clock frees nothing
    assert world.broker.usage_window()["attempts"] == 3


def test_s06_runtime_and_concurrency_caps(make_world):
    world = make_world(adapters=adapters([]))
    patch(world, {**ENABLE, "limits": {**ENABLE["limits"], "maxWorkerMsPerWindow": 100_000}})
    adapter = world.broker.adapters["mock.task"]
    world.broker.admit(adapter, "creative_design")
    with pytest.raises(WorldError) as concurrent:
        world.broker.admit(adapter, "creative_design")
    assert concurrent.value.code == "cap_concurrency"
    patch(world, {"limits": {"maxConcurrentCloud": 4}})
    with pytest.raises(WorldError) as runtime:
        world.broker.admit(adapter, "creative_design")
    assert runtime.value.code == "cap_runtime"


def test_s07_fresh_install_makes_zero_provider_calls(world):
    run(world, 3 * 3600, 2)
    assert ledger(world) == 0 and {r["route"] for r in world.runs(200)} == {"local.rules"}
    cloud = [p for p in world.broker.describe() if p["id"] != "local.rules"]
    assert cloud and not any(p["available"] for p in cloud)
    assert all(a.status() == "not_set_up" for a in world.broker.adapters.values() if a.id != "local.rules")


@pytest.mark.parametrize("state", ["auth_expired", "quota_exhausted"])
def test_s07_expired_login_or_quota_degrades_locally_with_a_reason(make_world, state):
    launched = []
    world = delegated(make_world, launched, status=lambda: state)
    cursor = world.project()["cursor"]
    run(world, 20)
    assert not launched and ledger(world) == 0
    assert world.project() is None or world.project()["cursor"] > cursor
    assert any(state in r["reason"] and r["route"] == "local.rules" for r in world.runs(10))


@pytest.mark.parametrize("overrides,reason", [({"billing": "paid"}, "paid_route_not_allowed"),
                                              ({"bounded": False}, "unbounded_in_strict_mode")])
def test_s07_no_paid_or_unbounded_path_opens(make_world, overrides, reason):
    launched = []
    world = delegated(make_world, launched, **overrides)
    run(world, 20)
    assert not launched and any(reason in r["reason"] for r in world.runs(10))


def test_s07_missing_usage_fields_stay_unknown(make_world):
    launched = []
    world = delegated(make_world, launched)
    run_until(world, lambda: launched, limit=60)
    launched[0].succeed()
    run(world, 1)
    usage = next(r for r in world.runs(10) if r["route"] == "mock.task")["usage"]
    assert usage["inputTokens"] is None and usage["costSource"] == "unknown"


def test_s07_malformed_output_and_disallowed_actions_change_nothing(make_world):
    launched = []
    world = delegated(make_world, launched)
    run_until(world, lambda: launched, limit=60)
    revisions = [a["revision"] for a in world.artifacts()]
    launched[0].succeed(actions=[{"type": "paint.new_canvas", "args": {"title": "sneaky"}}])
    world._collect_jobs()
    assert [a["revision"] for a in world.artifacts()] == revisions
    assert world.runs(1)[0]["status"] == "failed" and world.runs(1)[0]["reason"] == "capability_denied"


def test_s07_a_stuck_attempt_times_out_and_keeps_its_reservation(make_world):
    launched = []
    world = delegated(make_world, launched)
    run_until(world, lambda: launched, limit=60)
    run(world, 95)
    assert launched[0].cancelled
    assert world.store.one("SELECT state FROM reservations ORDER BY rowid LIMIT 1")["state"] == "uncertain"


def test_s08_a_run_can_be_inspected(owner, world):
    run_until(world, lambda: working(world))
    entry = owner.get("/v1/runs").json()["runs"][0]
    assert {"role", "route", "reason", "status", "durationMs", "usage"} <= entry.keys()
    assert entry["usage"]["costSource"] == "local"


def test_s08_pause_freezes_ticks_and_dispatch(world):
    run_until(world, lambda: working(world))
    world.pause()
    frozen = (world.store.tick, world.state["world_ms"], world.project()["cursor"], len(world.runs(200)))
    run(world, 3600, 5)
    assert (world.store.tick, world.state["world_ms"], world.project()["cursor"], len(world.runs(200))) == frozen
    world.resume()
    run(world, 30)
    assert world.store.tick > frozen[0]


@pytest.mark.parametrize("control", ["pause", "stop"])
def test_s08_late_results_are_fenced(make_world, control):
    launched = []
    world = delegated(make_world, launched)
    run_until(world, lambda: launched, limit=60)
    job = next(j for _, j in world.broker.handles.values())
    revisions = [a["revision"] for a in world.artifacts()]
    getattr(world, control)()
    assert launched[0].cancelled
    with pytest.raises(WorldError) as late:
        world._commit_delegated(job, world.project(), {"actions": [
            {"type": "paint.add_layer", "args": {"name": "late"}} if world.project()["tool"] == "paint"
            else {"type": "notebook.write", "args": {"text": "late"}}]})
    assert late.value.code == "fenced"
    assert [a["revision"] for a in world.artifacts()] == revisions


def test_s08_revoking_permission_cancels_now(make_world):
    launched = []
    world = delegated(make_world, launched)
    run_until(world, lambda: launched, limit=60)
    patch(world, {"limits": {"maxCloudAttempts": 0}})
    assert launched[0].cancelled and not world.broker.handles


def test_s08_stop_reaps_worker_processes_and_latches_across_restart(make_world):
    handles = []

    def launch(request):
        script = "import subprocess,time; subprocess.Popen(['sleep','300']); time.sleep(300)"
        handles.append(ProcessHandle([sys.executable, "-c", script], request))
        return handles[-1]

    world = delegated(make_world, [], launch=launch)
    run_until(world, lambda: handles, limit=60)
    group = handles[0].process.pid
    world.clock.advance(0.5)
    import time
    time.sleep(0.5)
    world.stop()
    assert handles[0].process.poll() is not None
    time.sleep(0.2)
    assert not [p for p in os.listdir("/proc") if p.isdigit() and _group(p) == group and _state(p) != "Z"]
    home = world.home
    world.close()
    again = make_world(home=home)
    assert again.mode == "stopped"
    with pytest.raises(WorldError):
        again.resume()
    with pytest.raises(WorldError):
        again.pause()
    assert again.reset_stop()["mode"] == "paused"
    assert again.resume()["mode"] == "running"


def _stat(pid):
    try:
        return open(f"/proc/{pid}/stat").read().rsplit(")", 1)[1].split()
    except OSError:
        return ["X", "0", "0"]


def _state(pid):
    return _stat(pid)[0]


def _group(pid):
    return int(_stat(pid)[2])
