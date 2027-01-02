"""Other disaster types, changed plans, public messages, closed roads, supplies, what-if, report and CAP."""
import json
import time
import xml.etree.ElementTree as ET
from datetime import timedelta

import pytest
from sqlalchemy import select, update

from app.agents.specialists import AssessmentAgent, MedicalAgent, NewsAgent, RescueAgent, ResourceAgent
from app.agents.triage import TriageAgent
from app.models.tables import AuditLog, Hospital, PublicMessage, RescueTeam, RestockOrder, Shelter, SOSRequest, now
from app.services import privacy, scenario
from app.services.geo import crosses, km, route
from test_agents import ZONE, hospital, state

QUAKE = {**ZONE, "type": "EARTHQUAKE", "magnitude": 6.0, "water_level_m": 0}
FIRE = {**ZONE, "type": "WILDFIRE", "magnitude": 0, "water_level_m": 0}


def decide(client, gov, rec, **body):
    return client.post(f"/api/recommendations/{rec['id']}/decision", json={"approve": True, "accept_gaps": True, **body}, headers=gov)


# ---------- other disasters ----------

@pytest.mark.parametrize("zone", [QUAKE, FIRE, {**ZONE, "type": "CYCLONE", "water_level_m": 0}])
def test_only_water_needs_a_boat(zone):
    found = RescueAgent().process(state(zones=[zone]))
    assert found["team"]["name"] == "Road" and not found["needs_boat"]
    assert "inside the danger zone" in found["score_parts"]


def test_a_cyclone_with_water_needs_a_boat():
    assert RescueAgent().process(state(zones=[{**ZONE, "type": "CYCLONE"}]))["team"]["name"] == "Boat"


def test_hospitals_inside_any_danger_zone_are_not_used():
    rows = [hospital(1, 17.735, 83.275), hospital(2, 17.77, 83.31)]
    assert MedicalAgent().process(state(zones=[QUAKE], hospitals=rows))["hospital"]["id"] == 2


def assess(zone):
    return AssessmentAgent().process(state(disaster=zone, open_sos=[]))


def test_severity_follows_magnitude_and_fire_size():
    assert "water level" not in assess(QUAKE)["score_parts"]
    assert assess({**QUAKE, "magnitude": 4})["score"] < assess(QUAKE)["score"] < assess({**QUAKE, "magnitude": 7})["score"]
    assert assess({**FIRE, "radius_km": 0.5})["severity"] == "LOW" and assess({**FIRE, "radius_km": 3})["severity"] == "HIGH"


@pytest.mark.parametrize("zone, text, status", [
    (QUAKE, "Magnitude 6.1 earthquake", "CORROBORATED"), (QUAKE, "Magnitude 8.5 earthquake", "DISPUTED"),
    (QUAKE, "H1 has collapsed", "DISPUTED"), (QUAKE, "H1 is flooded", "DISPUTED"), (FIRE, "H1 is burning", "DISPUTED"),
    (QUAKE, "Water is 3 m deep", "UNVERIFIED")])
def test_news_is_checked_against_the_right_disaster(zone, text, status):
    found = NewsAgent().process(state(zones=[zone], disaster=zone, news={"source": "Blog", "content": text}))
    assert found["status"] == status


@pytest.mark.parametrize("kind", ["EARTHQUAKE", "WILDFIRE"])
def test_the_other_scenarios_run_to_the_end(client, db, gov, plans, kind):
    client.post("/api/simulations", json={"seconds_per_step": 0, "scenario": kind}, headers=gov)
    for _ in range(100):
        run = client.get("/api/simulations/latest", headers=gov).json()
        if run["status"] != "RUNNING":
            break
        time.sleep(0.1)
    assert run["status"] == "FINISHED" and len(run["events"]) == run["total_events"] == len(scenario.SCENARIOS[kind])
    assert not any(p["content"]["needs_boat"] for p in plans())
    assert client.get("/api/situation", headers=gov).json()["closures"]
    assert client.post("/api/simulations", json={"seconds_per_step": 60}, headers=gov).status_code == 201
    assert client.get("/api/situation", headers=gov).json()["closures"] == [], "a new test opens the test's own closed roads"


