"""Owner sessions. A short-lived single-use code, shown only to the owner, is exchanged for a cookie."""
from __future__ import annotations

import hashlib
import hmac
import os
import secrets
import shutil
import subprocess
from datetime import timedelta
from pathlib import Path

from .clock import Clock, iso
from .db import Store
from .errors import WorldError

CODE_TTL_SEC = 300
SESSION_DAYS = 30
MAX_FAILURES = 5
NOTIFY_INTERVAL_SEC = 20
ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"


def _hash(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def desktop_notify(title: str, body: str) -> bool:
    if not shutil.which("notify-send"):
        return False
    try:
        return subprocess.run(["notify-send", "--app-name=Claudey", "--expire-time=60000", title, body],
                              timeout=5, check=False, capture_output=True).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


class Auth:
    def __init__(self, store: Store, home: Path, clock: Clock, notifier=desktop_notify) -> None:
        self.store, self.clock, self.notifier = store, clock, notifier
        self.codes: dict[str, float] = {}
        self.failures = 0
        self._last_notice = -1e9
        # The command line proves it is the owner by reading this 0600 file.
        self.token_path = Path(home) / "admin.token"
        if not self.token_path.exists():
            with open(os.open(self.token_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as handle:
                handle.write(secrets.token_urlsafe(32))
        self.admin_token = self.token_path.read_text().strip()

    def is_admin(self, header: str | None) -> bool:
        return bool(header) and header.startswith("Bearer ") and hmac.compare_digest(header[7:], self.admin_token)

    def new_code(self) -> str:
        now = self.clock.monotonic()
        self.codes = {h: e for h, e in self.codes.items() if e > now}
        while len(self.codes) >= 3:
            self.codes.pop(next(iter(self.codes)))
        code = "".join(secrets.choice(ALPHABET) for _ in range(8))
        self.codes[_hash(code)] = now + CODE_TTL_SEC
        self.failures = 0
        return f"{code[:4]}-{code[4:]}"

    def send_code(self) -> bool:
        if self.clock.monotonic() - self._last_notice < NOTIFY_INTERVAL_SEC:
            raise WorldError("too_soon", "A code was just sent. Check your notifications.", 429)
        self._last_notice = self.clock.monotonic()
        return self.notifier("Claudey sign-in code", f"{self.new_code()}\nValid for 5 minutes, one use.")

    def exchange(self, code: str) -> tuple[str, str]:
        digest = _hash(code.replace("-", "").replace(" ", "").upper())
        expiry = self.codes.pop(digest, None)
        if expiry is None or expiry <= self.clock.monotonic():
            self.failures += 1
            if self.failures >= MAX_FAILURES:
                self.codes.clear()
            raise WorldError("bad_code", "That code is wrong or has expired", 401)
        token, csrf = secrets.token_urlsafe(32), secrets.token_urlsafe(24)
        now = self.clock.utc()
        with self.store.write() as tx:
            tx.execute("INSERT INTO sessions VALUES(?,?,?,?)",
                       (_hash(token), csrf, iso(now), iso(now + timedelta(days=SESSION_DAYS))))
            tx.audit("session.created", {})
        return token, csrf

    def session(self, token: str | None):
        if not token:
            return None
        row = self.store.one("SELECT csrf, expires_at FROM sessions WHERE token_hash=?", (_hash(token),))
        return row if row and row["expires_at"] > self.clock.iso() else None

    def end(self, token: str) -> None:
        with self.store.write() as tx:
            tx.execute("DELETE FROM sessions WHERE token_hash=?", (_hash(token),))
