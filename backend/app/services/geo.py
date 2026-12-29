"""Distances, flood zones and shortest-path routing.

Roads come from backend/data/roads.json (real OpenStreetMap roads, see scripts/download_roads.py).
DESIGN GUESS: without that file, roads are a simulated 9 x 9 grid with some links missing.
DESIGN GUESS: flooded links stay usable by boat but cost six times their length, so a route
leaves the flood by the shortest way. Routes report how much of them is flooded.
"""
import heapq
import json
from functools import lru_cache
from math import asin, cos, radians, sin, sqrt

from app.config import settings

SOUTH, WEST, STEP, SIZE = 17.70, 83.24, 0.01, 9
NORTH, EAST = SOUTH + STEP * (SIZE - 1), WEST + STEP * (SIZE - 1)
FLOOD_COST = 6.0
MISSING_LINKS = {((2, 2), (2, 3)), ((4, 5), (5, 5)), ((6, 3), (6, 4)), ((3, 7), (4, 7)), ((1, 5), (1, 6))}


def km(a: tuple, b: tuple) -> float:
    la1, lo1, la2, lo2 = map(radians, (*a, *b))
    h = sin((la2 - la1) / 2) ** 2 + cos(la1) * cos(la2) * sin((lo2 - lo1) / 2) ** 2
    return 12742 * asin(sqrt(h))


def in_area(lat: float, lon: float) -> bool:
    return SOUTH - STEP <= lat <= NORTH + STEP and WEST - STEP <= lon <= EAST + STEP


def in_flood(p: tuple, zones: list[dict]) -> bool:
    return any(km(p, (z["lat"], z["lon"])) <= z["radius_km"] for z in zones)


class Roads:
    """An undirected road network. `points` are coordinates, `links` are pairs of point numbers."""

    def __init__(self, points: list, links: list, source: str):
        self.points, self.links, self.source = [tuple(p) for p in points], [tuple(link) for link in links], source
        self.lengths = [km(self.points[a], self.points[b]) for a, b in self.links]
        self.near: list[list[tuple[int, int]]] = [[] for _ in points]  # (neighbour, link number)
        for number, (a, b) in enumerate(self.links):
            self.near[a].append((b, number))
            self.near[b].append((a, number))

    @classmethod
    def simulated(cls) -> "Roads":
        points = [(round(SOUTH + r * STEP, 5), round(WEST + c * STEP, 5)) for r in range(SIZE) for c in range(SIZE)]
        links = [((r, c), n) for r in range(SIZE) for c in range(SIZE) for n in ((r + 1, c), (r, c + 1))
                 if max(n) < SIZE and ((r, c), n) not in MISSING_LINKS]
        return cls(points, [(a[0] * SIZE + a[1], b[0] * SIZE + b[1]) for a, b in links], "simulated")

    @classmethod
    def load(cls) -> "Roads":
        if settings.ROADS_FILE.is_file():
            data = json.loads(settings.ROADS_FILE.read_text(encoding="utf-8"))
            return cls(data["points"], data["links"], "OpenStreetMap")
        return cls.simulated()


ROADS = Roads.load()


def leg(a: tuple, b: tuple, length: float, zones: list[dict]) -> float:
    """Flooded length of a straight link, sampled at five points."""
    hits = sum(in_flood((a[0] + (b[0] - a[0]) * t / 4, a[1] + (b[1] - a[1]) * t / 4), zones) for t in range(5))
    return length * hits / 5


def _zones(circles: tuple) -> list[dict]:
    return [{"lat": a, "lon": b, "radius_km": r} for a, b, r in circles]


@lru_cache(maxsize=32)
def _flooded_lengths(circles: tuple) -> list[float]:
    """Flooded length of every link. Links clearly outside every zone are skipped quickly."""
    zones, out = _zones(circles), []
    for (a, b), length in zip(ROADS.links, ROADS.lengths):
        start = ROADS.points[a]
        close = any(abs(start[0] - z["lat"]) * 110 <= z["radius_km"] + length + 0.1 for z in zones)
        out.append(leg(start, ROADS.points[b], length, zones) if close else 0.0)
    return out


@lru_cache(maxsize=5000)
def _nearest_point(place: tuple) -> int:
    scale = cos(radians(place[0]))
    return min(range(len(ROADS.points)), key=lambda i: (ROADS.points[i][0] - place[0]) ** 2
               + ((ROADS.points[i][1] - place[1]) * scale) ** 2)


@lru_cache(maxsize=200)
def _paths_from(first: int, circles: tuple) -> list[int]:
    """Dijkstra from one point to every other. Returns the previous point on each best path."""
    wet = _flooded_lengths(circles)
    best, previous, queue = [float("inf")] * len(ROADS.points), [-1] * len(ROADS.points), [(0.0, first)]
    best[first] = 0.0
    while queue:
        cost, node = heapq.heappop(queue)
        if cost > best[node]:
            continue
        for nxt, link in ROADS.near[node]:
            total = cost + ROADS.lengths[link] + wet[link] * (FLOOD_COST - 1)
            if total < best[nxt]:
                best[nxt], previous[nxt] = total, node
                heapq.heappush(queue, (total, nxt))
    return previous


def route(start: tuple, end: tuple, zones: list[dict]) -> dict:
    return _route(start, end, tuple((z["lat"], z["lon"], z["radius_km"]) for z in zones))


@lru_cache(maxsize=5000)
def _route(start: tuple, end: tuple, circles: tuple) -> dict:
    """The lowest-cost route. Cost is length plus a penalty for flooded length."""
    first, node = _nearest_point(start), _nearest_point(end)
    previous, middle = _paths_from(first, circles), [ROADS.points[node]]
    while node != first:
        node = previous[node]
        middle.append(ROADS.points[node])
    path, zones = [start, *reversed(middle), end], _zones(circles)
    lengths = [km(a, b) for a, b in zip(path, path[1:])]
    distance, wet = sum(lengths), sum(leg(a, b, n, zones) for a, b, n in zip(path, path[1:], lengths))
    return {"path": [list(p) for p in path], "distance_km": round(distance, 2),
            "flooded_km": round(wet, 2), "cost": round(distance + wet * (FLOOD_COST - 1), 3)}
