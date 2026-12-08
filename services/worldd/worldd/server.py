"""Loopback HTTP and WebSocket gateway. Every route but health and sign-in needs the owner's session."""
from __future__ import annotations

import asyncio
import contextlib
import hmac
import hashlib
import io
import json
import logging
import time
import zipfile
from pathlib import Path

from fastapi import Depends, FastAPI, Header, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse, Response
from pydantic import ValidationError

from . import __version__, backup, idempotency
from . import soundtrack, speech, webapp
from .auth import SESSION_DAYS, Auth
from .contracts import ModeCommand, NewMessage, SessionExchange
from .errors import WorldError
from .world import World

log = logging.getLogger("claudey")
COOKIE = "claudey_session"
MAX_BODY = 64 * 1024
SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}
CSP = ("default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; "
       "connect-src 'self' ws://127.0.0.1:{port} ws://localhost:{port} blob:; font-src 'self'; object-src 'none'; "
       "frame-src 'self'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'")
HEADERS = {"X-Content-Type-Options": "nosniff", "Referrer-Policy": "no-referrer", "X-Frame-Options": "DENY",
           "Cross-Origin-Resource-Policy": "same-origin"}


class Runtime:
    """Drives the world's scheduler from the event loop."""

    def __init__(self, world: World) -> None:
        self.world = world
        self.wake = asyncio.Event()
        self.changed: set[asyncio.Event] = set()
        self.last_error: str | None = None
        self.last_tick_at: str | None = None
        world.store.listeners.append(self._on_events)

    def _on_events(self, _events) -> None:
        for event in self.changed:
            event.set()

    async def run(self) -> None:
        clock = self.world.clock
        last = clock.monotonic()
        housekeeping_at = last + 60
        backup_at = last + 600
        while True:
            wait = self.world.next_wake_seconds()
            with contextlib.suppress(asyncio.TimeoutError):
                await asyncio.wait_for(self.wake.wait(), wait)
            self.wake.clear()
            now = clock.monotonic()
            # Bounded catch-up: a stall or suspend never turns into a burst of missed ticks.
            elapsed, last = min(now - last, wait + 1.0), now
            try:
                self.world.advance(elapsed)
                self.last_tick_at = clock.iso()
                if now >= housekeeping_at:
                    housekeeping_at = now + 3600
                    self.world.housekeeping()
                if now >= backup_at:
                    backup_at = now + 86400
                    backup.create(self.world)
                self.last_error = None
            except Exception as exc:  # keep Stop and the viewer answering
                self.last_error = type(exc).__name__
                log.exception("scheduler step failed")
                await asyncio.sleep(2)


