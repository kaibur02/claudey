"""Chat routes against stand-ins on loopback. Nothing here contacts Anthropic or OpenAI."""
import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa

from conftest import patch, run
from mocks import Mock
from worldd import backup, chat, chatgpt, haiku, providers, qualify
from worldd.broker import Adapter, default_adapters
from worldd.secrets_store import Secrets


@pytest.fixture
def server():
    """A tiny HTTP server whose answers each test scripts: script[path] = (status, content-type, body)."""
    script, seen = {}, []

    class Handler(BaseHTTPRequestHandler):
        def _answer(self):
            body = self.rfile.read(int(self.headers.get("Content-Length", 0) or 0))
            seen.append((self.path, {k.lower(): v for k, v in self.headers.items()}, body.decode()))
            status, kind, answer = script.get(self.path.split("?")[0], (404, "application/json", "{}"))
            self.send_response(status)
            self.send_header("Content-Type", kind)
            self.end_headers()
            self.wfile.write(answer.encode())

        do_GET = do_POST = _answer

        def log_message(self, *args):
            pass

    httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{httpd.server_port}", script, seen
    httpd.shutdown()
    httpd.server_close()


TURNS = [{"role": "user", "content": "hello"}]


def message(stop="end_turn", content=None):
    return json.dumps({"id": "msg_1", "type": "message", "role": "assistant", "model": haiku.MODEL,
                       "content": content if content is not None else [
                           {"type": "thinking", "thinking": "", "signature": "x"}, {"type": "text", "text": "Hi there!"}],
                       "stop_reason": stop, "stop_sequence": None,
                       "usage": {"input_tokens": 200, "output_tokens": 20}})


def test_haiku_reads_the_text_and_prices_the_call(server, monkeypatch):
    base, script, seen = server
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-someone-elses")
    monkeypatch.setenv("ANTHROPIC_AUTH_TOKEN", "another-sign-in")
    script["/v1/messages"] = (200, "application/json", message())
    result = haiku.reply("sk-test", "be a pet", TURNS, 5, base=base)
    assert result["status"] == "succeeded" and result["text"] == "Hi there!"
    assert result["usage"]["costMicros"] == 30
    sent = json.loads(seen[0][2])
    assert sent["model"] == "claude-haiku-5-5" and sent["output_config"] == {"effort": "low"}
    assert "temperature" not in sent
    credentials = [v for k, v in seen[0][1].items() if k in ("authorization", "x-api-key")]
    assert credentials == ["Bearer sk-test"]  # how this SDK sends a key, and only the one Claudey was given
    assert haiku.worst_case_micros(len(seen[0][2])) >= result["usage"]["costMicros"]


@pytest.mark.parametrize("status, body, reason", [
    (401, {"type": "error", "error": {"type": "authentication_error", "message": "bad key"}}, "auth_expired"),
    (429, {"type": "error", "error": {"type": "rate_limit_error", "message": "slow"}}, "quota_exhausted"),
    (400, {"type": "error", "error": {"type": "invalid_request_error", "message": "Your credit balance is too low"}},
     "quota_exhausted"),
    (500, {"type": "error", "error": {"type": "api_error", "message": "oops"}}, "upstream_error"),
])
def test_haiku_failures_are_named_and_not_retried(server, status, body, reason):
    base, script, seen = server
    script["/v1/messages"] = (status, "application/json", json.dumps(body))
    assert haiku.reply("k", "i", TURNS, 5, base=base)["reason"] == reason and len(seen) == 1


def test_haiku_refusal_is_not_shown(server):
    base, script, _ = server
    script["/v1/messages"] = (200, "application/json", message("refusal", []))
    assert haiku.reply("k", "i", TURNS, 5, base=base)["reason"] == "refusal"


def sse(*events):
    return "".join(f"event: {e['type']}\ndata: {json.dumps(e)}\n\n" for e in events)


def signed_in(tmp_path, expires_in=3600) -> Secrets:
    store = Secrets(tmp_path / "secrets")
    store.save("chatgpt", {"clientId": "oaiapp_1", "accessToken": "at-1", "refreshToken": "rt-1",
                           "expiresAt": time.time() + expires_in, "scopes": [chatgpt.PLAN_SCOPE]})
    return store


DELTAS = ({"type": "response.output_text.delta", "delta": "Hi "}, {"type": "response.output_text.delta", "delta": "you!"})


def test_chatgpt_streams_a_reply_with_only_supported_fields(server, tmp_path):
    base, script, seen = server
    done = {"type": "response.completed", "response": {"usage": {"input_tokens": 9, "output_tokens": 3}}}
    script["/v1/responses"] = (200, "text/event-stream", sse(*DELTAS, done))
    result = chatgpt.reply(signed_in(tmp_path), "m1", "be a pet", TURNS, 5, api=f"{base}/v1")
    assert result["text"] == "Hi you!" and result["usage"]["outputTokens"] == 3
    assert sorted(json.loads(seen[0][2])) == ["input", "instructions", "model", "store", "stream", "text"]
    assert seen[0][1]["accept"] == "text/event-stream"


