"""Claudey's expressions as vector primitives in a unit square (origin top-left).

Both the Blender preview renders and the browser draw these, so there is one source for the face.
Run: python assets/character/make_faces.py
"""
import json
import math
from pathlib import Path

INK = "#4A2418"
MOUTH = "#8E3328"
TONGUE = "#F58A7A"
BLUSH = "#F79C8B"
WHITE = "#FFFFFF"
TEAR = "#8FD3F4"


def bezier(p0, p1, p2, n=20):
    return [[round((1 - t) ** 2 * p0[0] + 2 * (1 - t) * t * p1[0] + t * t * p2[0], 4),
             round((1 - t) ** 2 * p0[1] + 2 * (1 - t) * t * p1[1] + t * t * p2[1], 4)]
            for t in (i / n for i in range(n + 1))]


def line(points, width=0.032, color=INK):
    return {"t": "line", "pts": points, "w": width, "c": color}


def fill(points, color):
    return {"t": "fill", "pts": points, "c": color}


def oval(cx, cy, rx, ry, color, alpha=1.0):
    return {"t": "oval", "cx": round(cx, 4), "cy": round(cy, 4), "rx": rx, "ry": ry, "c": color, "a": alpha}


EYES_X = (0.315, 0.685)
EY = 0.45


def smile_eye(x, y=EY):  # ^ shaped, closed and delighted
    return [line(bezier((x - 0.075, y + 0.02), (x, y - 0.095), (x + 0.075, y + 0.02)), 0.038)]


def calm_eye(x, y=EY):  # u shaped, closed and peaceful
    return [line(bezier((x - 0.065, y - 0.01), (x, y + 0.06), (x + 0.065, y - 0.01)), 0.032)]


def open_eye(x, y=EY, rx=0.062, ry=0.082, look=(0.0, 0.0)):
    px, py = x + look[0], y + look[1]
    return [oval(px, py, rx, ry, INK), oval(px - rx * 0.32, py - ry * 0.38, rx * 0.36, ry * 0.3, WHITE),
            oval(px + rx * 0.34, py + ry * 0.36, rx * 0.17, ry * 0.14, WHITE, 0.85)]


def chevron(x, direction, y=EY):  # > <
    return [line([[x - 0.055 * direction, y - 0.06], [x + 0.05 * direction, y], [x - 0.055 * direction, y + 0.06]], 0.036)]


def brow(x, y, tilt=0.0, curve=0.025):
    return [line(bezier((x - 0.055, y + tilt), (x, y - curve), (x + 0.055, y - tilt)), 0.022)]


def open_mouth(cx=0.5, cy=0.605, w=0.105, h=0.145):
    top = bezier((cx - w, cy), (cx, cy + 0.025), (cx + w, cy))
    bottom = bezier((cx + w, cy), (cx + w * 0.62, cy + h), (cx, cy + h)) + bezier((cx, cy + h), (cx - w * 0.62, cy + h), (cx - w, cy))
    shape = top + bottom
    return [fill(shape, MOUTH), oval(cx, cy + h * 0.74, w * 0.55, h * 0.24, TONGUE), line(shape + [shape[0]], 0.016)]


def smile(cx=0.5, cy=0.62, w=0.07, depth=0.07):
    return [line(bezier((cx - w, cy), (cx, cy + depth), (cx + w, cy)), 0.028)]


def cat_mouth(cx=0.5, cy=0.625):
    return [line(bezier((cx - 0.085, cy), (cx - 0.045, cy + 0.058), (cx, cy + 0.005)), 0.026),
            line(bezier((cx, cy + 0.005), (cx + 0.045, cy + 0.058), (cx + 0.085, cy)), 0.026)]


def o_mouth(rx=0.04, ry=0.055, cy=0.65):
    return [oval(0.5, cy, rx, ry, MOUTH), oval(0.5, cy + ry * 0.4, rx * 0.6, ry * 0.35, TONGUE)]


def blush(alpha=0.75):
    out = []
    for x in (0.17, 0.83):
        out.append(oval(x, 0.60, 0.085, 0.048, BLUSH, alpha * 0.55))
        out += [line([[x - 0.034 + i * 0.03, 0.622], [x - 0.016 + i * 0.03, 0.582]], 0.011, "#EE7B6B") for i in range(3)]
    return out


