import pytest

from app.agents.coordinator import CoordinatorAgent
from app.agents.specialists import (ALL_AGENTS, AssessmentAgent, EvacuationAgent, MedicalAgent, NewsAgent,
                                    RescueAgent, ResourceAgent)
from app.services.geo import ROADS, SIZE, in_flood, km, route

ZONE = {"id": 1, "lat": 17.735, "lon": 83.275, "radius_km": 2.0, "water_level_m": 1.9, "severity": "MEDIUM", "simulated": True}


def hospital(id, lat, lon, beds=5, icu=2, ambulances=2, kits=10):
    return dict(id=id, name=f"H{id}", lat=lat, lon=lon, available_beds=beds, icu_capacity=icu,
                ambulances=ambulances, medical_kits=kits)


def shelter(id, lat, lon, capacity=50, occupancy=0):
    return dict(id=id, name=f"S{id}", lat=lat, lon=lon, capacity=capacity, occupancy=occupancy)


def state(**changes):
    sos = dict(id=1, lat=17.733, lon=83.272, emergency_type="MEDICAL", severity="CRITICAL", people=3)
    sos.update(changes.pop("sos", {}))
    return {"sos": sos, "zones": [ZONE], "hospitals": [hospital(1, 17.76, 83.29), hospital(2, 17.70, 83.32)],
            "shelters": [shelter(1, 17.765, 83.285), shelter(2, 17.705, 83.25)],
            "teams": [dict(id=1, name="Road", lat=17.733, lon=83.27, has_boat=False, status="AVAILABLE"),
                      dict(id=2, name="Boat", lat=17.76, lon=83.30, has_boat=True, status="AVAILABLE")], **changes}


def test_rescue_scores_rise_with_severity_and_flooding():
    scores = [RescueAgent().process(state(sos={"severity": s}))["score"] for s in ("LOW", "MEDIUM", "HIGH", "CRITICAL")]
    assert scores == sorted(scores) and len(set(scores)) == 4
    assert RescueAgent().process(state(zones=[]))["score"] == scores[-1] - 10


def test_rescue_sends_a_boat_into_water_even_if_a_road_team_is_nearer():
    assert RescueAgent().process(state())["team"]["name"] == "Boat"
    assert RescueAgent().process(state(zones=[]))["team"]["name"] == "Road"


def test_the_ai_uses_a_boat_on_dry_land_only_if_no_road_team_is_near():
    near_road, asks = state(zones=[], sos={"ai": {"team_id": 2}}), {"team_id": 2, "team_by_official": True}
    assert RescueAgent().process(near_road)["team"]["name"] == "Road"
    assert RescueAgent().process(state(zones=[], sos={"ai": asks}))["team"]["name"] == "Boat"
    busy = [{**t, "status": "AVAILABLE" if t["has_boat"] else "DEPLOYED"} for t in state()["teams"]]
    assert RescueAgent().process(state(zones=[], teams=busy))["team"]["name"] == "Boat"
    assert RescueAgent().process(state(sos={"ai": {"team_id": 2}}))["team"]["name"] == "Boat"


def test_rescue_reports_a_gap_when_no_boat_is_free():
    found = RescueAgent().process(state(teams=state()["teams"][:1]))
    assert found["team"] is None and "boat" in found["gaps"][0]


def test_medical_never_uses_a_flooded_or_full_hospital():
    flooded, full, far = hospital(1, 17.735, 83.275), hospital(2, 17.76, 83.28, icu=0), hospital(3, 17.77, 83.31)
    assert MedicalAgent().process(state(hospitals=[flooded, full, far]))["hospital"]["id"] == 3


def test_medical_falls_back_to_a_general_bed_and_says_so():
    found = MedicalAgent().process(state(hospitals=[hospital(1, 17.76, 83.29, icu=0)]))
    assert found["hospital"]["bed_field"] == "available_beds" and "No ICU" in found["gaps"][0]


def test_medical_borrows_an_ambulance():
    found = MedicalAgent().process(state(hospitals=[hospital(1, 17.76, 83.29, ambulances=0), hospital(2, 17.70, 83.32)], zones=[]))
    assert (found["hospital"]["id"], found["ambulance_from"]["id"]) == (1, 2)


