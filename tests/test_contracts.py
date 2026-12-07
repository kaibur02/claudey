"""Spec section 18 control and replay contracts."""
from conftest import LIVE, ORIGIN, run


def settings(owner):
    response = owner.get("/v1/settings")
    return response.headers["etag"], response.json()


def change(owner, body, etag, key):
    headers = owner.headers(key)
    if etag:
        headers["If-Match"] = etag
    return owner.client.patch("/v1/settings", json=body, headers=headers)


FIXTURE = {"schemaVersion": 1, "profile": "Custom", "routes": {"planning": "local.rules"},
           "limits": {"windowSec": 3600, "maxCloudAttempts": 0, "maxConcurrentCloud": 0, "maxWorkerMsPerWindow": 0,
                      "attemptTimeoutMs": 90000, "strict": True}, "allowPaidFallback": False}


def test_settings_fixture_and_preconditions(owner):
    etag, before = settings(owner)
    committed = change(owner, FIXTURE, etag, "s1")
    assert committed.status_code == 200 and committed.json()["revision"] == before["revision"] + 1
    assert committed.headers["etag"] != etag
    replay = change(owner, FIXTURE, etag, "s1")
    assert replay.status_code == 200 and replay.json() == committed.json()
    assert change(owner, {"profile": "Eco"}, etag, "s1").status_code == 409
    stale = change(owner, {"profile": "Eco"}, etag, "s2")
    assert stale.status_code == 412 and stale.json()["revision"] == committed.json()["revision"]
    assert change(owner, {"profile": "Eco"}, None, "s3").status_code == 428
    etag = committed.headers["etag"]
    for index, bad in enumerate(({"nope": 1}, {"limits": {"windowSec": None}}, {"routes": {"planning": "x"}},
                                 {"limits": {"maxCloudAttempts": -1}}, [1])):
        assert change(owner, bad, etag, f"bad{index}").status_code == 422, bad
    merged = change(owner, {"personality": {"calm": 0.9}}, etag, "s4").json()["settings"]
    assert merged["personality"]["calm"] == 0.9 and merged["personality"]["curiosity"] == 0.7
    assert merged["limits"] == before["settings"]["limits"]


def test_replay_is_contiguous_and_resyncs_on_a_new_epoch_or_gap(owner, world):
    snapshot = owner.get("/v1/world").json()
    run(world, 60)
    batch = owner.get(f"/v1/events?epoch={snapshot['epoch']}&afterSeq={snapshot['seq']}").json()
    assert not batch["resync"]
    assert [e["seq"] for e in batch["events"]] == list(range(snapshot["seq"] + 1, snapshot["seq"] + 1 + len(batch["events"])))
    assert owner.get("/v1/events?epoch=old&afterSeq=0").json()["resync"]
    assert owner.get(f"/v1/events?epoch={snapshot['epoch']}&afterSeq=999999").json()["resync"]


def test_live_socket_streams_events_poses_and_presence(owner, world):
    snapshot = owner.get("/v1/world").json()
    with owner.client.websocket_connect(LIVE, headers={"Origin": ORIGIN}) as socket:
        socket.send_json({"type": "subscribe", "epoch": snapshot["epoch"], "afterSeq": snapshot["seq"]})
        socket.send_json({"type": "presence", "tabId": "t1", "visible": True})
        owner.post("/v1/messages", {"body": "hi"})
        seen = set()
        for _ in range(30):
            message = socket.receive_json()
            seen.add(message["type"])
            if {"pose", "events"} <= seen:
                break
        assert {"pose", "events"} <= seen
        assert "t1" in world.presence.leases


def test_mode_commands_are_idempotent(owner, world):
    first = owner.post("/v1/world/stop", key="stop-1").json()
    assert owner.post("/v1/world/stop", key="stop-1").json() == first
    assert owner.get(f"/v1/operations/{first['operationId']}").json()["status"] == "done"
    assert owner.post("/v1/world/mode", {"mode": "resume"}).status_code == 409
    assert owner.post("/v1/world/mode", {"mode": "reset_stop"}).json()["mode"] == "paused"
    assert owner.post("/v1/world/mode", {"mode": "resume"}).json()["mode"] == "running"