def test_a_test_never_closes_a_real_request(client, gov, send_sos, plans):
    send_sos()
    answer = client.post("/api/simulations", json={"seconds_per_step": 0}, headers=gov)
    assert answer.status_code == 409 and "SOS #1" in answer.json()["detail"]
    client.post(f"/api/recommendations/{plans()[0]['id']}/decision", json={"approve": False, "note": "done"}, headers=gov)
    assert client.post("/api/simulations", json={"seconds_per_step": 0}, headers=gov).status_code == 201


# ---------- the official changes a plan ----------

def test_an_official_can_change_a_plan_and_must_still_approve_it(client, db, gov, flood, send_sos, plans):
    send_sos()
    [rec] = plans()
    options = client.get(f"/api/recommendations/{rec['id']}/options", headers=gov).json()
    assert all("Boat" in t["name"] for t in options["team"]) and rec["content"]["team"]["id"] == options["team"][0]["id"]
    assert "Riverbank School" not in [s["name"] for s in options["shelter"]]
    wanted = {"team": options["team"][-1]["id"], "hospital": options["hospital"][-1]["id"], "shelter": options["shelter"][-1]["id"]}
    assert client.post(f"/api/recommendations/{rec['id']}/change", json=wanted, headers=gov).status_code == 200
    [new] = plans()
    assert {k: new["content"][k]["id"] for k in wanted} == wanted and set(new["content"]["chosen_by_official"]) == set(wanted)
    assert decide(client, gov, rec).status_code == 409, "the old plan is gone"
    assert db.get(RescueTeam, wanted["team"]).status == "AVAILABLE", "nothing is sent before approval"
    send_sos(people=1)
    assert [p for p in plans() if p["sos_request_id"] == 1][0]["id"] == new["id"], "the choice survives a new plan"
    assert decide(client, gov, new).status_code == 200
    db.expire_all()
    assert db.get(RescueTeam, wanted["team"]).status == "DEPLOYED"
    assert "PLAN_CHANGED" in list(db.scalars(select(AuditLog.action)))


def test_unsafe_choices_are_refused(client, gov, flood, send_sos, plans, as_role):
    send_sos()
    [rec] = plans()
    for wanted in ({"team": 4}, {"shelter": 1}, {"hospital": 99}):  # no boat, flooded, unknown
        assert client.post(f"/api/recommendations/{rec['id']}/change", json=wanted, headers=gov).status_code == 409
    assert client.post(f"/api/recommendations/{rec['id']}/change", json={}, headers=gov).status_code == 422
    assert client.post(f"/api/recommendations/{rec['id']}/change", json={"team": 1}, headers=as_role("medical")).status_code == 403
    assert plans()[0]["id"] == rec["id"]


def test_a_choice_that_became_unsafe_is_dropped(client, gov, flood, send_sos, plans):
    send_sos(emergency_type="EVACUATION", severity="MEDIUM")
    [rec] = plans()
    shelter = client.get(f"/api/recommendations/{rec['id']}/options", headers=gov).json()["shelter"][-1]
    client.post(f"/api/recommendations/{rec['id']}/change", json={"shelter": shelter["id"]}, headers=gov)
    client.put(f"/api/shelters/{shelter['id']}", json={"capacity": 1, "occupancy": 1}, headers=gov)
    [new] = plans()
    assert new["content"]["shelter"]["id"] != shelter["id"] and new["content"]["chosen_by_official"] == []


# ---------- public messages ----------

@pytest.mark.parametrize("text, kind, severity, people", [
    ("HELP we are 5 people stuck on the roof, water rising fast", "TRAPPED", "HIGH", 5),
    ("My father has chest pain, need an ambulance", "MEDICAL", "CRITICAL", 1),
    ("2 adults and three children need a shelter, water is entering our house", "EVACUATION", "HIGH", 5),
    ("Please send food and drinking water for 40 people", "SUPPLIES", "LOW", 40),
    ("food for 10 people near Sports Stadium, please send", "SUPPLIES", "LOW", 10),
    ("No one is injured but we are trapped in a lift, 3 persons", "TRAPPED", "HIGH", 3)])
