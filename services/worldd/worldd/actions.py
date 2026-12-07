"""The only way creative content changes: typed, bounded, idempotent actions against a target revision."""
from __future__ import annotations

import json

from pydantic import ValidationError

from . import paint
from .artifacts import Blobs, safe_filename
from .contracts import ACTION_ARGS, Action
from .db import Store, dumps, fault, new_id
from .errors import WorldError
from .idempotency import payload_hash


class Tools:
    def __init__(self, store: Store, blobs: Blobs) -> None:
        self.store = store
        self.blobs = blobs

    def apply(self, raw: dict, *, project_id: str | None = None, allowed: set[str] | None = None,
              provenance: str = "local.rules", guard=None, after=None) -> dict:
        """Validate and commit one action.

        `guard(tx)` (fencing) and `after(tx, result)` (cursor advance) run inside the commit transaction.
        """
        try:
            action = Action.model_validate(raw)
        except ValidationError as exc:
            raise WorldError("invalid_action", exc.errors()[0]["msg"]) from None
        model = ACTION_ARGS.get(action.type)
        if model is None:
            raise WorldError("unknown_action", f"No such tool action: {action.type}")
        if allowed is not None and action.type not in allowed:
            raise WorldError("capability_denied", f"{action.type} is not allowed here", 403)
        try:
            args = model.model_validate(action.args).model_dump()
        except ValidationError as exc:
            first = exc.errors()[0]
            raise WorldError("invalid_args", f"{'.'.join(map(str, first['loc']))}: {first['msg']}") from None

        key, digest = action.actionId, payload_hash(action.model_dump())
        saved = self._saved(key, digest)
        if saved:
            return saved

        # Binary outputs are prepared and published before the metadata transaction.
        prepared = self._prepare(action, args)

        with self.store.write() as tx:
            saved = self._saved(key, digest)
            if saved:
                return saved
            if guard:
                guard(tx)
            result = self._commit(tx, action, args, prepared, project_id, provenance)
            tx.execute("INSERT INTO actions VALUES(?,?,?,?,?,?,?,?)",
                       (key, action.type, project_id, result["artifactId"], result["version"], digest,
                        dumps(result), self.store.clock.iso()))
            if after:
                after(tx, result)
            tx.emit("artifact.saved", {"projectId": project_id, **result})
        fault("kill_after_action")
        return result

    def _saved(self, key: str, digest: str) -> dict | None:
        row = self.store.one("SELECT payload_hash, result FROM actions WHERE key=?", (key,))
        if not row:
            return None
        if row["payload_hash"] != digest:
            raise WorldError("idempotency_conflict", "actionId reused with a different payload", 409)
        return json.loads(row["result"])

    def document(self, artifact_id: str, revision: int | None = None) -> tuple[bytes, dict]:
        artifact = self.store.one("SELECT * FROM artifacts WHERE id=?", (artifact_id,))
        if not artifact:
            raise WorldError("not_found", "No such artifact", 404)
        version = self.store.one("SELECT * FROM artifact_versions WHERE artifact_id=? AND revision=?",
                                 (artifact_id, revision or artifact["revision"]))
        if not version:
            raise WorldError("not_found", "No such revision", 404)
        return self.blobs.read(version["digest"]), {**dict(artifact), **dict(version)}

    def _prepare(self, action: Action, args: dict) -> dict:
        app, verb = action.type.split(".", 1)
        creating = verb in ("new_canvas", "new")
        if creating:
            if action.targetId or action.expectedRevision:
                raise WorldError("invalid_action", "Creation takes no target or revision")
        else:
            current, info = self.document(action.targetId or "")
            if info["kind"] != ("drawing" if app == "paint" else "note"):
                raise WorldError("wrong_target", "Action does not apply to this artifact")
            if info["revision"] != action.expectedRevision:
                raise WorldError("stale_target", "Target changed since the action was planned", 409,
                                 revision=info["revision"])
        if app == "computer":
            digest, size = self.blobs.publish(args["html"].encode(), "text/html")
            return {"digest": digest, "size": size, "mime": "text/html", "render": (None, None)}
        if app == "notebook":
            if creating:
                text = ""
            elif verb == "undo":
                text = self.document(action.targetId, args["toRevision"])[0].decode()
            elif args["mode"] == "replace":
                text = args["text"].rstrip() + "\n"
            else:
                text = current.decode() + args["text"].rstrip() + "\n"
            digest, size = self.blobs.publish(text.encode(), "text/markdown")
            return {"digest": digest, "size": size, "mime": "text/markdown", "render": (None, None)}

        if creating:
            doc = paint.new_document(args["title"], args["background"])
        elif verb == "undo":
            doc = json.loads(self.document(action.targetId, args["toRevision"])[0])
        else:
            doc = json.loads(current)
            if verb == "add_layer":
                if len(doc["layers"]) >= paint.MAX_LAYERS:
                    raise WorldError("limit", "Too many layers")
                doc["layers"].append({"name": args["name"], "ops": []})
            else:
                ops = ([{"type": "stroke", **s} for s in args["strokes"]] if verb == "add_strokes"
                       else [{**{k: v for k, v in s.items() if k != "kind"}, "type": s["kind"]} for s in args["shapes"]])
                if sum(len(layer["ops"]) for layer in doc["layers"]) + len(ops) > paint.MAX_OPS:
                    raise WorldError("limit", "Drawing is full")
                doc["layers"][-1]["ops"].extend(ops)
        digest, size = self.blobs.publish(dumps(doc).encode(), "application/json")
        render = self.blobs.publish(paint.render(doc), "image/png")
        return {"digest": digest, "size": size, "mime": "application/json", "render": render}

    def _commit(self, tx, action: Action, args: dict, prepared: dict, project_id, provenance) -> dict:
        now = self.store.clock.iso()
        kind = {"paint": "drawing", "notebook": "note", "computer": "app"}[action.type.split(".", 1)[0]]
        if action.type in ("paint.new_canvas", "notebook.new", "computer.new"):
            artifact_id, revision = new_id("a"), 1
            ext = {"drawing": "drawing.json", "note": "md", "app": "html"}[kind]
            visibility = args.get("visibility", "shared")
            tx.execute("INSERT INTO artifacts VALUES(?,?,?,?,?,?,?,?,?,?)",
                       (artifact_id, project_id, kind, args["title"], safe_filename(args["title"], ext),
                        visibility, revision, provenance, now, now))
        else:
            artifact_id, revision = action.targetId, action.expectedRevision + 1
            # A piece started here and finished by a helper is credited to the helper.
            changed = tx.execute("UPDATE artifacts SET revision=?, updated_at=?, provenance=CASE WHEN ?='local.rules' "
                                 "THEN provenance ELSE ? END WHERE id=? AND revision=?",
                                 (revision, now, provenance or "local.rules", provenance, artifact_id,
                                  action.expectedRevision)).rowcount
            if changed != 1:
                raise WorldError("stale_target", "Target changed during commit", 409)
        tx.execute("INSERT INTO artifact_versions VALUES(?,?,?,?,?,?,?,?)",
                   (artifact_id, revision, prepared["digest"], prepared["size"], prepared["mime"],
                    prepared["render"][0], prepared["render"][1], now))
        return {"artifactId": artifact_id, "version": revision, "digest": prepared["digest"]}
