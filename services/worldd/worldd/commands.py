"""The things the owner can ask him to do. This file is the one list of them.

A message is read once: by the chat model if one is on, otherwise by the word rules here. Either way
the result is the same typed commands, which are checked before anything happens, so a model can
propose but never act. The model's instructions are written from this list. To add a command: add it
to COMMANDS, handle it in World._accept, and add example messages to tests/fixtures/messages.json.
See docs/commands.md.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from .art import SUBJECTS

MAX_COMMANDS = 2
WRITING = ("poem", "story", "ideas")  # his diary is his own; nobody orders an entry


class _Args(BaseModel):
    model_config = ConfigDict(extra="ignore", str_strip_whitespace=True)


class Paint(_Args):
    brief: str = Field(min_length=1, max_length=240)
    title: str | None = Field(None, max_length=60)
    subject: str | None = None  # the closest built-in picture, used when no painting model is available


class Write(_Args):
    brief: str = Field(min_length=1, max_length=240)
    title: str | None = Field(None, max_length=60)
    kind: Literal["poem", "story", "ideas"] = "poem"


class GoTo(_Args):
    station: str = Field(min_length=1, max_length=40)


class Nothing(_Args):
    pass


@dataclass(frozen=True)
class Command:
    name: str
    args: type[_Args]
    use_when: str
    example: str


COMMANDS = {c.name: c for c in (
    Command("paint", Paint, "they ask for a picture, drawing or painting",
            '{"brief": "a sunset with a peach sky and a purple ribbon", "title": "Peach Sunset", "subject": "sea"}'),
    Command("write", Write, "they ask for a poem, a story or a list of ideas",
            '{"brief": "a poem about rain", "title": "Rain Song", "kind": "poem"}'),
    Command("go_to", GoTo, "they ask you to go somewhere in your room", '{"station": "window"}'),
    Command("rest", Nothing, "they ask you to sleep or rest", "{}"),
    Command("cancel_requests", Nothing, "they say to drop what they asked for earlier", "{}"),
)}


@dataclass(frozen=True)
class Call:
    name: str
    args: _Args


def check(raw) -> list[Call]:
    """Validate proposed commands. Raises ValueError on anything unknown or malformed."""
    if not isinstance(raw, list) or len(raw) > MAX_COMMANDS:
        raise ValueError("commands must be a short list")
    calls = []
    for item in raw:
        # Models often write {"paint": {...}}; it means the same and is checked the same way.
        if isinstance(item, dict) and len(item) == 1 and next(iter(item)) in COMMANDS:
            name, args = next(iter(item.items()))
            item = {"name": name, "args": args}
        if not isinstance(item, dict) or item.get("name") not in COMMANDS:
            raise ValueError("unknown command")
        try:
            args = COMMANDS[item["name"]].args.model_validate(item.get("args") or {})
        except ValidationError as error:
            raise ValueError(error.errors()[0]["msg"]) from None
        if item["name"] == "paint" and args.subject not in SUBJECTS:
            args.subject = closest_subject(f"{args.subject or ''} {args.brief}")
        calls.append(Call(item["name"], args))
    return calls


def instructions(stations: list[str], open_requests: list[str]) -> str:
    """What the chat model is told about answering and acting."""
    lines = [
        "Answer with one JSON object and nothing else: {\"reply\": \"what you say\", \"commands\": []}.",
        f"Put at most {MAX_COMMANDS} commands in the list, only when the owner is asking you to do something now "
        "or is asking again. A question or a compliment needs none. Commands:",
    ]
    lines += [f"- when {c.use_when}: {{\"name\": \"{c.name}\", \"args\": {c.example}}}" for c in COMMANDS.values()]
    lines += [
        f"Paint subjects (pick the closest): {', '.join(f'{k} ({v})' for k, v in SUBJECTS.items())}.",
        f"Places for go_to: {', '.join(stations)}.",
        "The brief is what to make, in your own words, including what they said it should look like.",
        "Never say you will make or do something unless you include its command, or it is already on your list.",
        "Already on your list: " + ("; ".join(open_requests) if open_requests else "nothing") + ".",
    ]
    return "\n".join(lines)


def read_answer(text: str) -> tuple[str, list[Call]]:
    """The model's JSON. Raises ValueError if it cannot be trusted as a whole."""
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end <= start:
        raise ValueError("no JSON in the answer")
    doc = json.loads(text[start:end + 1])
    reply = doc.get("reply")
    if not isinstance(reply, str) or not reply.strip():
        raise ValueError("no reply in the answer")
    return reply, check(doc.get("commands") or [])


