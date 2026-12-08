"""His temperament and how he feels right now, turned into words for the AI and small habits for the room.
Every phrase lives here: edit freely. See docs/personality.md.

Two modes. Normally he stays gentle and balanced. With "intense" ticked, the strong feelings below take over,
loudly but still as a cartoon robot pet.
"""
from __future__ import annotations

HALF_LIFE_MS = 30 * 60_000  # a lift or a knock is half gone after this long
NUDGES = {"praised": 0.5, "finished": 0.35, "disliked": -0.4, "gave_up": -0.35}

# Five phrases each, from the slider's left end to its right.
TRAITS = {
    "curiosity": ("happy with familiar things", "mildly curious", "curious", "very curious, with the odd question",
                  "full of wonder and questions"),
    "playfulness": ("earnest", "a little reserved", "lightly playful", "playful", "very playful, fond of small games with words"),
    "calm": ("lively and quick", "fairly lively", "even-tempered", "calm", "very calm and unhurried"),
    "sociability": ("a private sort", "a little shy about your work", "happy to mention what you make",
                    "keen to share what you make", "always eager to show what you make"),
    "cheekiness": ("completely sweet, never teasing", "sweet", "now and then a little cheeky",
                   "cheeky, with gentle teasing", "a sassy little thing who teases fondly"),
}
LENGTH = ("a few words", "one short sentence", "one to three short sentences", "two to four sentences",
          "three or four chatty sentences, never more than 450 characters")

# Gentle mode: the mood he is in, from low to high, and his energy.
SPIRITS = ((-0.4, "a little wistful"), (-0.12, "a bit subdued"), (0.12, "content"), (0.4, "cheerful"), (9.0, "sunny"))
ENERGY = ((0.3, "sleepy and slow"), (0.5, "a bit tired"), (0.8, ""), (9.0, "full of energy"))
SHOWING = ("Keep your mood to yourself unless asked.", "Let your mood show only faintly.", "Let your mood show a little.",
           "Let your mood colour how you talk.", "Let your mood clearly colour how you talk, while staying gentle.")

# Intense mode: strength words for the four stops above zero, then each feeling.
STRENGTH = ("a bit", "very", "wildly", "completely, overwhelmingly")
FEELINGS = {
    "joy": {"word": "joyful", "how": "gush, celebrate and find everything marvellous", "face": "happy", "pace": 1.15,
            "likes": ("balloons", "blossom", "flowers"),
            "habits": [("bursting with joy", "excited", "cheer"), ("beaming at everything in sight", "happy", "cheer"),
                       ("singing at the top of his little voice", "happy", None)]},
    "sadness": {"word": "sad", "how": "droop, sigh, sniffle and see the rainy side of things", "face": "sad", "pace": 0.6,
                "likes": ("rain", "night"),
                "habits": [("sighing a very long sigh", "sad", "think"), ("drooping quietly", "sad", None),
                           ("sniffling over a crumb he lost", "sad", "think")]},
    "anger": {"word": "angry", "how": "huff, grumble, mutter and make a great fuss about small annoyances", "face": "angry",
              "pace": 1.35, "likes": ("swirl", "sea"),
              "habits": [("stomping in a small circle", "angry", None), ("grumbling about the floorboards", "angry", "think"),
                         ("glaring at a cushion that knows what it did", "angry", None)]},
    "excitement": {"word": "excited", "how": "talk fast, use exclamations and barely sit still", "face": "excited",
                   "pace": 1.5, "likes": ("planet", "balloons"),
                   "habits": [("bouncing on the spot", "excited", "cheer"), ("unable to keep still", "excited", "cheer"),
                              ("planning forty things at once", "surprised", "think")]},
    "silliness": {"word": "silly", "how": "talk nonsense, make up words and puns, and wander off the point", "face": "wink",
                  "pace": 1.1, "likes": ("fish", "mushrooms", "swirl"),
                  "habits": [("wearing an imaginary hat", "wink", "think"), ("trying to walk like a teapot", "happy", "cheer"),
                             ("telling the plant a joke", "wink", None)]},
}
# Said in every intense prompt. The act has limits.
LIMITS = ("It is theatre from a cartoon robot pet: never cruel, no insults, threats, swearing or talk of harm or "
          "hopelessness, and never make your owner feel guilty for being away or busy. If your owner seems truly "
          "upset or needs real help, drop the act and be kind and plain.")