def test_triage_reads_plain_messages(text, kind, severity, people):
    found = TriageAgent().process({**state(), "message": text})
    assert (found["asks_for_help"], found["emergency_type"], found["severity"], found["people"]) == (True, kind, severity, people)


@pytest.mark.parametrize("text", ["Felt the shaking, nobody injured here", "Schools are closed tomorrow", "Thank you to all volunteers"])
def test_triage_leaves_other_messages_alone(text):
    assert not TriageAgent().process({**state(), "message": text})["asks_for_help"]


def test_a_message_becomes_a_request_only_through_an_official(client, db, gov, flood, plans, as_role):
    text = "3 people injured near Town Hall, please help"
    body = {"channel": "SMS", "messages": [text, text + "!", "Schools are closed tomorrow"]}
    assert client.post("/api/messages", json=body, headers=as_role("citizen")).status_code == 403
    assert client.post("/api/messages", json=body, headers=gov).status_code == 201
    news, twin, first = client.get("/api/messages", headers=gov).json()
    assert first["draft"]["place"]["name"] == "near Town Hall" and twin["draft"]["same_as"] == first["id"]
    assert db.scalar(select(SOSRequest.id)) is None
    draft = first["draft"]
    request = {"lat": draft["place"]["lat"], "lon": draft["place"]["lon"], "note": text,
               **{k: draft[k] for k in ("emergency_type", "severity", "people")}}
    assert client.post(f"/api/messages/{first['id']}/request", json=request, headers=gov).status_code == 201
    assert client.post(f"/api/messages/{first['id']}/request", json=request, headers=gov).status_code == 409
    decide(client, gov, plans()[0])
    assert "Official response" in client.get("/api/messages", headers=gov).json()[2]["replies"][0]
    assert client.post(f"/api/messages/{twin['id']}/dismiss", headers=gov).json()["status"] == "DISMISSED"
    assert client.post(f"/api/messages/{news['id']}/dismiss?to_news=true", headers=gov).json()["status"] == "SENT_TO_NEWS"
    assert client.get("/api/news", headers=gov).json()[0]["content"] == "Schools are closed tomorrow"


def test_coordinates_outside_the_map_are_ignored(client, gov):
    client.post("/api/messages", json={"channel": "SMS", "messages": ["Help, trapped at 28.6139, 77.2090"]}, headers=gov)
    assert client.get("/api/messages", headers=gov).json()[0]["draft"]["place"] is None


def test_old_message_text_is_deleted(client, db, gov):
    client.post("/api/messages", json={"channel": "SMS", "messages": ["Help, 2 people trapped", "Another one"]}, headers=gov)
    client.post("/api/messages/1/dismiss", headers=gov)
    db.execute(update(PublicMessage).values(created_at=now() - timedelta(days=60)))
    db.commit()
    privacy.anonymise_old_requests(db)
    assert [m["content"] for m in client.get("/api/messages", headers=gov).json()] == ["Another one", ""]


# ---------- closed roads ----------

def test_routes_avoid_a_closed_road_and_say_when_there_is_no_other():
    a, b = (17.70, 83.24), (17.70, 83.28)
    straight = route(a, b, [])
    closure = {"lat": 17.70, "lon": 83.255, "radius_km": 0.1}
    around = route(a, b, [], [closure])
    assert crosses(straight["path"], [closure]) and not crosses(around["path"], [closure])
    assert around["distance_km"] > straight["distance_km"] and not around["closed"]
    ring = [{"lat": b[0] + dy, "lon": b[1] + dx, "radius_km": 0.1} for dy, dx in ((0, .005), (0, -.005), (.005, 0))]
    assert route(a, b, [], ring)["closed"]


