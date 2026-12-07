import itertools

import pytest
from fastapi.testclient import TestClient

from worldd.auth import Auth
from worldd.clock import FakeClock
from worldd.server import create_app
from worldd.world import World

PORT = 8787
ORIGIN = f"http://127.0.0.1:{PORT}"
LIVE = f"ws://127.0.0.1:{PORT}/v1/live"


def run(world, seconds: float, step: float = 1.0) -> None:
    """Advance the injected clock and the same scheduler the daemon uses."""
    remaining = seconds
    while remaining > 0:
        dt = min(step, remaining)
        world.clock.advance(dt)
        world.advance(dt)
        remaining -= dt


def run_until(world, predicate, limit: float = 7200, step: float = 1.0) -> None:
    elapsed = 0.0
    while not predicate():
        assert elapsed < limit, "condition was not reached"
        run(world, step, step)
        elapsed += step


def done_projects(world) -> list[dict]:
    return [dict(r) for r in world.store.all("SELECT * FROM projects WHERE status='done' ORDER BY rowid")]


def patch(world, change: dict) -> dict:
    with world.store.write() as tx:
        return world.patch_settings(tx, change, world.settings.etag())


@pytest.fixture
def clock():
    return FakeClock()


@pytest.fixture
def make_world(tmp_path, clock):
    worlds = []
    counter = itertools.count()

    def make(seed: int = 7, home=None, **kwargs):
        world = World(home or tmp_path / f"world{next(counter)}", clock, seed=seed, **kwargs)
        worlds.append(world)
        return world

    yield make
    for world in worlds:
        try:
            world.close()
        except Exception:
            pass


@pytest.fixture
def world(make_world):
    return make_world()


class Owner:
    """A signed-in browser: same-origin, cookie and CSRF token."""

    def __init__(self, client: TestClient, csrf: str) -> None:
        self.client, self.csrf, self._keys = client, csrf, itertools.count()

    def headers(self, key=None, **extra):
        return {"Origin": ORIGIN, "X-CSRF-Token": self.csrf, "Idempotency-Key": key or f"k{next(self._keys)}", **extra}

    def get(self, url, **kwargs):
        return self.client.get(url, **kwargs)

    def post(self, url, json=None, key=None, headers=None):
        return self.client.post(url, json=json, headers=self.headers(key, **(headers or {})))


@pytest.fixture
def api(world):
    codes = []
    auth = Auth(world.store, world.home, world.clock, notifier=lambda title, body: codes.append(body.split()[0]) or True)
    app = create_app(world, port=PORT, run_scheduler=False, auth=auth)
    with TestClient(app, base_url=ORIGIN) as client:
        yield app, client, codes


@pytest.fixture
def owner(api):
    _, client, codes = api
    assert client.post("/v1/auth/request-code", headers={"Origin": ORIGIN}).json() == {"sent": True}
    response = client.post("/v1/auth/session", json={"code": codes[-1]}, headers={"Origin": ORIGIN})
    return Owner(client, response.json()["csrf"])