@pytest.mark.parametrize("status, kind, body, reason", [
    (200, "text/event-stream", sse(*DELTAS), "stream_ended_early"),
    (200, "text/event-stream", sse({"type": "response.failed", "response": {
        "error": {"code": "subscription_sharing_usage_limit_exceeded"}}}), "quota_exhausted"),
    (403, "application/json", json.dumps({"error": {"code": "subscription_sharing_user_not_eligible"}}), "not_eligible"),
    (429, "application/json", json.dumps({"error": {"code": "subscription_sharing_usage_limit_exceeded"}}), "quota_exhausted"),
    (503, "application/json", json.dumps({"detail": "routing unavailable"}), "upstream_error"),
])
def test_chatgpt_failures(server, tmp_path, status, kind, body, reason):
    base, script, _ = server
    script["/v1/responses"] = (status, kind, body)
    result = chatgpt.reply(signed_in(tmp_path), "m1", "i", TURNS, 5, api=f"{base}/v1")
    assert result["status"] != "succeeded" and result["reason"] == reason


def test_an_expiring_token_is_refreshed_once_and_the_new_one_kept(server, tmp_path):
    base, script, seen = server
    script["/token"] = (200, "application/json", json.dumps(
        {"access_token": "at-2", "refresh_token": "rt-2", "expires_in": 3600}))
    store = signed_in(tmp_path, expires_in=10)
    got = []
    threads = [threading.Thread(target=lambda: got.append(chatgpt.access_token(store, f"{base}/token"))) for _ in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert got == ["at-2"] * 4 and len(seen) == 1  # a rotating token must not be spent twice
    assert store.load("chatgpt")["refreshToken"] == "rt-2"
    assert store.path("chatgpt").stat().st_mode & 0o777 == 0o600


def test_a_dead_refresh_token_means_signed_out(server, tmp_path):
    base, script, _ = server
    script["/token"] = (400, "application/json", json.dumps({"error": "invalid_grant"}))
    with pytest.raises(chatgpt.SignInError, match="auth_expired"):
        chatgpt.access_token(signed_in(tmp_path, expires_in=0), f"{base}/token")


def test_id_token_must_match_this_attempt():
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    keys = {"keys": [{**json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(key.public_key())), "kid": "k1"}]}

    def token(**claims):
        now = int(time.time())
        body = {"iss": chatgpt.ISSUER, "aud": "oaiapp_1", "sub": "u1", "iat": now, "exp": now + 60, "nonce": "n1", **claims}
        return jwt.encode(body, key, algorithm="RS256", headers={"kid": "k1"})

    assert chatgpt.verify_id_token(token(), keys, "oaiapp_1", "n1")["sub"] == "u1"
    for bad in (token(nonce="other"), token(aud="someone"), token(iss="https://evil.example"), token(exp=1)):
        with pytest.raises(Exception):
            chatgpt.verify_id_token(bad, keys, "oaiapp_1", "n1")


def test_context_is_small_and_starts_with_the_owner():
    history = [{"role": "creature" if i % 2 == 0 else "owner", "body": "word " * 600} for i in range(30)]
    instructions, turns = chat.build_context(name="Claudey", doing="napping", last_work=None, manner="Your nature: warm.",
                                             memories=["I painted a hill."], history=history)
    assert turns[0]["role"] == "user" and "I painted a hill." in instructions
    assert len(json.dumps([instructions, turns]).encode()) <= chat.MAX_CONTEXT_BYTES
    assert chat.tidy("**Hello**\x07 `you`" + " x" * 600).startswith("Hello you") and len(chat.tidy("a " * 900)) <= 601


# --- inside the world --------------------------------------------------------------------------------

def talking(make_world, launched, billing="subscription", bounded=True, price=None, home=None):
    def start(request):
        launched.append(Mock(request))
        return launched[-1]

    route = Adapter("mock.chat", "openai", "inference", ("dialogue",), "Mock chat", billing, bounded,
                    launch=start, price=price)
    world = make_world(adapters=default_adapters() + [route], **({"home": home} if home else {}))
    patch(world, {"routes": {"dialogue": "mock.chat"}})
    return world


def replies(world):
    return [m["body"] for m in world.messages()["messages"] if m["role"] == "creature" and m["replyTo"]]


def answer(handle, text, commands=()):
    handle.result = {"status": "succeeded", "text": json.dumps({"reply": text, "commands": list(commands)})}


