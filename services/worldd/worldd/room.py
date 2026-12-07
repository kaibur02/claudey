"""One room: stations with approach points, round obstacles and a tiny visibility-graph path finder.

Metres. x is right, z points toward the viewer. heading 0 faces +z.
"""
from __future__ import annotations

import heapq
import math

ROOM_VERSION = 1
BOUNDS = (-3.7, -2.7, 3.7, 2.7)

STATIONS = {
    "easel": {"label": "easel", "object": (2.55, -1.65), "stand": (1.85, -0.95)},
    "desk": {"label": "desk computer", "object": (-3.35, -0.5), "stand": (-2.55, -0.5)},
    "cushion": {"label": "cushion", "object": (-2.2, 1.5), "stand": (-2.2, 1.5)},
    "window": {"label": "window", "object": (0.0, -3.0), "stand": (0.0, -2.15)},
    "shelf": {"label": "bookshelf", "object": (3.55, 0.7), "stand": (2.75, 0.7)},
    "rug": {"label": "rug", "object": (0.0, 0.6), "stand": (0.0, 0.8)},
}
# (x, z, radius) already inflated by the creature's own radius
OBSTACLES = [(-3.35, -0.5, 0.62), (2.55, -1.65, 0.65), (3.55, 0.7, 0.6), (-3.2, -2.35, 0.6), (2.9, 2.2, 0.55)]
HUBS = [(-1.4, -1.5), (1.0, -1.6), (-1.4, 0.4), (1.5, 0.4), (0.0, 1.8), (2.0, 1.5), (-2.4, -1.7), (3.1, -0.4)]


def facing(station: str) -> float:
    """Heading to hold once at the station."""
    if station in ("rug", "cushion"):
        return 0.35 if station == "cushion" else 0.0
    (ox, oz), (sx, sz) = STATIONS[station]["object"], STATIONS[station]["stand"]
    return math.atan2(ox - sx, oz - sz)


def _clear(a, b) -> bool:
    ax, az = a
    dx, dz = b[0] - ax, b[1] - az
    length2 = dx * dx + dz * dz
    for ox, oz, r in OBSTACLES:
        t = 0.0 if length2 == 0 else max(0.0, min(1.0, ((ox - ax) * dx + (oz - az) * dz) / length2))
        if math.hypot(ax + dx * t - ox, az + dz * t - oz) < r:
            return False
    return True


def path(start: tuple[float, float], station: str) -> list[tuple[float, float]] | None:
    """Waypoints from start to the station's stand point, or None when unreachable."""
    goal = STATIONS[station]["stand"]
    if _clear(start, goal):
        return [goal]
    nodes = [start, goal, *HUBS]
    best = {0: 0.0}
    queue = [(0.0, 0, [])]
    while queue:
        cost, index, route = heapq.heappop(queue)
        if index == 1:
            return route
        if cost > best.get(index, math.inf):
            continue
        for other, point in enumerate(nodes):
            if other == index or not _clear(nodes[index], point):
                continue
            total = cost + math.dist(nodes[index], point)
            if total < best.get(other, math.inf):
                best[other] = total
                heapq.heappush(queue, (total, other, route + [point]))
    return None


def describe() -> dict:
    return {"version": ROOM_VERSION, "bounds": BOUNDS,
            "stations": {k: {**v, "facing": facing(k)} for k, v in STATIONS.items()}}
