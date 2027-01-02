"""The two replays of real disasters: honest labels, places inside the map area, and safe plans from start to end."""
import time
from pathlib import Path

import pytest

from app.services import geo, real_events, scenario

ROOT = Path(__file__).resolve().parents[2]
EVENTS = [(kind, i, e) for kind, events in scenario.REAL.items() for i, e in enumerate(events)]


def play(client, gov, kind):
    assert client.post("/api/simulations", json={"seconds_per_step": 0, "scenario": kind}, headers=gov).status_code == 201
    for _ in range(300):
        run = client.get("/api/simulations/latest", headers=gov).json()
        if run["status"] != "RUNNING":
            return run
        time.sleep(0.1)
    raise AssertionError("The replay did not finish")


@pytest.mark.parametrize("kind, i, event", EVENTS, ids=[f"{k}-{i}" for k, i, _ in EVENTS])
def test_every_event_is_labelled_honestly(kind, i, event):
    assert event.action in ("observe", "start", "another", "change", "road", "news", "sos", "message", "hospital")
    if event.real:
        assert event.source, "a real event needs a source"
    else:
        assert event.note, "an invented event says what it builds on or why it is there"
    if event.action in ("sos", "message", "hospital"):
        assert not event.real, "calls for help and hospital numbers were never published"
    if event.action in ("start", "another", "change"):
        assert "estimate" in event.note, "the circle is ours, so the label must say it"
    if event.real and event.action == "news":
        assert event.data["source"] == real_events.SOURCES[event.source][0] and event.data["content"].startswith("Replay of ")
    if "lat" in event.data:
        assert geo.in_area(event.data["lat"], event.data["lon"])


@pytest.mark.parametrize("kind", scenario.REAL)
def test_events_are_in_order_and_start_the_disaster(kind):
    times = [e.when for e in scenario.REAL[kind]]
    assert times == sorted(times) and scenario.REAL[kind][0].action == "observe" and "start" in [e.action for e in scenario.REAL[kind]]
    assert any(e.real for e in scenario.REAL[kind]) and any(not e.real for e in scenario.REAL[kind])


def test_the_fact_sheet_lists_every_source():
    sheet = (ROOT / "REAL_EVENTS.md").read_text(encoding="utf-8")
    used = {e.source for _, _, e in EVENTS if e.source}
    assert used == set(real_events.SOURCES)
    assert [name for name, url in real_events.SOURCES.values() if url not in sheet] == []


@pytest.mark.parametrize("kind", scenario.REAL)
def test_a_replay_runs_to_the_end_with_safe_plans(client, gov, plans, kind):
    run = play(client, gov, kind)
    assert run["status"] == "FINISHED" and len(run["events"]) == run["total_events"] == len(scenario.REAL[kind])
    assert [(e["real"], e["time"]) for e in run["events"]] == [(e.real, e.label()["time"]) for e in scenario.REAL[kind]]
    situation = client.get("/api/situation", headers=gov).json()
    zones = [d for d in situation["disasters"] if d["area_known"]]
    places = {p["name"]: (p["lat"], p["lon"]) for p in situation["hospitals"] + situation["shelters"]}
    requests = {s["id"]: s for s in client.get("/api/sos", headers=gov).json()}
    found = plans()
    assert len(found) == sum(e.action == "sos" for e in scenario.REAL[kind])
    for plan in found:
        sos, findings = requests[plan["sos_request_id"]], plan["content"]
        assert findings["needs_boat"] == geo.needs_boat((sos["lat"], sos["lon"]), zones)
        assert not findings["needs_boat"] or not findings["team"] or findings["team"]["has_boat"]
        for place in (findings.get("hospital"), findings.get("shelter"), findings.get("ambulance_from"), findings.get("kit_from")):
            assert not place or not geo.in_flood(places[place["name"]], zones), f"{place} is inside a danger zone"
    rumours = [n for n in client.get("/api/news", headers=gov).json() if n["source"] == "Invented rumour"]
    assert rumours and {n["verification_status"] for n in rumours} == {"DISPUTED"}
    assert client.post("/api/simulations/end", headers=gov).json() == {"numbers_restored": True, "requests_kept": 0}
    assert client.get("/api/situation", headers=gov).json()["disasters"] == [], "every zone is closed, also the second one"


def test_the_written_stories_are_marked_invented(client, gov):
    assert {e["real"] for e in play(client, gov, "WILDFIRE")["events"]} == {False}
