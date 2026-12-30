import time
from concurrent.futures import ThreadPoolExecutor

import pytest
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from app.models.tables import Alert, AuditLog, Hospital, Recommendation, RescueTeam, SOSRequest, Shelter, User
from app.services import scenario, workflow


def count(db, table):
    return db.scalar(select(func.count()).select_from(table))


def decide(client, gov, rec, approve=True, **extra):
    body = {"approve": approve, "note": "checked", **extra}
    return client.post(f"/api/recommendations/{rec['id']}/decision", json=body, headers=gov)


def test_full_flow_from_sos_to_official_alert(client, db, gov, citizen, flood, send_sos, plans):
    assert send_sos().status_code == 201
    [rec] = plans()
    assert count(db, Alert) == 0, "nothing is official before approval"
    before = db.get(Hospital, rec["content"]["hospital"]["id"]).icu_capacity

    assert decide(client, gov, rec).status_code == 200
    db.expire_all()
    [alert] = client.get("/api/alerts", headers=citizen).json()
    assert alert["authorized_by"] == db.scalar(select(User.id).where(User.role == "GOVERNMENT"))
    assert rec["content"]["shelter"]["name"] in alert["message"]
    assert client.get("/api/sos", headers=citizen).json()[0]["status"] == "DISPATCHED"
    assert db.get(Hospital, rec["content"]["hospital"]["id"]).icu_capacity == before - 1
    assert db.get(RescueTeam, rec["content"]["team"]["id"]).status == "DEPLOYED"
    actions = list(db.scalars(select(AuditLog.action).order_by(AuditLog.id)))
    wanted = ["SOS_SUBMITTED", "RECOMMENDATION_CREATED", "RECOMMENDATION_APPROVED", "ALERT_ISSUED"]
    assert [a for a in actions if a in wanted][-4:] == wanted


def test_rejection_creates_no_alert_and_uses_nothing(client, db, gov, flood, send_sos, plans):
    send_sos()
    [rec] = plans()
    places = db.scalar(select(func.sum(Shelter.occupancy)))
    assert client.post(f"/api/recommendations/{rec['id']}/decision", json={"approve": False}, headers=gov).status_code == 422
    assert decide(client, gov, rec, approve=False).status_code == 200
    db.expire_all()
    assert count(db, Alert) == 0
    assert db.scalar(select(func.sum(Shelter.occupancy))) == places
    assert db.scalar(select(SOSRequest.status)) == "REJECTED"
    assert db.scalar(select(AuditLog).where(AuditLog.action == "RECOMMENDATION_REJECTED")).user_id


@pytest.mark.parametrize("who", ["citizen", "medical", "news"])
def test_only_government_can_decide(client, as_role, db, flood, send_sos, plans, who):
    send_sos()
    [rec] = plans()
    assert decide(client, as_role(who), rec).status_code == 403
    assert count(db, Alert) == 0


def test_service_layer_also_refuses_non_officials(db, flood, send_sos, plans):
    send_sos()
    medic = db.scalar(select(User).where(User.role == "MEDICAL"))
    with pytest.raises(PermissionError):
        workflow.decide(db, medic, plans()[0]["id"], True)


def test_database_refuses_an_alert_without_an_official(db, flood, send_sos, plans):
    send_sos()
    db.add(Alert(recommendation_id=plans()[0]["id"], message="x", authorized_by=None))
    with pytest.raises(IntegrityError):
        db.commit()


def test_two_simultaneous_approvals_issue_one_alert(client, db, gov, flood, send_sos, plans):
    send_sos()
    [rec] = plans()
    with ThreadPoolExecutor(8) as pool:
        codes = sorted(pool.map(lambda _: decide(client, gov, rec).status_code, range(8)))
    assert codes == [200] + [409] * 7
    assert count(db, Alert) == 1


def test_an_approval_replans_others_that_wanted_the_same_team(client, db, gov, flood, send_sos, plans):
    for _ in range(4):
        send_sos()
    teams = set()
    for _ in range(3):
        rec = next(r for r in plans() if not r["content"]["gaps"] or r["content"]["team"])
        assert decide(client, gov, rec, accept_gaps=True).status_code == 200
        teams.add(rec["content"]["team"]["id"])
    assert len(teams) == 3, "each boat is sent once"
    [last] = plans()
    assert last["content"]["team"] is None
    assert decide(client, gov, last).status_code == 409, "gaps must be accepted on purpose"


