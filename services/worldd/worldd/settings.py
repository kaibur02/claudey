"""Revisioned settings: ETag / If-Match, map merge by key, arrays replaced, nulls rejected."""
from __future__ import annotations

import json

from pydantic import ValidationError

from .contracts import Settings
from .db import Store, dumps
from .errors import WorldError

PROFILES: dict[str, dict] = {
    "Offline": {"activity": {"goalIntervalSec": 900, "goalIntervalMaxSec": 0, "workStepSec": 14},
                "routes": {"planning": "local.rules", "dialogue": "local.rules",
                           "reflection": "local.rules", "creative_design": "local.rules"},
                "limits": {"maxCloudAttempts": 0, "maxConcurrentCloud": 0, "maxWorkerMsPerWindow": 0}},
    "Eco": {"activity": {"goalIntervalSec": 2700, "goalIntervalMaxSec": 0, "workStepSec": 30}, "display": {"quality": "low"}},
    "Balanced": {"activity": {"goalIntervalSec": 900, "goalIntervalMaxSec": 0, "workStepSec": 14}, "display": {"quality": "high"}},
    "Creative": {"activity": {"goalIntervalSec": 240, "goalIntervalMaxSec": 0, "workStepSec": 8}, "display": {"quality": "high"}},
    "Sleep": {"activity": {"goalIntervalSec": 21600, "goalIntervalMaxSec": 0, "workStepSec": 60}, "presence": {"greet": True}},
    "Custom": {},
}


def merge(base: dict, patch: dict, path: str = "") -> dict:
    out = dict(base)
    for key, value in patch.items():
        if value is None:
            raise WorldError("invalid_settings", f"{path}{key}: null is not allowed")
        if isinstance(value, dict) and isinstance(out.get(key), dict):
            out[key] = merge(out[key], value, f"{path}{key}.")
        else:
            out[key] = value
    return out


class SettingsStore:
    def __init__(self, store: Store) -> None:
        self.store = store
        if not store.one("SELECT 1 FROM settings_versions"):
            with store.write() as tx:
                tx.execute("INSERT INTO settings_versions VALUES(1,?,?)",
                           (dumps(Settings().model_dump()), store.clock.iso()))
        self._cache: tuple[int, Settings] | None = None

    def current(self) -> tuple[int, Settings]:
        row = self.store.one("SELECT rev, doc FROM settings_versions ORDER BY rev DESC LIMIT 1")
        if not self._cache or self._cache[0] != row["rev"]:
            self._cache = (row["rev"], Settings.model_validate(json.loads(row["doc"])))
        return self._cache

    @property
    def rev(self) -> int:
        return self.current()[0]

    @property
    def doc(self) -> Settings:
        return self.current()[1]

    def etag(self) -> str:
        return f'"settings-{self.store.meta("epoch")}-{self.rev}"'

    def patch(self, tx, patch: dict, if_match: str | None, known_routes: set[str]) -> tuple[int, Settings, Settings]:
        """Apply inside the caller's transaction. Returns (new revision, new doc, previous doc)."""
        if not if_match:
            raise WorldError("precondition_required", "Send If-Match with the revision you read", 428)
        rev, old = self.current()
        if if_match != self.etag():
            raise WorldError("stale_revision", "Settings changed since you read them", 412,
                             revision=rev, etag=self.etag())
        if not isinstance(patch, dict):
            raise WorldError("invalid_settings", "Body must be an object")
        base = old.model_dump()
        profile = patch.get("profile")
        if isinstance(profile, str) and profile != old.profile and profile in PROFILES:
            base = merge(base, PROFILES[profile])
        merged = merge(base, patch)
        try:
            new = Settings.model_validate(merged)
        except ValidationError as exc:
            first = exc.errors()[0]
            raise WorldError("invalid_settings", f"{'.'.join(map(str, first['loc']))}: {first['msg']}") from None
        for role, route in new.routes.model_dump().items():
            if route not in known_routes:
                raise WorldError("unknown_route", f"routes.{role}: unknown route {route!r}")
        rev += 1
        tx.execute("INSERT INTO settings_versions VALUES(?,?,?)", (rev, dumps(new.model_dump()), self.store.clock.iso()))
        self._cache = None
        return rev, new, old
