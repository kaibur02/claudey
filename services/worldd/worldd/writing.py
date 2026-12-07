"""Local-rules writing. Text is assembled from what actually happened in the world."""
from __future__ import annotations

import random

KINDS = {"poem": "a small poem", "diary": "a diary page", "ideas": "a list of ideas", "story": "a tiny story"}

THINGS = ["the window", "my cushion", "the easel", "the little desk", "the shelf", "a stripe of light", "the rug"]
VERBS = ["waits", "hums", "leans", "glows", "listens", "naps", "drifts"]
WHERE = ["by the wall", "in the corner", "under the evening", "where I left it", "without a sound", "like it knows me"]
IDEAS = ["paint {subject} using only three colours", "write what {thing} would say if it could", "try {subject} again, but with dots",
         "give {thing} a name", "make a picture that is mostly quiet", "write a poem with no rhymes at all",
         "paint what yesterday felt like", "look out of the window until something changes"]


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
    else:
        hero = rng.choice(["a button", "a paper boat", "a very small cloud", "a crumb", "a lost pencil"])
        goal = rng.choice(["to see the other side of the room", "to become a color", "to find who was humming", "to be noticed"])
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
