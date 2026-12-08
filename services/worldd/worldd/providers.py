"""Cloud task adapters: the owner's official CLIs, run as bounded one-shot jobs for creative work.

Nothing here runs until the owner qualifies a route with `claudey providers test <name>`. The record
that command writes pins the binary and the account; if either changes, the route turns itself off.

Each job gets an empty scratch directory, a minimal environment and as few tools as the CLI allows,
and may only return a picture or a piece of text in a fixed shape. See docs/providers.md.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

from . import webapp
from .broker import UNKNOWN_USAGE, Adapter, ProcessHandle

COOLDOWN = timedelta(hours=1)  # after a quota or rate-limit answer
MAX_SHAPES = MAX_STROKES = 64


@dataclass(frozen=True)
class Provider:
    name: str  # what the owner types
    route: str
    colour: str  # which of his fins glows
    label: str
    binary: str  # the real program, never a shell dispatcher
    account_env: str | None = None
    caveat: str = ""


PROVIDERS = {p.name: p for p in (
    Provider("claude", "claude.task", "claude", "Claude", "/usr/lib/claude-code/claude", "CLAUDE_CONFIG_DIR"),
    Provider("codex", "codex.task", "openai", "Codex", "/usr/lib/openai-codex/bin/codex", "CODEX_HOME"),
    Provider("gemini", "antigravity.task", "gemini", "Gemini (Antigravity)", "/usr/bin/agy", None,
             "Antigravity has no switch to remove its tools; it runs sandboxed and headless, where "
             "anything needing permission is refused, but your own allow rules and plugins still load."),
)}


# --- what may be sent and what may come back --------------------------------------------------------

def _object(properties: dict) -> dict:
    return {"type": "object", "properties": properties, "required": list(properties), "additionalProperties": False}


_POINTS = {"type": "array", "items": {"type": "array", "items": {"type": "number"}}}
PAINT_SCHEMA = _object({
    "shapes": {"type": "array", "items": _object({
        "kind": {"type": "string", "enum": ["ellipse", "rect", "polygon"]}, "points": _POINTS,
        "color": {"type": "string"}, "opacity": {"type": "number"}})},
    "strokes": {"type": "array", "items": _object({
        "points": _POINTS, "color": {"type": "string"}, "width": {"type": "number"},
        "opacity": {"type": "number"}})},
})
WRITE_SCHEMA = _object({"text": {"type": "string"}})

SYSTEM = ("You make one small piece of art for a gentle little robot pet called Claudey, who lives in a "
          "cosy room. Answer only with the requested JSON. Do not use tools, read files or browse.")


BUILD_SYSTEM = ("You write one small, self-contained web page for a gentle little robot pet called Claudey to give "
                "its owner. Answer only with the requested JSON. Do not use tools, read files or browse.")
BUILD_SCHEMA = {"type": "object", "properties": {"html": {"type": "string"}}, "required": ["html"],
                "additionalProperties": False}


RENOVATE_SYSTEM = ("You are an interior designer for the little room of a gentle robot pet called Claudey. Answer only "
                   "with the requested JSON. Do not use tools, read files or browse.")


def _maybe(kind: str, **extra) -> dict:
    return {"type": [kind, "null"], **extra}


def _object(**properties) -> dict:
    return {"type": "object", "properties": properties, "required": list(properties), "additionalProperties": False}


_NUMBERS = {"type": "array", "items": {"type": "number"}}
_PART = _object(shape={"type": "string", "enum": ["box", "cylinder", "sphere", "cone"]}, size=_NUMBERS, at=_NUMBERS,
                color={"type": "string"}, turn=_maybe("number"), glow=_maybe("boolean"))
_ITEM = _object(name={"type": "string"}, mount={"type": "string", "enum": ["floor", "wall"]},
                parts={"type": "array", "items": _PART})
_OP = _object(op={"type": "string", "enum": ["move", "remove", "recolor", "add", "new_item", "room"]},
              id=_maybe("string"), kind=_maybe("string"), at={"anyOf": [_NUMBERS, {"type": "null"}]}, turn=_maybe("number"),
              size=_maybe("number"), color=_maybe("string"), item={"anyOf": [_ITEM, {"type": "null"}]},
              wall=_maybe("string"), floor=_maybe("string"))
RENOVATE_SCHEMA = _object(name={"type": "string"}, ops={"type": "array", "items": _OP})


def system_for(request: dict) -> str:
    tool = request["context"]["tool"]
    return BUILD_SYSTEM if tool == "build" else RENOVATE_SYSTEM if tool == "renovate" else SYSTEM


def schema_for(request: dict) -> dict:
    if request["context"]["tool"] == "build":
        return BUILD_SCHEMA
    if request["context"]["tool"] == "renovate":
        return RENOVATE_SCHEMA
    return PAINT_SCHEMA if request["context"]["tool"] == "paint" else WRITE_SCHEMA


def prompt_for(request: dict) -> str:
    """The project's title, subject and colours, plus what the owner asked for if they did. No
    conversation, memories or files."""
    c = request["context"]
    asked = (f"Your owner asked for this: \"{c['request']}\". Make what they asked for.\n" if c.get("request") else "")
    feeling = f"\nYour mood while making it: {c['mood']}" if c.get("mood") else ""
    if c["tool"] == "renovate":
        return asked + (
            f"The room now, in metres (x right, z toward the viewer): {json.dumps(c['layout'], separators=(',', ':'))}\n"
            "Answer with a short \"name\" for the new look and up to 16 \"ops\", changing only what the request needs. "
            "Use null for fields an op does not use. Colours are #RRGGBB.\n"
            "- move: id, at [x,z], turn (radians, 0 faces the viewer). Wall pieces slide along their wall.\n"
            "- remove: id (never a mustKeep piece).  recolor: id, color.\n"
            "- add: kind rug or plant, at, size 0.5 to 1.2, color.\n"
            "- room: wall and/or floor colour.\n"
            "- new_item: invent something. at [x,z], and item {name, mount floor or wall, parts}. Up to 24 parts, each "
            "shape box, cylinder, sphere or cone, size [width,height,depth], at [x,y,z] = the part's centre measured from "
            "the item's own spot on the floor (y up), color, turn, glow. Make it charming and recognisable, with no part "
            "floating. Put the main colour on the first part.\n"
            "Keep solid things apart, off the places where he stands, and inside the floor. Things taller than 1 m "
            "must have z of 1.3 or less. Wall items go at z = minZ (back) or x = minX (left).")
    if c["tool"] == "build":
        if c.get("idea"):
            asked = f"This is your own idea, nobody asked for it: {c['idea']}. Keep it small and delightful.\n"
        return asked + (
            f"Title: \"{c['title']}\". Put one complete HTML document in \"html\", with all CSS and JavaScript inline.\n"
            "Nothing can be loaded or sent: no external scripts, styles, fonts, images or links, and no fetch. "
            "localStorage, cookies and alert() do not work. Draw any art with code.\n"
            "For 3D, three.js r187 is ALREADY loaded as the global THREE, with THREE.OrbitControls. Do not import or "
            "load it. Its lights use physical units (ambient or hemisphere about 1 to 2, point lights tens).\n"
            "Fill the window and follow resizes, work with both mouse and touch, and show one short line of "
            "instructions. Make it warm, charming and finished, under 60 KB.") + feeling
    if c["tool"] == "paint":
        return asked + (f"Paint a picture titled \"{c['title']}\" (subject: {c.get('subject', 'anything')}).\n"
                f"The canvas is 4:3, background {c.get('background', '#FFF6EA')}. Coordinates are 0..1, x right, y down.\n"
                f"Suggested colours: {', '.join(c.get('palette', [])) or 'your choice'}. Colours are #RRGGBB.\n"
                "Shapes are painted first, then strokes. For ellipse and rect give two points, opposite corners; "
                "for polygon give 3 to 64 points. Use at most 40 shapes and 40 strokes. Stroke width is 0.002..0.05, "
                "opacity 0..1. Compose it with care: layered, warm and charming.") + feeling
    return asked + (f"Write {c.get('kind', 'a short piece')} titled \"{c['title']}\", in Claudey's own voice: small, warm, "
            "curious and honest. At most 120 words, plain text.") + feeling


def _unit(value) -> float:
    return min(1.0, max(0.0, float(value)))


def _colour(value: str) -> str:
    text = value.strip().lstrip("#")
    if len(text) == 3:
        text = "".join(c * 2 for c in text)
    if len(text) != 6:
        raise ValueError("not a colour")
    int(text, 16)
    return f"#{text}"


def actions_from(request: dict, answer: dict) -> list[dict]:
    """Turn the model's answer into typed actions. Sizes are clamped here; Tools validates the rest."""
    if request["context"]["tool"] == "renovate":
        if not isinstance(answer.get("ops"), list):
            raise ValueError("no plan")
        return [{"type": "home.propose", "args": {"name": str(answer.get("name", ""))[:80], "ops": answer["ops"][:16]}}]
    if request["context"]["tool"] == "build":
        title = request["context"]["title"][:80]
        return [{"type": "computer.new", "args": {"title": title, "html": webapp.tidy(answer["html"])}}]
    if request["context"]["tool"] != "paint":
        return [{"type": "notebook.write", "args": {"text": str(answer["text"])[:4000]}}]

    def tidy(items, minimum, make):
        """Keep what is usable: one sloppy item should not throw away the whole picture."""
        kept = []
        for item in items:
            try:
                points = [[_unit(x), _unit(y)] for x, y in item["points"][:200]]
                if len(points) >= minimum(item):
                    kept.append(make(item, points, _colour(item["color"]), _unit(item.get("opacity", 1))))
            except (ValueError, KeyError, TypeError, AttributeError):
                continue
        return kept

    shapes = tidy(answer.get("shapes", []), lambda s: {"ellipse": 2, "rect": 2, "polygon": 3}[s["kind"]],
                  lambda s, points, colour, opacity: {"kind": s["kind"], "points": points[:64], "color": colour,
                                                      "opacity": opacity})[:MAX_SHAPES]
    strokes = tidy(answer.get("strokes", []), lambda s: 1,
                   lambda s, points, colour, opacity: {"points": points, "color": colour, "opacity": opacity,
                                                       "width": min(0.2, max(0.001, float(s.get("width", 0.01))))})[:MAX_STROKES]
    out = []
    if shapes:
        out.append({"type": "paint.add_shapes", "args": {"shapes": shapes}})
    if strokes:
        out.append({"type": "paint.add_strokes", "args": {"strokes": strokes}})
    return out


