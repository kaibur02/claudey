"""Local-rules writing. Text is assembled from what actually happened in the world."""
from __future__ import annotations

import random

KINDS = {"poem": "a small poem", "diary": "a diary page", "ideas": "a list of ideas", "story": "a tiny story",
         "haiku": "a haiku", "letter": "a short letter to your owner", "recipe": "an imaginary recipe",
         "notes": "field notes about the room"}

THINGS = ["the window", "my cushion", "the easel", "the little desk", "the shelf", "a stripe of light", "the rug"]
VERBS = ["waits", "hums", "leans", "glows", "listens", "naps", "drifts"]
WHERE = ["by the wall", "in the corner", "under the evening", "where I left it", "without a sound", "like it knows me"]
IDEAS = ["paint {subject} using only three colours", "write what {thing} would say if it could", "try {subject} again, but with dots",
         "give {thing} a name", "make a picture that is mostly quiet", "write a poem with no rhymes at all",
         "paint what yesterday felt like", "look out of the window until something changes",
         "invent a holiday for {thing}", "draw a map of the room for someone very small", "write a letter from {thing}",
         "find out what colour a nap is", "make a game where nobody can lose", "write a recipe for a good afternoon"]


def _context_line(ctx: dict) -> str:
    if ctx.get("last_work"):
        return f"Earlier I made “{ctx['last_work']}”."
    return "I have not made anything yet, so everything is still possible."


def plan(rng: random.Random, kind: str, ctx: dict) -> tuple[str, list[dict], dict]:
    part = ctx.get("part_of_day", "day")
    subjects = ctx.get("subjects") or ["a meadow"]
    if kind == "poem":
        thing = rng.choice(THINGS)
        title = f"{rng.choice(['Song', 'Verse', 'Lines'])} for {thing}"
        chunks = ["\n".join(f"{t.capitalize()} {rng.choice(VERBS)} {rng.choice(WHERE)}," for t in rng.sample(THINGS, 3)) + "\n",
                  "\n".join(f"and {t} {rng.choice(VERBS)} {rng.choice(WHERE)}," for t in rng.sample(THINGS, 2)) + "\n",
                  f"and I, small and awake this {part},\nkeep {thing} company.\n"]
    elif kind == "diary":
        title = f"Diary, {ctx.get('date', 'today')}"
        mood = "sleepy" if ctx.get("energy", 1) < 0.35 else rng.choice(["curious", "cosy", "bouncy", "thoughtful"])
        chunks = [f"This {part} I feel {mood}.\n", _context_line(ctx) + "\n",
                  # Never quote the owner: forgetting a message must leave no copy of it behind.
                  ("I keep thinking about what you said to me.\n" if ctx.get("heard")
                   else f"The room was quiet. I looked at {rng.choice(THINGS)} for a while.\n"),
                  f"Next I would like to try {rng.choice(subjects)}.\n"]
    elif kind == "ideas":
        title = f"Ideas from this {part}"
        picks = rng.sample(IDEAS, 4)
        chunks = [f"- {p.format(subject=rng.choice(subjects), thing=rng.choice(THINGS))}\n" for p in picks]
    elif kind == "haiku":
        thing = rng.choice(THINGS)
        title = f"Haiku for {thing}"
        chunks = [rng.choice(["Soft light on the floor,", "The long afternoon,", "Nobody speaking,", "A small warm silence,"]) + "\n",
                  f"{thing} {rng.choice(VERBS)} {rng.choice(WHERE)},".capitalize() + "\n",
                  rng.choice(["I do not disturb.", "I stay a while too.", "my antenna tilts.", "that is enough news."]) + "\n"]
    elif kind == "letter":
        title = f"A note for you, {ctx.get('date', 'today')}"
        chunks = ["Hello,\n",
                  rng.choice(["I wanted you to have something with your name on it, even though I left the name off.",
                              "This is not about anything. Those are my favourite letters.",
                              "I have been busy doing very little, and doing it carefully."]) + "\n",
                  _context_line(ctx) + "\n",
                  rng.choice(["I hope you drink some water today.", "Please stretch. I will if you will.",
                              "Come and look out of the window with me later."]) + "\n\nYours, from the rug,\nClaudey\n"]
    elif kind == "recipe":
        dish = rng.choice(["Cloud Toast", "Window Soup", "Moonlight Jam", "Cushion Pudding", "Rainy Day Biscuits"])
        title = f"Recipe: {dish}"
        extras = ["one spoon of quiet", "a pinch of yesterday", "two warm socks (clean)", "the last bit of sunlight",
                  "a hum, finely chopped", "three polite raindrops", "one small yawn"]
        chunks = ["You will need:\n" + "".join(f"- {item}\n" for item in rng.sample(extras, 4)),
                  f"1. Set everything down near {rng.choice(THINGS)}.\n2. Stir until it {rng.choice(VERBS)}.\n",
                  f"3. Leave it {rng.choice(WHERE)} until the {part} is over.\n",
                  rng.choice(["Serves one robot and any visitors.\n", "Best shared. Does not keep.\n"])]
    elif kind == "notes":
        title = f"Field notes, {part}"
        seen = rng.sample(THINGS, 3)
        chunks = [f"Observed {part}. Conditions: calm.\n",
                  *[f"- {thing.capitalize()}: {rng.choice(['has not moved', 'seems pleased', 'is keeping a secret', 'looks warmer than usual', 'did nothing, expertly'])}.\n"
                    for thing in seen],
                  f"Conclusion: {rng.choice(['more watching is needed', 'the room is doing well', 'I may be the only one working'])}.\n"]
    else:
        hero = rng.choice(["a button", "a paper boat", "a very small cloud", "a crumb", "a lost pencil",
                           "a shy teaspoon", "one odd sock", "a sleepy marble"])
        goal = rng.choice(["to see the other side of the room", "to become a color", "to find who was humming", "to be noticed",
                           "to learn what the window knew", "to go on a holiday"])
        title = f"The tale of {hero}"
        chunks = [f"Once there was {hero} who wanted {goal}.\n",
                  f"It asked {rng.choice(THINGS)}, who only {rng.choice(VERBS)} {rng.choice(WHERE)}.\n",
                  f"So it set off on its own, past {rng.choice(THINGS)}, all {part}.\n",
                  rng.choice(["It did not quite get there, and found it did not mind.\n",
                              "When it arrived, someone had saved it a seat.\n",
                              "Halfway there it made a friend, which was better.\n"])]
    steps = [{"label": "opening the notebook", "type": "notebook.new",
              "args": {"title": title[:80], "visibility": "private" if kind == "diary" else "shared"}},
             {"label": "writing the heading", "type": "notebook.write", "args": {"text": f"# {title}\n", "mode": "append"}}]
    steps += [{"label": "writing a few lines", "type": "notebook.write", "args": {"text": chunk, "mode": "append"}}
              for chunk in chunks]
    return title[:80], steps, {"form": kind}
