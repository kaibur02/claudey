"""Chat credentials: owner-only files under <data>/secrets, never in the database, so backups and
restores cannot carry them. Nothing here is ever sent to the browser or logged."""
from __future__ import annotations

import contextlib
import fcntl
import json
import os
from pathlib import Path


class Secrets:
    def __init__(self, directory: Path) -> None:
        self.directory = Path(directory)

    def path(self, name: str) -> Path:
        return self.directory / f"{name}.json"

    def load(self, name: str) -> dict | None:
        try:
            return json.loads(self.path(name).read_text())
        except (OSError, ValueError):
            return None

    def save(self, name: str, doc: dict) -> None:
        self.directory.mkdir(parents=True, exist_ok=True, mode=0o700)
        temp = self.path(name).with_suffix(".new")
        fd = os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w") as out:
            json.dump(doc, out)
        os.replace(temp, self.path(name))

    def delete(self, name: str) -> None:
        self.path(name).unlink(missing_ok=True)

    @contextlib.contextmanager
    def lock(self, name: str):
        """One process at a time, for tokens that rotate on every refresh."""
        self.directory.mkdir(parents=True, exist_ok=True, mode=0o700)
        with open(self.directory / f"{name}.lock", "w") as handle:
            fcntl.flock(handle, fcntl.LOCK_EX)
            yield