def test_a_new_closure_reroutes_people_who_are_on_their_way(client, db, gov, citizen, flood, send_sos, plans):
    send_sos(emergency_type="EVACUATION", severity="MEDIUM", people=2)
    decide(client, gov, plans()[0])
    [mine] = client.get("/api/sos", headers=citizen).json()
    [way] = mine["directions"]
    middle = way["path"][len(way["path"]) // 2]
    before = db.scalars(select(Shelter.occupancy).order_by(Shelter.id)).all()
    closed = client.post("/api/closures", json={"lat": middle[0], "lon": middle[1], "reason": "Fallen tree"}, headers=gov)
    assert closed.status_code == 201
    [rec] = plans("REDIRECT")
    assert not crosses(rec["content"]["shelter_route"]["path"], [closed.json()])
    decide(client, gov, rec)
    message = client.get("/api/alerts", headers=citizen).json()[0]["message"]
    assert "closed" in message and "danger zone" not in message
    [mine] = client.get("/api/sos", headers=citizen).json()
    assert mine["directions"][0]["path"] == rec["content"]["shelter_route"]["path"] and plans("REDIRECT") == []
    assert sum(db.scalars(select(Shelter.occupancy)).all()) == sum(before), "places are moved, not lost"


def test_closures_need_a_road_and_an_official(client, gov, citizen):
    body = {"lat": 17.7050, "lon": 83.2450, "reason": "x"}  # the middle of a block
    assert client.post("/api/closures", json=body, headers=gov).status_code == 422
    assert client.post("/api/closures", json={**body, "lat": 17.70}, headers=citizen).status_code == 403
    made = client.post("/api/closures", json={**body, "lat": 17.70}, headers=gov).json()
    assert client.post(f"/api/closures/{made['id']}/reopen", headers=gov).json()["status"] == "REOPENED"
    assert client.post(f"/api/closures/{made['id']}/reopen", headers=gov).status_code == 409


# ---------- supplies ----------

def test_the_forecast_counts_people_and_time():
    shelters = [dict(id=1, name="S", lat=17.8, lon=83.4, capacity=99, occupancy=40, water_l=600, counted_at=now() - timedelta(hours=12))]
    hospitals = [{**hospital(1, 17.8, 83.4), "fuel_l": 1000, "fuel_per_day": 0, "kits_per_day": 5, "counted_at": None}]
    found = ResourceAgent().process({"zones": [], "hospitals": hospitals, "shelters": shelters})
    water = found["forecast"][0]
    assert (water["item"], water["left"], water["hours_left"]) == ("water", 300, 12)
    assert found["orders"] == [{"place_type": "SHELTER", "place_id": 1, "place": "S", "item": "water", "unit": "litres",
                                "hours_left": 12, "amount": 1800}]
    assert found["forecast"][-1]["hours_left"] is None


def test_restocking_is_recommended_ordered_and_delivered(client, db, gov, as_role, plans):
    assert plans("RESTOCK") == []
    client.put("/api/shelters/2", json={"capacity": 14, "occupancy": 14, "water_l": 100}, headers=gov)
    [rec] = plans("RESTOCK")
    assert rec["content"]["orders"][0]["place"] == "Town Hall"
    decide(client, gov, rec)
    assert plans("RESTOCK") == [], "do not ask again while the order is on its way"
    [order] = client.get("/api/supplies", headers=gov).json()["orders"]
    assert client.post(f"/api/supplies/orders/{order['id']}/delivered", headers=as_role("citizen")).status_code == 403
    assert client.post(f"/api/supplies/orders/{order['id']}/delivered", headers=as_role("medical")).status_code == 200
    assert client.post(f"/api/supplies/orders/{order['id']}/delivered", headers=gov).status_code == 409
    db.expire_all()
    assert db.get(Shelter, 2).water_l == pytest.approx(100 + order["amount"], abs=1) and plans("RESTOCK") == []


def test_kits_that_arrive_are_added(client, db, gov, as_role, plans):
    numbers = {"available_beds": 5, "icu_capacity": 1, "ambulances": 2, "medical_kits": 6, "kits_per_day": 10}
    client.put("/api/hospitals/3", json=numbers, headers=as_role("medical"))
    decide(client, gov, plans("RESTOCK")[0])
    order = db.scalars(select(RestockOrder)).one()
    client.post(f"/api/supplies/orders/{order.id}/delivered", headers=gov)
    assert db.get(Hospital, 3).medical_kits == 6 + 30


# ---------- what-if, report, field orders, CAP ----------

def test_what_if_predicts_losses_and_saves_nothing(client, db, gov, flood, send_sos, plans, citizen):
    send_sos(severity="MEDIUM", people=2, lat=17.742, lon=83.264)
    before, count = plans(), len(db.scalars(select(AuditLog.id)).all())
    url = f"/api/disasters/{flood['id']}/what-if"
    same = client.post(url, json={}, headers=gov).json()
    assert same["shelters_lost"] == [] and same["plans_changed"] == [] and same["severity"][0] == same["severity"][1]
    worse = client.post(url, json={"radius_km": 3.4, "water_level_m": 3}, headers=gov).json()
    assert {"name": "Town Hall", "people": 6} in worse["shelters_lost"] and worse["people_to_move"] >= 6
    assert worse["severity"][1] == "HIGH" and worse["road_km_in_zone"][1] > worse["road_km_in_zone"][0]
    assert worse["next_at_risk"] == sorted(worse["next_at_risk"], key=lambda r: r["km_from_edge"])
    assert plans() == before and len(db.scalars(select(AuditLog.id)).all()) == count
    assert client.post(url, json={}, headers=citizen).status_code == 403
    assert client.post("/api/disasters/99/what-if", json={}, headers=gov).status_code == 404


def test_the_report_covers_the_situation(client, gov, flood, send_sos, plans, as_role):
    assert client.get("/api/report", headers=as_role("news")).status_code == 403
    send_sos()
    decide(client, gov, plans()[0])
    report = client.get("/api/report", headers=gov).json()
    text = json.dumps(report["sections"])
    assert "1 response is on the way, covering 3 people" in text and "Riverbank School: inside a danger zone" in text
    assert report["performance"]["approved"] == 1 and report["performance"]["requests_planned"] == 1


def test_teams_and_hospitals_see_their_orders(client, as_role, gov, citizen, flood, send_sos, plans):
    send_sos()
    assert client.get("/api/field-orders", headers=gov).json() == []
    decide(client, gov, plans()[0])
    [order] = client.get("/api/field-orders", headers=as_role("medical")).json()
    assert "Boat" in order["team"] and order["hospital"]["icu"] and order["shelter_people"] == 2
    assert client.get("/api/field-orders", headers=citizen).status_code == 403


def test_public_alerts_export_as_cap(client, gov, flood, send_sos, plans, as_role):
    client.patch(f"/api/disasters/{flood['id']}", json={"water_level_m": 3, "radius_km": 3}, headers=gov)
    decide(client, gov, plans("DISASTER_ASSESSMENT")[0])
    alert = client.get("/api/alerts", headers=gov).json()[0]
    answer = client.get(f"/api/alerts/{alert['id']}/cap", headers=gov)
    root, ns = ET.fromstring(answer.content), {"c": "urn:oasis:names:tc:emergency:cap:1.2"}
    assert root.find("c:status", ns).text == "Test" and root.find("c:sent", ns).text.endswith("-00:00")
    assert root.find("c:info/c:severity", ns).text == "Severe"
    assert root.find("c:info/c:area/c:circle", ns).text == "17.735,83.275 3.0"
    send_sos()
    decide(client, gov, plans()[0])
    private = client.get("/api/alerts", headers=gov).json()[0]
    assert client.get(f"/api/alerts/{private['id']}/cap", headers=gov).status_code == 409
    assert client.get(f"/api/alerts/{alert['id']}/cap", headers=as_role("news")).status_code == 403


def test_boats_are_kept_for_water_unless_they_are_much_nearer():
    for road_lat, chosen in ((17.75, "Road"), (17.85, "Boat")):  # the boat is close by, the road team 2 or 13 km away
        teams = [dict(id=1, name="Road", lat=road_lat, lon=83.272, has_boat=False, status="AVAILABLE"),
                 dict(id=2, name="Boat", lat=17.734, lon=83.272, has_boat=True, status="AVAILABLE")]
        assert RescueAgent().process(state(zones=[], teams=teams))["team"]["name"] == chosen


def test_an_official_can_leave_out_the_shelter(client, gov, flood, send_sos, plans):
    send_sos(emergency_type="EVACUATION", severity="LOW")
    client.post(f"/api/recommendations/{plans()[0]['id']}/change", json={"shelter": 0}, headers=gov)
    plan = plans()[0]["content"]
    assert plan["shelter"] is None and plan["team"] and plan["chosen_by_official"] == ["no_shelter"]


def test_a_patient_in_a_danger_zone_is_not_left_there(client, gov, flood, send_sos, plans):
    send_sos(severity="LOW", people=1)
    client.post(f"/api/recommendations/{plans()[0]['id']}/change", json={"hospital": 0}, headers=gov)
    assert plans()[0]["content"]["shelter_people"] == 1


# ---------- ending a test ----------

def begin(client, gov, events):
    client.post("/api/simulations", json={"seconds_per_step": 0 if events is None else 0.05}, headers=gov)
    give_up = time.monotonic() + 30  # a busy Windows machine needs more than the 2 seconds this takes elsewhere
    while time.monotonic() < give_up:
        run = client.get("/api/simulations/latest", headers=gov).json()
        if run["status"] != "RUNNING" or len(run["events"]) >= (events or 999):
            return run
        time.sleep(0.02)
    raise AssertionError("The test did not get that far")


@pytest.mark.parametrize("events", [4, None])
def test_a_test_can_be_ended_while_it_runs_or_afterwards(client, db, gov, plans, events):
    assert client.post("/api/simulations/end", headers=gov).status_code == 409
    begin(client, gov, events)
    if plans():
        decide(client, gov, plans()[0])
    assert client.post("/api/simulations/end", headers=gov).json() == {"numbers_restored": True, "requests_kept": 0}
    now_ = client.get("/api/situation", headers=gov).json()
    assert now_["disasters"] == [] and now_["closures"] == [] and all(t["status"] == "AVAILABLE" for t in now_["teams"])
    assert {h["name"]: h["available_beds"] for h in now_["hospitals"]} == {h[0]: h[3] for h in scenario.HOSPITALS}
    assert client.get("/api/recommendations?status=PENDING", headers=gov).json() == [] and not [s for s in client.get("/api/sos", headers=gov).json() if s["status"] in ("RECEIVED", "UNDER_REVIEW", "DISPATCHED")]
    run = client.get("/api/simulations/latest", headers=gov).json()
    assert run["status"] == ("STOPPED" if events else "FINISHED")
    time.sleep(0.2)
    assert len(client.get("/api/simulations/latest", headers=gov).json()["events"]) == len(run["events"]), "no event after the end"
    assert begin(client, gov, None)["status"] == "FINISHED", "a new test can start"


def test_ending_a_test_keeps_real_work(client, db, gov, plans, send_sos):
    begin(client, gov, None)
    body = {"type": "FLOOD", "severity": "LOW", "lat": 17.70, "lon": 83.20, "radius_km": 0.5, "water_level_m": 1}
    real = client.post("/api/disasters", json=body, headers=gov).json()
    mine = send_sos(lat=17.70, lon=83.20, emergency_type="TRAPPED").json()["id"]
    beds = client.put(f"/api/shelters/{db.scalars(select(Shelter.id)).first()}", json={"capacity": 77, "occupancy": 5}, headers=gov)
    assert beds.status_code == 200
    test_plan = next(p for p in plans() if p["sos_request_id"] != mine)
    decide(client, gov, test_plan)
    assert client.post("/api/simulations/end", headers=gov).json() == {"numbers_restored": False, "requests_kept": 1}
    now_ = client.get("/api/situation", headers=gov).json()
    assert [d["id"] for d in now_["disasters"]] == [real["id"]] and now_["shelters"][0]["capacity"] == 77
    assert all(t["status"] == "AVAILABLE" for t in now_["teams"])
    assert [p["sos_request_id"] for p in plans()] == [mine]


def test_only_an_official_can_end_a_test(client, citizen):
    assert client.post("/api/simulations/end", headers=citizen).status_code == 403
