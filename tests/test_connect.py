"""The whole of `claudey providers connect`, against a stand-in sign-in service on loopback."""
import json
import socket
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa

from worldd import chat, chatgpt, haiku, providers, qualify
from worldd.secrets_store import Secrets


@pytest.fixture(autouse=True)
def loopback_only(monkeypatch):
    """A mistake here must not reach the real services."""
    real = socket.socket.connect

    def guarded(self, address):
        if self.family in (socket.AF_INET, socket.AF_INET6) and address[0] not in ("127.0.0.1", "::1"):
            raise AssertionError(f"tried to leave this machine: {address}")
        return real(self, address)

    monkeypatch.setattr(socket.socket, "connect", guarded)


class OpenAI:
    """Discovery, keys and the token endpoint; remembers what was asked."""

    def __init__(self):
        self.key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        self.scope = chatgpt.SCOPES
        self.nonce = None
        self.token_requests = []
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def _send(self, doc):
                self.send_response(200)
                self.end_headers()
                self.wfile.write(json.dumps(doc).encode())

            def do_GET(self):  # noqa: N802
                if self.path == "/discovery":
                    self._send({"jwks_uri": f"{outer.base}/jwks", "revocation_endpoint": f"{outer.base}/revoke"})
                else:
                    jwk = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(outer.key.public_key()))
                    self._send({"keys": [{**jwk, "kid": "k1"}]})

            def do_POST(self):  # noqa: N802
                form = dict(urllib.parse.parse_qsl(self.rfile.read(int(self.headers["Content-Length"])).decode()))
                outer.token_requests.append((self.path, form))
                if self.path == "/revoke":
                    self._send({})
                    return
                now = int(time.time())
                identity = jwt.encode({"iss": chatgpt.ISSUER, "aud": "oaiapp_1", "sub": "u1", "iat": now,
                                       "exp": now + 60, "nonce": outer.nonce}, outer.key, algorithm="RS256",
                                      headers={"kid": "k1"})
                self._send({"access_token": "at", "refresh_token": "rt", "id_token": identity, "expires_in": 3600,
                            "scope": outer.scope})

            def log_message(self, *args):
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.base = f"http://127.0.0.1:{self.server.server_port}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()


@pytest.fixture
def openai(monkeypatch):
    fake = OpenAI()
    monkeypatch.setattr(chatgpt, "AUTHORIZE", f"{fake.base}/authorize")
    monkeypatch.setattr(chatgpt, "TOKEN", f"{fake.base}/token")
    monkeypatch.setattr(chatgpt, "DISCOVERY", f"{fake.base}/discovery")
    monkeypatch.setattr(chatgpt, "models", lambda token, api=None: [{"slug": "small-1", "name": "Small"},
                                                                    {"slug": "big-1", "name": "Big"}])
    yield fake
    fake.server.shutdown()
    fake.server.server_close()


def browser(openai, asked: list, **answer):
    """Stands in for the owner's browser: follows the sign-in link and returns to the app."""
    def open_url(url):
        query = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(url).query))
        asked.append(query)
        openai.nonce = query["nonce"]
        reply = {"state": query["state"], "code": "one-time", "client_id": "oaiapp_1", **answer}

        def visit():
            base = query["redirect_uri"].rsplit("/auth/callback", 1)[0]
            try:
                urllib.request.urlopen(f"{base}/favicon.ico", timeout=5)  # browsers ask for this too
            except urllib.error.HTTPError:
                pass
            urllib.request.urlopen(f"{query['redirect_uri']}?{urllib.parse.urlencode(reply)}", timeout=5)

        threading.Thread(target=visit, daemon=True).start()
    return open_url


def connect(home, monkeypatch, openai, answers=("y", "2"), **answer):
    asked, said = [], []
    monkeypatch.setattr(qualify.webbrowser, "open", browser(openai, asked, **answer))
    replies = iter(answers)
    code = qualify.chat_command(home, "connect", "chatgpt", lambda _: next(replies), said.append)
    return code, asked, "\n".join(said)


def test_connecting_chatgpt_end_to_end_then_disconnecting(tmp_path, monkeypatch, openai):
    code, asked, said = connect(tmp_path, monkeypatch, openai)
    assert code == 0, said
    query = asked[0]
    assert query["client_id"] == "dynamic_agent_client" and query["agent_name_hint"] == "Claudey"
    assert query["redirect_uri"].startswith("http://127.0.0.1:") and query["code_challenge_method"] == "S256"
    exchange = openai.token_requests[0][1]
    assert exchange["client_id"] == "oaiapp_1" and exchange["redirect_uri"] == query["redirect_uri"]
    assert exchange["code_verifier"] and "client_secret" not in exchange
    assert chat.status(tmp_path, chat.CHATS["chatgpt"]) == "ok"
    assert providers.Registry(tmp_path).load()["chatgpt"]["model"] == "big-1"
    assert "at" not in said.split() and "rt" not in said.split()

    assert qualify.chat_command(tmp_path, "disconnect", "chatgpt", None, lambda _: None) == 0
    assert openai.token_requests[-1][0] == "/revoke" and openai.token_requests[-1][1]["token"] == "rt"
    assert chat.status(tmp_path, chat.CHATS["chatgpt"]) == "not_set_up"
    code, asked, _ = connect(tmp_path, monkeypatch, openai, answers=("y", ""))
    assert code == 0 and asked[0]["client_id"] == "oaiapp_1" and "agent_name_hint" not in asked[0]  # registered once
    assert asked[0]["ext_agent_host_id"] == query["ext_agent_host_id"]


@pytest.mark.parametrize("answer, scope, expected", [
    ({"state": "forged"}, None, "did not match"),
    ({"error": "access_denied"}, None, "access_denied"),
    ({}, "openid profile email", "did not allow"),
])
def test_a_sign_in_that_goes_wrong_leaves_it_off(tmp_path, monkeypatch, openai, answer, scope, expected):
    if scope:
        openai.scope = scope
    code, _, said = connect(tmp_path, monkeypatch, openai, **answer)
    assert code == 1 and expected in said
    saved = Secrets(tmp_path / "secrets").load("chatgpt") or {}
    assert "refreshToken" not in saved and "accessToken" not in saved
    assert chat.status(tmp_path, chat.CHATS["chatgpt"]) == "not_set_up"


def test_connecting_haiku_saves_a_key_that_checks_out(tmp_path, monkeypatch):
    checked = []
    monkeypatch.setattr(haiku, "check_key", checked.append)
    said = []
    assert qualify.chat_command(tmp_path, "connect", "haiku", lambda _: "y", said.append, secret=lambda _: " sk-1 ") == 0
    assert checked == ["sk-1"] and chat.status(tmp_path, chat.CHATS["haiku"]) == "ok"
    assert "sk-1" not in "\n".join(said) and "sk-1" not in (tmp_path / "providers.json").read_text()


def test_a_rejected_haiku_key_is_not_kept(tmp_path, monkeypatch):
    def reject(key):
        raise ValueError("nope")

    monkeypatch.setattr(haiku, "check_key", reject)
    assert qualify.chat_command(tmp_path, "connect", "haiku", lambda _: "y", lambda _: None, secret=lambda _: "sk-1") == 1
    assert Secrets(tmp_path / "secrets").load("haiku") is None
