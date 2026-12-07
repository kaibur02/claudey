import hashlib
import io
import zipfile

import pytest
from starlette.websockets import WebSocketDisconnect

from conftest import LIVE, ORIGIN, done_projects, patch, run, run_until
from mocks import ENABLE, adapters
from worldd import backup
from worldd.errors import WorldError


def test_s09_backup_restores_into_a_fresh_profile(make_world, tmp_path, clock):
    world = make_world()
    run_until(world, lambda: len(done_projects(world)) >= 2)
    saved = backup.create(world)
    expected = (world.creature, world.artifacts(), world.messages(), world.settings.rev)
    old_epoch = world.store.meta("epoch")
    backup.restore(saved, tmp_path / "restored", clock)
    restored = make_world(home=tmp_path / "restored")
    assert (restored.creature, restored.artifacts(), restored.messages(), restored.settings.rev) == expected
    for artifact in restored.artifacts():
        assert hashlib.sha256(restored.tools.document(artifact["id"])[0]).hexdigest() == artifact["digest"]
    assert restored.mode == "stopped"
    assert restored.events_after(old_epoch, 0)["resync"]
    with pytest.raises(WorldError):
        backup.restore(saved, tmp_path / "restored", clock)


def test_s09_damaged_backups_are_refused(world, tmp_path, clock):
    run_until(world, lambda: world.artifacts())
    saved = backup.create(world)
    victim = next((saved / "objects").iterdir())
    victim.write_bytes(b"tampered")
    with pytest.raises(WorldError, match="damaged"):
        backup.restore(saved, tmp_path / "nope", clock)
    assert not (tmp_path / "nope").exists()


def test_s09_rotation_keeps_seven(world):
    for _ in range(10):
        world.clock.advance(1)
        backup.create(world)
    assert len(list((world.home / "backups").glob("backup-*"))) == 7


def test_s09_restore_cannot_reset_a_budget_or_replay_a_job(make_world, tmp_path, clock):
    launched = []
    world = make_world(adapters=adapters(launched))
    run_until(world, lambda: world.artifacts())
    patch(world, ENABLE)
    run_until(world, lambda: launched, limit=120)
    saved = backup.create(world)
    backup.restore(saved, tmp_path / "restored", clock)
    relaunched = []
    restored = make_world(home=tmp_path / "restored", adapters=adapters(relaunched))
    restored.reset_stop()
    restored.resume()
    run(restored, 600)
    assert not relaunched
    assert restored.store.one("SELECT status FROM jobs")["status"] == "outcome_unknown"
    with pytest.raises(WorldError) as held:
        restored.broker.admit(restored.broker.adapters["mock.task"], "creative_design")
    assert held.value.code == "held_after_restore"


def test_s09_forgetting_removes_retrieval_preferences_and_summaries(world):
    source = world.memory.add("heard", "my favourite is the purple zeppelin", preferences={"subject:night": 0.6})
    summary = world.memory.add("reflection", "They keep mentioning a zeppelin", sources=[source])
    nested = world.memory.add("reflection", "zeppelin again", sources=[summary])
    keep = world.memory.add("episode", "I painted a meadow")
    assert len(world.memory.search("zeppelin")) == 3
    assert set(world.memory.forget(source)) == {source, summary, nested}
    assert world.memory.search("zeppelin") == []
    assert "subject:night" not in world.memory.preferences()
    assert [m["id"] for m in world.memory.recent()] == [keep]


@pytest.mark.parametrize("action", [
    {"type": "shell.run", "args": {"cmd": "rm -rf ~"}},
    {"type": "paint.add_strokes", "args": {"strokes": [{"points": [[5, 5]], "color": "#000000"}]}},
    {"type": "paint.add_strokes", "args": {"strokes": [{"points": [[0, 0]], "color": "url(http://x)"}]}},
    {"type": "paint.new_canvas", "args": {"title": "x", "path": "/etc/passwd"}},
    {"type": "notebook.write", "args": {"text": "a" * 5000}},
    {"type": "notebook.write", "targetId": "../../etc/passwd", "args": {"text": "x"}},
])
def test_s10_invalid_actions_have_no_effect(world, action):
    with pytest.raises(WorldError):
        world.tools.apply({"actionId": "evil", **action})
    assert world.artifacts() == [] and world.store.one("SELECT COUNT(*) AS n FROM actions")["n"] == 0