def create_app(world: World, *, port: int = 8787, static: Path | None = None, run_scheduler: bool = True,
               auth: Auth | None = None, remote_origin: str | None = None, remote_user: str | None = None) -> FastAPI:
    auth = auth or Auth(world.store, world.home, world.clock)
    hosts = {f"127.0.0.1:{port}", f"localhost:{port}"}
    origins = {f"http://{host}" for host in hosts}
    csp = CSP.format(port=port)
    remote_host = None
    if remote_origin:  # one extra address, served by a proxy on this machine (see ops/remote.sh)
        remote_host = remote_origin.removeprefix("https://")
        if remote_host == remote_origin or "/" in remote_host or not remote_user:
            raise ValueError("a remote address needs the form https://host[:port] and the user allowed to use it")
        hosts.add(remote_host)
        origins.add(remote_origin)
        csp = csp.replace("connect-src 'self'", f"connect-src 'self' wss://{remote_host}")

    def stranger(headers) -> bool:
        """The proxy names who is connecting; only the owner may use the remote address."""
        return headers.get("host") == remote_host and headers.get("tailscale-user-login") != remote_user

    def admin_request(headers) -> bool:
        """The command line's token is for this machine only."""
        return headers.get("host") != remote_host and auth.is_admin(headers.get("authorization"))
    runtime: Runtime | None = None

    @contextlib.asynccontextmanager
    async def lifespan(_app):
        nonlocal runtime
        runtime = Runtime(world)
        task = asyncio.create_task(runtime.run()) if run_scheduler else None
        try:
            yield
        finally:
            if task:
                task.cancel()
                with contextlib.suppress(asyncio.CancelledError):
                    await task
            world.persist()

    app = FastAPI(title="Claudey world", version=__version__, lifespan=lifespan, docs_url=None, redoc_url=None)
    app.state.world, app.state.auth = world, auth

    def poke() -> None:
        if runtime:
            runtime.wake.set()

    @app.exception_handler(WorldError)
    async def world_error(_request, exc: WorldError):
        return JSONResponse({"error": exc.code, "message": exc.message, **exc.extra}, exc.status)

    @app.middleware("http")
    async def boundary(request: Request, call_next):
        if request.headers.get("host") not in hosts:
            return JSONResponse({"error": "bad_host"}, 421)
        if stranger(request.headers):
            return JSONResponse({"error": "not_owner"}, 403)
        origin = request.headers.get("origin")
        if request.method not in SAFE_METHODS:
            admin = admin_request(request.headers)
            if not admin and origin not in origins:
                return JSONResponse({"error": "bad_origin"}, 403)
            length = request.headers.get("content-length")
            if length is None and request.headers.get("transfer-encoding"):
                return JSONResponse({"error": "length_required"}, 411)
            if length and int(length) > (speech.MAX_UPLOAD if request.url.path == "/v1/voice" else MAX_BODY):
                return JSONResponse({"error": "too_large"}, 413)
        if origin and origin not in origins:
            return JSONResponse({"error": "bad_origin"}, 403)
        response = await call_next(request)
        built = response.headers.get("Content-Security-Policy")  # only a built page sets its own, stricter one
        response.headers.update(HEADERS)
        response.headers["Content-Security-Policy"] = built or csp
        if built:
            response.headers["X-Frame-Options"] = "SAMEORIGIN"
        if request.url.path.startswith("/v1/"):
            response.headers["Cache-Control"] = "no-store"
        return response

    def owner(request: Request) -> None:
        if admin_request(request.headers):
            return
        session = auth.session(request.cookies.get(COOKIE))
        if not session:
            raise WorldError("unauthorized", "Sign in first", 401)
        if request.method not in SAFE_METHODS and not hmac.compare_digest(
                request.headers.get("x-csrf-token", "").encode(), session["csrf"].encode()):
            raise WorldError("bad_csrf", "Missing or wrong CSRF token", 403)

    async def body_of(request: Request, model=None):
        try:
            data = json.loads(await request.body() or b"{}")
            return model.model_validate(data) if model else data
        except ValidationError as exc:
            first = exc.errors()[0]
            raise WorldError("invalid_body", f"{'.'.join(map(str, first['loc']))}: {first['msg']}") from None
        except (ValueError, RecursionError):
            raise WorldError("invalid_body", "Body is not valid JSON") from None

    def reply(result: tuple[int, dict], headers: dict | None = None) -> JSONResponse:
        return JSONResponse(result[1], result[0], headers=headers)

    # --- health and sign-in ----------------------------------------------------------------------

    @app.get("/healthz")
    async def healthz():
        return {"ready": True}

    @app.get("/v1/session")
    async def get_session(request: Request):
        session = auth.session(request.cookies.get(COOKIE))
        return {"authenticated": bool(session), "csrf": session["csrf"] if session else None}

    @app.post("/v1/auth/request-code")
    async def request_code():
        return {"sent": auth.send_code()}

    @app.post("/v1/auth/launch-code", dependencies=[Depends(owner)])
    async def launch_code(request: Request):
        if not admin_request(request.headers):
            raise WorldError("forbidden", "Only the local command line can read a code", 403)
        return {"code": auth.new_code()}

    @app.post("/v1/auth/session")
    async def open_session(request: Request):
        body = await body_of(request, SessionExchange)
        token, csrf = auth.exchange(body.code)
        response = JSONResponse({"authenticated": True, "csrf": csrf})
        response.set_cookie(COOKIE, token, max_age=SESSION_DAYS * 86400, httponly=True, samesite="strict", path="/",
                            secure=request.headers.get("host") == remote_host)
        return response

    @app.delete("/v1/session", dependencies=[Depends(owner)])
    async def close_session(request: Request):
        auth.end(request.cookies.get(COOKIE, ""))
        response = JSONResponse({"authenticated": False})
        response.delete_cookie(COOKIE, path="/")
        return response

    # --- world -------------------------------------------------------------------------------------

    @app.get("/v1/world", dependencies=[Depends(owner)])
    async def get_world():
        return world.snapshot()

    @app.get("/v1/events", dependencies=[Depends(owner)])
    async def get_events(epoch: str, afterSeq: int = 0):
        return world.events_after(epoch, afterSeq)

    @app.post("/v1/world/mode", dependencies=[Depends(owner)])
    async def set_mode(request: Request, idempotency_key: str | None = Header(None)):
        command = await body_of(request, ModeCommand)
        action = {"pause": world.pause, "resume": world.resume, "reset_stop": world.reset_stop}[command.mode]
        result = idempotency.run(world.store, "mode", idempotency_key, command.model_dump(), lambda _tx: (200, action()))
        poke()
        return reply(result)

    @app.post("/v1/world/stop", dependencies=[Depends(owner)])
    async def stop(idempotency_key: str | None = Header(None)):
        result = idempotency.run(world.store, "stop", idempotency_key, {}, lambda _tx: (200, world.stop()))
        poke()
        return reply(result)

    @app.get("/v1/operations/{operation_id}", dependencies=[Depends(owner)])
    async def operation(operation_id: str):
        return world.operation(operation_id)

    # --- his home ------------------------------------------------------------------------------------

    @app.get("/v1/home", dependencies=[Depends(owner)])
    async def home_arrangements():
        return world.arrangements()

    @app.post("/v1/home/{arrangement_id}/apply", dependencies=[Depends(owner)])
    async def home_apply(arrangement_id: str):
        world.apply_arrangement(arrangement_id)
        poke()
        return {"ok": True}

    @app.post("/v1/home/{arrangement_id}/archive", dependencies=[Depends(owner)])
    async def home_archive(arrangement_id: str, request: Request):
        body = await body_of(request)
        world.archive_arrangement(arrangement_id, bool(body.get("archived", True)) if isinstance(body, dict) else True)
        return {"ok": True}

    @app.delete("/v1/home/{arrangement_id}", dependencies=[Depends(owner)])
    async def home_delete(arrangement_id: str):
        world.delete_arrangement(arrangement_id)
        return {"ok": True}

    # --- voice ---------------------------------------------------------------------------------------

    @app.post("/v1/voice", dependencies=[Depends(owner)])
    async def voice(request: Request):
        """Speech to text on this computer. Nothing is stored and no message is posted."""
        data = await request.body()
        if len(data) > speech.MAX_UPLOAD:
            raise WorldError("too_large", "That recording is too long", 413)
        return {"text": await speech.transcribe(world.home, data)}

    # --- settings ------------------------------------------------------------------------------------

    @app.get("/v1/settings", dependencies=[Depends(owner)])
    async def get_settings():
        revision, doc = world.settings.current()
        return JSONResponse({"revision": revision, "settings": doc.model_dump(), "providers": world.broker.describe(),
                             "chat": world.broker.chat_state(), "making": world.broker.creative_state(),
                             "voice": speech.state(world.home), "version": __version__,
                             "usage": world.broker.usage_window()}, headers={"ETag": world.settings.etag()})

    @app.patch("/v1/settings", dependencies=[Depends(owner)])
    async def patch_settings(request: Request, idempotency_key: str | None = Header(None),
                             if_match: str | None = Header(None)):
        patch = await body_of(request)
        result = idempotency.run(world.store, "settings", idempotency_key, patch,
                                 lambda tx: (200, world.patch_settings(tx, patch, if_match)))
        poke()
        return reply(result, {"ETag": f'"settings-{world.store.meta("epoch")}-{result[1]["revision"]}"'})

    # --- messages ------------------------------------------------------------------------------------

    @app.get("/v1/messages", dependencies=[Depends(owner)])
    async def get_messages(before: int | None = None, limit: int = 50):
        return world.messages(before, max(1, limit))

    @app.post("/v1/messages", dependencies=[Depends(owner)])
    async def post_message(request: Request, idempotency_key: str | None = Header(None)):
        message = await body_of(request, NewMessage)
        result = idempotency.run(world.store, "message", idempotency_key, message.model_dump(), lambda _tx: (
            201, world.post_message(message.body, message.artifactIds, idempotency_key)))
        poke()
        return reply(result)

    @app.post("/v1/messages/{message_id}/read", dependencies=[Depends(owner)])
    async def read_message(message_id: str):
        world.mark_read(message_id)  # naturally idempotent
        return {"ok": True}

    # --- artifacts -----------------------------------------------------------------------------------

    @app.get("/v1/artifacts", dependencies=[Depends(owner)])
    async def get_artifacts():
        return {"artifacts": world.artifacts()}

    @app.get("/v1/artifacts/{artifact_id}/preview", dependencies=[Depends(owner)])
    async def preview(artifact_id: str, revision: int | None = None):
        content, info = world.tools.document(artifact_id, revision)
        if info["kind"] == "drawing":
            return Response(world.blobs.read(info["render_digest"]), media_type="image/png")
        return Response(content, media_type="text/plain; charset=utf-8")

    # --- music -----------------------------------------------------------------------------------

    @app.get("/v1/music", dependencies=[Depends(owner)])
    async def music():
        return soundtrack.listing(world.home / "music")

    @app.get("/v1/music/files/{name}", dependencies=[Depends(owner)])
    async def music_file(name: str):
        path = soundtrack.audio_files(world.home / "music").get(name)  # only what the listing offers
        if not path:
            raise WorldError("unknown_track", "No such music file", 404)
        return FileResponse(path, media_type=soundtrack.AUDIO[path.suffix.lower()])

    three = static / "vendor" / "three-sandbox.js" if static else None

    @app.get("/v1/artifacts/{artifact_id}/run", dependencies=[Depends(owner)])
    async def run_app(artifact_id: str):
        content, info = world.tools.document(artifact_id)
        if info["kind"] != "app":
            raise WorldError("unsupported_format", "Only something he built can be run")
        return Response(webapp.page(content.decode(), three), media_type="text/html; charset=utf-8",
                        headers={"Content-Security-Policy": webapp.HEADER})

    def export_file(artifact_id: str, revision: int | None, fmt: str | None) -> tuple[str, bytes, str, str]:
        content, info = world.tools.document(artifact_id, revision)
        name, mime, digest = info["filename"], info["mime"], info["digest"]
        if fmt == "png" and info["kind"] == "drawing":
            content, digest, mime = world.blobs.read(info["render_digest"]), info["render_digest"], "image/png"
            name = name.removesuffix(".drawing.json") + ".png"
        elif fmt not in (None, "source"):
            raise WorldError("unsupported_format", "That format is not available")
        elif info["kind"] == "app":  # saved with its content policy and library, so it works on its own
            content = webapp.page(content.decode(), three).encode()
            digest = hashlib.sha256(content).hexdigest()
        return name, content, mime, digest

    @app.get("/v1/artifacts/{artifact_id}/download", dependencies=[Depends(owner)])
    async def download(artifact_id: str, revision: int | None = None, format: str | None = None):
        name, content, mime, digest = export_file(artifact_id, revision, format)
        return Response(content, media_type=mime, headers={
            "Content-Disposition": f'attachment; filename="{name}"', "X-Content-SHA256": digest})

    @app.get("/v1/export", dependencies=[Depends(owner)])
    async def export(ids: str):
        wanted = [i for i in ids.split(",") if i][:100]
        buffer, manifest = io.BytesIO(), []
        with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
            for artifact_id in dict.fromkeys(wanted):
                for fmt in (None, "png"):
                    try:
                        name, content, mime, digest = export_file(artifact_id, None, fmt)
                    except WorldError as exc:
                        if exc.code == "unsupported_format":
                            continue
                        raise
                    path = f"{artifact_id}/{name}"
                    archive.writestr(path, content)
                    manifest.append({"path": path, "type": mime, "sha256": digest, "size": len(content)})
            archive.writestr("manifest.json", json.dumps({"schemaVersion": 1, "files": manifest}, indent=1))
        return Response(buffer.getvalue(), media_type="application/zip",
                        headers={"Content-Disposition": 'attachment; filename="claudey-export.zip"'})

    # --- inspection and ownership ------------------------------------------------------------------------

    @app.get("/v1/runs", dependencies=[Depends(owner)])
    async def runs(limit: int = 50):
        return {"runs": world.runs(max(1, limit))}

    @app.get("/v1/providers", dependencies=[Depends(owner)])
    async def providers():
        return {"providers": world.broker.describe(), "usage": world.broker.usage_window()}

    @app.get("/v1/memories", dependencies=[Depends(owner)])
    async def memories(q: str | None = None, limit: int = 50):
        items = world.memory.search(q, min(limit, 200)) if q else world.memory.recent(max(1, min(limit, 200)))
        return {"memories": items, "preferences": world.memory.preferences()}

    @app.delete("/v1/memories/{memory_id}", dependencies=[Depends(owner)])
    async def forget(memory_id: str):
        return {"forgotten": world.memory.forget(memory_id)}

    @app.post("/v1/backups", dependencies=[Depends(owner)])
    async def make_backup():
        return {"name": backup.create(world).name}

    @app.get("/v1/status", dependencies=[Depends(owner)])
    async def status():
        backups = sorted((world.home / "backups").glob("backup-*"))
        age = None
        if backups:
            age = int(time.time() - (backups[-1] / "manifest.json").stat().st_mtime)
        return {"version": __version__, "mode": world.mode, "degraded": world.degraded(),
                "lastTickAt": runtime.last_tick_at if runtime else None,
                "lastError": runtime.last_error if runtime else None,
                "lastSavedAt": world.summary()["lastSavedAt"], "backupAgeSec": age, "backups": len(backups),
                "failedRuns": world.store.one("SELECT COUNT(*) AS n FROM runs WHERE status='failed'")["n"],
                "diskBytes": sum(p.stat().st_size for p in world.home.rglob("*") if p.is_file())}

    # --- live feed ---------------------------------------------------------------------------------------

    @app.websocket("/v1/live")
    async def live(socket: WebSocket):
        if (socket.headers.get("host") not in hosts or socket.headers.get("origin") not in origins
                or stranger(socket.headers)
                or not auth.session(socket.cookies.get(COOKIE))):
            await socket.close(code=4401)
            return
        await socket.accept()
        changed = asyncio.Event()
        runtime.changed.add(changed)
        cursor = {"epoch": None, "seq": 0}
        tab = {"id": None}

        async def send_loop():
            last_pose = None
            while True:
                if cursor["epoch"]:
                    batch = world.events_after(cursor["epoch"], cursor["seq"])
                    if batch["resync"]:
                        cursor["epoch"] = None
                        await socket.send_json({"type": "resync"})
                    elif batch["events"]:
                        cursor["seq"] = batch["events"][-1]["seq"]
                        await socket.send_json({"type": "events", "events": batch["events"]})
                        continue
                pose = world.pose()
                if pose != last_pose:
                    last_pose = pose
                    await socket.send_json({"type": "pose", "tick": world.store.tick, "pose": pose})
                if not auth.session(socket.cookies.get(COOKIE)):
                    await socket.close(code=4401)
                    return
                with contextlib.suppress(asyncio.TimeoutError):
                    await asyncio.wait_for(changed.wait(), 0.1)  # at most ten pose updates a second
                changed.clear()
                await asyncio.sleep(0.02)

        sender = asyncio.create_task(send_loop())
        try:
            while True:
                raw = await socket.receive_text()
                if len(raw) > 4096:
                    await socket.close(code=1009)
                    return
                try:
                    message = json.loads(raw)
                    kind = message["type"]
                    if kind == "subscribe":
                        cursor.update(epoch=str(message["epoch"]), seq=int(message["afterSeq"]))
                    elif kind == "presence":
                        tab["id"] = str(message["tabId"])[:64]
                        if len(world.presence.leases) < 32 or tab["id"] in world.presence.leases:
                            world.presence.heartbeat(tab["id"], message.get("visible") is True)
                        poke()
                except (ValueError, KeyError, TypeError):
                    await socket.close(code=1003)
                    return
        except (WebSocketDisconnect, RuntimeError):
            pass
        finally:
            sender.cancel()
            with contextlib.suppress(asyncio.CancelledError, WebSocketDisconnect, RuntimeError):
                await sender
            runtime.changed.discard(changed)
            # The lease is left to expire, so a quick reconnect is not a departure.

    # --- viewer ------------------------------------------------------------------------------------------

    if static:
        root = Path(static).resolve()

        @app.get("/{path:path}")
        async def viewer(path: str):
            if path.startswith("v1/"):
                return JSONResponse({"error": "not_found"}, 404)
            target = (root / path).resolve()
            if not path or not target.is_relative_to(root) or not target.is_file():
                target = root / "index.html"
            # Always check the entry page again, so an update is picked up; its assets have hashed names.
            fresh = {"Cache-Control": "no-cache"} if target.name == "index.html" else None
            return FileResponse(target, headers=fresh)

    return app
