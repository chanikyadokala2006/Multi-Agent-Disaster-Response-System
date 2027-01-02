"""Distances, danger zones, road closures and shortest-path routing.

A danger zone is the circle of any active disaster. "Flooded" in the names below is kept from the
first version and means "inside a danger zone", also for an earthquake, a fire or a cyclone.

Roads come from backend/data/roads.json (real OpenStreetMap roads, see scripts/download_roads.py).
DESIGN GUESS: without that file, roads are a simulated 9 x 9 grid with some links missing.
DESIGN GUESS: roads inside a danger zone stay usable by rescue teams but cost six times their length,
so a route leaves the zone by the shortest way. Routes report how much of them is inside.
A closed road costs so much that it is used only when there is no other way, and the route says so.
"""
import json
from functools import lru_cache
from heapq import heappop, heappush
from math import asin, cos, radians, sin, sqrt
from threading import Lock

from app.config import settings

SOUTH, WEST, STEP, SIZE = 17.70, 83.24, 0.01, 9
NORTH, EAST = SOUTH + STEP * (SIZE - 1), WEST + STEP * (SIZE - 1)
AREA = (17.62, 83.10, 17.86, 83.42)  # south, west, north, east: the part of Visakhapatnam that the app covers
OUTSIDE = "This place is outside the area that this prototype covers. Choose a place inside the dashed line on the map."
FLOOD_COST = 6.0
CLOSED_COST = 1000.0
GRID = 0.005                          # size of a search square in degrees, about 500 m
INFINITE = float("inf")
MISSING_LINKS = {((2, 2), (2, 3)), ((4, 5), (5, 5)), ((6, 3), (6, 4)), ((3, 7), (4, 7)), ((1, 5), (1, 6))}


def km(a: tuple, b: tuple) -> float:
    la1, lo1, la2, lo2 = map(radians, (*a, *b))
    h = sin((la2 - la1) / 2) ** 2 + cos(la1) * cos(la2) * sin((lo2 - lo1) / 2) ** 2
    return 12742 * asin(sqrt(h))


def in_area(lat: float, lon: float) -> bool:
    return AREA[0] <= lat <= AREA[2] and AREA[1] <= lon <= AREA[3]


def in_flood(p: tuple, zones: list[dict]) -> bool:
    # one degree of latitude is a little over 111 km, so the first test skips most of the work
    return any(abs(p[0] - z["lat"]) * 111 <= z["radius_km"] and km(p, (z["lat"], z["lon"])) <= z["radius_km"] for z in zones)


def needs_boat(p: tuple, zones: list[dict]) -> bool:
    """Floods always need a boat, a cyclone only if water came with it. Earthquakes and fires do not."""
    return in_flood(p, [z for z in zones if z.get("type", "FLOOD") == "FLOOD"
                        or (z["type"] == "CYCLONE" and z["water_level_m"] > 0)])


def _off_line(p: tuple, a: tuple, b: tuple) -> float:
    """Distance in km from a point to a short straight link. Flat ground is accurate enough here."""
    kx, ky = 111.32 * cos(radians(p[0])), 110.57
    ax, ay, bx, by = (a[1] - p[1]) * kx, (a[0] - p[0]) * ky, (b[1] - p[1]) * kx, (b[0] - p[0]) * ky
    dx, dy = bx - ax, by - ay
    t = max(0.0, min(1.0, -(ax * dx + ay * dy) / (dx * dx + dy * dy or 1)))
    return sqrt((ax + t * dx) ** 2 + (ay + t * dy) ** 2)


def crosses(path: list, closures: list[dict]) -> bool:
    return any(_off_line((c["lat"], c["lon"]), a, b) <= c["radius_km"] for c in closures for a, b in zip(path, path[1:]))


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


@lru_cache(maxsize=32)
def closed_links(closures: tuple) -> frozenset[int]:
    """Numbers of the links that pass through a closure."""
    return frozenset(n for n, (a, b) in enumerate(ROADS.links)
                     if any(abs(ROADS.points[a][0] - lat) * 110 <= ROADS.lengths[n] + r + 0.1
                            and _off_line((lat, lon), ROADS.points[a], ROADS.points[b]) <= r for lat, lon, r in closures))


def _cell(lat: float, lon: float) -> tuple[int, int]:
    return int(lat / GRID), int(lon / GRID)


