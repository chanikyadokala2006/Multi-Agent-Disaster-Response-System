import runpy
from pathlib import Path

ROADS = runpy.run_path(str(Path(__file__).resolve().parents[2] / "scripts" / "download_roads.py"))
build = ROADS["build"]


def test_only_the_largest_connected_network_is_kept():
    nodes = [{"type": "node", "id": i, "lat": 17.7 + i / 1000, "lon": 83.3 + i % 2 / 1000} for i in range(1, 7)]
    ways = [{"type": "way", "id": 1, "nodes": [1, 2, 3]}, {"type": "way", "id": 2, "nodes": [3, 4, 99]},
            {"type": "way", "id": 3, "nodes": [5, 6]}, {"type": "way", "id": 4, "nodes": [2, 1]}]
    roads = build(nodes + ways)
    assert roads["links"] == [[0, 1], [1, 2], [2, 3]] and len(roads["points"]) == 4


def test_points_on_a_straight_road_are_left_out_but_bends_stay():
    nodes = [{"type": "node", "id": i, "lat": 17.7 + i / 2000, "lon": 83.3} for i in range(1, 4)]
    nodes.append({"type": "node", "id": 4, "lat": 17.7015, "lon": 83.301})
    roads = build(nodes + [{"type": "way", "id": 1, "nodes": [1, 2, 3, 4]}])
    assert len(roads["points"]) == 3 and len(roads["links"]) == 2
