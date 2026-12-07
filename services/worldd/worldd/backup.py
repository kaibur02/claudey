"""Verified backups and restore into a stopped, offline profile."""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import sqlite3
from datetime import timedelta
from pathlib import Path

from .clock import Clock, iso
from .db import SCHEMA_VERSION, new_id
from .errors import WorldError

KEEP = 7
CLOUD_HOLD_DAYS = 7  # the longest budget window a route can have


def _sha(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def create(world, root: Path | None = None, keep: int = KEEP) -> Path:
    root = Path(root or world.home / "backups")
    root.mkdir(parents=True, exist_ok=True, mode=0o700)
    stamp = world.clock.utc().strftime("%Y%m%dT%H%M%S")
    target = root / f"backup-{stamp}-{new_id('b')[2:8]}"
    partial = target.with_suffix(".partial")
    partial.mkdir(mode=0o700)
    world.persist()
    world.store.set_meta("backup_lease", target.name)  # holds off the file reaper
    try:
        copy = sqlite3.connect(partial / "world.db")
        with world.store._lock:
            world.store.conn.backup(copy)
        copy.execute("DELETE FROM sessions")
        copy.execute("DELETE FROM meta WHERE key='backup_lease'")
        copy.commit()
        digests = set()
        for row in copy.execute("SELECT digest, render_digest FROM artifact_versions"):
            digests.update(filter(None, row))
        creature = copy.execute("SELECT id FROM creatures").fetchone()[0]
        epoch = copy.execute("SELECT value FROM meta WHERE key='epoch'").fetchone()[0]
        seq = copy.execute("SELECT COALESCE(MAX(seq),0) FROM events").fetchone()[0]
        copy.execute("PRAGMA journal_mode=DELETE")
        copy.close()
        (partial / "objects").mkdir(mode=0o700)
        # Backups share one copy of each immutable file. It is a real copy, independent of the live store.
        pool = root / "pool"
        pool.mkdir(exist_ok=True, mode=0o700)
        files = []
        for digest in sorted(digests):
            data = world.blobs.read(digest)  # verifies the digest
            shared = pool / digest
            if not shared.exists() or _sha(shared) != digest:
                staged = pool / f".{digest}"
                staged.write_bytes(data)
                os.replace(staged, shared)
            os.link(shared, partial / "objects" / digest)
            files.append({"digest": digest, "size": len(data)})
        manifest = {"schemaVersion": 1, "dbSchema": SCHEMA_VERSION, "createdAt": world.clock.iso(),
                    "creatureId": creature, "epoch": epoch, "stateRevision": seq,
                    "database": {"file": "world.db", "sha256": _sha(partial / "world.db")}, "files": files,
                    "excludes": ["sessions", "launcher codes", "admin token", "provider credentials"]}
        (partial / "manifest.json").write_text(json.dumps(manifest, indent=1))
        os.replace(partial, target)
    finally:
        shutil.rmtree(partial, ignore_errors=True)
        with world.store.write() as tx:
            tx.execute("DELETE FROM meta WHERE key='backup_lease'")
    for old in sorted(p for p in root.glob("backup-*") if p.is_dir())[:-keep]:
        shutil.rmtree(old)
    for shared in (root / "pool").iterdir():
        if shared.stat().st_nlink == 1:  # no remaining backup refers to it
            shared.unlink()
    return target


def verify(source: Path) -> dict:
    source = Path(source)
    try:
        manifest = json.loads((source / "manifest.json").read_text())
    except (OSError, ValueError):
        raise WorldError("bad_backup", "No readable manifest") from None
    if manifest.get("dbSchema", 0) > SCHEMA_VERSION:
        raise WorldError("bad_backup", "Backup comes from a newer release")
    database = source / "world.db"
    if database.is_symlink() or _sha(database) != manifest["database"]["sha256"]:
        raise WorldError("bad_backup", "Database checksum does not match")
    for item in manifest["files"]:
        path = source / "objects" / item["digest"]
        if path.is_symlink() or not path.is_file() or _sha(path) != item["digest"]:
            raise WorldError("bad_backup", f"File {item['digest'][:12]} is missing or damaged")
    check = sqlite3.connect(f"file:{database}?mode=ro", uri=True)
    try:
        if check.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
            raise WorldError("bad_backup", "Database integrity check failed")
        if check.execute("PRAGMA foreign_key_check").fetchone():
            raise WorldError("bad_backup", "Database references are broken")
        if check.execute("SELECT id FROM creatures").fetchone()[0] != manifest["creatureId"]:
            raise WorldError("bad_backup", "Identity does not match the manifest")
        referenced = set()
        for row in check.execute("SELECT digest, render_digest FROM artifact_versions"):
            referenced.update(filter(None, row))
        if referenced - {f["digest"] for f in manifest["files"]}:
            raise WorldError("bad_backup", "Manifest is missing referenced files")
    finally:
        check.close()
    return manifest


def restore(source: Path, home: Path, clock: Clock | None = None) -> dict:
    """Restore into an empty profile. It comes up Stopped, with a new stream epoch and cloud routes held."""
    clock = clock or Clock()
    source, home = Path(source), Path(home)
    if home.exists() and any(home.iterdir()):
        raise WorldError("profile_not_empty", "Restore into a new, empty profile", 409)
    manifest = verify(source)
    home.mkdir(parents=True, exist_ok=True, mode=0o700)
    shutil.copyfile(source / "world.db", home / "world.db")
    os.chmod(home / "world.db", 0o600)
    for item in manifest["files"]:
        folder = home / "files" / "objects" / item["digest"][:2]
        folder.mkdir(parents=True, exist_ok=True, mode=0o700)
        shutil.copyfile(source / "objects" / item["digest"], folder / item["digest"])
    db = sqlite3.connect(home / "world.db")
    with db:
        now = iso(clock.utc())
        db.execute("DELETE FROM sessions")
        db.execute("DELETE FROM events")
        db.execute("UPDATE jobs SET status='outcome_unknown', updated_at=? WHERE status='running'", (now,))
        db.execute("UPDATE reservations SET state='uncertain' WHERE state='reserved'")
        for key, value in (("epoch", new_id("e")), ("mode", "stopped"),
                           ("cloud_hold_until", iso(clock.utc() + timedelta(days=CLOUD_HOLD_DAYS)))):
            db.execute("INSERT INTO meta VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", (key, value))
        db.execute("UPDATE meta SET value=CAST(value AS INTEGER)+1 WHERE key='policy_fence'")
        db.execute("INSERT INTO audit(kind,detail,at) VALUES('restore',?,?)", (json.dumps({"from": source.name}), now))
    db.close()
    return manifest
