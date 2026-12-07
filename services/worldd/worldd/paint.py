"""The paint app: an editable layered drawing document and its PNG rendering."""
from __future__ import annotations

import io

from PIL import Image, ImageColor, ImageDraw

WIDTH, HEIGHT, SCALE = 800, 600, 2
MAX_LAYERS = 8
MAX_OPS = 1500


def new_document(title: str, background: str) -> dict:
    return {"schemaVersion": 1, "title": title, "width": WIDTH, "height": HEIGHT,
            "background": background, "layers": [{"name": "base", "ops": []}]}


def render(doc: dict) -> bytes:
    size = (doc["width"] * SCALE, doc["height"] * SCALE)
    image = Image.new("RGBA", size, ImageColor.getrgb(doc["background"]) + (255,))
    for layer in doc["layers"]:
        for op in layer["ops"]:
            _draw(image, op, size)
    out = io.BytesIO()
    image.convert("RGB").resize((doc["width"], doc["height"]), Image.LANCZOS).save(out, "PNG")
    return out.getvalue()


def _draw(image: Image.Image, op: dict, size: tuple[int, int]) -> None:
    points = [(x * size[0], y * size[1]) for x, y in op["points"]]
    width = max(1, int(op.get("width", 0) * size[0]))
    pad = width + 2
    left = max(0, int(min(p[0] for p in points)) - pad)
    top = max(0, int(min(p[1] for p in points)) - pad)
    right = min(size[0], int(max(p[0] for p in points)) + pad)
    bottom = min(size[1], int(max(p[1] for p in points)) + pad)
    if right <= left or bottom <= top:
        return
    # Draw on a tile and composite so opacity blends with what is underneath.
    tile = Image.new("RGBA", (right - left, bottom - top), (0, 0, 0, 0))
    draw = ImageDraw.Draw(tile)
    color = ImageColor.getrgb(op["color"]) + (int(round(op.get("opacity", 1.0) * 255)),)
    local = [(x - left, y - top) for x, y in points]
    if op["type"] == "stroke":
        if len(local) > 1:
            draw.line(local, fill=color, width=width, joint="curve")
        radius = width / 2
        for x, y in (local[0], local[-1]):
            draw.ellipse((x - radius, y - radius, x + radius, y + radius), fill=color)
    elif op["type"] == "polygon":
        draw.polygon(local, fill=color)
    else:
        (x0, y0), (x1, y1) = local[0], local[1]
        box = (min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1))
        (draw.ellipse if op["type"] == "ellipse" else draw.rectangle)(box, fill=color)
    image.alpha_composite(tile, (left, top))
