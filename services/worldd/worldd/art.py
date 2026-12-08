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
    "mountains": "mountains over a still lake", "balloons": "hot air balloons", "mushrooms": "mushrooms after rain",
    "planet": "a ringed planet", "blossom": "a blossom tree", "fish": "fish in a pond",
}
ADJECTIVES = ["Quiet", "Little", "Sleepy", "Bright", "Wandering", "Soft", "Hopeful", "Curly"]
NOUNS = {
    "meadow": ["Meadow", "Hills", "Afternoon"], "night": ["Stars", "Night", "Moon"],
    "flowers": ["Jar", "Bouquet", "Petals"], "swirl": ["Swirl", "Pinwheel", "Spin"],
    "sea": ["Tide", "Harbour", "Sunset"], "rain": ["Rain", "Window", "Drizzle"],
    "mountains": ["Peaks", "Lake", "Summit"], "balloons": ["Balloons", "Drift", "Voyage"],
    "mushrooms": ["Toadstools", "Mushrooms", "Undergrowth"], "planet": ["Planet", "Orbit", "Rings"],
    "blossom": ["Blossom", "Branches", "Petalfall"], "fish": ["Pond", "Fins", "Ripples"],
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
    elif subject == "mountains":
        wash("brushing the high sky", c["accent"], 0.0, 0.3, 8)
        peaks = [(rng.uniform(0.1, 0.3), 0.22), (rng.uniform(0.45, 0.62), 0.14), (rng.uniform(0.75, 0.9), 0.27)]
        shapes("hanging a pale sun", [_blob(rng.uniform(0.3, 0.7), 0.15, 0.06, 0.08, c["light"], 0.9)])
        layer("peaks")
        for x, y in peaks:
            shapes("raising a mountain", [
                _shape("polygon", [_p(x - 0.28, 0.62), _p(x, y), _p(x + 0.28, 0.62)], c["leaf"], 0.95),
                _shape("polygon", [_p(x - 0.075, y + 0.108), _p(x, y), _p(x + 0.075, y + 0.108),
                                   _p(x + 0.03, y + 0.09), _p(x, y + 0.13), _p(x - 0.03, y + 0.09)], "#FFFFFF")])
        layer("lake")
        shapes("filling the lake", [_shape("rect", [_p(0, 0.62), _p(1, 1)], c["ground"])])
        shapes("mirroring the peaks", [_shape("polygon", [_p(x - 0.2, 0.62), _p(x, 1.24 - y - 0.1), _p(x + 0.2, 0.62)], c["deep"], 0.25)
                                       for x, y in peaks])
        strokes("smoothing the water", [_stroke([_p(x, y), _p(x + rng.uniform(0.05, 0.16), y)], c["sky"], 0.005, 0.7)
                                        for x, y in [(rng.random(), rng.uniform(0.65, 0.97)) for _ in range(34)]])
        shapes("standing pine trees", [_shape("polygon", [_p(x - 0.018, 0.63), _p(x, 0.63 - tall), _p(x + 0.018, 0.63)], c["deep"])
                                       for x, tall in [(rng.uniform(0.02, 0.98), rng.uniform(0.06, 0.11)) for _ in range(22)]])
    elif subject == "balloons":
        wash("airing out the sky", c["accent"], 0.0, 0.45, 9)
        shapes("puffing clouds", [_blob(x + dx, y, 0.07, 0.045, "#FFFFFF", 0.8)
                                  for x, y in [(0.18, 0.2), (0.78, 0.46), (0.42, 0.62)] for dx in (-0.05, 0.0, 0.05)])
        layer("hills")
        shapes("rolling the land far below", [_hill(rng, 0.84, 0.04, c["leaf"]), _hill(rng, 0.92, 0.03, c["ground"])])
        layer("balloons")
        for x, y, r in [(0.3, 0.36, 0.13), (0.68, 0.24, 0.1), (0.8, 0.62, 0.06)]:
            x += rng.uniform(-0.04, 0.04)
            colour, stripe = rng.sample([c["accent"], c["light"], c["ground"], c["deep"]], 2)
            shapes("filling a balloon", [_blob(x, y, r, r * 1.3, colour), _blob(x, y, r * 0.45, r * 1.3, stripe),
                                         _shape("rect", [_p(x - r * 0.18, y + r * 1.75), _p(x + r * 0.18, y + r * 2.1)], c["deep"])])
            strokes("tying the ropes", [_stroke([_p(x + side * r * 0.5, y + r * 1.15), _p(x + side * r * 0.16, y + r * 1.76)],
                                                c["deep"], 0.004) for side in (-1, 1)])
    elif subject == "mushrooms":
        wash("dimming the woods", c["deep"], 0.0, 0.5, 8)
        strokes("standing far trunks", [_stroke([_p(x, 0.0), _p(x + rng.uniform(-0.02, 0.02), 0.8)], c["deep"], rng.uniform(0.02, 0.045), 0.4)
                                        for x in [rng.uniform(0.02, 0.98) for _ in range(9)]])
        layer("moss")
        shapes("laying the moss", [_hill(rng, 0.8, 0.03, c["leaf"])])
        layer("mushrooms")
        for x, size in [(0.28, 0.17), (0.63, 0.23), (0.83, 0.1)]:
            x += rng.uniform(-0.03, 0.03)
            top = 0.84 - size * 1.5
            cap = [_p(x + math.cos(math.pi + math.pi * i / 16) * size, top + math.sin(math.pi + math.pi * i / 16) * size) for i in range(17)]
            shapes("growing a mushroom", [_shape("polygon", [_p(x - size * 0.25, top), _p(x + size * 0.25, top),
                                                             _p(x + size * 0.35, 0.86), _p(x - size * 0.35, 0.86)], "#FFF3E0"),
                                          _shape("polygon", cap, c["accent"])])
            strokes("spotting its cap", _dots(rng, 7, (x - size * 0.6, top - size * 0.7, x + size * 0.6, top - size * 0.15),
                                              "#FFF6EA", size * 0.14))
        strokes("leaving raindrops sparkling", _dots(rng, 40, (0.02, 0.1, 0.98, 0.78), c["light"], 0.005, 0.9))
        strokes("tufting the grass", [_stroke([_p(x, 0.97), _p(x + rng.uniform(-0.02, 0.02), rng.uniform(0.85, 0.91))], c["leaf"], 0.005)
                                      for x in [rng.random() for _ in range(40)]])
    elif subject == "planet":
        shapes("darkening space", [_shape("rect", [_p(0, 0), _p(1, 1)], c["deep"])])
        strokes("scattering stars", _dots(rng, 64, (0.01, 0.01, 0.99, 0.99), "#FFF6EA", 0.005))
        layer("planet")
        px, py = rng.uniform(0.42, 0.58), rng.uniform(0.44, 0.54)

        def ring(start, end, rx, ry, color, width):
            points = [_p(px + math.cos(a) * rx, py + math.sin(a) * ry + math.cos(a) * 0.07)
                      for a in (start + (end - start) * i / 30 for i in range(31))]
            return _stroke(points, color, width, 0.95)

        strokes("sweeping the far side of the rings", [ring(math.pi, 2 * math.pi, 0.36, 0.1, c["light"], 0.018),
                                                       ring(math.pi, 2 * math.pi, 0.31, 0.08, c["ground"], 0.012)])
        shapes("rounding the planet", [_blob(px, py, 0.19, 0.253, c["accent"])])
        strokes("banding its weather", [_stroke([_p(px - w, py + dy), _p(px + w, py + dy + 0.012)], c["ground"], 0.018, 0.75)
                                        for dy, w in ((-0.12, 0.12), (-0.02, 0.17), (0.09, 0.14))])
        strokes("closing the rings in front", [ring(0, math.pi, 0.36, 0.1, c["light"], 0.018),
                                               ring(0, math.pi, 0.31, 0.08, c["ground"], 0.012)])
        shapes("adding a small moon", [_blob(0.14, 0.2, 0.05, 0.067, c["sky"]), _blob(0.125, 0.19, 0.012, 0.016, c["leaf"], 0.8)])
    elif subject == "blossom":
        wash("freshening the sky", c["accent"], 0.0, 0.35, 7)
        shapes("laying the grass", [_hill(rng, 0.84, 0.025, c["leaf"])])
        layer("tree")
        shapes("raising the trunk", [_shape("polygon", [_p(0.46, 0.55), _p(0.52, 0.55), _p(0.56, 0.87), _p(0.43, 0.87)], c["deep"])])
        tips = [(rng.uniform(0.22, 0.78), rng.uniform(0.17, 0.46)) for _ in range(7)]
        strokes("reaching out branches", [_stroke([_p(0.49, 0.62), _p((x + 0.49) / 2, (y + 0.52) / 2), _p(x, y)], c["deep"], 0.016)
                                          for x, y in tips])
        layer("blossom")
        for colour in (c["ground"], "#F6C1CC", "#FFF0F3"):
            strokes("dabbing blossom", [dot for x, y in tips
                                        for dot in _dots(rng, 9, (x - 0.09, y - 0.1, x + 0.09, y + 0.08), colour, 0.028, 0.9)])
        strokes("letting petals fall", _dots(rng, 40, (0.1, 0.5, 0.9, 0.97), "#F6C1CC", 0.01))
    elif subject == "fish":
        shapes("filling the pond", [_shape("rect", [_p(0, 0), _p(1, 1)], c["ground"])])
        wash("deepening the water", c["deep"], 0.1, 0.9, 10)
        layer("fish")
        for x, y, size in [(0.3, 0.3, 0.12), (0.68, 0.52, 0.15), (0.35, 0.72, 0.09)]:
            x, y, way = x + rng.uniform(-0.05, 0.05), y + rng.uniform(-0.04, 0.04), rng.choice((-1, 1))
            colour = rng.choice([c["accent"], c["light"], "#F28C38"])
            shapes("sketching a fish", [_blob(x, y, size, size * 0.6, colour),
                                        _shape("polygon", [_p(x - way * size * 0.8, y), _p(x - way * size * 1.6, y - size * 0.65),
                                                           _p(x - way * size * 1.6, y + size * 0.65)], colour),
                                        _blob(x + way * size * 0.55, y - size * 0.12, size * 0.09, size * 0.12, "#1E1B2E")])
        layer("lilies")
        pads = [(0.12, 0.14), (0.85, 0.2), (0.82, 0.86), (0.1, 0.9)]
        shapes("floating lily pads", [_blob(x, y, 0.1, 0.07, c["leaf"]) for x, y in pads])
        shapes("opening a water lily", _flower(rng, 0.85, 0.19, 0.022, "#FFF0F3", c["light"]))
        strokes("trailing bubbles", _dots(rng, 24, (0.1, 0.12, 0.9, 0.85), c["sky"], 0.012, 0.6))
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
