"""Chat replies on the owner's ChatGPT plan, through OpenAI's "Sign in with ChatGPT" preview for
locally run apps (https://developers.openai.com/siwc/token-sharing-open-source).

The owner signs in once in their own browser. Only the tokens issued to this installation are kept.
"""
from __future__ import annotations

import base64
import hashlib
import json
import secrets
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from http.server import BaseHTTPRequestHandler, HTTPServer

import jwt

from .secrets_store import Secrets

ISSUER = "https://auth.openai.com"
AUTHORIZE = f"{ISSUER}/api/accounts/authorize"
TOKEN = f"{ISSUER}/api/accounts/oauth/token"
DISCOVERY = f"{ISSUER}/.well-known/openid-configuration"
API = "https://api.openai.com/v1"
SCOPES = "openid profile email offline_access resource.invoke chatgpt.tokens.use.direct"
PLAN_SCOPE = "chatgpt.tokens.use.direct"
APP_NAME = "Claudey"
NAME = "chatgpt"  # the secrets file
REFRESH_MARGIN = 300
MANAGE_USAGE = "https://chatgpt.com/settings/usage"

DEAD_TOKEN = {"invalid_grant", "invalid_refresh_token", "token_expired", "refresh_token_expired",
              "refresh_token_invalidated", "refresh_token_reused"}


class SignInError(Exception):
    pass


def _fetch(url: str, *, form: dict | None = None, body: dict | None = None, token: str | None = None,
           timeout: float = 15, accept: str = "application/json"):
    headers = {"Accept": accept, "User-Agent": "claudey-local"}
    data = None
    if form is not None:
        data = urllib.parse.urlencode(form).encode()
        headers["Content-Type"] = "application/x-www-form-urlencoded"
    if body is not None:
        data = json.dumps(body).encode()
        headers["Content-Type"] = "application/json"
    if token:
        headers["Authorization"] = f"Bearer {token}"
    return urllib.request.urlopen(urllib.request.Request(url, data=data, headers=headers), timeout=timeout)


def _json(url: str, **kwargs) -> dict:
    with _fetch(url, **kwargs) as response:
        raw = response.read(2_000_000)
    return json.loads(raw) if raw.strip() else {}


def _error_code(error: urllib.error.HTTPError) -> str:
    try:
        doc = json.loads(error.read(100_000))
        detail = doc.get("error")
        return str(detail.get("code") if isinstance(detail, dict) else detail or "")
    except (ValueError, AttributeError, OSError):
        return ""


# --- signing in (run by the owner from a terminal) ---------------------------------------------------

def _callback_server(result: dict) -> HTTPServer:
    class Callback(BaseHTTPRequestHandler):
        def do_GET(self):  # noqa: N802
            url = urllib.parse.urlsplit(self.path)
            if url.path != "/auth/callback":
                self.send_error(404)
                return
            result.update({k: v[0] for k, v in urllib.parse.parse_qs(url.query).items()})
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write("<p>Done. You can close this tab and return to the terminal.</p>".encode())

        def log_message(self, *args):  # the query string holds the one-time code
            pass

    return HTTPServer(("127.0.0.1", 0), Callback)


def verify_id_token(token: str, keys: dict, client_id: str, nonce: str) -> dict:
    header = jwt.get_unverified_header(token)
    match = next((k for k in keys.get("keys", []) if k.get("kid") == header.get("kid")), None)
    if match is None:
        raise SignInError("the sign-in was signed with an unknown key")
    claims = jwt.decode(token, jwt.PyJWK(match).key, algorithms=["RS256"], audience=client_id, issuer=ISSUER,
                        leeway=5, options={"require": ["exp", "iat", "sub"]})
    if claims.get("nonce") != nonce:
        raise SignInError("the sign-in does not belong to this attempt")
    return claims


