"""The one extra address a phone may use, through a proxy on this machine."""
import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from worldd.server import create_app

REMOTE = "pc.example.ts.net:8445"
ORIGIN = f"https://{REMOTE}"
ME = {"Host": REMOTE, "Origin": ORIGIN, "Tailscale-User-Login": "owner@example"}


@pytest.fixture
def served(make_world):
    app = create_app(make_world(), run_scheduler=False, remote_origin=ORIGIN, remote_user="owner@example")
    with TestClient(app, base_url=ORIGIN) as client:
        yield app, client


def signed_in(app, client):
    response = client.post("/v1/auth/session", json={"code": app.state.auth.new_code()}, headers=ME)
    assert response.status_code == 200
    return response


def test_without_the_setting_the_address_is_refused(make_world):
    with TestClient(create_app(make_world(), run_scheduler=False), base_url=ORIGIN) as client:
        assert client.get("/healthz", headers=ME).status_code == 421


def test_the_owner_signs_in_and_uses_it(served):
    app, client = served
    cookie = signed_in(app, client).headers["set-cookie"]
    assert "Secure" in cookie and "HttpOnly" in cookie and "SameSite=strict" in cookie
    world = client.get("/v1/world", headers=ME)
    assert world.status_code == 200
    assert f"wss://{REMOTE}" in world.headers["content-security-policy"]
    with client.websocket_connect(f"wss://{REMOTE}/v1/live", headers=ME) as socket:
        assert socket


def test_someone_else_on_the_network_gets_nothing(served):
    app, client = served
    signed_in(app, client)  # even holding a valid session cookie
    for who in ({}, {"Tailscale-User-Login": "friend@example"}):
        headers = {"Host": REMOTE, "Origin": ORIGIN, **who}
        assert client.get("/healthz", headers=headers).status_code == 403
        assert client.post("/v1/auth/request-code", headers=headers).status_code == 403
        with pytest.raises(WebSocketDisconnect):
            with client.websocket_connect(f"wss://{REMOTE}/v1/live", headers=headers):
                pass


def test_other_hosts_origins_and_the_command_line_token_are_refused(served):
    app, client = served
    assert client.get("/healthz", headers={**ME, "Host": "evil.example"}).status_code == 421
    bad = {**ME, "Origin": "https://evil.example"}
    assert client.post("/v1/auth/request-code", headers=bad).status_code == 403
    token = {**ME, "Authorization": f"Bearer {app.state.auth.admin_token}"}
    assert client.get("/v1/world", headers=token).status_code == 401
    assert client.post("/v1/auth/launch-code", headers=token).status_code == 401


def test_a_remote_address_needs_an_allowed_user(make_world):
    with pytest.raises(ValueError):
        create_app(make_world(), remote_origin=ORIGIN)
