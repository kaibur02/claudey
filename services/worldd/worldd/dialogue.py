"""Local-rules conversation: recognise a few intents, learn from feedback, answer honestly."""
from __future__ import annotations

import random
import re

from .art import SUBJECTS

SUBJECT_WORDS = {
    "meadow": r"meadows?|hills?|fields?", "night": r"night|stars?|moon|space", "flowers": r"flowers?|bouquet|jar",
    "swirl": r"swirls?|pinwheel|spiral|yourself|self.portrait", "sea": r"sea|ocean|sunset|boats?|beach",
    "rain": r"rain(y)?|window|city|town",
}
WRITE_WORDS = {"poem": r"poems?|poetry", "story": r"story|stories|tale", "ideas": r"ideas?", "diary": r"diary|journal"}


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


def reply(rng: random.Random, body: str, ctx: dict) -> tuple[str, str, dict[str, float], str]:
    """Return (reply text, intent, preference deltas, expression)."""
    text = body.lower()
    keys = mentioned(text)
    last = ctx.get("last_work")
    negative = _has(r"don'?t like|hate|boring|ugly|stop (painting|writing)|no more", text)
    positive = not negative and _has(r"love|like|great|beautiful|pretty|nice|wonderful|amazing|good job|well done|cute", text)
    wish = not negative and _has(r"can you|could you|please|would you|why not|try|paint me|draw me|write me|make me", text)

    if positive or negative:
        sign = 1.0 if positive else -1.0
        target = keys or (ctx.get("last_keys") or {})
        deltas = {k: sign * 0.35 for k in target}
        if positive:
            text_out = (f"Eee, thank you! I'll remember that you liked {'“' + last + '”' if last and not keys else 'that'}."
                        if rng.random() < 0.6 else "That makes my whole face warm. I'll keep it in mind!")
            return text_out, "praise", deltas, "proud"
        return "Okay. I'll try something different next time.", "dislike", deltas, "thoughtful"
    if wish and keys:
        wanted = next((SUBJECTS[k[8:]] for k in keys if k.startswith("subject:") and k[8:] in SUBJECTS), None)
        what = wanted or ("some writing" if "tool:notebook" in keys else "a picture")
        return (f"Ooh, {what}. I'll put it high on my list. I can't promise it'll be next!",
                "wish", {k: 0.6 for k in keys}, "excited")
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