def sign_in(store: Secrets, open_browser, say, wait: float = 300) -> None:
    saved = store.load(NAME) or {}
    host_id = saved.get("hostId") or f"urn:uuid:{uuid.uuid4()}"
    client_id = saved.get("clientId")
    store.save(NAME, {**saved, "hostId": host_id})
    verifier = secrets.token_urlsafe(64)
    state, nonce = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
    discovery = _json(DISCOVERY)

    result: dict = {}
    server = _callback_server(result)  # listening before the browser opens
    redirect = f"http://127.0.0.1:{server.server_port}/auth/callback"
    query = {"client_id": client_id or "dynamic_agent_client", "ext_agent_host_id": host_id,
             "response_type": "code", "redirect_uri": redirect, "scope": SCOPES, "resource": API,
             "state": state, "nonce": nonce, "code_challenge_method": "S256", "code_challenge": challenge}
    if not client_id:
        query["agent_name_hint"] = APP_NAME
    url = f"{AUTHORIZE}?{urllib.parse.urlencode(query)}"
    say(f"Opening your browser to sign in. If it does not open, visit:\n{url}\n")
    open_browser(url)
    try:
        deadline = time.monotonic() + wait
        server.timeout = 1
        while not result and time.monotonic() < deadline:
            server.handle_request()
    finally:
        server.server_close()

    if not result:
        raise SignInError("no answer from the browser in time")
    if not secrets.compare_digest(result.get("state", ""), state):
        raise SignInError("the browser answer did not match this attempt")
    if "error" in result:
        raise SignInError(f"sign-in was not completed ({result['error']})")
    issued = result.get("client_id") or client_id
    if not issued or issued == "dynamic_agent_client" or (client_id and issued != client_id):
        raise SignInError("registration did not complete")
    try:
        tokens = _json(TOKEN, form={"grant_type": "authorization_code", "client_id": issued, "code": result["code"],
                                    "code_verifier": verifier, "redirect_uri": redirect, "resource": API})
    except urllib.error.HTTPError as error:
        raise SignInError(f"the code exchange failed ({error.code} {_error_code(error)})") from None
    claims = verify_id_token(tokens["id_token"], _json(discovery["jwks_uri"]), issued, nonce)
    scopes = str(tokens.get("scope", "")).split()
    if PLAN_SCOPE not in scopes:
        raise SignInError("you signed in, but did not allow this app to use your ChatGPT plan")
    store.save(NAME, {"hostId": host_id, "clientId": issued, "subject": claims["sub"],
                      "accessToken": tokens["access_token"], "refreshToken": tokens["refresh_token"],
                      "expiresAt": time.time() + int(tokens.get("expires_in", 3600)), "scopes": scopes})


def sign_out(store: Secrets) -> bool:
    """Revoke, then forget. Returns whether OpenAI confirmed the revocation."""
    with store.lock(NAME):
        saved = store.load(NAME) or {}
        confirmed = not saved.get("refreshToken")
        if saved.get("refreshToken"):
            try:
                _json(_json(DISCOVERY)["revocation_endpoint"],
                      form={"token": saved["refreshToken"], "token_type_hint": "refresh_token",
                            "client_id": saved["clientId"]})
                confirmed = True
            except (OSError, ValueError, KeyError):
                confirmed = False
        # The host and client ids are not secrets, and reusing them avoids registering twice.
        store.save(NAME, {k: saved[k] for k in ("hostId", "clientId") if k in saved})
    return confirmed


# --- using it -------------------------------------------------------------------------------------

