import runpy
from pathlib import Path

build = runpy.run_path(str(Path(__file__).resolve().parents[2] / "scripts" / "download_roads.py"))["build"]


def test_only_the_largest_connected_network_is_kept():
    nodes = [{"type": "node", "id": i, "lat": 17.7 + i / 1000, "lon": 83.3} for i in range(1, 7)]
    ways = [{"type": "way", "id": 1, "nodes": [1, 2, 3]}, {"type": "way", "id": 2, "nodes": [3, 4, 99]},
            {"type": "way", "id": 3, "nodes": [5, 6]}, {"type": "way", "id": 4, "nodes": [2, 1]}]
    roads = build(nodes + ways)
    assert roads["links"] == [[0, 1], [1, 2], [2, 3]] and len(roads["points"]) == 4
