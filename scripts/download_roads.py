"""Download the real roads of the map area once from OpenStreetMap, for routing on this computer.

    backend/.venv/bin/python scripts/download_roads.py      (then restart the app)

Only the edges of the map area are sent. Citizen locations never leave the app, because routes are
calculated locally. Road data (c) OpenStreetMap contributors, ODbL. Delete backend/data/roads.json to
go back to the simulated roads.
"""
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

import httpx

from app.config import settings
from app.services.geo import EAST, NORTH, SOUTH, STEP, WEST

SERVER = "https://overpass.private.coffee/api/interpreter"
TRIES, WAIT_SECONDS = 4, 12  # the server asks for at least 10 seconds between requests
KINDS = "motorway|trunk|primary|secondary|tertiary|unclassified|residential|living_street|road"
QUERY = (f'[out:json][timeout:60];way[highway~"^({KINDS})(_link)?$"]'
         f"({SOUTH - STEP},{WEST - STEP},{NORTH + STEP},{EAST + STEP});out body;>;out skel qt;")


def build(elements: list[dict]) -> dict:
    """Keep the largest connected road network, so that a route always exists."""
    places = {e["id"]: (e["lat"], e["lon"]) for e in elements if e["type"] == "node"}
    near: dict[int, set[int]] = {}
    for way in (e for e in elements if e["type"] == "way"):
        for a, b in zip(way["nodes"], way["nodes"][1:]):
            if a != b and a in places and b in places:
                near.setdefault(a, set()).add(b)
                near.setdefault(b, set()).add(a)
    groups, seen = [], set()
    for start in near:
        if start in seen:
            continue
        group, todo = {start}, [start]
        while todo:
            fresh = near[todo.pop()] - group
            group |= fresh
            todo += fresh
        seen |= group
        groups.append(group)
    if not groups:
        raise SystemExit("The answer contained no roads. Nothing was changed.")
    kept = sorted(max(groups, key=len))
    number = {node: i for i, node in enumerate(kept)}
    return {"licence": "(c) OpenStreetMap contributors, ODbL", "points": [places[n] for n in kept],
            "links": sorted([number[a], number[b]] for a in kept for b in near[a] if a < b)}


def main() -> None:
    try:
        for attempt in range(1, TRIES + 1):
            answer = httpx.post(SERVER, data={"data": QUERY}, timeout=90,
                                headers={"User-Agent": "disaster-response-student-prototype"})
            if answer.status_code not in (429, 504) or attempt == TRIES:
                break
            print(f"The server is busy. Trying again in {WAIT_SECONDS} seconds.")
            time.sleep(WAIT_SECONDS)
        answer.raise_for_status()
        elements = answer.json()["elements"]
    except (httpx.HTTPError, ValueError, KeyError) as error:
        raise SystemExit(f"Could not download the roads: {error}. The app keeps using its current roads.")
    roads = build(elements)
    settings.ROADS_FILE.parent.mkdir(exist_ok=True)
    settings.ROADS_FILE.write_text(json.dumps(roads), encoding="utf-8")
    print(f"Saved {len(roads['points'])} points and {len(roads['links'])} links to {settings.ROADS_FILE}. Restart the app.")


if __name__ == "__main__":
    main()
