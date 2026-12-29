"""The response workflow: save, analyse, wait for an official, then act.

Only `decide` creates an Alert, and it needs a government user. Agents only return findings.
All changes that affect planning run under one lock, so this app must run as one process.
"""
import json
import logging
import threading

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.agents.coordinator import CoordinatorAgent
from app.models.tables import (Alert, AuditLog, Disaster, Hospital, NewsReport, Recommendation, RescueTeam,
                               SOSRequest, Shelter, User, now)
from app.services.geo import km
from app.services.realtime import hub

log = logging.getLogger(__name__)
LOCK = threading.RLock()
coordinator = CoordinatorAgent()
OPEN_SOS = ("RECEIVED", "UNDER_REVIEW")
GOV = {"GOVERNMENT"}


class Conflict(Exception):
    """The request clashes with the current state. The message is shown to the user."""


def as_dict(row) -> dict:
    return {c.name: getattr(row, c.name) for c in row.__table__.columns}


def audit(db: Session, action: str, details: dict | str, user: User | None = None) -> None:
    text = details if isinstance(details, str) else json.dumps(details, default=str)
    db.add(AuditLog(user_id=user and user.id, action=action, details=text))


# ---------- shared state and planning ----------

def shared_state(db: Session, **extra) -> dict:
    """One consistent picture of the situation, given to every agent."""
    rows = {name: [as_dict(r) for r in db.scalars(select(table).order_by(table.id))]
            for name, table in (("hospitals", Hospital), ("shelters", Shelter), ("teams", RescueTeam))}
    zones = [as_dict(d) for d in db.scalars(select(Disaster).where(Disaster.status == "ACTIVE"))]
    return {**rows, "zones": zones, **extra}


def pending(db: Session, **where) -> list[Recommendation]:
    query = select(Recommendation).where(Recommendation.status == "PENDING").filter_by(**where)
    return list(db.scalars(query.order_by(Recommendation.id)))


def decision_key(plan: dict) -> dict:
    """The parts of a plan an official is deciding on. Counts that only inform are left out."""
    if "team" not in plan:
        return {k: plan.get(k) for k in ("severity", "transfers", "flooded_facilities")}

    def ident(name):
        return plan[name] and plan[name]["id"]
    return {**{k: ident(k) for k in ("team", "hospital", "ambulance_from", "shelter", "kit_from")},
            "priority": plan["priority"], "gaps": plan["gaps"], "needs_boat": plan["needs_boat"],
            "routes": [plan[r] and plan[r]["path"] for r in ("hospital_route", "shelter_route")],
            "bed": plan["hospital"] and plan["hospital"]["bed_field"]}


def save_plan(db: Session, kind: str, plan: dict, reason: str, sos_id=None, disaster_id=None) -> Recommendation | None:
    """Store a new pending plan, replacing an older pending one if the decision changed."""
    old = pending(db, kind=kind, sos_request_id=sos_id, disaster_id=disaster_id)
    if old and decision_key(json.loads(old[-1].content)) == decision_key(plan):
        return None
    if sos_id is None:  # do not ask again for something the official has just turned down
        last = db.scalar(select(Recommendation).where(Recommendation.status.in_(("APPROVED", "REJECTED")))
                         .filter_by(kind=kind, disaster_id=disaster_id).order_by(Recommendation.decided_at.desc()).limit(1))
        if last and last.status == "REJECTED" and decision_key(json.loads(last.content)) == decision_key(plan):
            return None
    for rec in old:
        rec.status = "SUPERSEDED"
    findings = plan.pop("findings")
    combined = Recommendation(kind=kind, sos_request_id=sos_id, disaster_id=disaster_id, status="PENDING",
                              agent_name="CoordinatorAgent", content=json.dumps(plan))
    db.add(combined)
    db.flush()
    for name, finding in findings.items():
        db.add(Recommendation(kind=kind, sos_request_id=sos_id, disaster_id=disaster_id, status="INPUT",
                              agent_name=name, content=json.dumps(finding), parent_id=combined.id))
    audit(db, "RECOMMENDATION_REPLACED" if old else "RECOMMENDATION_CREATED",
          {"recommendation_id": combined.id, "kind": kind, "sos_request_id": sos_id, "disaster_id": disaster_id,
           "replaces": [r.id for r in old], "reason": reason, "agents": sorted(findings)})
    return combined


