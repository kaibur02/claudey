"""The authoritative world: time, the creature's behaviour, projects, messages and modes.

Everything is driven by `advance(dt)` against an injectable clock, so headless tests and the daemon
run the same scheduler. World time (`world_ms`) only advances while the daemon runs and is not
paused, so powered-off, suspended and paused time produce no ticks.
"""
from __future__ import annotations

import json
import logging
import math
import random
import secrets
import shutil
import time
from datetime import timedelta
from pathlib import Path

from . import art, characters, chat, commands, decor, dialogue, habits, mood, room, writing
from .actions import Tools
from .artifacts import Blobs
from .broker import LOCAL, Adapter, Broker, default_adapters
from .clock import Clock, iso, parse
from .db import Store, dumps, new_id
from .errors import WorldError
from .memory import Memory
from .presence import Presence
from .settings import SettingsStore

STEP_MS = 50  # 20 Hz fixed step
MAX_CATCHUP_MS = 2000
WALK_SPEED = 0.85  # m/s
PERSIST_EVERY_MS = 30_000
TOY_GAP = timedelta(hours=6)
MIN_FREE_BYTES = 200 * 1024 * 1024
REPLY_DELAY_MS = 2500
MAX_STEP_ATTEMPTS = 3
EVENT_RETENTION = 20_000
WISH_WEIGHT = 0.6  # evidence weight dialogue gives an open request
GRANTED_WEIGHT = 0.15
log = logging.getLogger("claudey")
BUILD_TIMEOUT_MS = 240_000  # writing code takes longer than painting
MADE = ("paint", "write", "build", "renovate")  # commands that put something on his list
DELEGATED = {"paint": ("paint.add_strokes", "paint.add_shapes", "paint.add_layer"),
             "notebook": ("notebook.write",), "build": ("computer.new",), "renovate": ("home.propose",)}
HELPER_ONLY = ("build", "renovate")
MAX_IDEAS = 3  # arrangements waiting for the owner at once
MAX_QUEUED = 5  # things the owner has asked for and he has not started

EXPRESSION_BY_ACTIVITY = {"idle": "content", "walk": "content", "sit": "thoughtful", "work": "thoughtful",
                          "rest": "sleepy", "look": "curious"}


