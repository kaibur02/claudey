"""The map he lives in, read from maps/<id>.json, and a tiny visibility-graph path finder.

Metres. x is right, z points toward the viewer. heading 0 faces +z. A map is one or more rectangular
areas joined by portals; the daemon decides where he can go and the viewer draws what the daemon
describes. See docs/extending-the-world.md.
"""
from __future__ import annotations

import hashlib
import heapq
import json
import math
from pathlib import Path

MAPS = Path(__file__).with_name("maps")
REQUIRED_OFFERS = ("paint", "write", "code", "rest")  # activities the behaviour code cannot do without
EPS = 1e-6

Point = tuple[float, float]


class MapError(ValueError):
    pass


class Map:
    def __init__(self, doc: dict, radius: float) -> None:
        """`radius` is the walking character's, added around every solid prop."""
        try:
            self.doc = doc
            self.id = doc["id"]
            self.spawn = doc["spawn"]
            self.stations: dict[str, dict] = doc["stations"]
            self.walkable = {}
            for area in doc["areas"]:
                x0, z0, x1, z1 = area["rect"]
                inset = area.get("inset", radius)
                self.walkable[area["id"]] = (x0 + inset, z0 + inset, x1 - inset, z1 - inset)
            # Each portal is a crossing point on the edge shared by two areas.
            self.portals = [(tuple(p["at"]), tuple(p["between"])) for p in doc.get("portals", [])]
            self.obstacles = [(*p.get("solidAt", p["at"]), p["solid"] + radius) for p in doc["props"] if p.get("solid")]
            self.hubs = [tuple(p) for p in doc.get("hubs", [])]
        except (KeyError, TypeError, ValueError) as error:
            raise MapError(f"malformed map: {error!r}") from error
        self.version = hashlib.sha256(json.dumps([doc, radius], sort_keys=True).encode()).hexdigest()[:12]
        self.validate()

    # --- geometry ---------------------------------------------------------------------------------

    def areas_at(self, point: Point) -> set[str]:
        x, z = point
        found = {name for name, (x0, z0, x1, z1) in self.walkable.items()
                 if x0 - EPS <= x <= x1 + EPS and z0 - EPS <= z <= z1 + EPS}
        for at, between in self.portals:
            if math.dist(point, at) < EPS:
                found.update(between)
        return found

    def standable(self, point: Point) -> bool:
        return bool(self.areas_at(point)) and all(math.dist(point, (x, z)) >= r - EPS for x, z, r in self.obstacles)

    def _clear(self, a: Point, b: Point) -> bool:
        # Areas are rectangles, so a straight line between two points of one area stays inside it.
        # Moving between areas therefore only happens through a portal.
        if not self.areas_at(a) & self.areas_at(b):
            return False
        ax, az = a
        dx, dz = b[0] - ax, b[1] - az
        length2 = dx * dx + dz * dz
        for ox, oz, r in self.obstacles:
            t = 0.0 if length2 == 0 else max(0.0, min(1.0, ((ox - ax) * dx + (oz - az) * dz) / length2))
            if math.hypot(ax + dx * t - ox, az + dz * t - oz) < r:
                return False
        return True

    def path(self, start: Point, station: str) -> list[Point] | None:
        """Waypoints from start to the station's stand point, or None when unreachable."""
        goal = tuple(self.stations[station]["stand"])
        if self._clear(start, goal):
            return [goal]
        nodes = [start, goal, *self.hubs, *(at for at, _ in self.portals)]
        best = {0: 0.0}
        queue = [(0.0, 0, [])]
        while queue:
            cost, index, route = heapq.heappop(queue)
            if index == 1:
                return route
            if cost > best.get(index, math.inf):
                continue
            for other, point in enumerate(nodes):
                if other == index or not self._clear(nodes[index], point):
                    continue
                total = cost + math.dist(nodes[index], point)
                if total < best.get(other, math.inf):
                    best[other] = total
                    heapq.heappush(queue, (total, other, route + [point]))
        return None

    # --- facts for the behaviour code ---------------------------------------------------------------

    def offering(self, activity: str) -> str:
        return next(name for name, s in self.stations.items() if activity in s["offers"])

    def stand(self, station: str) -> Point:
        return tuple(self.stations[station]["stand"])

    def validate(self) -> None:
        """Refuse a map that would strand him. Raises MapError with every problem found."""
        problems = []
        if self.spawn not in self.stations:
            raise MapError(f"spawn station {self.spawn!r} does not exist")
        for activity in REQUIRED_OFFERS:
            if not any(activity in s.get("offers", ()) for s in self.stations.values()):
                problems.append(f"no station offers {activity!r}")
        for at, between in self.portals:
            for area in between:
                if area not in self.walkable:
                    problems.append(f"portal {at} names unknown area {area!r}")
        for name, station in self.stations.items():
            if not self.standable(self.stand(name)):
                problems.append(f"station {name!r} stands outside the floor or inside a solid prop")
        if not problems:
            for start in self.stations:
                for goal in self.stations:
                    if start != goal and self.path(self.stand(start), goal) is None:
                        problems.append(f"no way from {start!r} to {goal!r} (add a hub or portal)")
        if problems:
            raise MapError("; ".join(problems))

    def describe(self) -> dict:
        """What the viewer needs to draw it."""
        return {"id": self.id, "version": self.version, "areas": self.doc["areas"], "props": self.doc["props"],
                "stations": {k: {"label": s["label"], "stand": s["stand"], "facing": s["facing"]}
                             for k, s in self.stations.items()}}


def document(map_id: str = "home") -> dict:
    return json.loads((MAPS / f"{map_id}.json").read_text())
