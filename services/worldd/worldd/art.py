"""Local-rules compositions. Each is a sequence of ordinary paint actions, varied by seed and learned taste."""
from __future__ import annotations

import math
import random

PALETTES = {
    "warm": {"sky": "#FFE3C2", "ground": "#E8935F", "accent": "#D9644A", "light": "#FFD27D", "deep": "#6B3B33", "leaf": "#B98A52"},
    "cool": {"sky": "#D8E6F5", "ground": "#7FA7A0", "accent": "#6C7FC4", "light": "#F4F1D0", "deep": "#2F3A5C", "leaf": "#5E9484"},
    "dusk": {"sky": "#CBB7DD", "ground": "#8D6A9F", "accent": "#EF8E7D", "light": "#FFE1A8", "deep": "#3C2E52", "leaf": "#6F6A8E"},
}
SUBJECTS = {
    "meadow": "a meadow", "night": "a night sky", "flowers": "flowers in a jar",
    "swirl": "a pinwheel swirl", "sea": "the sea at sunset", "rain": "a rainy window",
}
ADJECTIVES = ["Quiet", "Little", "Sleepy", "Bright", "Wandering", "Soft", "Hopeful", "Curly"]
NOUNS = {
    "meadow": ["Meadow", "Hills", "Afternoon"], "night": ["Stars", "Night", "Moon"],
    "flowers": ["Jar", "Bouquet", "Petals"], "swirl": ["Swirl", "Pinwheel", "Spin"],
    "sea": ["Tide", "Harbour", "Sunset"], "rain": ["Rain", "Window", "Drizzle"],
}


def _c(value: float) -> float:
    return round(min(1.0, max(0.0, value)), 4)


def _p(x: float, y: float) -> list[float]:
    return [_c(x), _c(y)]


def _stroke(points, color, width=0.01, opacity=1.0) -> dict:
    return {"points": points, "color": color, "width": round(width, 4), "opacity": round(opacity, 3)}


def _shape(kind, points, color, opacity=1.0) -> dict:
    return {"kind": kind, "points": points, "color": color, "opacity": round(opacity, 3)}


def _blob(cx, cy, rx, ry, color, opacity=1.0) -> dict:
    return _shape("ellipse", [_p(cx - rx, cy - ry), _p(cx + rx, cy + ry)], color, opacity)


def _hill(rng, base, amp, color, opacity=1.0) -> dict:
    phase = rng.uniform(0, 6.28)
    top = [_p(i / 20, base + math.sin(i / 20 * rng.uniform(4, 6) + phase) * amp) for i in range(21)]
    return _shape("polygon", top + [_p(1, 1), _p(0, 1)], color, opacity)


def _dots(rng, n, box, color, size, opacity=1.0) -> list[dict]:
    x0, y0, x1, y1 = box
    return [_stroke([_p(rng.uniform(x0, x1), rng.uniform(y0, y1))], color, size * rng.uniform(0.6, 1.4), opacity)
            for _ in range(n)]


def _flower(rng, cx, cy, r, petal, centre) -> list[dict]:
    spin = rng.uniform(0, 1.2)
    out = [_blob(cx + math.cos(spin + k * 1.2566) * r, cy + math.sin(spin + k * 1.2566) * r * 1.33,
                 r * 0.75, r, petal, 0.95) for k in range(5)]
    return out + [_blob(cx, cy, r * 0.55, r * 0.72, centre)]