# --- reading a message without a model ------------------------------------------------------------------

SUBJECT_HINTS = {
    "sea": r"sunsets?|sea|ocean|beach|boats?|waves?|sunrise|lake|water",
    "night": r"night|stars?|moon|space|galaxy",
    "flowers": r"flowers?|roses?|bouquet|garden|jar|plant",
    "swirl": r"swirls?|pinwheel|spiral|yourself|self.portrait|abstract",
    "meadow": r"meadow|hills?|fields?|grass|trees?|forest|mountains?|house",
    "rain": r"rain|rainy|storm|clouds?",
}
ASKING = (r"\b(can you|could you|would you|will you|please|i want|i wanna|i'?d (like|love)|i would (like|love)|"
          r"make me|paint me|draw me|write me|time to|let'?s|how about|go (and )?(paint|draw|write)|wake up and)\b"
          r"|^\s*(paint|draw|write|sketch)\b")
PAINT_WORDS = r"\b(paint(ing|ings)?|draw(ing|ings)?|picture|sketch|artwork|see (a|an|the|some))\b"
WRITE_WORDS = r"\b(poem|poetry|story|stories|ideas|write)\b"


def closest_subject(text: str) -> str:
    low = text.lower()
    return next((subject for subject, words in SUBJECT_HINTS.items() if re.search(rf"\b({words})\b", low)), "meadow")


def _title(text: str) -> str | None:
    found = re.search(r"\b(?:painting|picture|drawing|poem|story) (?:of|about) ([^.!?,]{2,40})|"
                      r"\b(?:see|paint(?: me)?|draw(?: me)?) (?:a|an|the|some) ([^.!?,]{2,40})", text, re.I)
    words = next((g for g in found.groups() if g), "").strip() if found else ""
    if not words or re.fullmatch(r"(new )?(painting|picture|drawing|poem|story)", words, re.I):
        return None
    return words[:1].upper() + words[1:]


def read_locally(body: str) -> list[Call]:
    """Word rules for when no model is on. Cautious: it acts only on something clearly asked."""
    low = " ".join(body.lower().split())
    if re.search(r"\b(never ?mind|cancel (that|it|the)|forget (it|that|about))\b", low):
        return [Call("cancel_requests", Nothing())]
    if re.search(r"\b(go to sleep|take a nap|have a (nap|rest)|go rest)\b", low):
        return [Call("rest", Nothing())]
    if re.search(r"\b(don'?t|do not|stop|no more)\b", low) or not re.search(ASKING, low):
        return []
    # Only the sentences about the request go further, not whatever else the message said.
    relevant = rf"{ASKING}|{PAINT_WORDS}|{WRITE_WORDS}|\b({'|'.join(SUBJECT_HINTS.values())})\b"
    sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+|\n+", body.strip()) if s.strip()]
    brief = " ".join(s for s in sentences if re.search(relevant, s.lower()))[:240] or body.strip()[:240]
    if re.search(WRITE_WORDS, low) and not re.search(r"\b(paint|draw|picture)", low):
        kind = "story" if "stor" in low else "ideas" if "ideas" in low else "poem"
        return [Call("write", Write(brief=brief, title=_title(body), kind=kind))]
    if re.search(PAINT_WORDS, low):
        return [Call("paint", Paint(brief=brief, title=_title(body), subject=closest_subject(low)))]
    return []


def describes_something(call: Call) -> bool:
    """Whether a request says what to make, as opposed to just "paint something"."""
    return call.args.title is not None or any(re.search(rf"\b({w})\b", call.args.brief.lower()) for w in SUBJECT_HINTS.values())
