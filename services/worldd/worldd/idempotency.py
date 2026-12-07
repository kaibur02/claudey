from __future__ import annotations

import hashlib
import json

from .db import Store, dumps
from .errors import WorldError


def payload_hash(payload) -> str:
    return hashlib.sha256(dumps(payload).encode()).hexdigest()


def run(store: Store, operation: str, key: str | None, payload, effect):
    """Run `effect(tx) -> (status, body)` once per (operation, key).

    An identical retry returns the saved response; reusing a key with another payload is a 409.
    The effect and the saved response commit in the same transaction.
    """
    if not key or len(key) > 200:
        raise WorldError("idempotency_key_required", "Send an Idempotency-Key header", 400)
    digest = payload_hash(payload)
    with store.write() as tx:
        row = tx.one("SELECT * FROM idempotency WHERE operation=? AND key=?", (operation, key))
        if row:
            if row["payload_hash"] != digest:
                raise WorldError("idempotency_conflict", "Key was already used with a different payload", 409)
            return row["status"], json.loads(row["response"])
        status, body = effect(tx)
        tx.execute("INSERT INTO idempotency VALUES(?,?,?,?,?,?)",
                   (operation, key, digest, status, dumps(body), store.clock.iso()))
        return status, body
