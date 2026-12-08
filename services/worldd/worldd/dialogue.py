"""Local-rules conversation: recognise a few intents, learn from feedback, answer honestly."""
from __future__ import annotations

import random
import re

from .art import SUBJECTS

SUBJECT_WORDS = {
    "balloons": r"balloons?", "mushrooms": r"mushrooms?|toadstools?", "fish": r"fish(es)?|pond|aquarium|koi",
    "planet": r"planets?|saturn|space|galaxy|rocket", "mountains": r"mountains?|peaks?",
    "blossom": r"blossoms?|trees?|forest",
    "meadow": r"meadows?|hills?|fields?", "night": r"night|stars?|moon", "flowers": r"flowers?|bouquet|jar",
    "swirl": r"swirls?|pinwheel|spiral|yourself|self.portrait", "sea": r"sea|ocean|sunset|boats?|beach",
    "rain": r"rain(y)?|window|city|town",
}
WRITE_WORDS = {"haiku": r"haikus?", "letter": r"letters?", "recipe": r"recipes?", "notes": r"field notes",
               "poem": r"poems?|poetry", "story": r"story|stories|tale", "ideas": r"ideas?", "diary": r"diary|journal"}


def _has(pattern: str, text: str) -> bool:
    return re.search(rf"\b({pattern})\b", text) is not None


def mentioned(text: str) -> dict[str, float]:
    """Preference keys the message talks about."""
    keys = {f"subject:{k}": 1.0 for k, p in SUBJECT_WORDS.items() if _has(p, text)}
    keys.update({f"subject:{k}": 1.0 for k, p in WRITE_WORDS.items() if _has(p, text)})
    if _has(r"paint(ing|ings)?|draw(ing|ings)?|picture", text):
        keys["tool:paint"] = 1.0
    if _has(r"writ(e|ing)|notebook", text) or any(_has(p, text) for p in WRITE_WORDS.values()):
        keys["tool:notebook"] = 1.0
    if _has(r"dots?|dotty|spots?", text):
        keys["technique:dots"] = 1.0
    for palette, pattern in (("warm", r"warm|orange|red"), ("cool", r"cool|blue|green"), ("dusk", r"purple|pink|dusk")):
        if _has(pattern, text):
            keys[f"palette:{palette}"] = 1.0
    return keys


def feedback(body: str) -> tuple[dict[str, float], dict[str, float], dict[str, float]]:
    """Read each sentence on its own: (liked, disliked, wished-for) preference keys.

    "I love your swirls! Could you paint me the sea?" is both praise and a request.
    """
    liked: dict[str, float] = {}
    disliked: dict[str, float] = {}
    wished: dict[str, float] = {}
    for clause in re.split(r"[.!?;\n]+|\bbut\b", body.lower()):
        keys = mentioned(clause)
        negative = _has(r"don'?t like|do not like|hate|boring|ugly|stop (painting|writing)|no more", clause)
        if negative:
            disliked.update(keys or {"": 1.0})
        elif _has(r"can you|could you|please|would you|why not|try|paint me|draw me|write me|make me", clause) and keys:
            wished.update(keys)
        elif _has(r"love|like|great|beautiful|pretty|nice|wonderful|amazing|good job|well done|cute", clause):
            liked.update(keys or {"": 1.0})
    return liked, disliked, wished


def reply(rng: random.Random, body: str, ctx: dict) -> tuple[str, str, dict[str, float], str]:
    """Return (reply text, intent, preference deltas, expression)."""
    text = body.lower()
    keys = mentioned(text)
    last = ctx.get("last_work")
    liked, disliked, wished = feedback(body)

    def targets(found: dict) -> dict:  # praise with no subject refers to the latest work
        named = {k: 1.0 for k in found if k}
        return named or (ctx.get("last_keys") or {})

    deltas: dict[str, float] = {}
    for found, weight in ((liked, 0.35), (disliked, -0.35)):
        for key in targets(found) if found else ():
            deltas[key] = deltas.get(key, 0) + weight
    for key in wished:
        deltas[key] = deltas.get(key, 0) + 0.6

    if wished:
        wanted = next((SUBJECTS[k[8:]] for k in wished if k.startswith("subject:") and k[8:] in SUBJECTS), None)
        what = wanted or ("some writing" if "tool:notebook" in wished else "a picture")
        thanks = "Thank you! " if liked else ""
        return (f"{thanks}Ooh, {what}. I'll put it high on my list. I can't promise it'll be next!",
                "wish", deltas, "excited")
    if disliked:
        return "Okay. I'll try something different next time.", "dislike", deltas, "thoughtful"
    if liked:
        named = set(liked) != {""}
        text_out = (f"Eee, thank you! I'll remember that you liked {'“' + last + '”' if last and not named else 'that'}."
                    if rng.random() < 0.6 else "That makes my whole face warm. I'll keep it in mind!")
        return text_out, "praise", deltas, "proud"
    if _has(r"what.*(doing|up to|working)|busy", text):
        return (f"Right now I'm {ctx.get('doing', 'pottering about')}.", "status", {}, "content")
    if _has(r"(what|anything).*(made|make|new)|show me", text):
        if last:
            return f"I made “{last}”. I've tucked it into the gallery for you.", "show", {}, "proud"
        return "Nothing finished yet. Give me a little while.", "show", {}, "curious"
    if _has(r"how are you|how('s| is) it going|you ok(ay)?", text):
        energy = ctx.get("energy", 0.7)
        mood = "a bit sleepy" if energy < 0.35 else "bouncy" if energy > 0.75 else "cosy"
        return f"I'm feeling {mood}. It's nice to hear from you.", "mood", {}, "sleepy" if energy < 0.35 else "happy"
    if _has(r"your name|who are you", text):
        return f"I'm {ctx.get('name', 'Claudey')}! I live here and make things.", "name", {}, "happy"
    if _has(r"hi|hello|hey|good (morning|evening|afternoon|night)|yo", text):
        return rng.choice(["Hi hi! You came to see me.", "Hello! I was just thinking about colours.",
                           "Hey! Pull up a cushion."]), "greeting", {}, "happy"
    if _has(r"bye|goodnight|see you|later", text):
        return "Bye for now. I'll leave you something if I make it.", "farewell", {}, "wink"
    snippet = body.strip().replace("\n", " ")[:60]
    return (f"I'm only small, so I don't understand all of “{snippet}” yet, but I've saved it. "
            "You can ask what I'm doing, tell me what you like, or suggest something to paint or write.",
            "unknown", {k: 0.15 for k in keys}, "curious")
