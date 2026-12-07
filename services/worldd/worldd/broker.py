"""Routes, admission control and the job ledger.

local.rules is the default. The cloud routes (providers.py) stay off until the owner qualifies them
and raises the cloud limits above zero.
"""
from __future__ import annotations

import json
import os
import signal
import subprocess
import tempfile
from dataclasses import dataclass, field
from datetime import timedelta
from pathlib import Path
from typing import Callable

from .clock import iso, parse
from .db import Store, dumps, new_id
from .errors import WorldError
from .settings import SettingsStore

LOCAL = "local.rules"
ROLES = ("planning", "dialogue", "reflection", "creative_design")
UNKNOWN_USAGE = {"attempts": 1, "inputTokens": None, "outputTokens": None, "tokenSource": "unknown",
                 "costMicros": None, "currency": None, "costSource": "unknown"}


@dataclass
class Adapter:
    id: str
    provider: str  # local | claude | openai | gemini
    kind: str  # inference | task
    roles: tuple[str, ...]
    label: str
    billing: str = "none"  # none | subscription | paid
    bounded: bool = True  # has an enforceable upper bound on token/cost use
    unavailable: str | None = None
    launch: Callable[[dict], "Handle"] | None = None
    status: Callable[[], str] = field(default=lambda: "ok")  # ok | auth_expired | quota_exhausted
    price: Callable[[int], int] | None = None  # paid routes: most a request of this many bytes can cost


class Handle:
    """A running attempt. poll() returns None until finished, then a result dict."""

    def poll(self) -> dict | None:
        raise NotImplementedError

    def cancel(self) -> None:
        raise NotImplementedError