def plan_sos(db: Session, sos: SOSRequest, reason: str, state: dict | None = None) -> None:
    state = state or shared_state(db)
    plan = coordinator.orchestrate("SOS_RESPONSE", {**state, "sos": as_dict(sos)})
    # What the agents saw, so a decision can be traced later (NFR-09)
    plan["inputs"] = {
        "sos": {k: getattr(sos, k) for k in ("id", "lat", "lon", "emergency_type", "severity", "people")},
        "flood_zones": [{k: z[k] for k in ("id", "radius_km", "water_level_m")} for z in state["zones"]],
        "hospitals": {h["name"]: [h["available_beds"], h["icu_capacity"], h["ambulances"], h["medical_kits"]]
                      for h in state["hospitals"]},
        "shelters": {s["name"]: [s["occupancy"], s["capacity"]] for s in state["shelters"]}}
    save_plan(db, "SOS_RESPONSE", plan, reason, sos_id=sos.id)
    if sos.status == "RECEIVED":
        sos.status = "UNDER_REVIEW"


def replan(db: Session, reason: str) -> None:
    """Event-driven re-planning: refresh every undecided plan after conditions change."""
    db.flush()
    state = shared_state(db)
    open_sos = list(db.scalars(select(SOSRequest).where(SOSRequest.status.in_(OPEN_SOS)).order_by(SOSRequest.id)))
    for sos in open_sos:
        plan_sos(db, sos, reason, state)
    for zone in state["zones"]:
        mine = [as_dict(s) for s in open_sos if s.disaster_id == zone["id"]]
        found = coordinator.orchestrate("DISASTER_ASSESSMENT", {**state, "disaster": zone, "open_sos": mine})
        advice = found["findings"]["AssessmentAgent"]
        if advice.get("severity") and advice["severity"] != zone["severity"]:
            save_plan(db, "DISASTER_ASSESSMENT", {**advice, "findings": found["findings"]}, reason,
                      disaster_id=zone["id"])
        else:
            drop(db, "DISASTER_ASSESSMENT", zone["id"])
    found = coordinator.orchestrate("REALLOCATION", state)
    advice = found["findings"]["ResourceAgent"]
    if advice.get("transfers"):
        save_plan(db, "REALLOCATION", {**advice, "findings": found["findings"]}, reason)
    else:
        drop(db, "REALLOCATION", None)


def drop(db: Session, kind: str, disaster_id: int | None) -> None:
    for rec in pending(db, kind=kind, disaster_id=disaster_id):
        rec.status = "SUPERSEDED"
        audit(db, "RECOMMENDATION_WITHDRAWN", {"recommendation_id": rec.id, "kind": kind, "reason": "No longer needed"})


# ---------- events ----------

def submit_sos(db: Session, user: User, **fields) -> SOSRequest:
    """Step 2 of the sequence diagram: save first, so an agent failure cannot lose the request."""
    active = db.scalars(select(Disaster).where(Disaster.status == "ACTIVE")).all()
    here = (fields["lat"], fields["lon"])
    nearest = min(active, key=lambda d: km(here, (d.lat, d.lon)), default=None)
    sos = SOSRequest(user_id=user.id, disaster_id=nearest and nearest.id, **fields)
    db.add(sos)
    db.flush()
    audit(db, "SOS_SUBMITTED", {"sos_request_id": sos.id, "type": sos.emergency_type, "severity": sos.severity}, user)
    db.commit()
    hub.publish("sos", GOV, {user.id})
    return sos