def access_token(store: Secrets, token_url: str = TOKEN) -> str:
    """A current access token, refreshing under a lock because each refresh replaces the refresh token."""
    with store.lock(NAME):
        saved = store.load(NAME) or {}
        if not saved.get("refreshToken"):
            raise SignInError("auth_expired")
        if saved.get("expiresAt", 0) - time.time() > REFRESH_MARGIN:
            return saved["accessToken"]
        try:
            tokens = _json(token_url, form={"grant_type": "refresh_token", "client_id": saved["clientId"],
                                            "refresh_token": saved["refreshToken"], "resource": API}, timeout=10)
        except urllib.error.HTTPError as error:
            raise SignInError("auth_expired" if _error_code(error) in DEAD_TOKEN else "upstream_error") from None
        except OSError:
            raise SignInError("upstream_error") from None
        saved.update(accessToken=tokens["access_token"], refreshToken=tokens.get("refresh_token", saved["refreshToken"]),
                     expiresAt=time.time() + int(tokens.get("expires_in", 3600)),
                     scopes=str(tokens.get("scope", " ".join(saved.get("scopes", [])))).split())
        store.save(NAME, saved)
        return saved["accessToken"]


def models(token: str, api: str = API) -> list[dict]:
    listed = _json(f"{api}/models", token=token).get("models", [])
    return [{"slug": m["slug"], "name": m.get("display_name") or m["slug"]} for m in listed
            if m.get("visibility") == "list"]


def _reason(code: str, status: int | None = None) -> str:
    if code in ("subscription_sharing_usage_limit_exceeded", "subscription_sharing_usage_unavailable"):
        return "quota_exhausted"
    if code == "subscription_sharing_user_not_eligible":
        return "not_eligible"
    if status == 429:
        return "quota_exhausted"
    return "upstream_error"


def reply(store: Secrets, model: str, instructions: str, messages: list[dict], timeout: float,
          api: str = API, token_url: str = TOKEN, as_json: bool = True) -> dict:
    try:
        token = access_token(store, token_url)
    except SignInError as error:
        return {"status": "failed", "reason": str(error)}
    body = {"model": model, "instructions": instructions, "input": messages, "store": False, "stream": True}
    if as_json:  # without this the model copies the plain style of earlier replies and drops the commands
        body["text"] = {"format": {"type": "json_object"}}
        body["input"] = [*messages, {"role": "developer", "content": "Answer with the JSON object described."}]
    deadline = time.monotonic() + timeout
    text, size = [], 0
    try:
        with _fetch(f"{api}/responses", body=body, token=token, timeout=timeout,
                    accept="text/event-stream") as stream:
            for line in stream:
                size += len(line)
                if size > 1_000_000 or time.monotonic() > deadline:
                    return {"status": "outcome_unknown", "reason": "timeout"}
                if not line.startswith(b"data:"):
                    continue
                try:
                    event = json.loads(line[5:])
                except ValueError:
                    continue
                kind = event.get("type")
                if kind == "response.output_text.delta":
                    text.append(str(event.get("delta", "")))
                elif kind == "response.completed":  # the only success signal
                    answer = "".join(text).strip()
                    used = (event.get("response") or {}).get("usage") or {}
                    usage = {"attempts": 1, "inputTokens": used.get("input_tokens"),
                             "outputTokens": used.get("output_tokens"),
                             "tokenSource": "provider" if used else "unknown",
                             "costMicros": None, "currency": None, "costSource": "unknown"}
                    if not answer:
                        return {"status": "failed", "reason": "malformed_output", "usage": usage}
                    return {"status": "succeeded", "text": answer, "usage": usage}
                elif kind in ("response.failed", "response.incomplete", "error"):
                    detail = (event.get("response") or {}).get("error") or event.get("error") or event
                    return {"status": "failed", "reason": _reason(str(detail.get("code", "")))}
    except urllib.error.HTTPError as error:
        code = _error_code(error)
        if as_json and error.code == 400:  # this connection or model will not take a format: ask plainly
            return reply(store, model, instructions, messages, timeout, api, token_url, as_json=False)
        return {"status": "failed", "reason": _reason(code, error.code)}
    except OSError:
        return {"status": "outcome_unknown", "reason": "connection_lost"}
    return {"status": "outcome_unknown", "reason": "stream_ended_early"}
