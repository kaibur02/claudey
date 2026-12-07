"""Model-written chat replies: what may be sent, the two routes, and the worker process that sends it.

Each request runs in its own short-lived process (`python -I -m worldd.chat`), so the world never
waits on the network and a late or cancelled call can simply be killed. The model writes the words
only; what he learns from a message is still worked out locally. See docs/providers.md.
"""
from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path

from .broker import Adapter, ProcessHandle
from .providers import Registry
from .secrets_store import Secrets

CHAT_TIMEOUT_MS = 25_000
HISTORY_MESSAGES = 12
MAX_CONTEXT_BYTES = 10_000
MAX_REPLY_CHARS = 600


class Chat:
    """A chat route as the owner names it."""

    def __init__(self, name: str, route: str, colour: str, label: str, billing: str, bounded: bool) -> None:
        self.name, self.route, self.colour, self.label = name, route, colour, label
        self.billing, self.bounded = billing, bounded


CHATS = {c.name: c for c in (
    Chat("haiku", "haiku.chat", "claude", "Claude Haiku (paid API)", "paid", True),
    # OpenAI's preview rejects a reply length limit, so strict mode keeps this route off.
    Chat("chatgpt", "chatgpt.chat", "openai", "ChatGPT plan", "subscription", False),
)}


# --- what leaves the machine ------------------------------------------------------------------------

def build_context(*, name: str, doing: str, last_work: str | None, traits: dict, memories: list[str],
                  history: list[dict], actions: str = "") -> tuple[str, list[dict]]:
    """Instructions and recent conversation, size-capped. Callers pass only non-private memories."""
    lean = ", ".join(word for word, value in traits.items() if value >= 0.6) or "gentle"
    lines = [
        f"You are {name}, a small robot pet who lives in a cosy room on your owner's computer. You paint, "
        "write little things, nap and look out of the window. You are talking with your owner.",
        f"Your manner: warm, {lean}. What you say is plain text, one to three short sentences, as {name}.",
        "Be honest: you are a program with a small world. Only say you did something if it is listed below. "
        "You have a little computer for building small web pages, games and 3D scenes (it has three.js). "
        "You cannot browse the internet. You can plan changes to your own room for the owner to approve. "
        "You act only through the commands described below.",
        f"Right now you are {doing}.",
    ]
    if last_work:
        lines.append(f"The last thing you finished was “{last_work}”.")
    if memories:
        lines.append("Some things you remember:\n" + "\n".join(f"- {m}" for m in memories[:5]))
    instructions = "\n".join(lines)[:3000] + (f"\n\n{actions[:3000]}" if actions else "")

    turns = [{"role": "user" if m["role"] == "owner" else "assistant", "content": m["body"][:1500]}
             for m in history[-HISTORY_MESSAGES:]]
    while turns and (turns[0]["role"] != "user"
                     or len(json.dumps([instructions, turns]).encode()) > MAX_CONTEXT_BYTES):
        if len(turns) == 1:
            break
        turns.pop(0)
    return instructions, turns


def tidy(text: str) -> str:
    """The answer is shown as words and nothing else."""
    text = re.sub(r"[*_`#]{1,}", "", text)
    text = "".join(c for c in text if c == "\n" or c.isprintable())
    text = re.sub(r"\n{3,}", "\n\n", text).strip()
    if len(text) > MAX_REPLY_CHARS:
        text = text[:MAX_REPLY_CHARS].rsplit(" ", 1)[0] + "…"
    return text


# --- routes -------------------------------------------------------------------------------------------

def status(home: Path, chat: Chat) -> str:
    record = Registry(home).load().get(chat.name)
    secret = Secrets(Path(home) / "secrets").load(chat.name)
    if not record or not secret or not (secret.get("apiKey") or secret.get("refreshToken")):
        return "not_set_up"
    if record.get("notEligible"):
        return "not_eligible"
    return Registry(home).resting(chat.name) or "ok"


def launch(home: Path, chat: Chat, request: dict) -> ProcessHandle:
    registry = Registry(home)
    payload = {"kind": chat.name, "secrets": str(Path(home) / "secrets"),
               "model": registry.load()[chat.name].get("model"), "instructions": request["instructions"],
               "messages": request["messages"], "timeout": max(1, request["deadlineMs"] / 1000 - 2)}

    def finish(stdout: str, stderr: str, code: int) -> dict:
        try:
            result = json.loads(stdout)
            result["status"]
        except (ValueError, KeyError, TypeError):
            result = {"status": "failed", "reason": "worker_failed"}
        if result["status"] != "succeeded":
            registry.note_failure(chat.name, result.get("reason", ""))
        return result

    env = {k: os.environ[k] for k in ("HOME", "LANG") if k in os.environ}
    return ProcessHandle([sys.executable, "-I", "-m", "worldd.chat"], stdin=json.dumps(payload),
                         env={"PATH": "/usr/bin:/bin", **env}, parse=finish)


def adapters(home: Path | None) -> list[Adapter]:
    out = []
    for chat in CHATS.values():
        def state(chat=chat):
            return status(home, chat) if home else "not_set_up"

        def start(request, chat=chat):
            return launch(home, chat, request)

        price = None
        if chat.name == "haiku":
            def price(size: int) -> int:
                from . import haiku  # the SDK is only needed once this route is used

                return haiku.worst_case_micros(size)

        out.append(Adapter(chat.route, chat.colour, "inference", ("dialogue",), chat.label, chat.billing,
                           chat.bounded, launch=start, status=state, price=price))
    return out


# --- the worker ---------------------------------------------------------------------------------------

def work(payload: dict) -> dict:
    store = Secrets(Path(payload["secrets"]))
    if payload["kind"] == "haiku":
        from . import haiku

        secret = store.load("haiku") or {}
        if not secret.get("apiKey"):
            return {"status": "failed", "reason": "auth_expired"}
        return haiku.reply(secret["apiKey"], payload["instructions"], payload["messages"], payload["timeout"])
    from . import chatgpt

    return chatgpt.reply(store, payload["model"], payload["instructions"], payload["messages"], payload["timeout"])


if __name__ == "__main__":
    print(json.dumps(work(json.load(sys.stdin))))