def analyse(session_factory, reason: str) -> None:
    """Step 3 onwards. Runs after the citizen has been answered."""
    try:
        with LOCK, session_factory() as db:
            replan(db, reason)
            db.commit()
        hub.publish("recommendations", GOV)
    except Exception:
        log.exception("Analysis failed; the request stays saved and is retried on the next event or restart")


def check_news(db: Session, report: NewsReport) -> None:
    disaster = db.get(Disaster, report.disaster_id) if report.disaster_id else None
    state = shared_state(db, news=as_dict(report), disaster=disaster and as_dict(disaster))
    found = coordinator.orchestrate("NEWS_CHECK", state)["findings"]["NewsAgent"]
    report.verification_status = found.get("status", "UNVERIFIED")
    report.reasons = "; ".join(found.get("reasons", found["gaps"]))
    audit(db, "NEWS_CHECKED", {"news_id": report.id, "status": report.verification_status, "agent": "NewsAgent"})


# ---------- the human decision ----------

def _take(db: Session, table, row_id: int, field: str, amount: int = 1) -> None:
    column = getattr(table, field)
    done = db.execute(update(table).where(table.id == row_id, column >= amount).values({field: column - amount}))
    if done.rowcount != 1:
        raise Conflict("A resource in this plan has just been used. The agents are making a new plan.")


def _apply_sos(db: Session, rec: Recommendation, plan: dict) -> tuple[str, int]:
    sos = db.get(SOSRequest, rec.sos_request_id)
    lines = []
    if plan["team"]:
        done = db.execute(update(RescueTeam).where(RescueTeam.id == plan["team"]["id"],
                                                   RescueTeam.status == "AVAILABLE").values(status="DEPLOYED"))
        if done.rowcount != 1:
            raise Conflict("The rescue team in this plan has just been sent elsewhere. A new plan is being made.")
        lines.append(f"{plan['team']['name']} has been sent to you.")
    if plan["ambulance_from"]:
        _take(db, Hospital, plan["ambulance_from"]["id"], "ambulances")
        lines.append(f"An ambulance is coming from {plan['ambulance_from']['name']}.")
    if plan["hospital"]:
        _take(db, Hospital, plan["hospital"]["id"], plan["hospital"]["bed_field"])
        lines.append(f"A bed is reserved at {plan['hospital']['name']}.")
    if plan["shelter"]:
        people = plan["shelter_people"]
        done = db.execute(update(Shelter).where(
            Shelter.id == plan["shelter"]["id"], Shelter.capacity - Shelter.occupancy >= people
        ).values(occupancy=Shelter.occupancy + people))
        if done.rowcount != 1:
            raise Conflict("The shelter in this plan has just filled up. A new plan is being made.")
        way = plan["shelter_route"]
        lines.append(f"{people} place(s) held at {plan['shelter']['name']}, {way['distance_km']} km away.")
        lines.append("Part of the route is flooded. Wait for the rescue boat, do not cross water on your own."
                     if way["flooded_km"] else "The recommended route is on your map.")
    if plan["kit_from"]:
        _take(db, Hospital, plan["kit_from"]["id"], "medical_kits")
        lines.append(f"A supply kit is coming from {plan['kit_from']['name']}.")
    if not lines:
        raise Conflict("This plan has nothing to send. Free a team or add capacity first.")
    sos.status = "DISPATCHED"
    return f"Official response to your SOS #{sos.id}. " + " ".join(lines), sos.user_id