def test_a_model_writes_the_words_and_learning_stays_local(make_world):
    launched = []
    world = talking(make_world, launched)
    world.post_message("I love your flowers, please paint more!", [])
    run(world, 3)
    assert len(launched) == 1 and not replies(world)
    assert world.pose()["activeRoute"] == "openai"
    run(world, 3)
    assert len(launched) == 1  # waiting, not asking again
    answer(launched[0], "**Yay!** More flowers it is.")
    run(world, 2)
    assert replies(world) == ["Yay! More flowers it is."]
    assert world.memory.preferences().get("subject:flowers", 0) > 0
    assert world.broker.usage_window()["attempts"] == 0 and world.broker.usage_window()["chatCalls"] == 1
    shown = next(r["sent"] for r in world.runs(20) if r["route"] == "mock.chat")
    assert shown["categories"] == ["conversation", "current_activity", "shared_memories", "personality_and_mood"] and shown["bytes"] > 0
    assert all(r["sent"] is None for r in world.runs(20) if r["route"] == "local.rules")


def test_a_slow_model_gets_a_local_reply_and_its_late_answer_is_dropped(make_world):
    launched = []
    world = talking(make_world, launched)
    world.post_message("hello", [])
    run(world, 3)
    run(world, chat.CHAT_TIMEOUT_MS / 1000 + 2)
    assert launched[0].cancelled and len(replies(world)) == 1
    answer(launched[0], "too late")
    run(world, 5)
    assert len(replies(world)) == 1 and "too late" not in replies(world)[0]


def test_stop_and_restart_never_leave_a_message_hanging_or_ask_twice(make_world, tmp_path):
    launched = []
    world = talking(make_world, launched, home=tmp_path / "w")
    world.post_message("hello", [])
    run(world, 3)
    world.close()  # the job's outcome is unknown
    again = []
    world = talking(make_world, again, home=tmp_path / "w")
    run(world, 5)
    assert not again and len(replies(world)) == 1


def test_the_paid_gate_and_the_daily_ceiling(make_world):
    launched = []
    world = talking(make_world, launched, billing="paid", price=lambda size: 100)
    assert world.broker.chat_state()["blocked"] == "paid_route_not_allowed"
    patch(world, {"allowPaidFallback": True, "limits": {"maxPaidMicrosPerDay": 150}})
    for text in ("one", "two"):
        world.post_message(text, [])
        run(world, 3)
        if launched:
            launched[0].result = {"status": "succeeded", "text": '{"reply": "ok"}', "usage": {"costMicros": 60}}
        run(world, 3)
    assert len(launched) == 1 and len(replies(world)) == 2  # the second would pass the ceiling
    assert world.broker.usage_window()["paidMicrosToday"] == 60
    assert any("cap_spend" in r["reason"] for r in world.runs(10))


def test_strict_mode_keeps_the_chatgpt_route_off(make_world):
    world = make_world()
    route = world.broker.adapters["chatgpt.chat"]
    route.status = lambda: "ok"
    assert world.broker.refusal(route, "dialogue") == "unbounded_in_strict_mode"
    assert world.broker.refusal(world.broker.adapters["claude.task"], "dialogue") is not None


def test_credentials_stay_out_of_backups_and_descriptions(make_world, tmp_path):
    world = make_world(home=tmp_path / "w")
    store = Secrets(world.home / "secrets")
    store.save("haiku", {"apiKey": "sk-very-secret"})
    providers.Registry(world.home).save("haiku", {"model": haiku.MODEL})
    assert world.broker.adapters["haiku.chat"].status() == "ok"
    made = backup.create(world, tmp_path / "backups")
    for path in (tmp_path / "backups").rglob("*"):
        assert not path.is_file() or b"sk-very-secret" not in path.read_bytes()
    assert made and "sk-very-secret" not in json.dumps(world.broker.describe())


def test_connecting_needs_consent_and_skipping_the_key_leaves_it_off(tmp_path):
    said = []
    assert qualify.chat_command(tmp_path, "connect", "haiku", lambda _: "n", said.append) == 1
    assert qualify.chat_command(tmp_path, "connect", "haiku", lambda _: "y", said.append, secret=lambda _: "") == 1
    assert chat.status(tmp_path, chat.CHATS["haiku"]) == "not_set_up"
    assert any("non-private memories" in line for line in said)


def test_the_real_worker_process_runs_and_reports_a_missing_key(tmp_path):
    providers.Registry(tmp_path).save("haiku", {"model": haiku.MODEL})
    handle = chat.launch(tmp_path, chat.CHATS["haiku"],
                         {"instructions": "i", "messages": TURNS, "deadlineMs": 20_000})
    end = time.monotonic() + 20
    while (result := handle.poll()) is None:
        assert time.monotonic() < end
        time.sleep(0.05)
    assert result == {"status": "failed", "reason": "auth_expired"}
