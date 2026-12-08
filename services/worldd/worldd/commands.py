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

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from .art import SUBJECTS

MAX_COMMANDS = 2
WRITING = ("poem", "story", "ideas", "haiku", "letter", "recipe", "notes")  # his diary is his own; nobody orders an entry


class _Args(BaseModel):
    model_config = ConfigDict(extra="ignore", str_strip_whitespace=True)

    @model_validator(mode="before")
    @classmethod
    def _shorten(cls, data):
        """A long-winded description is cut, not refused: losing the end beats losing the request."""
        if isinstance(data, dict):
            for key, limit in (("brief", 400), ("title", 60)):
                if isinstance(data.get(key), str):
                    data = {**data, key: data[key].strip()[:limit]}
        return data


class Paint(_Args):
    brief: str = Field(min_length=1, max_length=400)
    title: str | None = Field(None, max_length=60)
    subject: str | None = None  # the closest built-in picture, used when no painting model is available


class Write(_Args):
    brief: str = Field(min_length=1, max_length=400)
    title: str | None = Field(None, max_length=60)
    kind: Literal["poem", "story", "ideas", "haiku", "letter", "recipe", "notes"] = "poem"


class Build(_Args):
    brief: str = Field(min_length=1, max_length=400)
    title: str | None = Field(None, max_length=60)


class Renovate(_Args):
    brief: str = Field(min_length=1, max_length=400)
    title: str | None = Field(None, max_length=60)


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
    Command("build", Build, "they ask you to build something on your computer: a game, tool, web page or 3D scene",
            '{"brief": "a cosy little office in 3D that can be turned around, with a desk and a lamp", "title": "Cosy Office"}'),
    Command("renovate", Renovate, "they ask you to change your own room: furniture, decorations or colours "
            "(your real room, not a page on your computer; you only draw up a plan, which they approve first)",
            '{"brief": "add a cat bed by the window and make the walls sage green", "title": "Cat Corner"}'),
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
    if start < 0 and text.strip():
        return text.strip(), []  # plain words: something to say and nothing to do
    if start < 0 or end <= start:
        raise ValueError("no JSON in the answer")
    doc = json.loads(text[start:end + 1])
    reply = doc.get("reply")
    if not isinstance(reply, str) or not reply.strip():
        raise ValueError("no reply in the answer")
    return reply, check(doc.get("commands") or [])


# --- reading a message without a model ------------------------------------------------------------------

SUBJECT_HINTS = {
    "balloons": r"balloons?",
    "mushrooms": r"mushrooms?|toadstools?",
    "fish": r"fish(es)?|pond|aquarium|koi",
    "planet": r"planets?|saturn|space|galaxy|rocket",
    "mountains": r"mountains?|peaks?|alps",
    "blossom": r"blossoms?|trees?|forest|autumn|spring",
    "sea": r"sunsets?|sea|ocean|beach|boats?|waves?|sunrise|lake|water",
    "night": r"night|stars?|moon",
    "flowers": r"flowers?|roses?|bouquet|garden|jar|plant",
    "swirl": r"swirls?|pinwheel|spiral|yourself|self.portrait|abstract",
    "meadow": r"meadow|hills?|fields?|grass|house",
    "rain": r"rain|rainy|storm|clouds?",
}
ASKING = (r"\b(can you|could you|would you|will you|please|i want|i wanna|i'?d (like|love)|i would (like|love)|"
          r"would you be able to|are you able to|can u|build|code me|make (a|an)|make me|paint me|draw me|write me|time to|let'?s|how about|go (and )?(paint|draw|write)|wake up and)\b"
          r"|^\s*(paint|draw|write|sketch)\b")
PAINT_WORDS = r"\b(paint(ing|ings)?|draw(ing|ings)?|picture|sketch|artwork|see (a|an|the|some))\b"
WRITE_WORDS = r"\b(poem|poetry|story|stories|ideas|write|haikus?|recipe|letter|field notes)\b"