def decide(db: Session, official: User, rec_id: int, approve: bool, note: str = "", accept_gaps: bool = False) -> dict:
    """The only path from a recommendation to an official action."""
    if official.role != "GOVERNMENT":
        raise PermissionError("Only a government official can decide")
    with LOCK:
        rec = db.get(Recommendation, rec_id, populate_existing=True)
        if not rec or rec.status == "INPUT":
            raise LookupError("Recommendation not found")
        if rec.status != "PENDING":
            raise Conflict(f"This recommendation is already {rec.status.lower()}. Please review the latest one.")
        plan = json.loads(rec.content)
        if approve and plan["gaps"] and not accept_gaps:
            raise Conflict("This plan has unmet needs. Confirm that you accept them: " + "; ".join(plan["gaps"]))
        alert = None
        try:
            rec.status = "APPROVED" if approve else "REJECTED"
            rec.approved_by, rec.decided_at, rec.decision_note = official.id, now(), note
            db.flush()
            if not approve:
                if rec.sos_request_id:
                    db.get(SOSRequest, rec.sos_request_id).status = "REJECTED"
            elif rec.kind == "SOS_RESPONSE":
                message, recipient = _apply_sos(db, rec, plan)
                alert = Alert(message=message, recipient_user_id=recipient)
            elif rec.kind == "DISASTER_ASSESSMENT":
                disaster = db.get(Disaster, rec.disaster_id)
                disaster.severity = plan["severity"]
                closed = plan["flooded_facilities"]
                alert = Alert(message=f"Official {disaster.type.lower()} alert: severity is now {disaster.severity}. "
                              f"Water level {disaster.water_level_m} m, affected radius {disaster.radius_km} km."
                              + (f" Do not travel to: {', '.join(closed)}." if closed else ""))
            else:
                for t in plan["transfers"]:
                    _take(db, Hospital, t["from_id"], t["item"], t["amount"])
                    column = getattr(Hospital, t["item"])
                    db.execute(update(Hospital).where(Hospital.id == t["to_id"])
                               .values({t["item"]: column + t["amount"]}))
            audit(db, "RECOMMENDATION_APPROVED" if approve else "RECOMMENDATION_REJECTED",
                  {"recommendation_id": rec.id, "kind": rec.kind, "sos_request_id": rec.sos_request_id,
                   "note": note, "accepted_gaps": plan["gaps"] if approve else []}, official)
            if alert:
                alert.recommendation_id, alert.authorized_by = rec.id, official.id
                db.add(alert)
                db.flush()
                audit(db, "ALERT_ISSUED", {"alert_id": alert.id, "recommendation_id": rec.id}, official)
            db.commit()
        except Conflict:
            db.rollback()
            replan(db, "A planned resource was no longer free")
            db.commit()
            raise
        # The decision is already saved; a failure here must not undo or hide it.
        result = {"id": rec_id, "status": rec.status, "alert_id": alert and alert.id}
        try:
            replan(db, f"Recommendation {rec_id} was {rec.status.lower()}")
            db.commit()
        except Exception:
            db.rollback()
            log.exception("Re-planning after a decision failed")
    hub.publish("everything")
    return result


def resolve_sos(db: Session, official: User, sos_id: int) -> SOSRequest:
    """The rescue is finished: free the team and the ambulance. Beds and shelter places stay in use."""
    with LOCK:
        sos = db.get(SOSRequest, sos_id, populate_existing=True)
        if not sos:
            raise LookupError("SOS request not found")
        if sos.status != "DISPATCHED":
            raise Conflict("Only a dispatched request can be marked resolved")
        rec = db.scalars(select(Recommendation).filter_by(sos_request_id=sos_id, status="APPROVED")).one()
        plan = json.loads(rec.content)
        if plan["team"]:
            db.get(RescueTeam, plan["team"]["id"], populate_existing=True).status = "AVAILABLE"
        if plan["ambulance_from"]:
            db.execute(update(Hospital).where(Hospital.id == plan["ambulance_from"]["id"])
                       .values(ambulances=Hospital.ambulances + 1))
        sos.status = "RESOLVED"
        audit(db, "SOS_RESOLVED", {"sos_request_id": sos_id}, official)
        replan(db, f"SOS {sos_id} was resolved")
        db.commit()
    hub.publish("everything")
    return sos
