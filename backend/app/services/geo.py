"""Distances, flood zones and shortest-path routing.

DESIGN GUESS: roads are a simulated 9 x 9 grid with some links missing, not real streets.
DESIGN GUESS: flooded links stay usable by boat but cost six times their length, so a route
leaves the flood by the shortest way. Routes report how much of them is flooded.
"""
import heapq
from functools import lru_cache
from math import asin, cos, radians, sin, sqrt

SOUTH, WEST, STEP, SIZE = 17.70, 83.24, 0.01, 9
FLOOD_COST = 6.0
MISSING_LINKS = {((2, 2), (2, 3)), ((4, 5), (5, 5)), ((6, 3), (6, 4)), ((3, 7), (4, 7)), ((1, 5), (1, 6))}


def km(a: tuple, b: tuple) -> float:
    la1, lo1, la2, lo2 = map(radians, (*a, *b))
    h = sin((la2 - la1) / 2) ** 2 + cos(la1) * cos(la2) * sin((lo2 - lo1) / 2) ** 2
    return 12742 * asin(sqrt(h))


def point(node: tuple) -> tuple:
    return (round(SOUTH + node[0] * STEP, 5), round(WEST + node[1] * STEP, 5))


NODES = [(r, c) for r in range(SIZE) for c in range(SIZE)]
ROADS: dict = {n: [] for n in NODES}
for _a in NODES:
    for _b in ((_a[0] + 1, _a[1]), (_a[0], _a[1] + 1)):
        if _b in ROADS and (_a, _b) not in MISSING_LINKS:
            ROADS[_a].append(_b)
            ROADS[_b].append(_a)


def in_area(lat: float, lon: float) -> bool:
    top = STEP * (SIZE - 1)
    return SOUTH - STEP <= lat <= SOUTH + top + STEP and WEST - STEP <= lon <= WEST + top + STEP


def in_flood(p: tuple, zones: list[dict]) -> bool:
    return any(km(p, (z["lat"], z["lon"])) <= z["radius_km"] for z in zones)


def leg(a: tuple, b: tuple, zones: list[dict]) -> tuple[float, float]:
    """(length, flooded length) of a straight link, sampled at five points."""
    length = km(a, b)
    hits = sum(in_flood((a[0] + (b[0] - a[0]) * t / 4, a[1] + (b[1] - a[1]) * t / 4), zones) for t in range(5))
    return length, length * hits / 5


def route(start: tuple, end: tuple, zones: list[dict]) -> dict:
    """Dijkstra over the road grid. Cost is length plus a penalty for flooded length."""
    return _route(start, end, tuple((z["lat"], z["lon"], z["radius_km"]) for z in zones))


@lru_cache(maxsize=20000)
def _route(start: tuple, end: tuple, circles: tuple) -> dict:
    zones = [{"lat": a, "lon": b, "radius_km": r} for a, b, r in circles]
    first = min(NODES, key=lambda n: km(start, point(n)))
    last = min(NODES, key=lambda n: km(end, point(n)))
    best, previous, queue = {first: 0.0}, {}, [(0.0, first)]
    while queue:
        cost, node = heapq.heappop(queue)
        if node == last:
            break
        if cost > best[node]:
            continue
        for nxt in ROADS[node]:
            length, wet = leg(point(node), point(nxt), zones)
            total = cost + length + wet * (FLOOD_COST - 1)
            if total < best.get(nxt, float("inf")):
                best[nxt], previous[nxt] = total, node
                heapq.heappush(queue, (total, nxt))
    nodes = [last]
    while nodes[-1] != first:
        nodes.append(previous[nodes[-1]])
    path = [start, *(point(n) for n in reversed(nodes)), end]
    legs = [leg(a, b, zones) for a, b in zip(path, path[1:])]
    distance, wet = sum(x[0] for x in legs), sum(x[1] for x in legs)
    return {"path": [list(p) for p in path], "distance_km": round(distance, 2),
            "flooded_km": round(wet, 2), "cost": round(distance + wet * (FLOOD_COST - 1), 3)}
