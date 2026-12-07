"""`claudey` command: run the daemon, sign in a browser, control the world, back up and restore."""
from __future__ import annotations

import argparse
import fcntl
import json
import logging
import os
import secrets
import subprocess
import sys
import urllib.error
import urllib.request
from pathlib import Path

DEFAULT_PORT = 8787
REPO = Path(__file__).resolve().parents[3]


def default_home() -> Path:
    if os.environ.get("CLAUDEY_HOME"):
        return Path(os.environ["CLAUDEY_HOME"])
    return Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share") / "claudey"


def default_static() -> Path | None:
    for candidate in (Path(os.environ.get("CLAUDEY_STATIC", "/nonexistent")),
                      Path(__file__).resolve().parents[1] / "viewer", REPO / "apps/viewer/dist"):
        if (candidate / "index.html").is_file():
            return candidate
    return None


def serve(args) -> int:
    import uvicorn

    from .server import create_app
    from .world import World

    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s %(message)s")
    args.home.mkdir(parents=True, exist_ok=True, mode=0o700)
    lock = open(args.home / "daemon.lock", "w")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        print("Another daemon already owns this world.", file=sys.stderr)
        return 1
    os.umask(0o077)
    world = World(args.home, seed=args.seed)
    app = create_app(world, port=args.port, static=default_static(),
                     remote_origin=os.environ.get("CLAUDEY_REMOTE_ORIGIN") or None,
                     remote_user=os.environ.get("CLAUDEY_REMOTE_USER") or None)
    print(f"Claudey's world is at http://127.0.0.1:{args.port}  (data: {args.home})", flush=True)
    uvicorn.run(app, host="127.0.0.1", port=args.port, log_level="warning", access_log=False,
                ws_max_size=8192, timeout_graceful_shutdown=3)
    world.close()
    return 0


def call(args, method: str, path: str, body=None) -> dict:
    token = (args.home / "admin.token").read_text().strip()
    request = urllib.request.Request(
        f"http://127.0.0.1:{args.port}{path}", method=method,
        data=None if body is None else json.dumps(body).encode(),
        headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json",
                 "Idempotency-Key": secrets.token_hex(12)})
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with opener.open(request, timeout=30) as response:
        return json.load(response)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="claudey")
    parser.add_argument("--home", type=Path, default=default_home())
    parser.add_argument("--port", type=int, default=int(os.environ.get("CLAUDEY_PORT", DEFAULT_PORT)))
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("serve", help="run the daemon in the foreground").add_argument("--seed", type=int)
    for name, text in (("open", "open the viewer in a browser"), ("code", "print a one-time sign-in code"),
                       ("status", "show daemon status"), ("pause", "freeze the world"), ("resume", "carry on"),
                       ("stop", "emergency stop (latched)"), ("reset-stop", "release the stop latch into Paused"),
                       ("backup", "make a verified backup")):
        sub.add_parser(name, help=text)
    cloud = sub.add_parser("providers", help="list, check or switch off cloud providers")
    cloud.add_argument("action", nargs="?", default="list", choices=("list", "test", "off", "connect", "disconnect"))
    cloud.add_argument("name", nargs="?", choices=("claude", "codex", "gemini", "haiku", "chatgpt"))
    voice = sub.add_parser("voice", help="set up talking with a microphone")
    voice.add_argument("action", choices=["setup", "status"], nargs="?", default="status")
    restore = sub.add_parser("restore", help="restore a backup into a new empty profile (use --home)")
    restore.add_argument("source", type=Path)
    args = parser.parse_args(argv)

    if args.command == "serve":
        return serve(args)
    if args.command == "providers":
        from . import qualify

        return qualify.main(args.home, args.action, args.name)
    if args.command == "voice":
        from . import speech
        from .errors import WorldError

        try:
            print(speech.setup(args.home) if args.action == "setup" else speech.state(args.home))
        except (WorldError, OSError) as error:
            print(f"Voice setup failed: {getattr(error, 'message', error)}")
            return 1
        return 0
    if args.command == "restore":
        from . import backup
        from .errors import WorldError
        try:
            manifest = backup.restore(args.source, args.home)
        except WorldError as exc:
            print(f"Restore refused: {exc.message}", file=sys.stderr)
            return 1
        print(f"Restored creature {manifest['creatureId']} into {args.home}. It is Stopped; reset-stop when ready.")
        return 0
    try:
        if args.command == "open":
            url = f"http://127.0.0.1:{args.port}/"
            opener = ["omarchy-launch-webapp", url] if _which("omarchy-launch-webapp") else ["xdg-open", url]
            subprocess.Popen(opener, start_new_session=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        elif args.command == "code":
            print(call(args, "POST", "/v1/auth/launch-code")["code"])
        elif args.command == "status":
            print(json.dumps(call(args, "GET", "/v1/status"), indent=2))
        elif args.command == "stop":
            print(call(args, "POST", "/v1/world/stop")["mode"])
        elif args.command == "backup":
            print(call(args, "POST", "/v1/backups")["name"])
        else:
            print(call(args, "POST", "/v1/world/mode", {"mode": args.command.replace("-", "_")})["mode"])
    except urllib.error.HTTPError as exc:
        print(json.load(exc).get("message", exc.reason), file=sys.stderr)
        return 1
    except (urllib.error.URLError, FileNotFoundError):
        print("The daemon is not running. Start it with: claudey serve", file=sys.stderr)
        return 1
    return 0


def _which(name: str) -> bool:
    from shutil import which
    return which(name) is not None


if __name__ == "__main__":
    sys.exit(main())