def both(fn, *args, **kwargs):
    return fn(EYES_X[0], *args, **kwargs) + fn(EYES_X[1], *args, **kwargs)


FACES = {
    "happy": both(smile_eye) + open_mouth() + blush(),
    "surprised": both(open_eye, rx=0.052, ry=0.07) + brow(EYES_X[0], 0.31) + brow(EYES_X[1], 0.31) + o_mouth() + blush(0.5),
    "excited": chevron(EYES_X[0], 1) + chevron(EYES_X[1], -1) + open_mouth(w=0.12, h=0.16) + blush(0.95),
    "thoughtful": both(open_eye, look=(0.02, -0.03)) + brow(EYES_X[0], 0.31, 0.012) + brow(EYES_X[1], 0.285, -0.012)
                  + [line(bezier((0.45, 0.65), (0.5, 0.63), (0.55, 0.655)), 0.026)] + blush(0.45),
    "curious": open_eye(EYES_X[0]) + open_eye(EYES_X[1], rx=0.07, ry=0.092) + brow(EYES_X[1], 0.295, -0.015)
               + o_mouth(0.028, 0.034, 0.645) + blush(0.55),
    "proud": both(calm_eye) + cat_mouth() + blush(),
    "sleepy": both(calm_eye, y=0.48) + cat_mouth(cy=0.64) + blush(0.4),
    "content": both(open_eye) + smile() + blush(0.65),
    "wink": open_eye(EYES_X[0]) + chevron(EYES_X[1], -1) + cat_mouth() + blush(),
}
FACES["sad"] = (both(open_eye, y=0.48, rx=0.056, ry=0.07, look=(0.0, 0.012)) + brow(EYES_X[0], 0.34, 0.026, 0.0)
                + brow(EYES_X[1], 0.34, -0.026, 0.0) + smile(cy=0.665, w=0.065, depth=-0.06)
                + blush(0.35) + [oval(0.285, 0.59, 0.022, 0.034, TEAR)])
FACES["angry"] = (both(open_eye, y=0.47, rx=0.054, ry=0.062) + brow(EYES_X[0], 0.35, -0.036, 0.0)
                  + brow(EYES_X[1], 0.35, 0.036, 0.0) + smile(cy=0.668, w=0.085, depth=-0.045) + blush(0.9))
FACES["blink"] = both(calm_eye) + smile() + blush(0.65)

if __name__ == "__main__":
    out = Path(__file__).with_name("faces.json")
    out.write_text(json.dumps({"version": 1, "faces": FACES}, separators=(",", ":")))
    from PIL import Image, ImageColor, ImageDraw
    size = 512
    sheet = Image.new("RGB", (size * 5, size * 3), "#FFF1E0")
    previews = Path(__file__).with_name("previews")
    previews.mkdir(exist_ok=True)
    for index, (name, ops) in enumerate(FACES.items()):
        image = Image.new("RGBA", (size * 2, size * 2), "#FFF1E0")
        for op in ops:
            layer = Image.new("RGBA", image.size, (0, 0, 0, 0))
            draw = ImageDraw.Draw(layer)
            color = ImageColor.getrgb(op["c"])
            k = size * 2
            if op["t"] == "oval":
                draw.ellipse([(op["cx"] - op["rx"]) * k, (op["cy"] - op["ry"]) * k,
                              (op["cx"] + op["rx"]) * k, (op["cy"] + op["ry"]) * k], fill=color + (int(op["a"] * 255),))
            else:
                points = [(x * k, y * k) for x, y in op["pts"]]
                if op["t"] == "fill":
                    draw.polygon(points, fill=color + (255,))
                else:
                    width = int(op["w"] * k)
                    draw.line(points, fill=color + (255,), width=width, joint="curve")
                    for x, y in (points[0], points[-1]):
                        draw.ellipse([x - width / 2, y - width / 2, x + width / 2, y + width / 2], fill=color + (255,))
            image.alpha_composite(layer)
        face = image.resize((size, size), Image.LANCZOS).convert("RGB")
        face.save(previews / f"face_{name}.png")
        sheet.paste(face, ((index % 5) * size, (index // 5) * size))
    sheet.resize((1600, 960)).save(previews / "faces.png")
