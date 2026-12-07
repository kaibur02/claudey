"""Provider adapters against stand-in programs. Nothing here runs or contacts a real provider."""
import json
import os
import stat
import sys
import time
from pathlib import Path

import pytest

from conftest import patch, run, run_until
from worldd import providers, qualify
from worldd.broker import default_adapters
from worldd.contracts import ACTION_ARGS

PAINTING = {"shapes": [{"kind": "ellipse", "points": [[0.2, 0.2], [1.4, 0.6]], "color": "#FF9E77", "opacity": 1}],
            "strokes": [{"points": [[0.1, 0.1], [0.5, 0.5]], "color": "#453F90", "width": 0.01, "opacity": 1}]}


def request(tool="paint"):
    return {"deadlineMs": 5000, "context": {"tool": tool, "title": "Soft Hill", "subject": "hills",
                                            "kind": "a small poem", "palette": ["#FF9E77"]}}


def stand_in(tmp_path: Path, body: str) -> str:
    script = tmp_path / "fake-cli"
    script.write_text(f"#!{sys.executable}\nimport sys, os, json\n{body}\n")
    script.chmod(script.stat().st_mode | stat.S_IEXEC)
    return str(script)


def finish(handle, limit=10.0):
    end = time.monotonic() + limit
    while (result := handle.poll()) is None:
        assert time.monotonic() < end
        time.sleep(0.02)
    return result


def claude_says(answer, **extra) -> str:
    record = {"type": "result", "is_error": False, "structured_output": answer, **extra}
    return f"print({json.dumps(json.dumps(record))})"


CODEX = "\n".join(f"print({json.dumps(json.dumps(event))})" for event in (
    {"type": "item.completed", "item": {"type": "agent_message", "text": json.dumps({"text": "a poem"})}},
    {"type": "turn.completed", "usage": {"input_tokens": 12, "output_tokens": 3}}))


def test_each_format_becomes_typed_actions(tmp_path):
    claude = providers.PROVIDERS["claude"]
    binary = stand_in(tmp_path, claude_says(PAINTING, usage={"input_tokens": 5, "output_tokens": 7}, total_cost_usd=0.002))
    result = finish(providers.run(claude, binary, "", request()))
    assert result["status"] == "succeeded" and result["usage"]["outputTokens"] == 7
    assert result["usage"]["costSource"] == "provider_estimate"
    assert [a["type"] for a in result["actions"]] == ["paint.add_shapes", "paint.add_strokes"]
    assert result["actions"][0]["args"]["shapes"][0]["points"][1] == [1.0, 0.6]  # clamped onto the canvas

    result = finish(providers.run(providers.PROVIDERS["codex"], stand_in(tmp_path, CODEX), "", request("notebook")))
    assert result["actions"] == [{"type": "notebook.write", "args": {"text": "a poem"}}]
    assert result["usage"]["inputTokens"] == 12 and result["usage"]["costMicros"] is None


@pytest.mark.parametrize("body, reason", [
    ("print('not json')", "malformed_output"),
    ("print(json.dumps({'unexpected': 'protocol'}))", "malformed_output"),
    ("print(json.dumps({'structured_output': {'wrong': 1}}))", "malformed_output"),
    ("sys.exit('Error: usage limit reached')", "quota_exhausted"),
    ("sys.exit('Please log in first')", "auth_expired"),
    ("sys.exit(3)", "upstream_error"),
    ("print(json.dumps({'is_error': True, 'result': 'Overloaded', 'session_id': 'a-429-401'}))", "upstream_error"),
])
def test_failures_are_named_and_usage_stays_unknown(tmp_path, body, reason):
    result = finish(providers.run(providers.PROVIDERS["claude"], stand_in(tmp_path, body), "", request("notebook")))
    assert result["status"] == "failed" and result["reason"] == reason
    assert result["usage"]["inputTokens"] is None


def test_cancel_kills_the_job_and_removes_its_scratch_directory(tmp_path):
    binary = stand_in(tmp_path, f"open({str(tmp_path / 'where')!r}, 'w').write(os.getcwd())\nimport time; time.sleep(60)")
    handle = providers.run(providers.PROVIDERS["claude"], binary, "", request())
    while not (tmp_path / "where").exists() or not (tmp_path / "where").read_text():
        time.sleep(0.02)
    scratch = Path((tmp_path / "where").read_text())
    handle.cancel()
    assert handle.process.returncode is not None and not scratch.exists()


def test_a_job_sees_no_secrets_and_no_tools(tmp_path, monkeypatch):
    for key in ("ANTHROPIC_API_KEY", "OPENAI_API_KEY", "GEMINI_API_KEY"):
        monkeypatch.setenv(key, "secret")
    for provider in providers.PROVIDERS.values():
        assert "secret" not in providers.environment(provider, "/some/home").values()
        argv, _ = providers.command(provider, provider.binary, request(), tmp_path)
        assert not any("dangerously" in a for a in argv) and "--bare" not in argv
        assert "omarchy" not in argv[0]  # never the account dispatcher, which can delete itself
    argv, _ = providers.command(providers.PROVIDERS["claude"], "claude", request(), tmp_path)
    assert argv[argv.index("--tools") + 1] == ""