def _scene(rng: random.Random, subject: str, c: dict, dotted: bool) -> list[tuple[str, str, dict]]:
    """Return (stage label, action verb, args) triples."""
    steps: list[tuple[str, str, dict]] = []

    def shapes(label, items):
        steps.append((label, "paint.add_shapes", {"shapes": items[:64]}))

    def strokes(label, items):
        steps.append((label, "paint.add_strokes", {"strokes": items[:64]}))

    def layer(name):
        steps.append((f"a new layer for the {name}", "paint.add_layer", {"name": name}))

    def wash(label, color, y0, y1, n=14):
        if dotted:
            strokes(label, _dots(rng, 60, (0, y0, 1, y1), color, 0.05, 0.55))
        else:
            strokes(label, [_stroke([_p(-0.0, y0 + (y1 - y0) * i / n + rng.uniform(-0.02, 0.02)),
                                     _p(1.0, y0 + (y1 - y0) * i / n + rng.uniform(-0.02, 0.02))],
                                    color, rng.uniform(0.04, 0.07), 0.35) for i in range(n)])

    if subject == "meadow":
        wash("washing in the sky", c["accent"], 0.0, 0.3)
        shapes("hanging a sun", [_blob(rng.uniform(0.15, 0.85), rng.uniform(0.15, 0.28), 0.08, 0.107, c["light"])])
        layer("hills")
        shapes("rolling the far hills", [_hill(rng, 0.55, 0.06, c["leaf"], 0.9)])
        shapes("laying the near hill", [_hill(rng, 0.72, 0.05, c["ground"])])
        layer("flowers")
        for _ in range(2):
            items = []
            for _ in range(4):
                x, y = rng.uniform(0.05, 0.95), rng.uniform(0.76, 0.94)
                items += _flower(rng, x, y, rng.uniform(0.012, 0.022), c["light"], c["accent"])
            shapes("planting flowers", items)
        strokes("brushing grass", [_stroke([_p(x, 0.99), _p(x + rng.uniform(-0.02, 0.02), rng.uniform(0.86, 0.93))],
                                           c["deep"], 0.004, 0.6) for x in [rng.random() for _ in range(40)]])
    elif subject == "night":
        shapes("filling the night", [_shape("rect", [_p(0, 0), _p(1, 1)], c["deep"])])
        wash("sweeping clouds of colour", c["accent"], 0.1, 0.6, 8)
        layer("stars")
        strokes("dotting small stars", _dots(rng, 64, (0.02, 0.02, 0.98, 0.7), c["light"], 0.006))
        mx, my = rng.uniform(0.2, 0.8), rng.uniform(0.18, 0.32)
        shapes("rounding the moon", [_blob(mx, my, 0.09, 0.12, c["light"]), _blob(mx + 0.045, my - 0.025, 0.075, 0.1, c["deep"])])
        strokes("adding a few big twinkles", [s for x, y in [(rng.random(), rng.uniform(0.05, 0.55)) for _ in range(6)]
                                              for s in (_stroke([_p(x - 0.018, y), _p(x + 0.018, y)], c["sky"], 0.004),
                                                        _stroke([_p(x, y - 0.025), _p(x, y + 0.025)], c["sky"], 0.004))])
        layer("land")
        shapes("settling the dark hills", [_hill(rng, 0.8, 0.07, "#1E1B2E")])
        strokes("lighting windows", _dots(rng, 5, (0.15, 0.88, 0.85, 0.95), "#FFD27D", 0.014))
    elif subject == "flowers":
        wash("tinting the wall", c["sky"], 0.0, 0.7)
        shapes("setting the table", [_shape("rect", [_p(0, 0.74), _p(1, 1)], c["ground"])])
        layer("stems")
        heads = [(rng.uniform(0.28, 0.72), rng.uniform(0.18, 0.46)) for _ in range(rng.randint(5, 8))]
        strokes("drawing stems", [_stroke([_p(0.5 + (x - 0.5) * 0.15, 0.72), _p((x + 0.5) / 2, (y + 0.7) / 2), _p(x, y)],
                                          c["leaf"], 0.009) for x, y in heads])
        shapes("adding leaves", [_blob((x + 0.5) / 2 + rng.choice((-0.03, 0.03)), (y + 0.7) / 2, 0.035, 0.022, c["leaf"], 0.9)
                                 for x, y in heads])
        layer("jar")
        shapes("shaping the jar", [_shape("polygon", [_p(0.41, 0.6), _p(0.59, 0.6), _p(0.63, 0.7), _p(0.6, 0.86),
                                                      _p(0.4, 0.86), _p(0.37, 0.7)], c["accent"], 0.75)])
        strokes("catching the glint", [_stroke([_p(0.415, 0.67), _p(0.43, 0.82)], "#FFFFFF", 0.012, 0.7)])
        layer("blooms")
        for i in range(0, len(heads), 2):
            items = []
            for x, y in heads[i:i + 2]:
                items += _flower(rng, x, y, rng.uniform(0.03, 0.045), rng.choice([c["accent"], c["light"], c["ground"]]), c["deep"])
            shapes("opening blooms", items)
    elif subject == "swirl":
        wash("warming the paper", c["sky"], 0.0, 1.0)
        arms = rng.choice([3, 5, 6])
        colours = [c["accent"], c["ground"], c["light"], c["leaf"]]
        rng.shuffle(colours)
        turn = rng.uniform(1.6, 2.6) * rng.choice((-1, 1))
        for arm in range(arms):
            base = arm * 6.283 / arms
            items = []
            for i in range(18):
                points = []
                for t in (i / 18, (i + 1) / 18):
                    angle, radius = base + turn * t, 0.04 + 0.27 * t
                    points.append(_p(0.5 + math.cos(angle) * radius * 0.75, 0.5 + math.sin(angle) * radius))
                items.append(_stroke(points, colours[arm % 4], 0.02 + 0.07 * math.sin(math.pi * (i + 1) / 19), 0.92))
            strokes(f"curling arm {arm + 1}", items)
        shapes("giving it a face", [_blob(0.5, 0.5, 0.09, 0.115, "#FFF3E0")])
        strokes("drawing a happy face", [
            _stroke([_p(0.465, 0.49), _p(0.478, 0.475), _p(0.49, 0.49)], c["deep"], 0.007),
            _stroke([_p(0.51, 0.49), _p(0.522, 0.475), _p(0.535, 0.49)], c["deep"], 0.007),
            _stroke([_p(0.482, 0.53), _p(0.5, 0.552), _p(0.518, 0.53)], c["deep"], 0.007)])
    elif subject == "sea":
        wash("glowing the sky", c["accent"], 0.0, 0.5)
        sx = rng.uniform(0.25, 0.75)
        shapes("lowering the sun", [_blob(sx, 0.52, 0.12, 0.16, c["light"])])
        layer("water")
        shapes("pouring the sea", [_shape("rect", [_p(0, 0.55), _p(1, 1)], c["deep"])])
        for band in range(3):
            y0 = 0.58 + band * 0.13
            strokes("rippling the water", [_stroke([_p(x, y), _p(x + rng.uniform(0.03, 0.12), y)],
                                                   rng.choice([c["ground"], c["leaf"], c["sky"]]), 0.006, 0.8)
                                           for x, y in [(rng.random(), rng.uniform(y0, y0 + 0.12)) for _ in range(22)]])
        strokes("reflecting the sun", [_stroke([_p(sx - w, y), _p(sx + w, y)], c["light"], 0.009, 0.85)
                                       for i in range(9) for y, w in [(0.57 + i * 0.045, 0.11 - i * 0.01)]])
        bx = rng.uniform(0.12, 0.8)
        shapes("floating a boat", [_shape("polygon", [_p(bx, 0.66), _p(bx + 0.12, 0.66), _p(bx + 0.095, 0.7), _p(bx + 0.025, 0.7)], "#2A1F2D"),
                                   _shape("polygon", [_p(bx + 0.06, 0.52), _p(bx + 0.06, 0.65), _p(bx + 0.11, 0.65)], "#FFF6EA")])
    else:  # rain
        shapes("greying the sky", [_shape("rect", [_p(0, 0), _p(1, 1)], c["leaf"], 0.55)])
        wash("blurring the weather", c["sky"], 0.0, 0.8, 10)
        layer("town")
        items, x = [], 0.0
        while x < 1:
            w, h = rng.uniform(0.09, 0.18), rng.uniform(0.2, 0.45)
            items.append(_shape("rect", [_p(x, 0.9 - h), _p(x + w, 0.9)], c["deep"], 0.65))
            x += w + 0.01
        shapes("stacking a little town", items)
        strokes("leaving lights on", _dots(rng, 26, (0.03, 0.62, 0.97, 0.86), c["light"], 0.015, 0.95))
        layer("rain")
        for _ in range(2):
            strokes("letting it rain", [_stroke([_p(x, y), _p(x - 0.012, y + 0.055)], "#FFFFFF", 0.003, 0.55)
                                        for x, y in [(rng.random(), rng.random() * 0.9) for _ in range(40)]])
        layer("frame")
        strokes("framing the window", [_stroke([_p(0, 0.02), _p(1, 0.02)], c["accent"], 0.05),
                                       _stroke([_p(0, 0.95), _p(1, 0.95)], c["accent"], 0.09),
                                       _stroke([_p(0.02, 0), _p(0.02, 1)], c["accent"], 0.04),
                                       _stroke([_p(0.98, 0), _p(0.98, 1)], c["accent"], 0.04),
                                       _stroke([_p(0.5, 0), _p(0.5, 1)], c["accent"], 0.018)])
    return steps


def plan(rng: random.Random, subject: str, preferences: dict[str, float]) -> tuple[str, list[dict], dict]:
    """Return (title, steps, choices). Learned taste shifts palette and technique."""
    weights = [max(0.05, 1.0 + 3.0 * preferences.get(f"palette:{name}", 0.0)) for name in PALETTES]
    palette = rng.choices(list(PALETTES), weights)[0]
    dotted = rng.random() < max(0.05, min(0.95, 0.2 + 0.7 * preferences.get("technique:dots", 0.0)))
    title = f"{rng.choice(ADJECTIVES)} {rng.choice(NOUNS[subject])}"
    colours = PALETTES[palette]
    background = colours["sky"] if subject not in ("flowers", "swirl") else "#FFF6EA"
    steps = [{"label": "setting out a fresh canvas", "type": "paint.new_canvas",
              "args": {"title": title, "background": background}}]
    steps += [{"label": label, "type": kind, "args": args} for label, kind, args in _scene(rng, subject, colours, dotted)]
    return title, steps, {"palette": palette, "technique": "dots" if dotted else "washes"}