def test_flood_growth_replaces_a_plan_and_the_old_one_cannot_be_approved(client, gov, flood, send_sos, plans):
    send_sos(lat=17.752, lon=83.265, severity="MEDIUM", emergency_type="EVACUATION")
    [old] = plans()
    client.patch(f"/api/disasters/{flood['id']}", json={"radius_km": 2.8}, headers=gov)
    [new] = plans()
    assert new["id"] != old["id"] and new["content"]["needs_boat"]
    assert decide(client, gov, old).status_code == 409


def test_resolving_frees_the_team(client, db, gov, flood, send_sos, plans):
    sos = send_sos().json()
    [rec] = plans()
    decide(client, gov, rec)
    assert client.post(f"/api/sos/{sos['id']}/resolve", headers=gov).status_code == 200
    assert client.post(f"/api/sos/{sos['id']}/resolve", headers=gov).status_code == 409
    assert set(db.scalars(select(RescueTeam.status))) == {"AVAILABLE"}


@pytest.fixture
def rising(client, gov, flood):
    client.patch(f"/api/disasters/{flood['id']}", json={"radius_km": 3, "water_level_m": 3}, headers=gov)


def wait_for_simulation(client, gov):
    for _ in range(200):
        run = client.get("/api/simulations/latest", headers=gov).json()
        if run["status"] != "RUNNING":
            return run
        time.sleep(0.1)
    raise AssertionError("The simulation did not finish")


def test_severity_change_is_public_only_after_approval(client, db, gov, as_role, rising, plans):
    [rec] = plans("DISASTER_ASSESSMENT")
    viewer = as_role("news")
    assert client.get("/api/alerts", headers=viewer).json() == []
    decide(client, gov, rec)
    assert rec["content"]["severity"] in client.get("/api/alerts", headers=viewer).json()[0]["message"]


def test_a_rejected_assessment_is_not_asked_again(client, gov, rising, send_sos, plans):
    decide(client, gov, plans("DISASTER_ASSESSMENT")[0], approve=False)
    send_sos(severity="LOW", emergency_type="SUPPLIES")  # makes the agents plan again
    assert plans("DISASTER_ASSESSMENT") == []


def test_reallocation_moves_stock_only_after_approval(client, db, gov, flood, plans):
    [rec] = plans("REALLOCATION")
    move = rec["content"]["transfers"][0]
    before = {h.id: getattr(h, move["item"]) for h in db.scalars(select(Hospital))}
    assert decide(client, gov, rec).status_code == 200
    db.expire_all()
    after = {h.id: getattr(h, move["item"]) for h in db.scalars(select(Hospital))}
    assert after[move["to_id"]] == before[move["to_id"]] + move["amount"]
    assert sum(after.values()) == sum(before.values())


def test_agent_crash_keeps_the_request_and_restart_recovers_it(db, flood, send_sos, plans, monkeypatch):
    def crash(*_):
        raise RuntimeError("boom")
    with monkeypatch.context() as patch:
        patch.setattr(workflow.coordinator, "orchestrate", crash)
        assert send_sos().status_code == 201
    assert db.scalar(select(SOSRequest.status)) == "RECEIVED" and plans() == []
    scenario.recover(db)
    assert len(plans()) == 1


def test_every_agent_finding_is_stored_under_the_combined_plan(client, db, gov, flood, send_sos, plans):
    send_sos()
    [rec] = plans()
    found = client.get(f"/api/recommendations/{rec['id']}/agents", headers=gov).json()
    assert set(found) == {"RescueAgent", "MedicalAgent", "EvacuationAgent", "ResourceAgent"}
    part = db.scalar(select(Recommendation).where(Recommendation.parent_id == rec["id"]))
    assert decide(client, gov, {"id": part.id}).status_code == 404
    assert rec["content"]["inputs"]["hospitals"]


def test_simulation_runs_to_the_end_without_deciding_anything(client, db, gov):
    assert client.post("/api/simulations", json={"seconds_per_step": 0}, headers=gov).status_code == 201
    run = wait_for_simulation(client, gov)
    assert run["status"] == "FINISHED" and len(run["events"]) == len(scenario.FLOOD_TIMELINE)
    assert count(db, Alert) == 0
    sos = sum(step[1] == "sos" for step in scenario.FLOOD_TIMELINE)
    assert db.scalar(select(func.count()).where(SOSRequest.status == "UNDER_REVIEW")) == sos
    assert client.post("/api/simulations", json={"seconds_per_step": 0}, headers=gov).status_code == 201
    wait_for_simulation(client, gov)


def test_simulation_refuses_to_reset_a_real_disaster(client, gov, flood):
    assert client.post("/api/simulations", json={}, headers=gov).status_code == 409