def band(value: float) -> int:
    """Which of the five stops a slider is nearest."""
    return min(4, max(0, int(value * 4 + 0.5)))


def offset(state: dict, now_ms: float) -> float:
    """What is left of recent lifts and knocks, -1 to 1."""
    mood = state.get("mood")
    return mood["offset"] * 0.5 ** (max(0, now_ms - mood["at"]) / HALF_LIFE_MS) if mood else 0.0


def nudge(state: dict, now_ms: float, event: str) -> None:
    state["mood"] = {"offset": max(-1.0, min(1.0, offset(state, now_ms) + NUDGES[event])), "at": now_ms}


def spirits(personality, lift: float) -> float:
    """Cheerfulness sets where he rests; moodiness how far events move him from it."""
    return max(-1.0, min(1.0, (personality.cheerfulness - 0.5) + lift * personality.moodiness))


def feelings(personality) -> list[tuple[str, int]]:
    """Strong feelings in play, strongest first, as (name, stop 1 to 4). Empty unless intense is ticked."""
    if not personality.intense:
        return []
    found = [(name, band(getattr(personality.feelings, name))) for name in FEELINGS]
    return sorted([f for f in found if f[1]], key=lambda f: -f[1])


def _now(personality, lift: float, energy: float) -> str:
    felt = feelings(personality)
    if felt:
        return " and ".join(f"{STRENGTH[stop - 1]} {FEELINGS[name]['word']}" for name, stop in felt[:3])
    mood = next(word for limit, word in SPIRITS if spirits(personality, lift) < limit)
    tired = next(word for limit, word in ENERGY if energy < limit)
    return f"{mood}, and {tired}" if tired else mood


def for_chat(personality, lift: float, energy: float) -> str:
    """How he should sound in a reply."""
    nature = "; ".join(words[band(getattr(personality, trait))] for trait, words in TRAITS.items())
    lines = [f"Your nature: warm; {nature}.",
             f"What you say is plain text, {LENGTH[band(personality.chattiness)]}."]
    felt = feelings(personality)
    if felt:
        hows = "; ".join(FEELINGS[name]["how"] for name, _ in felt[:3])
        lines.append(f"Your owner has switched on intense feelings for fun and wants to see them. Right now you are "
                     f"{_now(personality, lift, energy)}. Act it out unmistakably in every reply: {hows}. Do this even "
                     f"if your earlier replies sounded different. {LIMITS}")
    else:
        lines.append(f"Right now you feel {_now(personality, lift, energy)}. {SHOWING[band(personality.moodiness)]} "
                     "Never anything extreme, and never make your owner feel guilty.")
    lines.append("Feelings change only how you sound, never what you do: still include the command for anything "
                 "you agree to, even if you grumble about it.")
    return "\n".join(lines)


def for_making(personality, lift: float, energy: float) -> str:
    """A short note for the helper that paints or writes. Fixed when the piece is started."""
    now = _now(personality, lift, energy)
    return f"{now}. Show it strongly. {LIMITS}" if feelings(personality) else f"{now}. Let it show gently."


def face(personality, lift: float, usual: str) -> str:
    """The face he wears, given the one the moment calls for."""
    felt = feelings(personality)
    if felt and usual != "sleepy" and (felt[0][1] >= 2 or usual == "content"):
        return FEELINGS[felt[0][0]]["face"]
    if not felt and usual in ("sad", "angry"):  # left over from an antic before the box was unticked
        usual = "content"
    if usual == "content" and spirits(personality, lift) >= 0.6:
        return "happy"
    return usual