class ProcessHandle(Handle):
    """A worker in its own process group. Cancel reaps the whole group.

    Output goes to unlinked temporary files, so a chatty worker cannot deadlock on a full pipe. By
    default the request is sent as JSON and one JSON result is expected back; `parse` replaces that.
    """

    LIMIT = 1_000_000

    def __init__(self, argv: list[str], request: dict | None = None, *, stdin: str | None = None,
                 env: dict | None = None, cwd: Path | None = None,
                 parse: Callable[[str, str, int], dict] | None = None,
                 cleanup: Callable[[], None] = lambda: None) -> None:
        self._parse, self._cleanup = parse or _plain_result, cleanup
        self._out, self._err = tempfile.TemporaryFile(), tempfile.TemporaryFile()
        feed = tempfile.TemporaryFile()
        feed.write((dumps(request) if stdin is None else stdin).encode())
        feed.seek(0)
        try:
            self.process = subprocess.Popen(argv, stdin=feed, stdout=self._out, stderr=self._err, cwd=cwd,
                                            start_new_session=True, env=env or {"PATH": "/usr/bin:/bin"})
        except OSError:
            cleanup()
            raise
        finally:
            feed.close()

    def _size(self) -> int:
        return max(os.fstat(f.fileno()).st_size for f in (self._out, self._err))

    def _read(self, stream) -> str:
        stream.seek(0)
        return stream.read(self.LIMIT).decode(errors="replace")

    def poll(self) -> dict | None:
        if self._size() > self.LIMIT:
            self.cancel()
            return {"status": "failed", "reason": "output_too_large"}
        code = self.process.poll()
        if code is None:
            return None
        result = self._parse(self._read(self._out), self._read(self._err), code)
        self._cleanup()
        return result

    def cancel(self) -> None:
        try:
            os.killpg(self.process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        self.process.wait(timeout=5)
        self._cleanup()


def _plain_result(stdout: str, stderr: str, code: int) -> dict:
    try:
        result = json.loads(stdout)
        return result if isinstance(result, dict) else {"status": "failed", "reason": "malformed_output"}
    except ValueError:
        return {"status": "failed", "reason": "malformed_output"}


REASONS = {"not_set_up": "Not set up. Run: claudey providers test <name>",
           "version_changed": "The program was updated since you checked it. Run the test again.",
           "account_changed": "You switched accounts since you checked it. Run the test again.",
           "auth_expired": "Signed out. Sign in with the provider's own program, then run the test again.",
           "quota_exhausted": "Usage limit reached. Trying again later.",
           "not_eligible": "OpenAI says this account or region cannot use its plan this way."}


def default_adapters(home: Path | None = None) -> list[Adapter]:
    from . import chat, providers  # both build on this module

    return [Adapter(LOCAL, "local", "inference", ROLES, "Local rules (offline)"), *chat.adapters(home),
            *providers.adapters(home)]


class Broker:
    def __init__(self, store: Store, settings: SettingsStore, adapters: list[Adapter] | None = None) -> None:
        self.store = store
        self.settings = settings
        self.adapters = {a.id: a for a in (adapters or default_adapters())}
        self.handles: dict[str, tuple[Handle, dict]] = {}  # job id -> (handle, attempt)

    # --- routing --------------------------------------------------------------------------------

    def refusal(self, adapter: Adapter, role: str) -> str | None:
        """Why this route may not be used right now, or None."""
        if adapter.id == LOCAL:
            return None
        doc = self.settings.doc
        if adapter.unavailable:
            return "unavailable"
        if role not in adapter.roles:
            return "unsupported_role"
        state = adapter.status()
        if state != "ok":
            return state
        if adapter.billing == "paid" and not doc.allowPaidFallback:
            return "paid_route_not_allowed"
        if doc.limits.strict and not adapter.bounded:
            return "unbounded_in_strict_mode"
        hold = self.store.meta("cloud_hold_until")
        if hold and self._now() < parse(hold):
            return "held_after_restore"
        return None

    def resolve(self, role: str) -> tuple[Adapter, str | None]:
        """The adapter to use and, when it differs from the configured one, why."""
        wanted = getattr(self.settings.doc.routes, role)
        adapter = self.adapters.get(wanted)
        reason = "unknown_route" if adapter is None else self.refusal(adapter, role)
        if reason:
            return self.adapters[LOCAL], reason
        return adapter, None

    def chat_state(self) -> dict:
        """Which route chat is set to, and why it is not being used if it is not."""
        wanted = self.settings.doc.routes.dialogue
        _, reason = self.resolve("dialogue")
        if reason is None and wanted != LOCAL:
            used = self.usage_window()
            if used["chatCalls"] >= self.settings.doc.limits.maxChatCalls:
                reason = "cap_chat"
        return {"route": wanted, "blocked": reason}

    def creative_state(self) -> dict:
        """Which route makes things, and why it would not be used if it would not."""
        wanted = self.settings.doc.routes.creative_design
        _, reason = self.resolve("creative_design")
        limits = self.settings.doc.limits
        if reason is None and wanted != LOCAL and not (
                limits.maxCloudAttempts and limits.maxConcurrentCloud
                and limits.maxWorkerMsPerWindow >= limits.attemptTimeoutMs):
            reason = "limits_zero"
        return {"route": wanted, "blocked": reason}

    def waiting_reason(self) -> str | None:
        """Why a making-things job could not start this moment, or None."""
        adapter, reason = self.resolve("creative_design")
        if adapter.id == LOCAL:
            return reason or "no_helper"
        limits, used = self.settings.doc.limits, self.usage_window()
        if used["attempts"] + 1 > limits.maxCloudAttempts:
            return "cap_attempts"
        if used["inFlight"] + 1 > limits.maxConcurrentCloud:
            return "cap_concurrency"
        if used["workerMs"] + limits.attemptTimeoutMs > limits.maxWorkerMsPerWindow:
            return "cap_runtime"
        return None

    def record_run(self, role: str, route: str, reason: str, status: str, duration_ms: int,
                   usage: dict | None = None, job_id: str | None = None) -> str:
        run_id = new_id("r")
        if usage is None:
            usage = {"attempts": 1, "inputTokens": 0, "outputTokens": 0, "tokenSource": "none",
                     "costMicros": 0, "currency": None, "costSource": "local"} if route == LOCAL else UNKNOWN_USAGE
        with self.store.write() as tx:
            tx.execute("INSERT INTO runs VALUES(?,?,?,?,?,?,?,?,?,?)",
                       (run_id, role, route, reason, status, duration_ms, dumps(usage), self.settings.rev,
                        job_id, self.store.clock.iso()))
        return run_id

    # --- admission ------------------------------------------------------------------------------

    def _now(self):
        """Wall time that never runs backwards, so a clock change cannot free budget."""
        now = self.store.clock.utc()
        seen = self.store.meta("latest_utc")
        return max(now, parse(seen)) if seen else now

    def fence(self) -> int:
        return int(self.store.meta("policy_fence", "0"))

    def usage_window(self) -> dict:
        """Creative jobs and chat are counted apart, so neither can starve the other."""
        limits = self.settings.doc.limits
        since = iso(self._now() - timedelta(seconds=limits.windowSec))
        counted = ("SELECT COUNT(*) AS n, COALESCE(SUM(COALESCE(r.used_ms, r.reserved_ms)),0) AS ms "
                   "FROM reservations r JOIN jobs j ON j.id=r.job_id WHERE r.at > ? AND (j.role='dialogue') = ?")
        row, talk = self.store.one(counted, (since, 0)), self.store.one(counted, (since, 1))
        running = self.store.one("SELECT COALESCE(SUM(role!='dialogue'),0) AS work, COALESCE(SUM(role='dialogue'),0) AS talk "
                                 "FROM jobs WHERE status='running'")
        paid = self.store.one("SELECT COALESCE(SUM(COALESCE(actual_micros, reserved_micros)),0) AS m FROM spend "
                              "WHERE at > ?", (iso(self._now() - timedelta(days=1)),))
        return {"windowSec": limits.windowSec, "attempts": row["n"], "workerMs": row["ms"], "inFlight": running["work"],
                "chatCalls": talk["n"], "chatInFlight": running["talk"], "paidMicrosToday": paid["m"]}

    def admit(self, adapter: Adapter, role: str, *, project_id=None, target_id=None, expected_revision=None,
              timeout_ms: int | None = None, request_bytes: int = 0, up_to_ms: int | None = None) -> dict:
        """Reserve a slot and create the job in one transaction. Raises WorldError when over any cap."""
        limits = self.settings.doc.limits
        with self.store.write() as tx:
            reason = self.refusal(adapter, role)
            if reason:
                raise WorldError(reason, f"Route {adapter.id} is not eligible: {reason}", 409)
            used = self.usage_window()
            if role == "dialogue":
                if used["chatCalls"] + 1 > limits.maxChatCalls:
                    raise WorldError("cap_chat", "Chat limit for this window is used up", 429)
                if used["chatInFlight"]:
                    raise WorldError("cap_concurrency", "A chat reply is already on its way", 429)
            else:
                if used["attempts"] + 1 > limits.maxCloudAttempts:
                    raise WorldError("cap_attempts", "Attempt cap for this window is used up", 429)
                if used["inFlight"] + 1 > limits.maxConcurrentCloud:
                    raise WorldError("cap_concurrency", "Too many cloud jobs in flight", 429)
                if used["workerMs"] + limits.attemptTimeoutMs > limits.maxWorkerMsPerWindow:
                    raise WorldError("cap_runtime", "Not enough runtime budget left in this window", 429)
            timeout_ms = timeout_ms or limits.attemptTimeoutMs
            if up_to_ms:  # a longer job, as far as the run-time allowance has room
                timeout_ms = max(timeout_ms, min(up_to_ms, limits.maxWorkerMsPerWindow - used["workerMs"]))
            cost = None
            if adapter.billing == "paid" and adapter.price:
                cost = adapter.price(request_bytes)
                if used["paidMicrosToday"] + cost > limits.maxPaidMicrosPerDay:
                    raise WorldError("cap_spend", "Today's spending ceiling is reached", 429)
            now = iso(self._now())
            tx.execute("INSERT INTO meta VALUES('latest_utc',?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", (now,))
            job = {"jobId": new_id("j"), "attemptId": new_id("t"), "generation": 1, "fence": self.fence(),
                   "role": role, "route": adapter.id, "projectId": project_id, "targetId": target_id,
                   "expectedRevision": expected_revision, "settingsRevision": self.settings.rev,
                   "deadlineMs": timeout_ms}
            tx.execute("INSERT INTO jobs VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                       (job["jobId"], role, adapter.id, project_id, "running", 1, job["fence"], target_id,
                        expected_revision, self.settings.rev, now, now))
            tx.execute("INSERT INTO reservations VALUES(?,?,?,?,?,?,?)",
                       (job["attemptId"], job["jobId"], adapter.id, now, timeout_ms, None, "reserved"))
            if cost is not None:
                tx.execute("INSERT INTO spend VALUES(?,?,?,NULL)", (job["attemptId"], now, cost))
            tx.emit("job.started", {"jobId": job["jobId"], "route": adapter.id, "role": role})
        return job

    # --- lifecycle ------------------------------------------------------------------------------

    def start(self, job: dict, request: dict) -> None:
        adapter = self.adapters[job["route"]]
        try:
            handle = adapter.launch({**request, "requestId": job["jobId"]})
        except Exception:  # a launch failure still counts as an attempt
            self.settle(job, {"status": "failed", "reason": "launch_failed"}, 0)
            self.finish(job, "failed", "launch_failed")
            return
        attempt = {**job, "startedMono": self.store.clock.monotonic()}
        self.handles[job["jobId"]] = (handle, attempt)

    def poll(self) -> list[tuple[dict, dict]]:
        """Collect finished and timed-out attempts as (job, result)."""
        done = []
        for job_id, (handle, job) in list(self.handles.items()):
            elapsed = int((self.store.clock.monotonic() - job["startedMono"]) * 1000)
            result = handle.poll()
            if result is None and elapsed >= job["deadlineMs"]:
                handle.cancel()
                result = {"status": "outcome_unknown", "reason": "timeout"}
            if result is None:
                continue
            del self.handles[job_id]
            self.settle(job, result, elapsed)
            done.append((job, result))
        return done

    def settle(self, job: dict, result: dict, elapsed_ms: int) -> None:
        """Account for one attempt exactly once. An unknown outcome keeps the full reservation."""
        uncertain = result.get("status") == "outcome_unknown"
        with self.store.write() as tx:
            inserted = tx.execute("INSERT OR IGNORE INTO settlements VALUES(?,?,?,?)",
                                  (job["attemptId"], "terminal", dumps(result.get("usage") or UNKNOWN_USAGE),
                                   self.store.clock.iso())).rowcount
            if inserted:
                tx.execute("UPDATE reservations SET used_ms=?, state=? WHERE attempt_id=?",
                           (None if uncertain else elapsed_ms, "uncertain" if uncertain else "settled", job["attemptId"]))
                actual = (result.get("usage") or {}).get("costMicros")
                if actual is not None:
                    tx.execute("UPDATE spend SET actual_micros=? WHERE attempt_id=?", (actual, job["attemptId"]))

    def guard(self, job: dict):
        """Commit-time check: job, attempt, generation, policy fence and consent must all still hold."""
        def check(tx):
            row = tx.one("SELECT * FROM jobs WHERE id=?", (job["jobId"],))
            attempt = tx.one("SELECT 1 FROM reservations WHERE attempt_id=? AND job_id=?", (job["attemptId"], job["jobId"]))
            if (not row or not attempt or row["status"] != "running" or row["generation"] != job["generation"]
                    or row["fence"] != self.fence() or self.revoked(job)):
                raise WorldError("fenced", "This result arrived after its permission ended", 409)
        return check

    def revoked(self, job: dict) -> bool:
        """A route change alone lets an in-flight job finish; losing eligibility does not."""
        adapter = self.adapters.get(job["route"])
        limits = self.settings.doc.limits
        allowance = limits.maxChatCalls if job["role"] == "dialogue" else limits.maxCloudAttempts
        return (adapter is None or allowance == 0
                or self.refusal(adapter, job["role"]) is not None)

    def finish(self, job: dict, status: str, reason: str, usage: dict | None = None) -> None:
        with self.store.write() as tx:
            changed = tx.execute("UPDATE jobs SET status=?, updated_at=? WHERE id=? AND status='running'",
                                 (status, self.store.clock.iso(), job["jobId"])).rowcount
            row = tx.one("SELECT * FROM reservations WHERE attempt_id=?", (job["attemptId"],))
            if changed:
                self.record_run(job["role"], job["route"], reason, status, row["used_ms"] or 0, usage, job["jobId"])
                tx.emit("job.finished", {"jobId": job["jobId"], "status": status, "reason": reason})

    def cancel_all(self, reason: str, only: Callable[[dict], bool] | None = None) -> int:
        """Fence first (commit ability is revoked in one transaction), then kill the workers."""
        doomed = [(h, j) for h, j in self.handles.values() if only is None or only(j)]
        with self.store.write() as tx:
            if only is None:
                tx.execute("INSERT INTO meta VALUES('policy_fence','1') ON CONFLICT(key) "
                           "DO UPDATE SET value=CAST(value AS INTEGER)+1")
            for _, job in doomed:
                # The provider may already have done the work: say so, and keep the reservation.
                self.settle(job, {"status": "outcome_unknown"}, 0)
                self.finish(job, "outcome_unknown", reason)
        for handle, job in doomed:
            handle.cancel()
            self.handles.pop(job["jobId"], None)
        return len(doomed)

    def reconcile(self) -> int:
        """After a restart, jobs that were running have unknown outcomes and are never relaunched."""
        rows = self.store.all("SELECT j.id, j.role, j.route, r.attempt_id FROM jobs j "
                              "JOIN reservations r ON r.job_id=j.id WHERE j.status='running'")
        for row in rows:
            job = {"jobId": row["id"], "attemptId": row["attempt_id"], "role": row["role"], "route": row["route"]}
            self.settle(job, {"status": "outcome_unknown"}, 0)
            self.finish(job, "outcome_unknown", "interrupted_by_restart")
        return len(rows)

    def active_provider(self) -> str | None:
        for _, job in self.handles.values():
            return self.adapters[job["route"]].provider
        return None

    def describe(self) -> list[dict]:
        out = []
        for a in self.adapters.values():
            state = "ok" if a.id == LOCAL else a.status()
            reason = a.unavailable or (None if state == "ok" else REASONS.get(state, state))
            out.append({"id": a.id, "label": a.label, "provider": a.provider, "kind": a.kind, "roles": list(a.roles),
                        "billing": a.billing, "available": reason is None, "reason": reason,
                        "allowance": {"status": "not_applicable" if a.id == LOCAL else "unavailable", "asOf": None}})
        return out