def test_medical_is_skipped_when_not_needed():
    assert not MedicalAgent().process(state(sos={"emergency_type": "EVACUATION", "severity": "HIGH"}))["required"]


def test_evacuation_skips_full_and_flooded_shelters():
    rows = [shelter(1, 17.735, 83.28), shelter(2, 17.76, 83.28, capacity=10, occupancy=9), shelter(3, 17.705, 83.25)]
    found = EvacuationAgent().process(state(shelters=rows))
    assert found["shelter"]["id"] == 3 and found["people"] == 2  # one of the three goes to hospital


def test_evacuation_reports_a_gap_when_nothing_fits():
    found = EvacuationAgent().process(state(shelters=[shelter(1, 17.76, 83.28, capacity=1)]))
    assert found["shelter"] is None and found["gaps"]


def test_resource_suggests_a_transfer_that_does_not_empty_the_donor():
    found = ResourceAgent().process(state(hospitals=[hospital(1, 17.76, 83.29, kits=1), hospital(2, 17.70, 83.32, kits=14)]))
    move = next(t for t in found["transfers"] if t["item"] == "medical_kits")
    assert (move["from_id"], move["to_id"], move["amount"]) == (2, 1, 6)


def test_assessment_severity_grows_with_water():
    def run(level, radius):
        zone = {**ZONE, "water_level_m": level, "radius_km": radius}
        return AssessmentAgent().process(state(disaster=zone, zones=[zone], open_sos=[]))["score"]
    assert run(0.5, 1) < run(1.9, 2) < run(3, 3)


def test_real_rain_adds_to_real_disasters_only():
    def run(simulated):
        zone = {**ZONE, "simulated": simulated}
        return AssessmentAgent().process(state(disaster=zone, open_sos=[], rain_24h_mm=80))["score_parts"]
    assert run(False)["rain forecast"] == 8 and "rain forecast" not in run(True)


@pytest.mark.parametrize("source, content, expected", [
    ("Blog", "The water is 5 m deep", "DISPUTED"),
    ("Blog", "The water is 2 m deep", "CORROBORATED"),
    ("Blog", "Stay safe everyone", "UNVERIFIED"),
    ("District Control Room", "Stay safe everyone", "CORROBORATED"),
    ("District Control Room", "The water is 5 m deep", "DISPUTED"),
    ("Blog", "Earthquake, magnitude 5M", "UNVERIFIED"),
    ("Blog", "S1 is full", "DISPUTED"),
    ("Blog", "H1 is flooded", "DISPUTED")])
def test_news_checks_claims_and_never_declares_truth(source, content, expected):
    found = NewsAgent().process(state(disaster=ZONE, news={"source": source, "content": content}))
    assert found["status"] == expected


def test_every_road_node_is_reachable():
    seen, todo = set(), [0]
    while todo:
        node = todo.pop()
        if node not in seen:
            seen.add(node)
            todo += [n for n, _ in ROADS.near[node]]
    assert len(seen) == len(ROADS.points)


def test_route_goes_around_the_flood():
    start, end = ROADS.points[3 * SIZE], ROADS.points[3 * SIZE + 7]
    dry, wet = route(start, end, []), route(start, end, [ZONE])
    assert dry["flooded_km"] == 0 and wet["distance_km"] > dry["distance_km"]
    assert wet["flooded_km"] == 0 and not any(in_flood(tuple(p), [ZONE]) for p in wet["path"])
    assert dry["distance_km"] >= round(km(start, end), 2)


def test_coordinator_runs_four_agents_and_survives_one_failure():
    class Broken(MedicalAgent):
        def process(self, _):
            raise RuntimeError("boom")
    agents = [Broken() if cls is MedicalAgent else cls() for cls in ALL_AGENTS]
    plan = CoordinatorAgent(agents).orchestrate("SOS_RESPONSE", state())
    assert set(plan["findings"]) == {"RescueAgent", "MedicalAgent", "EvacuationAgent", "ResourceAgent"}
    assert plan["team"] and plan["shelter"] and plan["hospital"] is None
    assert any("MedicalAgent failed" in g for g in plan["gaps"])