FURNITURE = r"(rug|plants?|cushion|easel|desk|bookshelf|furniture|cat bed|fish tank|lamp|sofa|couch|chair|table|shelf)"
RENOVATE = (r"\b(redecorate|renovate|rearrange|refurnish|makeover)\b|\bturn (your|the) (room|home|house) into\b"
            rf"|\b(add|put|move|remove|get rid of)\b[^.?!]*\b({FURNITURE}|(your|the) (room|home|house))\b"
            r"|\b(paint|change|make)\b[^.?!]*\b(your|the) (walls?|floor|room)\b")
BUILD_WORDS = (r"\b(games?|apps?|web ?(app|page|site)s?|website|tool|three\.?js|3d|calculator|timer|simulator|"
               r"on your computer)\b")


def _build_title(text: str) -> str | None:
    found = re.search(r"\b(?:make|build|create|code)(?: me)? (?:a|an) (.{2,40}?)(?= in | on | with | using |[.?!,]|$)",
                      " ".join(text.split()), re.I)
    words = found.group(1).strip() if found else ""
    return words[:1].upper() + words[1:] if words else None


def closest_subject(text: str) -> str:
    low = text.lower()
    return next((subject for subject, words in SUBJECT_HINTS.items() if re.search(rf"\b({words})\b", low)), "meadow")


def _title(text: str) -> str | None:
    found = re.search(r"\b(?:painting|picture|drawing|poem|story) (?:of|about) ([^.!?,]{2,40})|"
                      r"\b(?:see|paint(?: me)?|draw(?: me)?) (?:a|an|the|some) ([^.!?,]{2,40})", text, re.I)
    words = next((g for g in found.groups() if g), "").strip() if found else ""
    words = re.sub(r"\s*\b(please|for me|right now|now|thanks)\b.*$", "", words, flags=re.I)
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
    negative = re.search(r"\b(don'?t|do not|stop|no more)\b", low)
    imperative = re.search(r"^\s*(add|put|move|remove|rearrange|redecorate|renovate|turn)\b", low)
    if (not negative and re.search(RENOVATE, low) and (imperative or re.search(ASKING, low))
            and not re.search(BUILD_WORDS, low) and not re.search(r"\bmove (over )?to\b", low)):
        return [Call("renovate", Renovate(brief=body.strip()))]
    if negative or not re.search(ASKING, low):
        return []
    if re.search(BUILD_WORDS, low) and re.search(r"\b(make|build|create|code)\b", low):
        relevant = rf"{ASKING}|{BUILD_WORDS}"
        sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+|\n+", body.strip()) if s.strip()]
        brief = " ".join(s for s in sentences if re.search(relevant, s.lower())) or body.strip()
        return [Call("build", Build(brief=brief, title=_build_title(body)))]
    # Only the sentences about the request go further, not whatever else the message said.
    relevant = rf"{ASKING}|{PAINT_WORDS}|{WRITE_WORDS}|\b({'|'.join(SUBJECT_HINTS.values())})\b"
    sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+|\n+", body.strip()) if s.strip()]
    brief = " ".join(s for s in sentences if re.search(relevant, s.lower()))[:240] or body.strip()[:240]
    if re.search(WRITE_WORDS, low) and not re.search(r"\b(paint|draw|picture)", low):
        kind = next((k for k, w in (("haiku", "haiku"), ("recipe", "recipe"), ("letter", "letter"), ("notes", "field notes"),
                                    ("story", "stor"), ("ideas", "ideas")) if w in low), "poem")
        return [Call("write", Write(brief=brief, title=_title(body), kind=kind))]
    if re.search(PAINT_WORDS, low):
        return [Call("paint", Paint(brief=brief, title=_title(body), subject=closest_subject(low)))]
    return []


def describes_something(call: Call) -> bool:
    """Whether a request says what to make, as opposed to just "paint something"."""
    return call.args.title is not None or any(re.search(rf"\b({w})\b", call.args.brief.lower()) for w in SUBJECT_HINTS.values())