# --- command lines ----------------------------------------------------------------------------------

def command(provider: Provider, binary: str, request: dict, scratch: Path) -> tuple[list[str], str]:
    """argv and what goes to stdin."""
    prompt, schema = prompt_for(request), json.dumps(schema_for(request))
    if provider.name == "claude":
        # Not --bare: that mode ignores subscription sign-in and would only accept an API key.
        return ([binary, "-p", "--output-format", "json", "--json-schema", schema, "--system-prompt", system_for(request),
                 "--tools", "", "--safe-mode", "--strict-mcp-config", "--setting-sources", "",
                 "--disable-slash-commands", "--no-session-persistence"], prompt)
    if provider.name == "codex":
        (scratch / "schema.json").write_text(schema)
        argv = [binary, "-c", "check_for_update_on_startup=false", "-c", 'web_search="disabled"', "exec",
                "--ephemeral", "--ignore-user-config", "--ignore-rules", "--skip-git-repo-check",
                "--sandbox", "read-only", "-C", str(scratch), "--json", "--output-schema", str(scratch / "schema.json")]
        for feature in ("shell_tool", "unified_exec", "apps", "plugins", "hooks", "computer_use", "browser_use",
                        "image_generation", "memories", "multi_agent",
                        "daemon_auto_start", "daemon_updates"):  # nothing may outlive the job
            argv += ["--disable", feature]
        return argv + ["-"], f"{system_for(request)}\n\n{prompt}"
    seconds = max(1, request["deadlineMs"] // 1000)
    return ([binary, "--sandbox", "--disable-slash-commands", "--output-format", "json", "--json-schema", schema,
             "--print-timeout", f"{seconds}s", "--print", f"{system_for(request)}\n\n{prompt}"], "")


def environment(provider: Provider, account_home: str) -> dict[str, str]:
    """A fresh environment: no API keys or other secrets from the daemon's own can leak in."""
    env = {"PATH": "/usr/bin:/bin", "HOME": str(Path.home()), "LANG": os.environ.get("LANG", "C.UTF-8")}
    for key in ("USER", "LOGNAME", "XDG_RUNTIME_DIR", "DBUS_SESSION_BUS_ADDRESS"):  # keyring access
        if key in os.environ:
            env[key] = os.environ[key]
    if provider.account_env and account_home:
        env[provider.account_env] = account_home
    if provider.name == "claude":
        env.update(DISABLE_UPDATES="1", DISABLE_INSTALLATION_CHECKS="1", CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC="1")
    return env


# --- reading the terminal result ----------------------------------------------------------------------

def _usage(inputs=None, outputs=None, cost=None) -> dict:
    usage = dict(UNKNOWN_USAGE)
    if inputs is not None or outputs is not None:
        usage.update(inputTokens=inputs, outputTokens=outputs, tokenSource="provider")
    if cost is not None:  # an estimate of API-equivalent price, not a charge to the subscription
        usage.update(costMicros=int(cost * 1_000_000), currency="USD", costSource="provider_estimate")
    return usage


def _failure_reason(text: str) -> str:
    low = text.lower()
    if any(k in low for k in ("rate limit", "usage limit", "quota", "429", "resource_exhausted")):
        return "quota_exhausted"
    if any(k in low for k in ("log in", "login", "logged in", "unauthorized", "401", "authenticat", "sign in")):
        return "auth_expired"
    return "upstream_error"


def _json(text) -> dict:
    if isinstance(text, dict):
        return text
    text = str(text).strip()
    if text.startswith("```"):
        text = text.split("\n", 1)[1].rsplit("```", 1)[0]
    value = json.loads(text)
    if not isinstance(value, dict):
        raise ValueError("not an object")
    return value


def parse(provider: Provider, stdout: str, stderr: str, code: int) -> tuple[dict | None, dict, str | None]:
    """(answer, usage, failure reason). Usage is read from the terminal record once."""
    usage = dict(UNKNOWN_USAGE)
    try:
        if provider.name == "codex":
            events = [json.loads(line) for line in stdout.splitlines() if line.startswith("{")]
            for event in events:
                if event.get("type") == "turn.completed":
                    u = event.get("usage") or {}
                    usage = _usage(u.get("input_tokens"), u.get("output_tokens"))
            failed = [e for e in events if e.get("type") in ("turn.failed", "error")]
            messages = [e["item"]["text"] for e in events
                        if e.get("type") == "item.completed" and e.get("item", {}).get("type") == "agent_message"]
            if code != 0 or not messages:
                return None, usage, _failure_reason(" ".join(str(e.get("message") or e.get("error") or "") for e in failed) + stderr)
            return _json(messages[-1]), usage, None
        record = _json(stdout)
        u = record.get("usage") or {}
        usage = _usage(u.get("input_tokens"), u.get("output_tokens"), record.get("total_cost_usd"))
        status = str(record.get("status", "")).lower()
        if code != 0 or record.get("is_error") or status in ("error", "failed"):
            # Only the message fields: ids and counters elsewhere in the record could look like "429".
            said = " ".join(str(record.get(k) or "") for k in ("result", "error", "api_error", "api_error_status", "response"))
            return None, usage, _failure_reason(f"{said} {stderr}")
        for key in ("structured_output", "result", "response"):
            if record.get(key):
                return _json(record[key]), usage, None
        return None, usage, "malformed_output"
    except (ValueError, KeyError, TypeError, AttributeError, IndexError):
        return None, usage, _failure_reason(stderr) if code != 0 else "malformed_output"


# --- qualification ------------------------------------------------------------------------------------

def sign_in(provider: Provider, binary: str, home: str) -> tuple[bool | None, str]:
    """How the program says it is signed in: (True = subscription, False = refuse, None = cannot tell).

    A stored API key would bill per request whatever the account's overage setting says.
    """
    argv = {"claude": [binary, "auth", "status", "--json"], "codex": [binary, "login", "status"]}.get(provider.name)
    if argv is None:
        return None, "Antigravity offers no command to confirm how it is signed in."
    done = subprocess.run(argv, capture_output=True, text=True, timeout=30, env=environment(provider, home))
    if provider.name == "codex":
        said = next((line for line in (done.stdout + done.stderr).splitlines() if "logged in" in line.lower()), "unknown")
        return said.strip() == "Logged in using ChatGPT", said.split(" - ")[0].strip()
    try:
        doc = json.loads(done.stdout)
        method, plan = doc.get("authMethod"), doc.get("subscriptionType") or "plan not stated"
        good = bool(doc.get("loggedIn")) and method == "claude.ai" and doc.get("apiProvider") == "firstParty"
        return good, f"signed in by {method} ({plan})"
    except (ValueError, AttributeError):
        return False, "sign-in status could not be read"

def account_home(provider: Provider) -> str:
    """Where Omarchy's account switcher currently points for this CLI ('' means the CLI's default)."""
    tool = shutil.which("omarchy-agent-account-home")
    if not tool or not provider.account_env:
        return ""
    done = subprocess.run([tool, provider.name], capture_output=True, text=True, timeout=10)
    return done.stdout.strip() if done.returncode == 0 else ""


def account_selection(provider: Provider) -> str:
    """Changes when the owner switches account, so the route can ask to be checked again."""
    state = Path(os.environ.get("XDG_STATE_HOME", Path.home() / ".local/state"))
    try:
        doc = json.loads((state / "omarchy/agents/accounts" / f"{provider.name}.json").read_text())
        return f"{doc.get('active')}/{doc.get('seated')}"
    except (OSError, ValueError, AttributeError):
        return ""


def fingerprint(binary: str) -> str | None:
    try:
        info = os.stat(binary)
    except OSError:
        return None
    return f"{os.path.realpath(binary)}:{info.st_size}:{info.st_mtime_ns}"


class Registry:
    """<data>/providers.json: which routes the owner qualified, and against what."""

    def __init__(self, home: Path) -> None:
        self.path = Path(home) / "providers.json"

    def load(self) -> dict:
        try:
            return json.loads(self.path.read_text())
        except (OSError, ValueError):
            return {}

    def save(self, name: str, record: dict | None) -> None:
        doc = self.load()
        doc.pop(name, None)
        if record is not None:
            doc[name] = record
        temp = self.path.with_suffix(".new")
        fd = os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w") as out:
            json.dump(doc, out, indent=1)
        os.replace(temp, self.path)

    def status(self, provider: Provider) -> str:
        record = self.load().get(provider.name)
        if not record:
            return "not_set_up"
        if record.get("fingerprint") != fingerprint(record.get("binary", "")):
            return "version_changed"
        if record.get("account") != account_selection(provider):
            return "account_changed"
        return self.resting(provider.name) or "ok"

    def resting(self, name: str) -> str | None:
        """Why a qualified route is not to be used for now."""
        record = self.load().get(name, {})
        if record.get("authExpired"):
            return "auth_expired"
        until = record.get("cooldownUntil")
        if until and datetime.now(timezone.utc) < datetime.fromisoformat(until):
            return "quota_exhausted"
        return None

    def note_failure(self, name: str, reason: str) -> None:
        record = self.load().get(name)
        if not record or reason not in ("quota_exhausted", "auth_expired", "not_eligible"):
            return
        if reason == "auth_expired":
            record["authExpired"] = True
        elif reason == "not_eligible":
            record["notEligible"] = True
        else:
            record["cooldownUntil"] = (datetime.now(timezone.utc) + COOLDOWN).isoformat()
        self.save(name, record)


def run(provider: Provider, binary: str, home: str, request: dict, on_failure=lambda reason: None) -> ProcessHandle:
    scratch = Path(tempfile.mkdtemp(prefix="claudey-job-"))
    argv, stdin = command(provider, binary, request, scratch)

    def finish(stdout: str, stderr: str, code: int) -> dict:
        answer, usage, reason = parse(provider, stdout, stderr, code)
        if reason is None:
            try:
                actions = actions_from(request, answer)
                return {"status": "succeeded", "actions": actions, "usage": usage}
            except (ValueError, KeyError, TypeError, AttributeError):
                reason = "malformed_output"
        on_failure(reason)
        return {"status": "failed", "reason": reason, "usage": usage}

    return ProcessHandle(argv, stdin=stdin, env=environment(provider, home), cwd=scratch, parse=finish,
                         cleanup=lambda: shutil.rmtree(scratch, ignore_errors=True))


def adapters(home: Path | None) -> list[Adapter]:
    registry = Registry(home) if home else None
    out = []
    for provider in PROVIDERS.values():
        def status(provider=provider):
            return registry.status(provider) if registry else "not_set_up"

        def launch(request, provider=provider):
            record = registry.load()[provider.name]
            return run(provider, record["binary"], record["accountHome"], request,
                       lambda reason: registry.note_failure(provider.name, reason))

        out.append(Adapter(provider.route, provider.colour, "task", ("creative_design",), provider.label,
                           "subscription", False, launch=launch, status=status))
    return out