def qualify_with(tmp_path, home, monkeypatch, binary, answers):
    fake = providers.Provider("claude", "claude.task", "claude", "Claude", binary, "CLAUDE_CONFIG_DIR")
    monkeypatch.setitem(providers.PROVIDERS, "claude", fake)
    monkeypatch.setattr(providers, "account_home", lambda p: "")
    replies = iter(answers)
    return qualify.main(home, "test", "claude", ask=lambda _: next(replies), say=lambda _: None)


def signed_in(method="claude.ai"):
    status = json.dumps({"loggedIn": True, "authMethod": method, "apiProvider": "firstParty"})
    return ("if '--version' in sys.argv: print('1.0 (stand-in)'); sys.exit()\n"
            f"if sys.argv[1] == 'auth': print({status!r}); sys.exit()\n")


def cli(tmp_path, answer):
    return stand_in(tmp_path, signed_in() + claude_says(answer))


def test_an_api_key_sign_in_is_refused_before_anything_is_sent(tmp_path, monkeypatch):
    binary = stand_in(tmp_path, signed_in("api_key") + f"open({str(tmp_path / 'sent')!r}, 'w')")
    assert qualify_with(tmp_path, tmp_path / "data", monkeypatch, binary, []) == 1
    assert not (tmp_path / "sent").exists()


def test_one_sloppy_item_does_not_lose_the_picture():
    line = [[0, 0], [1, 1]]
    answer = {"shapes": [{"kind": "rect", "points": line, "color": "#fff"},
                         {"kind": "rect", "points": line, "color": "coral"},
                         {"kind": "polygon", "points": line, "color": "#000000"}],
              "strokes": [{"points": [], "color": "#000000"}, {"points": line, "color": "453F90"}]}
    shapes, strokes = providers.actions_from(request(), answer)
    assert [s["color"] for s in shapes["args"]["shapes"]] == ["#ffffff"]
    assert [s["color"] for s in strokes["args"]["strokes"]] == ["#453F90"]
    for action in (shapes, strokes):
        ACTION_ARGS[action["type"]].model_validate(action["args"])


def test_nothing_is_sent_without_consent(tmp_path, monkeypatch):
    binary = stand_in(tmp_path, signed_in() + f"open({str(tmp_path / 'sent')!r}, 'w')")
    for answers in (["n"], ["y", "n"]):
        assert qualify_with(tmp_path, tmp_path / "data", monkeypatch, binary, answers) == 1
    assert not (tmp_path / "sent").exists()
    assert providers.Registry(tmp_path / "data").status(providers.PROVIDERS["claude"]) == "not_set_up"


def test_a_checked_route_turns_itself_off_when_the_program_changes(tmp_path, monkeypatch):
    home = tmp_path / "data"
    binary = cli(tmp_path, PAINTING)
    assert qualify_with(tmp_path, home, monkeypatch, binary, ["y", "y"]) == 0
    registry, claude = providers.Registry(home), providers.PROVIDERS["claude"]
    assert registry.status(claude) == "ok" and (home / "providers.json").stat().st_mode & 0o777 == 0o600
    registry.note_failure("claude", "quota_exhausted")
    assert registry.status(claude) == "quota_exhausted"
    os.utime(binary, ns=(1, 1))
    assert registry.status(claude) == "version_changed"


def test_one_job_paints_the_whole_picture(tmp_path, monkeypatch, make_world):
    home = tmp_path / "data"
    assert qualify_with(tmp_path, home, monkeypatch, cli(tmp_path, {**PAINTING, "text": "hi"}), ["y", "y"]) == 0
    routes = default_adapters(home)
    world = make_world(adapters=routes)
    patch(world, {"routes": {"creative_design": "claude.task"},
                  "limits": {"strict": False, "onlyWhileWatched": False, "maxCloudAttempts": 5, "maxConcurrentCloud": 1,
                             "maxWorkerMsPerWindow": 3_600_000}})

    def delegated_piece():
        run(world, 1)
        time.sleep(0.02)
        return world.store.one("SELECT 1 FROM jobs WHERE status='succeeded'")

    run_until(world, delegated_piece, limit=4 * 3600)
    job = world.store.one("SELECT * FROM jobs WHERE status='succeeded'")
    project = world.project(job["project_id"])
    assert project["cursor"] == project["steps"]
    assert world.store.one("SELECT COUNT(*) AS n FROM jobs WHERE project_id=?", (project["id"],))["n"] == 1


def test_strict_mode_keeps_unbounded_subscription_routes_off(tmp_path, monkeypatch, make_world):
    world = make_world()
    claude = world.broker.adapters["claude.task"]
    claude.status = lambda: "ok"
    assert world.broker.refusal(claude, "creative_design") == "unbounded_in_strict_mode"
    assert world.broker.refusal(claude, "dialogue") == "unsupported_role"