@lru_cache(maxsize=1)
def _cells() -> dict[tuple[int, int], list[int]]:
    """The road points in small squares, so that a search does not read all of them."""
    cells: dict[tuple[int, int], list[int]] = {}
    for i, point in enumerate(ROADS.points):
        cells.setdefault(_cell(*point), []).append(i)
    return cells


@lru_cache(maxsize=5000)
def _nearest_point(place: tuple) -> int:
    scale, cells, (row, col) = cos(radians(place[0])), _cells(), _cell(*place)

    def far(i: int) -> float:
        return (ROADS.points[i][0] - place[0]) ** 2 + ((ROADS.points[i][1] - place[1]) * scale) ** 2

    best = None
    for ring in range(100):
        # a point in ring n is at least n - 1 squares away, so a nearer one cannot follow
        if best is not None and far(best) <= ((ring - 1) * GRID * scale) ** 2:
            return best
        found = [i for r in range(row - ring, row + ring + 1) for c in range(col - ring, col + ring + 1)
                 if max(abs(r - row), abs(c - col)) == ring for i in cells.get((r, c), ())]
        best = min(found if best is None else [best, *found], key=far, default=None)
    return min(range(len(ROADS.points)), key=far)


@lru_cache(maxsize=4)
def _costs(circles: tuple, closures: tuple) -> list[list[tuple[int, float]]]:
    """The neighbours of every point with the cost of the way there."""
    wet, closed = _flooded_lengths(circles), closed_links(closures)
    cost = [length + w * (FLOOD_COST - 1) for length, w in zip(ROADS.lengths, wet)]
    for link in closed:
        cost[link] += CLOSED_COST
    return [[(nxt, cost[link]) for nxt, link in near] for near in ROADS.near]


class Search:
    """Dijkstra from one point. It stops when the wanted point is reached, and goes on from there for the next one."""

    def __init__(self, first: int, circles: tuple, closures: tuple):
        self.best, self.previous, self.queue = {first: 0.0}, {}, [(0.0, first)]
        self.near, self.done, self.lock = _costs(circles, closures), set(), Lock()

    def back_from(self, wanted: int) -> list[int]:
        """The points from the wanted one back to the first."""
        with self.lock:  # the agents work at the same time
            best, previous, queue, near, done = self.best, self.previous, self.queue, self.near, self.done
            while wanted not in done and queue:
                cost, node = heappop(queue)
                if node in done:
                    continue
                done.add(node)
                for nxt, step in near[node]:
                    total = cost + step
                    if total < best.get(nxt, INFINITE):
                        best[nxt], previous[nxt] = total, node
                        heappush(queue, (total, nxt))
            points = [wanted]
            while points[-1] in previous:
                points.append(previous[points[-1]])
            return points


@lru_cache(maxsize=300)
def _search(first: int, circles: tuple, closures: tuple) -> Search:
    return Search(first, circles, closures)


@lru_cache(maxsize=32)
def _closed_pairs(closures: tuple) -> set[frozenset]:
    return {frozenset(ROADS.links[n]) for n in closed_links(closures)}


def circles_of(rows: list[dict]) -> tuple:
    return tuple((r["lat"], r["lon"], r["radius_km"]) for r in rows)


def route(start: tuple, end: tuple, zones: list[dict], closures: list[dict] = ()) -> dict:
    return _route(start, end, circles_of(zones), circles_of(closures))


@lru_cache(maxsize=5000)
def _route(start: tuple, end: tuple, circles: tuple, closures: tuple) -> dict:
    """The lowest-cost route. Cost is length plus penalties for danger zones and closed roads."""
    first, node = _nearest_point(start), _nearest_point(end)
    back, closed = _search(first, circles, closures).back_from(node), _closed_pairs(closures)
    used = sum(frozenset(pair) in closed for pair in zip(back, back[1:])) if closed else 0
    path, zones = [start, *(ROADS.points[n] for n in reversed(back)), end], _zones(circles)
    lengths = [km(a, b) for a, b in zip(path, path[1:])]
    distance, wet = sum(lengths), sum(leg(a, b, n, zones) for a, b, n in zip(path, path[1:], lengths))
    return {"path": [list(p) for p in path], "distance_km": round(distance, 2),
            "flooded_km": round(wet, 2), "cost": round(distance + wet * (FLOOD_COST - 1) + used * CLOSED_COST, 3),
            "closed": used > 0}
