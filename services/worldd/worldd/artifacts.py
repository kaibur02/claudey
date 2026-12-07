"""Immutable content-addressed files. Stage privately, validate, publish durably, then commit metadata."""
from __future__ import annotations

import hashlib
import io
import os
import re
import secrets
from pathlib import Path

from PIL import Image

from .db import Store, fault
from .errors import WorldError

MAX_BYTES = {"application/json": 2_000_000, "text/markdown": 200_000, "text/html": 400_000, "image/png": 8_000_000}
DIGEST = re.compile(r"^[0-9a-f]{64}$")


def safe_filename(title: str, ext: str) -> str:
    stem = re.sub(r"[^A-Za-z0-9]+", "-", title).strip("-").lower()[:60] or "untitled"
    return f"{stem}.{ext}"


class Blobs:
    def __init__(self, root: Path) -> None:
        self.root = Path(root)
        self.staging = self.root / "staging"
        self.objects = self.root / "objects"
        for directory in (self.root, self.staging, self.objects):
            directory.mkdir(parents=True, exist_ok=True, mode=0o700)

    def path(self, digest: str) -> Path:
        if not DIGEST.match(digest):
            raise WorldError("bad_digest", "Not a digest", 400)
        return self.objects / digest[:2] / digest

    def publish(self, data: bytes, mime: str) -> tuple[str, int]:
        if mime not in MAX_BYTES:
            raise WorldError("unsupported_type", f"Unsupported artifact type {mime}")
        if len(data) > MAX_BYTES[mime]:
            raise WorldError("too_large", "Artifact exceeds the size limit")
        if mime == "image/png":
            Image.open(io.BytesIO(data)).verify()
        else:
            data.decode("utf-8")
        digest = hashlib.sha256(data).hexdigest()
        final = self.path(digest)
        if final.exists() and hashlib.sha256(final.read_bytes()).hexdigest() == digest:
            return digest, len(data)
        staged = self.staging / secrets.token_hex(12)
        with open(os.open(staged, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        fault("kill_after_stage")
        final.parent.mkdir(exist_ok=True, mode=0o700)
        os.replace(staged, final)
        fd = os.open(final.parent, os.O_RDONLY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)
        fault("kill_after_publish")
        return digest, len(data)

    def read(self, digest: str) -> bytes:
        path = self.path(digest)
        if path.is_symlink() or not path.is_file():
            raise WorldError("missing_blob", "Artifact content is missing", 404)
        data = path.read_bytes()
        if hashlib.sha256(data).hexdigest() != digest:
            raise WorldError("corrupt_blob", "Artifact content failed its digest check", 500)
        return data

    def reap(self, store: Store, older_than_sec: float = 3600) -> int:
        """Remove unreferenced files after a grace period. Never runs while a backup holds the lease."""
        if store.meta("backup_lease"):
            return 0
        live = set()
        for row in store.all("SELECT digest, render_digest FROM artifact_versions"):
            live.update(filter(None, (row["digest"], row["render_digest"])))
        cutoff = store.clock.utc().timestamp() - older_than_sec
        removed = 0
        for path in [*self.staging.glob("*"), *self.objects.glob("*/*")]:
            if path.name not in live and path.stat().st_mtime < cutoff:
                path.unlink(missing_ok=True)
                removed += 1
        return removed