class World:
    def __init__(self, home: Path, clock: Clock | None = None, seed: int | None = None,
                 adapters: list[Adapter] | None = None, name: str = "Claudey",
                 map_doc: dict | None = None) -> None:
        self.home = Path(home)
        self.home.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.clock = clock or Clock()
        self.store = Store(self.home / "world.db", self.clock)
        self.home_doc = map_doc or room.document()  # the original room, as shipped
        self.map_doc = self.home_doc
        if not self.store.meta("epoch"):
            self._create(seed, name)
        self.blobs = Blobs(self.home / "files")
        self.tools = Tools(self.store, self.blobs)
        self.settings = SettingsStore(self.store)
        self.memory = Memory(self.store)
        self.broker = Broker(self.store, self.settings, adapters or default_adapters(self.home))
        self.presence = Presence(self.clock)
        self.seed = int(self.store.meta("seed"))
        self.state = json.loads(self.store.one("SELECT doc FROM world_state")["doc"])
        self.store.tick = self.state["tick"]
        self._last_persist_ms = self.state["world_ms"]
        self._accumulator = 0.0
        self.broker.reconcile()
        self._clear_gesture()
        self._load_arrangement()
        self._rehome()

    # --- the map and the character that walks it -------------------------------------------------------

    def _character(self, wanted: str) -> str:
        """A pack that has since been removed falls back to the default; identity is unaffected."""
        return wanted if wanted in characters.packs() else characters.DEFAULT

    def _map_for(self, character: str) -> room.Map:
        return room.Map(self.map_doc, characters.packs()[character]["navRadius"])

    # --- arrangements of his home -------------------------------------------------------------------

    def _radius(self) -> float:
        return characters.packs()[self._character(self.settings.doc.display.character)]["navRadius"]

    def _original(self) -> dict:
        return decor.with_ids(self.home_doc)

    def _load_arrangement(self) -> None:
        """Use the chosen arrangement. If it no longer works, fall back to the original: he must always start."""
        chosen = self.store.meta("arrangement") or "original"
        row = self.store.one("SELECT doc FROM arrangements WHERE id=?", (chosen,))
        try:
            self.map_doc = json.loads(row["doc"]) if row else self._original()
            self.map = room.Map(self.map_doc, self._radius())
        except (ValueError, KeyError, TypeError) as error:
            log.warning("arrangement %s cannot be used (%s); using the original room", chosen, error)
            with self.store.write() as tx:
                tx.execute("UPDATE arrangements SET broken=1 WHERE id=?", (chosen,))
                tx.execute("UPDATE meta SET value='original' WHERE key='arrangement'")
            self.map_doc = self._original()
            self.map = room.Map(self.map_doc, self._radius())

    def arrangements(self) -> dict:
        current = self.store.meta("arrangement") or "original"

        def entry(id_, title, doc, changes, status, broken, created):
            return {"id": id_, "title": title, "changes": changes, "status": status, "broken": bool(broken),
                    "createdAt": created, "current": id_ == current,
                    "room": {"version": f"{id_}", "areas": doc.get("areas", []), "props": doc.get("props", [])}}

        def stored(row):
            try:
                doc, broken = json.loads(row["doc"]), row["broken"]
            except ValueError:  # damaged on disk: still listed, so it can be deleted
                doc, broken = {}, 1
            return entry(row["id"], row["title"], doc, json.loads(row["changes"]), row["status"], broken, row["created_at"])

        listed = [stored(r) for r in self.store.all("SELECT * FROM arrangements ORDER BY rowid DESC")]
        return {"arrangements": listed + [entry("original", "Original room", self._original(), [], "saved", 0, None)]}

    def _arrangement(self, tx, arrangement_id: str):
        row = tx.one("SELECT * FROM arrangements WHERE id=?", (arrangement_id,))
        if not row:
            raise WorldError("not_found", "No such arrangement", 404)
        return row

    def apply_arrangement(self, arrangement_id: str) -> None:
        """The owner's choice only: nothing he or a model does reaches this."""
        with self.store.write() as tx:
            row = None if arrangement_id == "original" else self._arrangement(tx, arrangement_id)
            try:
                doc = json.loads(row["doc"]) if row else self._original()
                if row:
                    decor.check(doc, self._radius())
                new_map = room.Map(doc, self._radius())
            except (ValueError, KeyError, TypeError) as error:
                raise WorldError("does_not_fit", f"That arrangement no longer fits: {error}", 409) from None
            tx.execute("UPDATE arrangements SET status='saved', applied_at=? WHERE id=?", (self.clock.iso(), arrangement_id))
            tx.execute("INSERT INTO meta VALUES('arrangement',?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                       (arrangement_id,))
            tx.audit("home.applied", {"id": arrangement_id})
            tx.emit("home.changed", {"id": arrangement_id})
            self.map_doc, self.map = doc, new_map
            self._rehome()
            if self.state["projectId"]:  # carry on with what he was making, at its new place
                self._resume_project()
            self.persist()

    def archive_arrangement(self, arrangement_id: str, archived: bool) -> None:
        with self.store.write() as tx:
            self._arrangement(tx, arrangement_id)
            if archived and arrangement_id == (self.store.meta("arrangement") or "original"):
                raise WorldError("in_use", "That is the room he is in now", 409)
            tx.execute("UPDATE arrangements SET status=? WHERE id=?", ("archived" if archived else "saved", arrangement_id))
            tx.emit("home.changed", {"id": arrangement_id})

    def delete_arrangement(self, arrangement_id: str) -> None:
        with self.store.write() as tx:
            self._arrangement(tx, arrangement_id)  # the original has no row, so it cannot be deleted
            if arrangement_id == (self.store.meta("arrangement") or "original"):
                raise WorldError("in_use", "That is the room he is in now", 409)
            tx.execute("DELETE FROM arrangements WHERE id=?", (arrangement_id,))
            tx.audit("home.deleted", {"id": arrangement_id})
            tx.emit("home.changed", {"id": arrangement_id})

    def _ideas_waiting(self) -> int:
        return self.store.one("SELECT COUNT(*) AS n FROM arrangements WHERE status='proposed'")["n"]

    def _propose_arrangement(self, job: dict, project: dict, plan: dict) -> None:
        """Turn a model's operations into a room waiting for approval. The current room does not change."""
        try:
            doc, changes, skipped = decor.propose(self.map_doc, plan.get("ops"), self._radius())
        except decor.Problem:
            raise WorldError("does_not_fit", "Nothing in the plan would fit safely") from None
        guard = self.broker.guard(job)
        arrangement_id = new_id("h")
        title = decor.safe_title(plan.get("name"), project["title"])
        with self.store.write() as tx:
            guard(tx)
            tx.execute("INSERT INTO arrangements VALUES(?,?,?,?,'proposed',0,?,NULL)",
                       (arrangement_id, title, room.dumps(doc), dumps(changes), self.clock.iso()))
            tx.execute("UPDATE projects SET status='done', cursor=?, updated_at=? WHERE id=?",
                       (project["steps"], self.clock.iso(), project["id"]))
            tx.execute("UPDATE requests SET status='done', updated_at=? WHERE project_id=?", (self.clock.iso(), project["id"]))
            body = f"I've drawn up “{title}”: {', '.join(changes[:6])}."
            if skipped:
                body += " I left out some of it, because " + skipped[0] + "."
            self._insert_message(tx, "creature", body + " Nothing changes until you say so.", [arrangement_id], None, None,
                                 "delivered")
            self.state["projectId"] = None
            tx.emit("home.changed", {"id": arrangement_id})
            tx.emit("request.changed", {})
        self._finish_pose()

    def _rehome(self) -> None:
        """After the map or the character changes, keep him where he is if that still makes sense."""
        s, c = self.state, self.state["creature"]
        if s.get("map") == self.map.version:
            return
        station = c["station"]
        path = None
        if station in self.map.stations and self.map.standable((c["x"], c["z"])):
            if c["activity"] == "walk":
                path = self.map.path((c["x"], c["z"]), station)
            elif math.dist((c["x"], c["z"]), self.map.stand(station)) < 0.05:
                path = []
        if path is None:  # his old spot is gone: start again from the spawn point
            x, z = self.map.stand(self.map.spawn)
            c.update(x=x, z=z, station=self.map.spawn, activity="idle", path=[], intent=None,
                     heading=self.map.stations[self.map.spawn]["facing"])
            s["until"] = s["world_ms"] + 3000
        else:
            c["path"] = [list(point) for point in path]
        s["map"] = self.map.version
        self.persist()

    # --- creation and persistence ------------------------------------------------------------------

    def _create(self, seed: int | None, name: str) -> None:
        seed = secrets.randbits(48) if seed is None else seed
        world_id, now = new_id("w"), self.clock.iso()
        spawn = self.map_doc["spawn"]
        x, z = self.map_doc["stations"][spawn]["stand"]
        state = {"world_ms": 0, "tick": 0, "decision": 0,
                 "creature": {"x": x, "z": z, "heading": 0.0, "activity": "idle", "station": spawn, "path": [],
                              "intent": None, "expression": "happy", "gesture": None, "gestureUntil": 0},
                 "energy": 0.85, "projectId": None, "nextGoalAt": 12_000, "nextStepAt": 0, "until": 4_000,
                 "wallArt": None, "easelArt": None, "completed": 0, "sinceReflection": [],
                 "lastGreetAt": None, "status": "settling in", "decor": []}
        with self.store.write() as tx:
            for key, value in (("epoch", new_id("e")), ("seed", str(seed)), ("mode", "running"), ("policy_fence", "0")):
                tx.execute("INSERT INTO meta VALUES(?,?)", (key, value))
            tx.execute("INSERT INTO creatures VALUES(?,?,?,?)", (new_id("c"), name, 1, now))
            tx.execute("INSERT INTO world_state VALUES(1,?,?,?)", (world_id, dumps(state), now))

    def persist(self, tx=None) -> None:
        self.state["tick"] = self.store.tick
        with self.store.write() as tx:
            tx.execute("UPDATE world_state SET doc=?, saved_at=? WHERE id=1", (dumps(self.state), self.clock.iso()))
        self._last_persist_ms = self.state["world_ms"]

    def close(self) -> None:
        self.broker.cancel_all("shutdown")
        self.persist()
        self.store.close()

    # --- basic facts -------------------------------------------------------------------------------

    @property
    def mode(self) -> str:
        return self.store.meta("mode")

    @property
    def creature(self) -> dict:
        row = self.store.one("SELECT * FROM creatures")
        return {"id": row["id"], "name": row["name"], "profileRevision": row["profile_rev"],
                "appearance": self._character(self.settings.doc.display.character)}

    def rng(self, *scope) -> random.Random:
        return random.Random(":".join(map(str, (self.seed, *scope))))

    def degraded(self) -> str | None:
        if shutil.disk_usage(self.home).free < MIN_FREE_BYTES:
            return self.store.degraded or "disk_low"
        if self.store.degraded:
            # Space is back: carry on only once a checkpoint actually succeeds.
            try:
                self.persist()
            except Exception:
                return self.store.degraded
            self.store.degraded = None
        return None

    def pose(self) -> dict:
        c = self.state["creature"]
        return {"x": round(c["x"], 3), "z": round(c["z"], 3), "heading": round(c["heading"], 3),
                "activity": c["activity"], "gesture": c["gesture"],
                "expression": mood.face(self.settings.doc.personality, self._lift(), c["expression"]),
                "station": c["station"], "activeRoute": self.broker.active_provider()}

    def _lift(self) -> float:
        return mood.offset(self.state, self.state["world_ms"])

    def _felt(self) -> tuple[dict, float] | None:
        """The strongest intense feeling and how strong, 0.25 to 1. None in the normal, balanced mode."""
        felt = mood.feelings(self.settings.doc.personality)
        return (mood.FEELINGS[felt[0][0]], felt[0][1] / 4) if felt else None

    def project(self, project_id: str | None = None) -> dict | None:
        project_id = project_id or self.state["projectId"]
        row = self.store.one("SELECT * FROM projects WHERE id=?", (project_id,)) if project_id else None
        if not row:
            return None
        plan = json.loads(row["plan"])
        return {"id": row["id"], "tool": row["tool"], "subject": row["subject"], "title": row["title"],
                "status": row["status"], "cursor": row["cursor"], "steps": len(plan), "artifactId": row["artifact_id"],
                "evidence": json.loads(row["evidence"]), "plan": plan, "updatedAt": row["updated_at"]}

    def summary(self) -> dict:
        project = self.project()
        if project:
            del project["plan"]
        saved = self.store.one("SELECT saved_at FROM world_state")["saved_at"]
        return {"mode": self.mode, "observed": self.presence.observed, "status": self.state["status"],
                "energy": round(self.state["energy"], 2), "project": project, "wallArt": self.state["wallArt"],
                "easelArt": self.state["easelArt"], "decor": self.state["decor"], "lastSavedAt": saved,
                "degraded": self.degraded(), "requests": self.open_requests(),
                "unread": self.store.one("SELECT COUNT(*) AS n FROM messages WHERE role='creature' AND read_at IS NULL")["n"]}

    def snapshot(self) -> dict:
        with self.store.write() as tx:  # cursor and state from the same transaction
            epoch = self.store.meta("epoch")
            seq = tx.one("SELECT COALESCE(MAX(seq),0) AS s FROM events WHERE epoch=?", (epoch,))["s"]
            easel = self._artifact_revision(self.state["easelArt"])
            wall = self._artifact_revision(self.state["wallArt"])
            return {"schemaVersion": 1, "epoch": epoch, "seq": seq, "tick": self.store.tick,
                    "creature": self.creature, "pose": self.pose(), "room": self.map.describe(),
                    "easelRevision": easel, "wallRevision": wall, **self.summary()}

    def events_after(self, epoch: str, after: int, limit: int = 500) -> dict:
        current = self.store.meta("epoch")
        bounds = self.store.one("SELECT COALESCE(MIN(seq),0) AS lo, COALESCE(MAX(seq),0) AS hi FROM events WHERE epoch=?",
                                (current,))
        if epoch != current or after > bounds["hi"] or (bounds["lo"] and after < bounds["lo"] - 1):
            return {"resync": True, "epoch": current, "events": []}
        rows = self.store.all("SELECT * FROM events WHERE epoch=? AND seq>? ORDER BY seq LIMIT ?", (current, after, limit))
        return {"resync": False, "epoch": current, "events": [
            {"schemaVersion": 1, "epoch": r["epoch"], "seq": r["seq"], "tick": r["tick"], "type": r["type"],
             "at": r["at"], "data": json.loads(r["data"])} for r in rows]}

    def _artifact_revision(self, artifact_id: str | None) -> int:
        row = self.store.one("SELECT revision FROM artifacts WHERE id=?", (artifact_id,)) if artifact_id else None
        return row["revision"] if row else 0

    def _status(self, text: str) -> None:
        if self.state["status"] != text:
            self.state["status"] = text
            with self.store.write() as tx:
                self.persist()
                tx.emit("creature.status", {"status": text, "activity": self.state["creature"]["activity"]})

    # --- the scheduler -----------------------------------------------------------------------------

    def advance(self, seconds: float) -> None:
        """Move the world forward by `seconds` of running time."""
        change = self.presence.poll()
        if change:
            self._observation(change)
        if self.mode != "running" or self.degraded():
            return
        self._collect_jobs()
        total = seconds * 1000
        # While moving, use the fixed step; otherwise jump straight to the next due moment.
        while total > 0 and self.mode == "running":
            step = min(total, STEP_MS) if self._moving() else min(total, max(STEP_MS, self._due_in_ms()))
            self.state["world_ms"] += int(step)
            self.store.tick += max(1, int(step / STEP_MS))
            self._update(step)
            total -= step
        if self.state["world_ms"] - self._last_persist_ms >= PERSIST_EVERY_MS:
            self.persist()

    def next_wake_seconds(self) -> float:
        if self.mode != "running":
            return 1.0 if self.presence.observed or self.presence.leases else 30.0
        if self._moving() or self.presence.observed:
            return STEP_MS / 1000
        if self.broker.handles:
            return 0.25
        return min(30.0, max(STEP_MS, self._due_in_ms()) / 1000)

    def _moving(self) -> bool:
        c = self.state["creature"]
        return c["activity"] == "walk" or c["gesture"] is not None

    def _due_in_ms(self) -> float:
        s, now = self.state, self.state["world_ms"]
        c = s["creature"]
        if c["activity"] in ("work", "sit"):
            due = [s["nextStepAt"]]
        elif c["activity"] == "idle":
            due = [s["until"]] if s["projectId"] else [s["until"], s["nextGoalAt"]]
        else:
            due = [s["until"]]
        replies = self.store.one("SELECT 1 FROM messages WHERE role='owner' AND status IN ('queued','deferred')")
        if replies:
            due.append(now + 500)
        return max(0, min(due) - now)

    def _update(self, dt_ms: float) -> None:
        s, c, now = self.state, self.state["creature"], self.state["world_ms"]
        self._energy(dt_ms)
        self._answer_messages()
        if c["gesture"]:
            # A greeting holds the animation layer; the logical step resumes where it was.
            s["nextStepAt"] += int(dt_ms)
            s["until"] += int(dt_ms)
            if now >= c["gestureUntil"]:
                self._clear_gesture()
            return
        activity = c["activity"]
        if activity in ("idle", "look", "rest") and not s["projectId"] and self._start_requested():
            return
        if activity == "walk":
            self._walk(dt_ms / 1000)
        elif activity in ("work", "sit"):
            if now >= s["nextStepAt"]:
                self._work_step()
        elif activity in ("look", "rest"):
            if now >= s["until"] and (activity == "look" or s["energy"] > 0.6):
                c["activity"], c["expression"] = "idle", "content"
                s["until"] = now + 3000
                self._status("pottering about")
        else:
            self._idle()

    def _energy(self, dt_ms: float) -> None:
        activity = self.state["creature"]["activity"]
        per_hour = {"rest": 2.4, "work": -0.45, "sit": -0.35, "walk": -0.25}.get(activity, 0.05)
        self.state["energy"] = min(1.0, max(0.05, self.state["energy"] + per_hour * dt_ms / 3_600_000))

    def _idle(self) -> None:
        s, now = self.state, self.state["world_ms"]
        if now < s["until"]:
            return
        if s["projectId"]:
            self._resume_project()
        elif now >= s["nextGoalAt"]:
            self._decide()
        else:
            rng = self.rng("potter", now)
            felt = self._felt()
            if s["energy"] < 0.3:
                self._go(self.map.offering("rest"), "rest", "heading off for a nap")
            elif felt and rng.random() < felt[1]:  # carried away by it, right where he stands
                doing, expression, gesture = rng.choice(felt[0]["habits"])
                s["until"] = now + rng.randint(8_000, 20_000)
                s["creature"]["expression"] = expression
                if gesture:
                    self._gesture(gesture, 2200, expression)
                self._status(doing)
            else:
                choices = [(name, st["offers"][0], st["potter"]["going"], st["potter"]["weight"])
                           for name, st in self.map.stations.items() if "potter" in st]
                choices.append((None, "idle", "pottering about", 3))
                spot, intent, text, _ = rng.choices(choices, [c[3] for c in choices])[0]
                if spot:
                    self._go(spot, intent, text)
                else:
                    s["until"] = now + rng.randint(15_000, 45_000)
                    doing, expression, gesture = rng.choice(habits.HERE)
                    s["creature"]["expression"] = expression
                    if gesture:
                        self._gesture(gesture, 2200, expression)
                    self._status(doing)

    def _go(self, station: str, intent: str, status: str) -> None:
        c = self.state["creature"]
        waypoints = self.map.path((c["x"], c["z"]), station)
        if waypoints is None:
            self.state["until"] = self.state["world_ms"] + 20_000
            self._status(f"couldn't reach the {self.map.stations[station]['label']}, trying something else")
            return
        c.update(activity="walk", path=[list(p) for p in waypoints], station=station, intent=intent,
                 expression="content")
        self._status(status)

    def _walk(self, dt: float) -> None:
        c = self.state["creature"]
        felt = self._felt()
        budget = WALK_SPEED * dt * (1 + (felt[0]["pace"] - 1) * felt[1] if felt else 1)
        while c["path"] and budget > 0:
            tx, tz = c["path"][0]
            dx, dz = tx - c["x"], tz - c["z"]
            distance = math.hypot(dx, dz)
            if distance > 1e-6:
                c["heading"] = math.atan2(dx, dz)
            if distance <= budget:
                c["x"], c["z"] = tx, tz
                c["path"].pop(0)
                budget -= distance
            else:
                c["x"] += dx / distance * budget
                c["z"] += dz / distance * budget
                budget = 0
        if not c["path"]:
            self._arrive()

    def _arrive(self) -> None:
        s, c, now = self.state, self.state["creature"], self.state["world_ms"]
        station, intent = c["station"], c["intent"]
        c["heading"] = self.map.stations[station]["facing"]
        doing = self.map.stations[station].get("potter", {}).get("doing")
        if station in habits.AT:
            doing = self.rng("at", station, now).choice([doing or habits.AT[station][0], *habits.AT[station]])
        if intent in ("work", "sit"):
            c["activity"], c["expression"] = intent, "thoughtful"
            s["nextStepAt"] = now + 3000
            project = self.project()
            doing_now = {"paint": "painting", "build": "building", "renovate": "planning"}.get(project["tool"], "writing") if project else ""
            self._status(f"{doing_now} “{project['title']}”" if project else "working")
        elif intent == "rest":
            c["activity"], c["expression"] = "rest", "sleepy"
            s["until"] = now + 90_000
            self._status(doing or "having a nap")
        elif intent == "look":
            c["activity"], c["expression"] = "look", "curious"
            s["until"] = now + 20_000
            self._status(doing or f"looking at the {self.map.stations[station]['label']}")
        else:
            c["activity"], c["expression"] = "idle", "content"
            s["until"] = now + 12_000
            self._status(doing or "pottering about")
        self.persist()

    # --- choosing what to do -------------------------------------------------------------------------

    def candidates(self) -> list[dict]:
        """Rank candidate goals from traits, energy, novelty, learned preferences and a seeded nudge."""
        traits = self.settings.doc.personality
        preferences = self.memory.preferences()
        energy = self.state["energy"]
        rng = self.rng("decide", self.state["decision"])
        recent = [(r["tool"], r["subject"]) for r in
                  self.store.all("SELECT tool, subject FROM projects ORDER BY rowid DESC LIMIT 4")]
        out = []
        for tool, subjects, base in (("paint", art.SUBJECTS, 0.5 + 0.2 * traits.playfulness),
                                     ("notebook", writing.KINDS, 0.5 + 0.2 * traits.calm)):
            tool_recent = sum(1 for t, _ in recent[:2] if t == tool)
            for subject in subjects:
                factors = {
                    "trait": base,
                    "preference": 0.7 * preferences.get(f"tool:{tool}", 0) + 0.8 * preferences.get(f"subject:{subject}", 0),
                    "novelty": traits.curiosity * (0.35 if all(s != subject for _, s in recent) else -0.25),
                    "variety": -0.15 * tool_recent,
                    "tired": -0.5 if energy < 0.25 else 0.0,
                    "whim": rng.uniform(0, 0.45),
                }
                if felt := self._felt():
                    factors["mood"] = 0.8 * felt[1] if subject in felt[0]["likes"] else 0.0
                out.append({"tool": tool, "subject": subject, "score": round(sum(factors.values()), 3),
                            "factors": {k: round(v, 3) for k, v in factors.items()}})
        if self._may_invent():
            factors = {"trait": 0.5 + 0.2 * traits.playfulness, "treat": 0.35,  # rare, so keen when it can
                       "preference": 0.7 * preferences.get("tool:build", 0),
                       "tired": -0.5 if energy < 0.25 else 0.0, "whim": rng.uniform(0, 0.45)}
            out.append({"tool": "build", "subject": "toy", "score": round(sum(factors.values()), 3),
                        "factors": {k: round(v, 3) for k, v in factors.items()}})
        out.append({"tool": "rest", "subject": "nap", "factors": {"tired": round(2.6 * (0.55 - energy), 3)},
                    "score": round(2.6 * (0.55 - energy), 3)})
        return sorted(out, key=lambda item: item["score"], reverse=True)

    def _may_invent(self) -> bool:
        """A toy of his own costs a helper job, so only when one can start now, and not often."""
        if not self.settings.doc.activity.inventToys or self.broker.waiting_reason():
            return False
        if self.settings.doc.limits.onlyWhileWatched and not self.presence.observed:
            return False
        last = self.store.one("SELECT created_at FROM projects WHERE tool='build' AND subject='toy' ORDER BY rowid DESC LIMIT 1")
        return not last or self.clock.utc() - parse(last["created_at"]) >= TOY_GAP

    def _decide(self) -> None:
        started = time.monotonic()
        s, now = self.state, self.state["world_ms"]
        _, fallback = self.broker.resolve("planning")
        ranked = self.candidates()
        best = ranked[0]
        top = max((k for k in best["factors"] if k != "whim"), key=lambda k: best["factors"][k], default="whim")
        reason = f"{best['tool']}:{best['subject']} (mostly {top})" + (f"; local fallback: {fallback}" if fallback else "")
        s["decision"] += 1
        pace = self.settings.doc.activity
        shortest, longest = pace.goalIntervalSec, pace.goalIntervalMaxSec or pace.goalIntervalSec
        s["nextGoalAt"] = now + int(self.rng("jitter", s["decision"]).uniform(shortest, longest) * 1000)
        with self.store.write():
            self.broker.record_run("planning", LOCAL, reason, "succeeded", int((time.monotonic() - started) * 1000))
            if best["tool"] != "rest":
                self._start_project(best, ranked[1:4])
            self.persist()
        if best["tool"] == "rest":
            self._go(self.map.offering("rest"), "rest", "feeling sleepy, off for a nap")
        else:
            self._resume_project()

    # --- what the owner asked for ------------------------------------------------------------------

    def open_requests(self) -> list[dict]:
        rows = self.store.all("SELECT * FROM requests WHERE status IN ('queued','started') ORDER BY rowid")
        held = any(r["tool"] in HELPER_ONLY and r["status"] == "queued" for r in rows) and self.broker.waiting_reason()
        return [{"id": r["id"], "tool": r["tool"], "label": r["title"] or r["brief"],
                 "status": "waiting" if held and r["tool"] in HELPER_ONLY and r["status"] == "queued" else r["status"]}
                for r in rows]

    def _request_for(self, project_id: str):
        return self.store.one("SELECT * FROM requests WHERE project_id=?", (project_id,))

    def _queue(self, tx, call: commands.Call, message_id: str) -> None:
        tool = {"paint": "paint", "write": "notebook", "build": "build", "renovate": "renovate"}[call.name]
        subject = (call.args.subject if call.name == "paint" else call.args.kind if call.name == "write"
                   else "app" if call.name == "build" else "home")
        waiting = tx.one("SELECT * FROM requests WHERE tool=? AND status IN ('queued','started') ORDER BY rowid DESC", (tool,))
        vague = call.name in ("paint", "write") and not commands.describes_something(call)
        now = self.clock.iso()
        if waiting and (vague or waiting["status"] == "queued"):
            if not vague:  # they changed their mind before he started: keep the newer wish
                tx.execute("UPDATE requests SET subject=?, brief=?, title=?, message_id=?, updated_at=? WHERE id=?",
                           (subject, call.args.brief, call.args.title, message_id, now, waiting["id"]))
        else:
            if tx.one("SELECT COUNT(*) AS n FROM requests WHERE status='queued'")["n"] >= MAX_QUEUED:
                raise WorldError("list_full", "his list is already full")
            tx.execute("INSERT INTO requests VALUES(?,?,?,?,?,?,?,?,?,?)",
                       (new_id("q"), message_id, tool, subject, call.args.brief, call.args.title, "queued", None, now, now))
        tx.emit("request.changed", {"tool": tool})

    def _accept(self, tx, calls: list[commands.Call], message_id: str) -> tuple[list[tuple], str | None]:
        """Check every command against the world before any of them takes effect.

        Returns the moves to make once saved, and why a command was refused (if one was).
        """
        for call in calls:
            if call.name == "go_to" and call.args.station not in self.map.stations:
                return [], "there is no such place in my room"
        # Painting and writing have a local fallback; these have none, so refuse rather than promise.
        if any(c.name == "renovate" for c in calls) and self._ideas_waiting() >= MAX_IDEAS:
            return [], "I already have some room ideas waiting for you in the Home tab. Look at those first"
        if any(c.name in HELPER_ONLY for c in calls):
            state = self.broker.creative_state()
            if state["route"] == LOCAL or state["blocked"]:
                why = ("my building helper's limits are set to zero in Settings" if state["blocked"] == "limits_zero"
                       else "I need a making-things helper to build, and none is ready (see Settings)")
                return [], why
        moves = []
        for call in calls:
            if call.name in MADE:
                try:
                    self._queue(tx, call, message_id)
                except WorldError as error:
                    return moves, error.message
            elif call.name == "cancel_requests":
                tx.execute("UPDATE requests SET status='cancelled', updated_at=? WHERE status='queued'", (self.clock.iso(),))
                tx.emit("request.changed", {})
            elif call.name == "rest":
                moves.append((self.map.offering("rest"), "rest", "going for a nap, as you said"))
            else:
                station = call.args.station
                intent = self.map.stations[station]["offers"][0]
                intent = intent if intent in ("look", "rest") else "idle"
                moves.append((station, intent, f"going to the {self.map.stations[station]['label']} for you"))
        return moves, None

    def _start_requested(self) -> bool:
        """Begin the oldest thing the owner asked for. Skips the usual weighing of what to do."""
        if self.state["projectId"]:
            return False
        rows = self.store.all("SELECT * FROM requests WHERE status='queued' ORDER BY rowid")
        # Building waits for the allowance; other things on the list do not wait behind it.
        row = next((r for r in rows if r["tool"] not in HELPER_ONLY or not self.broker.waiting_reason()), None)
        if not row:
            return False
        self.state["decision"] += 1
        choice = {"tool": row["tool"], "subject": row["subject"], "score": 0, "factors": {"asked": 1.0}}
        with self.store.write() as tx:
            project_id = self._start_project(choice, [], title=row["title"])
            tx.execute("UPDATE requests SET status='started', project_id=?, updated_at=? WHERE id=?",
                       (project_id, self.clock.iso(), row["id"]))
            self.broker.record_run("planning", LOCAL, f"{row['tool']}: because you asked", "succeeded", 0)
            tx.emit("request.changed", {})
        self._resume_project()
        return True

    def _start_project(self, choice: dict, runners_up: list[dict], title: str | None = None) -> str:
        tool, subject = choice["tool"], choice["subject"]
        rng = self.rng("project", self.state["decision"])
        preferences = self.memory.preferences()
        if tool == "paint":
            named, steps, choices = art.plan(rng, subject, preferences)
        elif tool == "build":  # one step, and only a helper can do it
            named, idea = rng.choice(habits.TOYS) if subject == "toy" else ("A little something", None)
            steps, choices = [{"label": "writing the code", "type": "computer.new", "args": {}}], {"idea": idea} if idea else {}
        elif tool == "renovate":
            named, steps, choices = "A new look", [{"label": "sketching ideas", "type": "home.propose", "args": {}}], {}
        else:
            named, steps, choices = writing.plan(rng, subject, self._writing_context())
        title = title or named
        personality = self.settings.doc.personality
        if tool == "notebook" or mood.feelings(personality):  # fixed now, so it cannot change halfway through
            choices = {**choices, "mood": mood.for_making(personality, self._lift(), self.state["energy"])}
        if "title" in steps[0]["args"]:
            steps[0]["args"]["title"] = title
        evidence = {"factors": choice["factors"], "score": choice["score"], "choices": choices,
                    "alternatives": [f"{c['tool']}:{c['subject']}" for c in runners_up],
                    "memories": self.memory.evidence(f"tool:{tool}") + self.memory.evidence(f"subject:{subject}")}
        project_id, now = new_id("p"), self.clock.iso()
        with self.store.write() as tx:
            tx.execute("INSERT INTO projects VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                       (project_id, tool, subject, title, "active", dumps(steps), 0, dumps(evidence), None, 0, now, now))
            self.state["projectId"] = project_id
            if tool == "paint":
                self.state["easelArt"] = None
            self.persist()
            tx.emit("project.started", {"projectId": project_id, "tool": tool, "title": title})
        return project_id

    def _writing_context(self) -> dict:
        local = self.clock.utc().astimezone()
        part = "night" if local.hour < 5 or local.hour >= 21 else "morning" if local.hour < 12 else \
            "afternoon" if local.hour < 18 else "evening"
        last = self.store.one("SELECT title FROM projects WHERE status='done' ORDER BY updated_at DESC, rowid DESC LIMIT 1")
        heard = self.memory.recent(1, "heard")
        return {"part_of_day": part, "date": local.strftime("%d %B"), "energy": self.state["energy"],
                "last_work": last["title"] if last else None,
                "heard": bool(heard), "subjects": list(art.SUBJECTS.values())}

    def _resume_project(self) -> None:
        project = self.project()
        if not project or project["status"] != "active":
            self.state["projectId"] = None
            return
        intent, verb = {"paint": ("work", "paint"), "notebook": ("sit", "write"), "build": ("sit", "code"),
                        "renovate": ("sit", "code")}[project["tool"]]
        station = self.map.offering(verb)
        c = self.state["creature"]
        if c["station"] == station and not c["path"]:
            self._arrive_at_work(intent)
        else:
            doing_verb = {"build": "build", "renovate": "plan"}.get(project["tool"], verb)
            self._go(station, intent, f"off to the {self.map.stations[station]['label']} to {doing_verb} “{project['title']}”")

    def _arrive_at_work(self, intent: str) -> None:
        self.state["creature"]["intent"] = intent
        self._arrive()

    # --- making things ----------------------------------------------------------------------------

    def _work_step(self) -> None:
        s = self.state
        s["nextStepAt"] = s["world_ms"] + self.settings.doc.activity.workStepSec * 1000
        project = self.project()
        if not project or project["status"] != "active":
            self._finish_pose()
            return
        if any(job["projectId"] == project["id"] for _, job in self.broker.handles.values()):
            return  # waiting for a delegated step
        if project["cursor"] >= project["steps"]:
            self._complete(project)
            return
        adapter, fallback = self.broker.resolve("creative_design")
        if project["tool"] in HELPER_ONLY:
            self._build_step(project, adapter, fallback)
            return
        # One delegated job per project at most: it finishes the piece, or local rules carry on.
        if (adapter.id != LOCAL and project["cursor"] > 0 and self._may_delegate(project)
                and self._delegate(adapter, project)):
            return
        self._local_step(project, fallback)

    def _build_step(self, project: dict, adapter: Adapter, fallback: str | None) -> None:
        job = self.store.one("SELECT id, status FROM jobs WHERE project_id=? ORDER BY rowid DESC LIMIT 1", (project["id"],))
        if job:  # it ended without a page: stopped part way, or failed
            run = self.store.one("SELECT reason FROM runs WHERE job_id=?", (job["id"],))
            self._end_build(project, run["reason"] if run else job["status"], again=job["status"] == "cancelled")
        elif adapter.id == LOCAL or not self._may_delegate(project):
            self._end_build(project, fallback or "no_helper", again=False)
        else:
            self._delegate(adapter, project)

    def _end_build(self, project: dict, why: str, *, again: bool) -> None:
        """No page came of it. Either put it back on the list or tell the owner plainly."""
        said = {"malformed_output": "what came back wasn't a working page", "timeout": "it took too long",
                "quota_exhausted": "my helper has used up its allowance", "does_not_fit": "nothing in the plan would fit safely", "auth_expired": "my helper needs signing in again"
                }.get(why.split(":")[0], why.replace("_", " "))
        with self.store.write() as tx:
            tx.execute("UPDATE projects SET status='deferred', updated_at=? WHERE id=?", (self.clock.iso(), project["id"]))
            if again:
                tx.execute("UPDATE requests SET status='queued', project_id=NULL WHERE project_id=?", (project["id"],))
            elif project["subject"] != "toy":  # his own idea: drop it quietly, nobody was waiting
                tx.execute("UPDATE requests SET status='cancelled' WHERE project_id=?", (project["id"],))
                doing_what = "planning" if project["tool"] == "renovate" else "building"
                self._insert_message(tx, "creature", f"I couldn't finish {doing_what} “{project['title']}”: {said}. "
                                     "Ask me again and I'll have another go.", [], None, None, "delivered")
            self.state["projectId"] = None
            tx.emit("request.changed", {})
            tx.emit("project.deferred", {"projectId": project["id"], "reason": why})
        self._finish_pose()

    def _action_for(self, project: dict, step: dict) -> dict:
        creating = step["type"] in ("paint.new_canvas", "notebook.new")
        artifact = None if creating else project["artifactId"]
        return {"type": step["type"], "actionId": f"{project['id']}:{project['cursor']}", "targetId": artifact,
                "expectedRevision": self._artifact_revision(artifact), "args": step["args"]}

    def _advance_cursor(self, project: dict):
        def after(tx, result):
            tx.execute("UPDATE projects SET cursor=cursor+1, attempts=0, artifact_id=?, updated_at=? WHERE id=?",
                       (result["artifactId"], self.clock.iso(), project["id"]))
        return after

    def _finish_plan(self, project: dict):
        """A delegated answer is the whole piece, so no local steps are painted over it."""
        def after(tx, result):
            tx.execute("UPDATE projects SET cursor=?, attempts=0, artifact_id=?, updated_at=? WHERE id=?",
                       (project["steps"], result["artifactId"], self.clock.iso(), project["id"]))
        return after

    def _local_step(self, project: dict, fallback: str | None) -> None:
        started = time.monotonic()
        step = project["plan"][project["cursor"]]
        reason = f"{step['label']} for “{project['title']}”" + (f"; local fallback: {fallback}" if fallback else "")
        try:
            result = self.tools.apply(self._action_for(project, step), project_id=project["id"],
                                      after=self._advance_cursor(project))
        except (WorldError, OSError) as exc:
            self._step_failed(project, reason, getattr(exc, "code", "io_error"))
            return
        self.broker.record_run("creative_design", LOCAL, reason, "succeeded", int((time.monotonic() - started) * 1000))
        self._after_step(project, result, step["label"])

    def _after_step(self, project: dict, result: dict, label: str) -> None:
        if project["tool"] == "paint":
            self.state["easelArt"] = result["artifactId"]
        self._status(f"{label} for “{project['title']}”")
        self.persist()

    def _step_failed(self, project: dict, reason: str, code: str) -> None:
        """Cap attempts, back off, then set the project aside. The last good revision stays."""
        self.broker.record_run("creative_design", LOCAL, f"{reason}: {code}", "failed", 0)
        with self.store.write() as tx:
            tx.execute("UPDATE projects SET attempts=attempts+1, updated_at=? WHERE id=?", (self.clock.iso(), project["id"]))
            attempts = tx.one("SELECT attempts FROM projects WHERE id=?", (project["id"],))["attempts"]
            if attempts >= MAX_STEP_ATTEMPTS:
                tx.execute("UPDATE projects SET status='deferred' WHERE id=?", (project["id"],))
                tx.execute("UPDATE requests SET status='cancelled' WHERE project_id=?", (project["id"],))
                self.state["projectId"] = None
                mood.nudge(self.state, self.state["world_ms"], "gave_up")
                tx.emit("project.deferred", {"projectId": project["id"], "reason": code})
        self.state["nextStepAt"] = self.state["world_ms"] + 30_000 * attempts
        if attempts >= MAX_STEP_ATTEMPTS:
            self._finish_pose()

    def _may_delegate(self, project: dict) -> bool:
        if self.store.one("SELECT 1 FROM jobs WHERE project_id=?", (project["id"],)):
            return False
        # Something you asked for may be finished after you leave; his own ideas wait for company.
        if (self.settings.doc.limits.onlyWhileWatched and not self.presence.observed
                and not self._request_for(project["id"])):
            return False
        # A private page, and anything about it, never leaves the machine.
        return not self.store.one("SELECT 1 FROM artifacts WHERE id=? AND visibility='private'", (project["artifactId"],))

    def _context_for(self, project: dict) -> dict:
        """Everything about a project that may be sent out. No messages, memories or file contents."""
        context = {"tool": project["tool"], "title": project["title"],
                   "step": project["plan"][project["cursor"]]["label"]}
        if feeling := project["evidence"].get("choices", {}).get("mood"):
            context["mood"] = feeling
        if project["tool"] == "paint":
            colours = [item["color"] for step in project["plan"] for key in ("shapes", "strokes")
                       for item in step["args"].get(key, [])]
            context.update(subject=art.SUBJECTS.get(project["subject"], project["subject"]),
                           background=project["plan"][0]["args"].get("background", "#FFF6EA"),
                           palette=list(dict.fromkeys(colours))[:6])
        elif project["tool"] == "notebook":
            context["kind"] = writing.KINDS.get(project["subject"], "a short piece")
        if project["tool"] == "renovate":
            context["layout"] = decor.describe(self.map_doc)
        if project["subject"] == "toy":
            context["idea"] = dict(habits.TOYS).get(project["title"], "a tiny toy")
        asked = self._request_for(project["id"])
        if asked:
            context["request"] = asked["brief"]
            context.pop("palette", None)  # their words decide the colours, not the stand-in picture's
        return context

    def _delegate(self, adapter: Adapter, project: dict) -> bool:
        """Ask an eligible external adapter for the next actions. Falls back to local rules when refused."""
        allowed = list(DELEGATED[project["tool"]])
        try:
            job = self.broker.admit(adapter, "creative_design", project_id=project["id"],
                                    target_id=project["artifactId"],
                                    expected_revision=self._artifact_revision(project["artifactId"]),
                                    up_to_ms=BUILD_TIMEOUT_MS if project["tool"] in HELPER_ONLY else None)
        except WorldError as exc:
            if project["tool"] in HELPER_ONLY:
                self._end_build(project, exc.code, again=exc.code.startswith("cap_"))
            else:
                self._local_step(project, exc.code)
            return True
        # Only allowlisted, non-private context leaves the daemon.
        context = self._context_for(project)
        with self.store.write() as tx:
            tx.audit("job.context", {"jobId": job["jobId"], "route": adapter.id,
                                     "categories": sorted({"request": "owner_request", "layout": "room_layout"}.get(k, k) for k in context),
                                     "bytes": len(dumps(context).encode())})
        self.broker.start(job, {"schemaVersion": 1, "role": "creative_design", "projectId": project["id"],
                                "deadlineMs": job["deadlineMs"], "allowedActions": allowed,
                                "context": context})
        self._status(f"thinking about “{project['title']}” with {adapter.label}")
        return True

    def _collect_jobs(self) -> None:
        for job, result in self.broker.poll():
            if job["role"] == "dialogue":
                self._collect_reply(job, result)
                continue
            project = self.project(job["projectId"])
            status, reason, usage = result.get("status", "failed"), result.get("reason", ""), result.get("usage")
            if status == "succeeded" and project and project["status"] == "active":
                try:
                    self._commit_delegated(job, project, result)
                    reason = "applied"
                except WorldError as exc:
                    status, reason = ("cancelled" if exc.code == "fenced" else "failed"), exc.code
            self.broker.finish(job, status, reason or status, usage)

    def _collect_reply(self, job: dict, result: dict) -> None:
        status, reason = result.get("status", "failed"), result.get("reason", "")
        row = self.store.one("SELECT * FROM messages WHERE id=? AND status IN ('queued','deferred')", (job["targetId"],))
        if status == "succeeded" and row:
            try:
                try:
                    said, calls = commands.read_answer(str(result.get("text", "")))
                except ValueError as error:
                    with self.store.write() as tx:  # kept on this computer, to find out what went wrong
                        tx.audit("chat.rejected", {"why": str(error)[:200], "answer": str(result.get("text", ""))[:800]})
                    raise WorldError("malformed_output", str(error)[:120]) from None
                if not any(c.name in MADE for c in calls):
                    # A model that talks about painting but forgets the command must not lose the request.
                    calls += [c for c in commands.read_locally(row["body"]) if c.name in MADE]
                text = chat.tidy(said)
                if not text:
                    raise WorldError("malformed_output", "Empty reply")
                self._reply_to(row, None, remote=text, guard=self.broker.guard(job), calls=calls)
                reason = "replied" + (f" and understood: {', '.join(c.name for c in calls)}" if calls else "")
            except WorldError as exc:
                status, reason = ("cancelled" if exc.code == "fenced" else "failed"), exc.code
                if exc.code == "malformed_output":
                    reason = f"{exc.code}: {exc.message}"
        self.broker.finish(job, status, reason or status, result.get("usage"))

    def _commit_delegated(self, job: dict, project: dict, result: dict) -> None:
        proposed = result.get("actions")
        if not isinstance(proposed, list) or not 1 <= len(proposed) <= 4:
            raise WorldError("malformed_output", "Adapter proposed no usable actions")
        if project["tool"] == "renovate":
            plan = proposed[0].get("args") if isinstance(proposed[0], dict) and proposed[0].get("type") == "home.propose" else None
            if not isinstance(plan, dict):
                raise WorldError("malformed_output", "Adapter proposed no plan")
            self._propose_arrangement(job, project, plan)
            return
        allowed = set(DELEGATED[project["tool"]])
        guard = self.broker.guard(job)
        with self.store.write():
            revision = job["expectedRevision"]
            for index, item in enumerate(proposed):
                if not isinstance(item, dict):
                    raise WorldError("malformed_output", "Action must be an object")
                committed = self.tools.apply(
                    {"type": item.get("type"), "args": item.get("args"), "actionId": f"{job['attemptId']}:{index}",
                     "targetId": job["targetId"], "expectedRevision": revision},
                    project_id=project["id"], allowed=allowed, provenance=job["route"], guard=guard,
                    after=self._finish_plan(project) if index == 0 else None)
                revision = committed["version"]
        self._after_step(project, committed, "applied a suggestion")

    def _finish_pose(self) -> None:
        c = self.state["creature"]
        c["activity"], c["expression"] = "idle", "content"
        self.state["until"] = self.state["world_ms"] + 8000
        self._status("pottering about")

    def _complete(self, project: dict) -> None:
        s = self.state
        traits = self.settings.doc.personality
        rng = self.rng("complete", project["id"], s["completed"])
        kind = {"paint": "drawing", "notebook": "note", "build": "app"}[project["tool"]]
        visibility = self.store.one("SELECT visibility FROM artifacts WHERE id=?", (project["artifactId"],))["visibility"]
        share_chance = traits.sociability * (0.4 if self.presence.observed else 0.95)
        asked = self._request_for(project["id"])
        share = visibility == "shared" and (bool(asked) or rng.random() < share_chance)
        verb = {"drawing": "painted", "note": "wrote", "app": "built"}[kind]
        with self.store.write() as tx:
            tx.execute("UPDATE projects SET status='done', updated_at=? WHERE id=?", (self.clock.iso(), project["id"]))
            memory_id = self.memory.add(
                "episode", f"I {verb} “{project['title']}” ({project['subject']}).",
                tags=[project["tool"], project["subject"]], private=visibility == "private")
            self._settle_wishes(tx, project)
            tx.execute("UPDATE requests SET status='done', updated_at=? WHERE project_id=?", (self.clock.iso(), project["id"]))
            s["completed"] += 1
            mood.nudge(s, s["world_ms"], "finished")
            s["sinceReflection"].append(memory_id)
            s["projectId"] = None
            if kind == "drawing":
                s["wallArt"] = project["artifactId"]
                s["easelArt"] = project["artifactId"]
            if share:
                body = rng.choice([f"I {verb} “{project['title']}” while I was thinking. Want to see?",
                                   f"Look! I finished “{project['title']}”.",
                                   f"I left “{project['title']}” for you."])
                if asked:
                    body = f"Here's “{project['title']}”, which you asked for."
                    if kind == "app":
                        body += " Open it to try it out."
                    elif not tx.one("SELECT 1 FROM jobs WHERE project_id=? AND status='succeeded'", (project["id"],)):
                        body += " I made it with my own simple brushes, so it may not look just as you pictured."
                self._insert_message(tx, "creature", body, [project["artifactId"]], None, None, "delivered")
            tx.emit("project.completed", {"projectId": project["id"], "title": project["title"],
                                          "artifactId": project["artifactId"], "shared": share})
            self.persist()
        self._reflect()
        c = s["creature"]
        c["activity"], c["expression"] = "idle", "proud"
        c["heading"] = 0.0
        self._gesture("cheer", 2200, "proud")
        s["until"] = s["world_ms"] + 12_000
        self._status(f"finished “{project['title']}”")

    def _settle_wishes(self, tx, project: dict) -> None:
        """A granted request settles into a mild liking instead of steering every later choice."""
        subject, tool = f"subject:{project['subject']}", f"tool:{project['tool']}"
        wishes = tx.all("SELECT DISTINCT e.memory_id FROM preference_evidence e WHERE e.delta >= ? AND "
                        "(e.key=? OR (e.key=? AND NOT EXISTS (SELECT 1 FROM preference_evidence s WHERE "
                        "s.memory_id=e.memory_id AND s.delta >= ? AND s.key LIKE 'subject:%')))",
                        (WISH_WEIGHT, subject, tool, WISH_WEIGHT))
        for wish in wishes:
            tx.execute("UPDATE preference_evidence SET delta=? WHERE memory_id=? AND delta >= ?",
                       (GRANTED_WEIGHT, wish["memory_id"], WISH_WEIGHT))

    def _reflect(self) -> None:
        s = self.state
        if len(s["sinceReflection"]) < self.settings.doc.memory.reflectEveryProjects:
            return
        started = time.monotonic()
        marks = ",".join("?" * len(s["sinceReflection"]))
        rows = self.store.all(f"SELECT id, tags FROM memories WHERE id IN ({marks})", s["sinceReflection"])
        if rows:
            counts: dict[str, int] = {}
            for row in rows:
                tool = json.loads(row["tags"])[0]
                counts[tool] = counts.get(tool, 0) + 1
            names = {"paint": "pictures", "notebook": "pieces of writing", "build": "things on the computer"}
            made = ", ".join(f"{n} {names.get(t, 'things')}" for t, n in sorted(counts.items()))
            self.memory.add("reflection", f"Lately I made {made}.", sources=[r["id"] for r in rows], confidence=0.6)
            self.broker.record_run("reflection", LOCAL, f"looked back over {len(rows)} finished things",
                                   "succeeded", int((time.monotonic() - started) * 1000))
        s["sinceReflection"] = []
        self.memory.prune(self.settings.doc.memory.retentionDays)
        self.persist()

    # --- visits ------------------------------------------------------------------------------------

    def _gesture(self, name: str, duration_ms: int, expression: str) -> None:
        c = self.state["creature"]
        c.update(gesture=name, gestureUntil=self.state["world_ms"] + duration_ms, expression=expression)

    def _clear_gesture(self) -> None:
        c = self.state["creature"]
        if c["gesture"]:
            c.update(gesture=None, gestureUntil=0, expression=EXPRESSION_BY_ACTIVITY[c["activity"]])

    def _observation(self, change: str) -> None:
        with self.store.write() as tx:
            if change == "left":
                tx.emit("visit.left", {})
                return
            presence = self.settings.doc.presence
            last = self.state["lastGreetAt"]
            due = not last or (self.clock.utc() - parse(last)).total_seconds() >= presence.greetCooldownSec
            greet = presence.greet and due
            if greet:
                self.state["lastGreetAt"] = self.clock.iso()
                if self.mode == "running":
                    self._gesture("wave", 4200, "happy")
            unread = tx.one("SELECT COUNT(*) AS n FROM messages WHERE role='creature' AND read_at IS NULL")["n"]
            tx.emit("visit.arrived", {"greet": greet, "unread": unread,
                                      "text": f"{self.creature['name']} waves hello." if greet else None})
            self.persist()

    # --- messages ----------------------------------------------------------------------------------

    def _insert_message(self, tx, role, body, artifact_ids, reply_to, client_id, status) -> dict:
        message = {"id": new_id("msg"), "role": role, "body": body, "artifactIds": artifact_ids, "replyTo": reply_to,
                   "status": status, "at": self.clock.iso(), "readAt": None}
        tx.execute("INSERT INTO messages VALUES(?,?,?,?,?,?,?,?,?)",
                   (message["id"], role, body, dumps(artifact_ids), reply_to, client_id, status, message["at"], None))
        tx.emit("message.created", {"message": message})
        return message

    def post_message(self, body: str, artifact_ids: list[str], client_id: str | None = None) -> dict:
        body = body.strip()
        if not body:
            raise WorldError("empty_message", "Message is empty")
        for artifact_id in artifact_ids:
            if not self.store.one("SELECT 1 FROM artifacts WHERE id=?", (artifact_id,)):
                raise WorldError("unknown_artifact", "Attachment does not exist")
        status = "queued" if self.mode == "running" else "deferred"
        with self.store.write() as tx:
            return self._insert_message(tx, "owner", body, artifact_ids, None, client_id, status)

    def _answer_messages(self) -> None:
        row = self.store.one("SELECT * FROM messages WHERE role='owner' AND status IN ('queued','deferred') "
                             "ORDER BY rowid LIMIT 1")
        if not row or (self.clock.utc() - parse(row["at"])).total_seconds() * 1000 < REPLY_DELAY_MS:
            return
        adapter, fallback = self.broker.resolve("dialogue")
        earlier = self.store.one("SELECT status, route FROM jobs WHERE role='dialogue' AND target_id=?", (row["id"],))
        if earlier:
            if earlier["status"] == "running":
                return  # his words are on their way
            fallback = f"{earlier['route']} gave no reply"  # never asked twice about one message
        elif adapter.id != LOCAL:
            fallback = self._ask_model(adapter, row)
            if fallback is None:
                return
        self._reply_to(row, fallback)

    def _last_work(self):
        return self.store.one("SELECT title, tool, subject FROM projects WHERE status='done' "
                              "ORDER BY updated_at DESC, rowid DESC LIMIT 1")

    def _ask_model(self, adapter: Adapter, row) -> str | None:
        """Send a chat request. Returns None when sent, or why local rules must answer instead."""
        history = self.store.all("SELECT role, body FROM messages WHERE rowid <= (SELECT rowid FROM messages WHERE id=?) "
                                 "ORDER BY rowid DESC LIMIT ?", (row["id"], chat.HISTORY_MESSAGES))
        memories = [r["text"] for r in self.store.all(
            "SELECT text FROM memories WHERE private=0 ORDER BY rowid DESC LIMIT 5")]
        last = self._last_work()
        instructions, messages = chat.build_context(
            name=self.creature["name"], doing=self.state["status"], last_work=last["title"] if last else None,
            manner=mood.for_chat(self.settings.doc.personality, self._lift(), self.state["energy"]),
            memories=memories, history=[dict(r) for r in reversed(history)],
            actions=commands.instructions(list(self.map.stations), [r["label"] for r in self.open_requests()]))
        size = len(dumps([instructions, messages]).encode())
        try:
            job = self.broker.admit(adapter, "dialogue", target_id=row["id"], timeout_ms=chat.CHAT_TIMEOUT_MS,
                                    request_bytes=size)
        except WorldError as error:
            return error.code
        with self.store.write() as tx:
            tx.audit("job.context", {"jobId": job["jobId"], "route": adapter.id,
                                     "categories": ["conversation", "current_activity", "shared_memories", "personality_and_mood"],
                                     "bytes": size})
        self.broker.start(job, {"schemaVersion": 1, "role": "dialogue", "deadlineMs": job["deadlineMs"],
                                "instructions": instructions, "messages": messages})
        return None

    def _reply_to(self, row, fallback: str | None, remote: str | None = None, guard=None,
                  calls: list[commands.Call] | None = None) -> None:
        """Post the reply. What he learns from the message is always worked out locally."""
        started = time.monotonic()
        last = self._last_work()
        context = {"name": self.creature["name"], "energy": self.state["energy"], "doing": self.state["status"],
                   "last_work": last["title"] if last else None,
                   "last_keys": {f"tool:{last['tool']}": 1, f"subject:{last['subject']}": 1} if last else {}}
        text, intent, deltas, expression = dialogue.reply(self.rng("reply", row["id"]), row["body"], context)
        with self.store.write() as tx:
            if guard:
                guard(tx)  # a reply that lost its permission is dropped, not posted
            liked, disliked, _ = dialogue.feedback(row["body"])  # how it makes him feel
            if liked or disliked:
                mood.nudge(self.state, self.state["world_ms"], "disliked" if disliked else "praised")
            if calls is None:  # no model read it: use the word rules
                calls = commands.read_locally(row["body"])
            moves, refused = self._accept(tx, calls, row["id"])
            made = next((c for c in calls if c.name in MADE), None)
            held = made is not None and made.name in HELPER_ONLY and not refused and self.broker.waiting_reason()
            if made:  # learn only the wish that was understood, not whatever other words suggest
                wanted = made.args.subject if made.name == "paint" else made.args.kind if made.name == "write" else None
                for key in dialogue.feedback(row["body"])[2]:
                    if made.name in HELPER_ONLY or (key.startswith("subject:") and key != f"subject:{wanted}"):
                        deltas.pop(key, None)
            if not made and intent == "wish":
                # The word rules heard a wish but could not tell what: say so, and learn nothing from a guess.
                deltas, intent, expression = {}, "unclear", "curious"
                text = ("I'm not sure what you'd like me to make. Could you say it like “paint a sunset”, "
                        "“write a poem about rain” or “build me a little game”?")
            # He only says what is true: a promise is passed on only if it was actually written down.
            if refused:
                remote, text, expression = None, f"I can't do that one: {refused}.", "thoughtful"
            elif held:
                remote, expression = None, "thoughtful"
                text = ("It's on my list! My helper has used its allowance for now, so I'll start "
                        "when there's room.")
            elif made and not remote:
                what = made.args.title or {"paint": "a picture", "write": "some writing", "build": "something new", "renovate": "a new look"}[made.name]
                when = "after this one" if self.state["projectId"] else "right now"
                text, expression = f"Ooh, {what}! I'll make it {when}.", "excited"
            elif not remote and any(c.name == "cancel_requests" for c in calls):
                text = "Okay, I've crossed it off my list."
            elif not remote and moves:
                text = "Okay, off I go!"
            self.memory.add("heard", row["body"][:300], tags=[intent], provenance=f"owner message {row['id']}",
                            private=True, preferences=deltas)
            self._insert_message(tx, "creature", remote or text, [], row["id"], None, "delivered")
            tx.execute("UPDATE messages SET status='answered' WHERE id=?", (row["id"],))
            tx.emit("message.updated", {"id": row["id"], "status": "answered"})
            if not remote:  # a model's reply is already recorded as its job
                note = f"reply ({intent})" + (f"; local fallback: {fallback}" if fallback else "")
                self.broker.record_run("dialogue", LOCAL, note, "succeeded", int((time.monotonic() - started) * 1000))
        c = self.state["creature"]
        if moves and not self.state["projectId"]:
            self._go(*moves[-1])
        elif c["activity"] in ("idle", "look", "rest") and not c["gesture"]:
            self._start_requested()
        if not c["gesture"] and c["activity"] != "walk":
            if self.state["energy"] < 0.3:
                expression = "sleepy"
            expression = mood.face(self.settings.doc.personality, self._lift(), expression)
            move = "think" if expression in ("thoughtful", "sad", "angry") else "cheer" if expression == "excited" else "wave"
            self._gesture(move, 1600, expression)

    def messages(self, before: int | None = None, limit: int = 50) -> dict:
        rows = self.store.all("SELECT rowid AS cursor, * FROM messages WHERE rowid < ? ORDER BY rowid DESC LIMIT ?",
                              (before or 2**62, min(limit, 200)))
        items = [{"id": r["id"], "role": r["role"], "body": r["body"], "artifactIds": json.loads(r["artifact_ids"]),
                  "replyTo": r["reply_to"], "status": r["status"], "at": r["at"], "readAt": r["read_at"]}
                 for r in reversed(rows)]
        return {"messages": items, "nextCursor": rows[-1]["cursor"] if len(rows) == min(limit, 200) else None}

    def mark_read(self, message_id: str) -> None:
        with self.store.write() as tx:
            row = tx.one("SELECT role, read_at FROM messages WHERE id=?", (message_id,))
            if not row:
                raise WorldError("not_found", "No such message", 404)
            if row["role"] == "creature" and not row["read_at"]:
                tx.execute("UPDATE messages SET read_at=?, status='read' WHERE id=?", (self.clock.iso(), message_id))
                tx.emit("message.updated", {"id": message_id, "status": "read"})

    # --- artifacts -----------------------------------------------------------------------------------

    def artifacts(self) -> list[dict]:
        rows = self.store.all("SELECT a.*, v.digest, v.size, p.status AS project_status FROM artifacts a "
                              "JOIN artifact_versions v ON v.artifact_id=a.id AND v.revision=a.revision "
                              "LEFT JOIN projects p ON p.id=a.project_id ORDER BY a.updated_at DESC, a.rowid DESC")
        return [{"id": r["id"], "projectId": r["project_id"], "kind": r["kind"], "title": r["title"],
                 "filename": r["filename"], "visibility": r["visibility"], "revision": r["revision"],
                 "digest": r["digest"], "size": r["size"], "provenance": r["provenance"], "updatedAt": r["updated_at"],
                 "inProgress": r["project_status"] == "active"} for r in rows]

    # --- settings and modes ----------------------------------------------------------------------------

    def patch_settings(self, tx, patch: dict, if_match: str | None) -> dict:
        display = patch.get("display") if isinstance(patch, dict) else None
        wanted = display.get("character") if isinstance(display, dict) else None
        new_map = None
        if wanted is not None:  # check before committing: an unusable character must not be saved
            if wanted not in characters.packs():
                raise WorldError("invalid_settings", f"No character pack named {wanted!r}", 422)
            try:
                new_map = self._map_for(wanted)
            except room.MapError as error:
                raise WorldError("invalid_settings", f"{wanted} does not fit this map: {error}", 422) from error
        rev, new, old = self.settings.patch(tx, patch, if_match, set(self.broker.adapters))
        if new_map:
            self.map = new_map
            self._rehome()
        tx.audit("settings.changed", {"rev": rev, "keys": sorted(patch)})
        tx.emit("settings.changed", {"revision": rev})
        if new.activity != old.activity:
            interval = max(new.activity.goalIntervalSec, new.activity.goalIntervalMaxSec) * 1000
            self.state["nextGoalAt"] = min(self.state["nextGoalAt"], self.state["world_ms"] + interval)
            self.state["nextStepAt"] = min(self.state["nextStepAt"],
                                           self.state["world_ms"] + new.activity.workStepSec * 1000)
        # Revoked permission stops affected work now; a mere route change lets it finish.
        self.broker.cancel_all("permission_revoked", only=self.broker.revoked)
        return {"revision": rev, "settings": new.model_dump()}

    def _set_mode(self, mode: str, kind: str) -> dict:
        operation = new_id("op")
        with self.store.write() as tx:
            tx.execute("UPDATE meta SET value=? WHERE key='mode'", (mode,))
            tx.audit(f"mode.{kind}", {"mode": mode})
            tx.emit("mode.changed", {"mode": mode, "operationId": operation})
            cancelled = self.broker.cancel_all(kind) if mode != "running" else 0
            tx.execute("INSERT INTO operations VALUES(?,?,?,?,?)",
                       (operation, kind, "done", dumps({"cancelledJobs": cancelled, "mode": mode}), self.clock.iso()))
            self.persist()
        return {"operationId": operation, "mode": mode, "cancelledJobs": cancelled}

    def pause(self) -> dict:
        if self.mode == "stopped":
            raise WorldError("stopped", "Reset the stop latch first", 409)
        return self._set_mode("paused", "pause")

    def stop(self) -> dict:
        return self._set_mode("stopped", "stop")

    def reset_stop(self) -> dict:
        if self.mode != "stopped":
            raise WorldError("not_stopped", "The world is not stopped", 409)
        return self._set_mode("paused", "reset_stop")

    def resume(self) -> dict:
        if self.mode == "stopped":
            raise WorldError("stopped", "Reset the stop latch first", 409)
        return self._set_mode("running", "resume")

    def operation(self, operation_id: str) -> dict:
        row = self.store.one("SELECT * FROM operations WHERE id=?", (operation_id,))
        if not row:
            raise WorldError("not_found", "No such operation", 404)
        return {"id": row["id"], "kind": row["kind"], "status": row["status"], "at": row["at"], **json.loads(row["detail"])}

    def runs(self, limit: int = 50) -> list[dict]:
        rows = self.store.all("SELECT * FROM runs ORDER BY rowid DESC LIMIT ?", (min(limit, 200),))
        return [{"id": r["id"], "role": r["role"], "route": r["route"], "reason": r["reason"], "status": r["status"],
                 "durationMs": r["duration_ms"], "usage": json.loads(r["usage"]),
                 "settingsRevision": r["settings_rev"], "at": r["at"], "sent": self._sent(r["job_id"])} for r in rows]

    def _sent(self, job_id: str | None) -> dict | None:
        """What a cloud run was given: the kinds of information and how much, never the content."""
        row = self.store.one("SELECT detail FROM audit WHERE kind='job.context' AND json_extract(detail,'$.jobId')=?",
                             (job_id,)) if job_id else None
        if not row:
            return None
        detail = json.loads(row["detail"])
        return {"categories": detail["categories"], "bytes": detail["bytes"]}

    def housekeeping(self) -> None:
        epoch = self.store.meta("epoch")
        with self.store.write() as tx:
            top = tx.one("SELECT COALESCE(MAX(seq),0) AS s FROM events WHERE epoch=?", (epoch,))["s"]
            tx.execute("DELETE FROM events WHERE epoch != ? OR seq <= ?", (epoch, top - EVENT_RETENTION))
            cutoff = iso(self.clock.utc() - timedelta(days=30))
            tx.execute("DELETE FROM runs WHERE at < ?", (cutoff,))
            tx.execute("DELETE FROM sessions WHERE expires_at < ?", (self.clock.iso(),))
        self.memory.prune(self.settings.doc.memory.retentionDays)
        self.blobs.reap(self.store)