def test_s10_stale_revision_and_reused_action_id(world):
    made = world.tools.apply({"actionId": "a", "type": "notebook.new", "args": {"title": "t"}})
    write = {"actionId": "b", "type": "notebook.write", "targetId": made["artifactId"], "expectedRevision": 1,
             "args": {"text": "one"}}
    first = world.tools.apply(write)
    assert world.tools.apply(write) == first
    with pytest.raises(WorldError, match="different payload"):
        world.tools.apply({**write, "args": {"text": "two"}})
    with pytest.raises(WorldError, match="changed"):
        world.tools.apply({**write, "actionId": "c"})


def test_s10_hostile_titles_become_safe_files(owner, world):
    made = world.tools.apply({"actionId": "a", "type": "notebook.new",
                              "args": {"title": '../../<script>alert(1)</script>"\r\nX: y'}})
    response = owner.get(f"/v1/artifacts/{made['artifactId']}/download")
    disposition = response.headers["content-disposition"]
    assert disposition.startswith('attachment; filename="script-alert-1-script-x-y.md"')
    assert response.headers["x-content-type-options"] == "nosniff"
    archive = zipfile.ZipFile(io.BytesIO(owner.get(f"/v1/export?ids={made['artifactId']}").content))
    assert all(".." not in n and not n.startswith("/") for n in archive.namelist())
    assert owner.get("/v1/artifacts/../../admin.token/download").status_code in (404, 200)
    assert owner.get(f"/v1/artifacts/{made['artifactId']}/download?format=exe").status_code == 422


PROTECTED = ["/v1/world", "/v1/settings", "/v1/messages", "/v1/artifacts", "/v1/runs", "/v1/memories", "/v1/status",
             "/v1/providers", "/v1/export?ids=x"]


def test_s10_strangers_get_nothing(api):
    _, client, _ = api
    for url in PROTECTED:
        assert client.get(url).status_code == 401, url
    assert client.post("/v1/world/stop", headers={"Origin": ORIGIN, "Idempotency-Key": "x"}).status_code == 401
    assert client.get("/v1/session").json() == {"authenticated": False, "csrf": None}
    assert client.get("/healthz").json() == {"ready": True}
    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect(LIVE, headers={"Origin": ORIGIN}) as socket:
            socket.receive_json()


def test_s10_cross_origin_bad_host_and_missing_csrf_are_rejected(owner, world):
    client = owner.client
    evil = {**owner.headers(), "Origin": "http://evil.example"}
    assert client.post("/v1/world/stop", headers=evil).status_code == 403
    assert client.get("/v1/world", headers={"Origin": "http://evil.example"}).status_code == 403
    assert client.get("/v1/world", headers={"Host": "attacker.example:8787"}).status_code == 421
    assert client.post("/v1/world/stop", headers={"Idempotency-Key": "k"}).status_code == 403
    assert client.post("/v1/world/stop", headers={**owner.headers(), "X-CSRF-Token": "guess"}).status_code == 403
    assert client.post("/v1/auth/session", json={"code": "AAAA-AAAA"}).status_code == 403
    assert world.mode == "running"
    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect(LIVE, headers={"Origin": "http://evil.example"}) as socket:
            socket.receive_json()
    assert owner.post("/v1/messages", {"body": "x" * 100_000}).status_code == 413


def test_s10_codes_are_single_use_expire_and_lock_out(api, clock):
    app, client, codes = api
    auth = app.state.auth
    exchange = lambda code: client.post("/v1/auth/session", json={"code": code}, headers={"Origin": ORIGIN}).status_code
    code = auth.new_code()
    assert exchange(code) == 200 and exchange(code) == 401
    old = auth.new_code()
    clock.advance(301)
    assert exchange(old) == 401
    good = auth.new_code()
    for _ in range(5):
        exchange("WRONG-ONE")
    assert exchange(good) == 401
    cookie = client.post("/v1/auth/session", json={"code": auth.new_code()}, headers={"Origin": ORIGIN}).headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=strict" in cookie and "domain=" not in cookie


def test_s10_secrets_are_private_files_and_never_served(owner, world):
    assert (world.home / "admin.token").stat().st_mode & 0o777 == 0o600
    assert (world.home / "world.db").stat().st_mode & 0o777 == 0o600
    token = (world.home / "admin.token").read_text()
    for url in PROTECTED[:-1]:
        assert token not in owner.get(url).text
