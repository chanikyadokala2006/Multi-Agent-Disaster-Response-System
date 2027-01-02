"""The response workflow: save, analyse, wait for an official, then act.

Only `decide` creates an Alert, and it needs a government user. Agents only return findings.
All changes that affect planning run under one lock, so this app must run as one process.
"""
import json
import logging
import threading
from datetime import datetime, timedelta, timezone
from statistics import median

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.agents.coordinator import CoordinatorAgent
from app.agents.specialists import EvacuationAgent, MedicalAgent, RescueAgent, ResourceAgent, measured_level, nearest, pos, way
from app.models.tables import (AIReview, Alert, AuditLog, Disaster, Hospital, NewsReport, PublicMessage, Recommendation,
                               RescueTeam, RestockOrder, RoadClosure, SOSRequest, Shelter, User, now)
from app.services import claims, spatial, supplies
from app.services.geo import crosses, km
from app.services.realtime import hub

log = logging.getLogger(__name__)
LOCK = threading.RLock()
coordinator = CoordinatorAgent()
OPEN_SOS = ("RECEIVED", "UNDER_REVIEW")
GOV = {"GOVERNMENT"}


class Conflict(Exception):
    """The request clashes with the current state. The message is shown to the user."""


def only_mine(official: User, rec: Recommendation) -> None:
    if name := claims.other(claims.key(rec), official):
        raise Conflict(f"{name} is handling this now. Please take another one.")


def claim(db: Session, official: User, rec_id: int) -> None:
    """Mark a decision as being handled by this official. Nobody else can decide on it for two minutes."""
    rec = db.get(Recommendation, rec_id)
    if not rec or rec.status == "INPUT":
        raise LookupError("Recommendation not found")
    # The agents may have just replaced the plan. The decision is still the same one, so look for its latest plan.
    if not pending(db, kind=rec.kind, sos_request_id=rec.sos_request_id, disaster_id=rec.disaster_id):
        raise Conflict("This is already decided or no longer needed.")
    if name := claims.take(claims.key(rec), official):
        raise Conflict(f"{name} is handling this now. Please take another one.")
    hub.publish("recommendations", GOV)


def in_utc(value):
    """SQLite drops the time zone. Without it, browsers would show UTC times as local ones."""
    return value.replace(tzinfo=timezone.utc) if isinstance(value, datetime) and value.tzinfo is None else value


def as_dict(row) -> dict:
    return {c.name: in_utc(getattr(row, c.name)) for c in row.__table__.columns}


def audit(db: Session, action: str, details: dict | str, user: User | None = None) -> None:
    text = details if isinstance(details, str) else json.dumps(details, default=str)
    db.add(AuditLog(user_id=user and user.id, action=action, details=text))


# ---------- shared state and planning ----------

def shared_state(db: Session, **extra) -> dict:
    """One consistent picture of the situation, given to every agent."""
    rows = {name: [as_dict(r) for r in db.scalars(select(table).order_by(table.id))]
            for name, table in (("hospitals", Hospital), ("shelters", Shelter), ("teams", RescueTeam))}
    disasters = [as_dict(d) for d in db.scalars(select(Disaster).where(Disaster.status == "ACTIVE"))]
    zones = [d for d in disasters if d["area_known"]]
    closures = [as_dict(c) for c in db.scalars(select(RoadClosure).where(RoadClosure.status == "CLOSED"))]
    ordered = {(o.place_type, o.place_id, o.item) for o in db.scalars(select(RestockOrder).where(RestockOrder.status == "ORDERED"))}
    return {**rows, "disasters": disasters, "zones": zones, "closures": closures, "ordered": ordered, **extra}


def pending(db: Session, **where) -> list[Recommendation]:
    query = select(Recommendation).where(Recommendation.status == "PENDING").filter_by(**where)
    return list(db.scalars(query.order_by(Recommendation.id)))


def decision_key(plan: dict) -> dict:
    """The parts of a plan an official is deciding on. Counts that only inform are left out."""
    if "team" not in plan:
        return {"orders": sorted([o["place"], o["item"]] for o in plan.get("orders", [])),
                **{k: plan.get(k) for k in ("severity", "transfers", "flooded_facilities", "from_hospital", "hospital",
                                            "from_shelter", "shelter", "hospital_route", "shelter_route", "gaps")}}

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
        if plan.get("ai") and json.loads(old[-1].content).get("ai") != plan["ai"]:
            _explain(db, old[-1], plan)  # same decision, so it stays open and only gains the AI team's reasons
        return None
    if kind != "SOS_RESPONSE":  # do not ask again for something the official has just turned down
        last = db.scalar(select(Recommendation).where(Recommendation.status.in_(("APPROVED", "REJECTED")))
                         .filter_by(kind=kind, disaster_id=disaster_id, sos_request_id=sos_id)
                         .order_by(Recommendation.decided_at.desc()).limit(1))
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


def _explain(db: Session, rec: Recommendation, plan: dict) -> None:
    rec.content = json.dumps({k: v for k, v in plan.items() if k != "findings"})
    for row in db.scalars(select(Recommendation).where(Recommendation.parent_id == rec.id)):
        if row.agent_name in plan["findings"]:
            row.content = json.dumps(plan["findings"][row.agent_name])


def basis(plan: dict) -> list:
    """What the AI team's reasons depend on. If this changes, the reasons are out of date."""
    return [plan["needs_boat"], plan["gaps"], *(plan[k] and plan[k]["id"] for k in ("team", "hospital", "shelter", "kit_from"))]


def ai_review(db: Session, sos_id: int) -> dict:
    row = db.scalar(select(AIReview).where(AIReview.sos_request_id == sos_id, AIReview.status == "DONE")
                    .order_by(AIReview.id.desc()).limit(1))
    return json.loads(row.content) if row else {}


def sos_facts(db: Session, sos: SOSRequest) -> dict:
    """The request as the agents see it, with the choices of the AI team and, above those, of an official."""
    official = json.loads(sos.official_choices)
    return {**as_dict(sos), "ai": {**ai_review(db, sos.id).get("choices", {}), **official, "team_by_official": "team_id" in official}}


CHOICES = {"team": "team_id", "hospital": "hospital_id", "shelter": "shelter_id", "kit_from": "kit_from_id"}


def _open_plan(db: Session, rec_id: int) -> tuple[SOSRequest, dict]:
    rec = db.get(Recommendation, rec_id, populate_existing=True)
    if not rec or rec.status == "INPUT":
        raise LookupError("Recommendation not found")
    if rec.kind != "SOS_RESPONSE":
        raise Conflict("Only a plan for an SOS request can be changed")
    if rec.status != "PENDING":
        raise Conflict(f"This recommendation is already {rec.status.lower()}. Please review the latest one.")
    return db.get(SOSRequest, rec.sos_request_id), json.loads(rec.content)


def options(db: Session, rec_id: int) -> dict:
    """Everything an official may choose instead: free, safe and large enough, the nearest first."""
    sos, plan = _open_plan(db, rec_id)
    state = {**shared_state(db), "sos": sos_facts(db, sos)}

    def by_road(rows):
        found = [{"id": r["id"], "name": r["name"], "distance_km": path["distance_km"], "closed": path["closed"],
                  "cost": path["cost"]} for r in nearest(state, rows) for path in [way(state, r)]]
        return sorted(found, key=lambda r: r.pop("cost"))
    bed = "icu_capacity" if sos.severity == "CRITICAL" and MedicalAgent.suitable(state, "icu_capacity") else "available_beds"
    supplies_only = sos.emergency_type == "SUPPLIES"
    return {
        "team": sorted(({"id": t["id"], "name": t["name"], "distance_km": round(km(pos(state["sos"]), pos(t)), 2), "closed": False}
                        for t in RescueAgent.suitable(state)), key=lambda t: t["distance_km"]),
        "hospital": [] if supplies_only else by_road(MedicalAgent.suitable(state, bed)),
        "shelter": by_road(EvacuationAgent.suitable(state, plan["shelter_people"] or sos.people)) if sos.emergency_type != "SUPPLIES" else [],
        "kit_from": by_road(ResourceAgent.suitable(state)) if plan["kit_from"] or supplies_only else []}


def change_plan(db: Session, official: User, rec_id: int, wanted: dict[str, int]) -> dict:
    """An official picks another team or place. The same safety rules apply, and the plan still needs approval."""
    with LOCK:
        sos, plan = _open_plan(db, rec_id)
        only_mine(official, db.get(Recommendation, rec_id))
        allowed = options(db, rec_id)
        choices = json.loads(sos.official_choices)
        for part, row_id in wanted.items():
            if part in ("hospital", "shelter"):
                for old in (f"{part}_id", f"needs_{part}", f"no_{part}"):
                    choices.pop(old, None)
                if row_id == 0:  # left out: without a hospital, the team treats the person where they are
                    choices[f"no_{part}"] = True
                    continue
                choices[f"needs_{part}"] = True
            if row_id not in [row["id"] for row in allowed[part]]:
                raise Conflict("That choice is not free, not safe or too small now. Please look at the options again.")
            choices[CHOICES[part]] = row_id
        sos.official_choices = json.dumps(choices)
        audit(db, "PLAN_CHANGED", {"recommendation_id": rec_id, "sos_request_id": sos.id, "chosen": wanted,
                                   "instead_of": {part: plan[part] and plan[part]["id"] for part in wanted}}, official)
        replan(db, "An official changed the plan")
        db.commit()
        claims.take(claims.key(db.get(Recommendation, rec_id)), official)  # they need time to read the new plan
        latest = pending(db, kind="SOS_RESPONSE", sos_request_id=sos.id)[-1]
        result = {"id": latest.id}
    hub.publish("recommendations", GOV)
    return result


def plan_sos(db: Session, sos: SOSRequest, reason: str, state: dict | None = None) -> None:
    state = state or shared_state(db)
    state = {**state, "sos": sos_facts(db, sos)}
    plan = coordinator.orchestrate("SOS_RESPONSE", state)
    review = ai_review(db, sos.id)
    if review and review["basis"] == basis(plan):
        plan["ai"] = review["ai"]
    plan["chosen_by_official"] = [part for part, field in CHOICES.items()
                                  if plan[part] and plan[part]["id"] == json.loads(sos.official_choices).get(field)]
    plan["chosen_by_official"] += [k for k in ("no_hospital", "no_shelter") if json.loads(sos.official_choices).get(k)]
    # What the agents saw, so a decision can be traced later (NFR-09)
    plan["inputs"] = {
        "sos": {k: getattr(sos, k) for k in ("id", "lat", "lon", "emergency_type", "severity", "people")},
        "flood_zones": [{k: z[k] for k in ("id", "radius_km", "water_level_m")} for z in state["zones"]],
        "road_closures": [c["id"] for c in state["closures"]],
        "hospitals": {h["name"]: [h["available_beds"], h["icu_capacity"], h["ambulances"], h["medical_kits"]]
                      for h in nearest(state, state["hospitals"])},
        "shelters": {s["name"]: [s["occupancy"], s["capacity"]] for s in nearest(state, state["shelters"])}}
    save_plan(db, "SOS_RESPONSE", plan, reason, sos_id=sos.id)
    if sos.status == "RECEIVED":
        sos.status = "UNDER_REVIEW"


def destination(db: Session, sos: SOSRequest) -> dict:
    """Where a dispatched request is being sent now: its approved plan plus any approved redirects."""
    now_at: dict = {}
    for rec in db.scalars(select(Recommendation).where(
            Recommendation.sos_request_id == sos.id, Recommendation.status == "APPROVED",
            Recommendation.kind.in_(("SOS_RESPONSE", "REDIRECT"))).order_by(Recommendation.id)):
        plan = json.loads(rec.content)
        for place in ("hospital", "shelter"):
            if rec.kind == "SOS_RESPONSE":
                now_at[place], now_at[f"{place}_needed"] = plan[place], bool(plan[place])
                now_at[f"{place}_route"] = plan[f"{place}_route"]
            elif plan["moves"][place]:
                now_at[place], now_at[f"{place}_route"] = plan[place], plan[f"{place}_route"]
        if plan["shelter_people"]:
            now_at["people"] = plan["shelter_people"]
    return now_at


def plan_redirect(db: Session, sos: SOSRequest, reason: str, state: dict, flooded: dict[str, set[int]]) -> None:
    """If an approved place is now in danger, or its road is closed, recommend another. An official still decides."""
    current = destination(db, sos)
    unsafe = {p: current[f"{p}_needed"] and (current[p] is None or current[p]["id"] in flooded[p])
              for p in ("hospital", "shelter")}
    shut = {p: bool(current[p] and not unsafe[p] and current[f"{p}_route"]
                    and crosses(current[f"{p}_route"].get("path", []), state["closures"])) for p in unsafe}
    moves = {p: unsafe[p] or shut[p] for p in unsafe}
    # Its own bed and places count as free, so that the same place can be kept with a new route
    own = {**state, "sos": sos_facts(db, sos), "hospitals": [dict(h) for h in state["hospitals"]],
           "shelters": [dict(s) for s in state["shelters"]]}
    for p, rows in (("hospital", own["hospitals"]), ("shelter", own["shelters"])):
        for row in rows:
            if shut[p] and row["id"] == current[p]["id"]:
                if p == "hospital":
                    row[current[p]["bed_field"]] += 1
                else:
                    row["occupancy"] -= current.get("people", 0)
    found = coordinator.orchestrate("REDIRECT", own) if any(moves.values()) else None
    if found:
        medical, evac = found["findings"]["MedicalAgent"], found["findings"]["EvacuationAgent"]
        new = {"hospital": medical.get("hospital") if moves["hospital"] else None,
               "shelter": evac.get("shelter") if moves["shelter"] else None}
        for p, finding in (("hospital", medical), ("shelter", evac)):
            if shut[p] and (not new[p] or finding["route"]["closed"]):  # no better way, so nothing to recommend
                moves[p] = shut[p] = False
                new[p] = None
    # Nothing to say if no place is flooded, or if someone is already waiting and there is still no space
    if not found or not any(moves[p] and (current[p] or new[p]) for p in moves):
        drop(db, "REDIRECT", None, sos.id)
        return
    save_plan(db, "REDIRECT", {
        "moves": moves, "road_closed": shut, "from_hospital": current["hospital"] if moves["hospital"] else None,
        "from_shelter": current["shelter"] if moves["shelter"] else None, **new,
        "hospital_route": medical.get("route") if new["hospital"] else None,
        "shelter_route": evac.get("route") if new["shelter"] else None,
        "shelter_people": current.get("people", 0) if moves["shelter"] else 0,
        "score": 101,  # shown before new requests: people are on their way to a dangerous place or a closed road
        "gaps": [f"No safe {p} has space" for p in moves if moves[p] and not new[p]],
        "findings": found["findings"]}, reason, sos_id=sos.id)


def replan(db: Session, reason: str) -> None:
    """Event-driven re-planning: refresh every undecided plan after conditions change."""
    from app.services import external  # here, because external imports this module
    db.flush()
    weather = external.latest_weather(db, external.WEATHER_VALID)
    state = shared_state(db, rain_24h_mm=weather and weather.rain_24h_mm)
    open_sos = list(db.scalars(select(SOSRequest).where(SOSRequest.status.in_(OPEN_SOS)).order_by(SOSRequest.id)))
    for sos in open_sos:
        plan_sos(db, sos, reason, state)
    dispatched = list(db.scalars(select(SOSRequest).where(SOSRequest.status == "DISPATCHED").order_by(SOSRequest.id)))
    if dispatched:
        flooded = {"hospital": spatial.flooded_ids(db, Hospital), "shelter": spatial.flooded_ids(db, Shelter)}
        for sos in dispatched:
            plan_redirect(db, sos, reason, state, flooded)
    for zone in state["disasters"]:
        # Until an official agrees, the detector sets the severity. Without an area or a measurement there is nothing to rate
        if not zone["confirmed"] or not (zone["area_known"] or measured_level(zone["type"], zone["measured"])):
            drop(db, "DISASTER_ASSESSMENT", zone["id"])
            continue
        mine = [as_dict(s) for s in open_sos if s.disaster_id == zone["id"]]
        found = coordinator.orchestrate("DISASTER_ASSESSMENT", {**state, "disaster": zone, "open_sos": mine})
        advice = found["findings"]["AssessmentAgent"]
        if advice.get("severity") and advice["severity"] != zone["severity"]:
            save_plan(db, "DISASTER_ASSESSMENT", {**advice, "area": [zone["lat"], zone["lon"], zone["radius_km"]], "findings": found["findings"]}, reason,
                      disaster_id=zone["id"])
        else:
            drop(db, "DISASTER_ASSESSMENT", zone["id"])
    found = coordinator.orchestrate("REALLOCATION", state)
    advice = found["findings"]["ResourceAgent"]
    if advice.get("transfers"):
        plan = {k: advice[k] for k in ("shortages", "transfers", "gaps")}
        save_plan(db, "REALLOCATION", {**plan, "findings": found["findings"]}, reason)
    else:
        drop(db, "REALLOCATION", None)
    if advice.get("orders"):
        save_plan(db, "RESTOCK", {"orders": advice["orders"], "gaps": [], "findings": {"ResourceAgent": {
            "forecast": advice["forecast"], "gaps": []}}}, reason)
    else:
        drop(db, "RESTOCK", None)


def drop(db: Session, kind: str, disaster_id: int | None, sos_id: int | None = None) -> None:
    for rec in pending(db, kind=kind, disaster_id=disaster_id, sos_request_id=sos_id):
        rec.status = "SUPERSEDED"
        audit(db, "RECOMMENDATION_WITHDRAWN", {"recommendation_id": rec.id, "kind": kind, "reason": "No longer needed"})


def overview(db: Session) -> dict:
    """What the person in charge needs at a glance, with the coordinator's short briefing."""
    state = shared_state(db)
    waiting = [{"kind": r.kind, "sos_request_id": r.sos_request_id, "content": json.loads(r.content)} for r in pending(db)]
    requests = [as_dict(s) for s in db.scalars(select(SOSRequest).where(SOSRequest.status.in_((*OPEN_SOS, "DISPATCHED"))))]
    decided = db.execute(select(SOSRequest.submitted_at, Recommendation.decided_at).join(
        Recommendation, Recommendation.sos_request_id == SOSRequest.id).where(
        Recommendation.kind == "SOS_RESPONSE", Recommendation.status.in_(("APPROVED", "REJECTED")),
        Recommendation.decided_at > now() - timedelta(hours=24))).all()
    seconds = [(in_utc(end) - in_utc(start)).total_seconds() for start, end in decided]
    messages = sum(json.loads(d)["asks_for_help"] for d in db.scalars(
        select(PublicMessage.draft).where(PublicMessage.status == "NEW")))
    return {"brief": coordinator.brief(state, waiting, requests, messages), "decided_24h": len(seconds),
            "median_decision_seconds": round(median(seconds)) if seconds else None}


# ---------- events ----------

def add_requests(db: Session, sender: User, rows: list[dict]) -> None:
    """Many requests at once, from a file. The caller saves and then starts one analysis for all."""
    for row in rows:
        sos = SOSRequest(user_id=sender.id, disaster_id=spatial.nearest_disaster_id(db, row["lat"], row["lon"]), **row)
        db.add(sos)
        db.flush()
        audit(db, "SOS_SUBMITTED", {"sos_request_id": sos.id, "type": sos.emergency_type, "severity": sos.severity, "from": "file"})


def add_news(db: Session, rows: list[dict]) -> None:
    disaster_id = db.scalar(select(Disaster.id).where(Disaster.status == "ACTIVE").order_by(Disaster.id.desc()).limit(1))
    state = shared_state(db)
    for row in rows:
        report = NewsReport(disaster_id=disaster_id, **row)
        db.add(report)
        db.flush()
        check_news(db, report, state)


def submit_sos(db: Session, user: User, **fields) -> SOSRequest:
    """Step 2 of the sequence diagram: save first, so an agent failure cannot lose the request."""
    sos = SOSRequest(user_id=user.id, disaster_id=spatial.nearest_disaster_id(db, fields["lat"], fields["lon"]), **fields)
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


def check_news(db: Session, report: NewsReport, state: dict | None = None) -> None:
    disaster = db.get(Disaster, report.disaster_id) if report.disaster_id else None
    state = {**(state or shared_state(db)), "news": as_dict(report), "disaster": as_dict(disaster) if disaster and disaster.area_known else None}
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


def _hold_places(db: Session, shelter_id: int, people: int) -> None:
    supplies.settle_shelter(db.get(Shelter, shelter_id, populate_existing=True))
    db.flush()
    done = db.execute(update(Shelter).where(Shelter.id == shelter_id, Shelter.capacity - Shelter.occupancy >= people)
                      .values(occupancy=Shelter.occupancy + people))
    if done.rowcount != 1:
        raise Conflict("The shelter in this plan has just filled up. A new plan is being made.")


def _warning(plan: dict, place: str) -> str:
    old, new = plan[f"from_{place}"], plan[place]
    if not plan.get("road_closed", {}).get(place):
        return f"Do not go to {old['name']}, it is now in the danger zone."
    if new and new["id"] == old["id"]:
        return f"A road on your way to {old['name']} is closed. Follow the new route on your map."
    return f"The road to {old['name']} is closed, do not go there."


def _apply_redirect(db: Session, rec: Recommendation, plan: dict) -> tuple[str, int]:
    sos, lines = db.get(SOSRequest, rec.sos_request_id), []
    if old := plan["from_hospital"]:
        field = getattr(Hospital, old["bed_field"])
        db.execute(update(Hospital).where(Hospital.id == old["id"]).values({old["bed_field"]: field + 1}))
        lines.append(_warning(plan, "hospital"))
    if new := plan["hospital"]:
        _take(db, Hospital, new["id"], new["bed_field"])
        if not old or old["id"] != new["id"]:
            lines.append(f"A bed is reserved at {new['name']} instead.")
    if old := plan["from_shelter"]:
        supplies.settle_shelter(db.get(Shelter, old["id"], populate_existing=True))
        db.flush()
        db.execute(update(Shelter).where(Shelter.id == old["id"], Shelter.occupancy >= plan["shelter_people"])
                   .values(occupancy=Shelter.occupancy - plan["shelter_people"]))
        lines.append(_warning(plan, "shelter"))
    if new := plan["shelter"]:
        _hold_places(db, new["id"], plan["shelter_people"])
        if not old or old["id"] != new["id"]:
            lines.append(f"{plan['shelter_people']} place(s) held at {new['name']} instead.")
    if plan["gaps"]:
        lines.append("Stay with the rescue team. A new place is being arranged.")
    return f"Official change to your SOS #{sos.id}. " + " ".join(lines), sos.user_id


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
        _hold_places(db, plan["shelter"]["id"], people)
        path = plan["shelter_route"]
        lines.append(f"{people} place(s) held at {plan['shelter']['name']}, {path['distance_km']} km away.")
        if path.get("closed"):
            lines.append("The road there is closed. Wait for the rescue team, do not set out on your own.")
        elif path["flooded_km"]:
            lines.append("Part of the route is flooded. Wait for the rescue boat, do not cross water on your own."
                         if plan["needs_boat"] else
                         "Part of the route is in the danger zone. Wait for the rescue team, do not set out on your own.")
        else:
            lines.append("The recommended route is on your map.")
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
        only_mine(official, rec)
        plan = json.loads(rec.content)
        if approve and plan["gaps"] and not accept_gaps:
            raise Conflict("This plan has unmet needs. Confirm that you accept them: " + "; ".join(plan["gaps"]))
        alert = None
        try:
            rec.status = "APPROVED" if approve else "REJECTED"
            rec.approved_by, rec.decided_at, rec.decision_note = official.id, now(), note
            db.flush()
            if not approve:
                if rec.kind == "SOS_RESPONSE":
                    db.get(SOSRequest, rec.sos_request_id).status = "REJECTED"
            elif rec.kind in ("SOS_RESPONSE", "REDIRECT"):
                message, recipient = (_apply_sos if rec.kind == "SOS_RESPONSE" else _apply_redirect)(db, rec, plan)
                alert = Alert(message=message, recipient_user_id=recipient)
            elif rec.kind == "DISASTER_ASSESSMENT":
                disaster = db.get(Disaster, rec.disaster_id)
                disaster.severity = plan["severity"]
                closed = plan["flooded_facilities"]
                strength = {"EARTHQUAKE": f"Magnitude {disaster.magnitude}, affected", "WILDFIRE": "Affected"}.get(
                    disaster.type, f"Water level {disaster.water_level_m} m, affected")
                size = f"{strength} radius {disaster.radius_km} km." if disaster.area_known else "The danger area is not known yet."
                alert = Alert(message=f"Official {disaster.type.lower()} alert: severity is now {disaster.severity}. {size}"
                              + (f" Do not travel to: {', '.join(closed)}." if closed else ""))
            elif rec.kind == "RESTOCK":
                for o in plan["orders"]:
                    db.add(RestockOrder(recommendation_id=rec.id, **{k: o[k] for k in (
                        "place_type", "place_id", "place", "item", "amount")}))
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
        claims.finish(claims.key(rec))
        result = {"id": rec_id, "status": rec.status, "alert_id": alert and alert.id}
        try:
            replan(db, f"Recommendation {rec_id} was {rec.status.lower()}")
            db.commit()
        except Exception:
            db.rollback()
            log.exception("Re-planning after a decision failed")
    hub.publish("everything")
    return result


def deliver(db: Session, user: User, order_id: int) -> RestockOrder:
    """An ordered supply has arrived, so it counts from now on."""
    with LOCK:
        order = db.get(RestockOrder, order_id, populate_existing=True)
        if not order:
            raise LookupError("Order not found")
        if order.status != "ORDERED":
            raise Conflict(f"This order is already {order.status.lower()}")
        order.status, order.delivered_at = "DELIVERED", now()
        place = db.get(Hospital if order.place_type == "HOSPITAL" else Shelter, order.place_id, populate_existing=True)
        if order.item == "water":
            supplies.settle_shelter(place)
            place.water_l += order.amount
        elif order.item == "fuel":
            place.fuel_l = supplies.left(place.fuel_l, place.fuel_per_day, place.counted_at) + order.amount
            place.counted_at = now()
        else:
            place.medical_kits += order.amount
        audit(db, "SUPPLIES_DELIVERED", {"order_id": order.id, "place": order.place, "item": order.item, "amount": order.amount}, user)
        replan(db, f"Supplies arrived at {order.place}")
        db.commit()
    hub.publish("everything")
    return order


def field_orders(db: Session) -> list[dict]:
    """What teams, hospitals and shelters have been told to do for each request in progress."""
    rows = []
    for sos in db.scalars(select(SOSRequest).where(SOSRequest.status == "DISPATCHED").order_by(SOSRequest.id)):
        plan = json.loads(db.scalars(select(Recommendation.content).filter_by(
            sos_request_id=sos.id, status="APPROVED", kind="SOS_RESPONSE")).one())
        at = destination(db, sos)
        rows.append({"sos_request_id": sos.id, "lat": sos.lat, "lon": sos.lon, "emergency_type": sos.emergency_type,
                     "severity": sos.severity, "people": sos.people, "note": sos.note, "needs_boat": plan["needs_boat"],
                     "team": plan["team"] and plan["team"]["name"],
                     "ambulance_from": plan["ambulance_from"] and plan["ambulance_from"]["name"],
                     "kit_from": plan["kit_from"] and plan["kit_from"]["name"],
                     "hospital": at["hospital"] and {"name": at["hospital"]["name"], "icu": at["hospital"]["bed_field"] == "icu_capacity"},
                     "shelter": at["shelter"] and at["shelter"]["name"], "shelter_people": at.get("people", 0)})
    return rows


def free_team(db: Session, sos_id: int) -> None:
    """The team and the ambulance of an approved plan can be sent again."""
    rec = db.scalars(select(Recommendation).filter_by(sos_request_id=sos_id, status="APPROVED", kind="SOS_RESPONSE")).one()
    plan = json.loads(rec.content)
    if plan["team"]:
        db.get(RescueTeam, plan["team"]["id"], populate_existing=True).status = "AVAILABLE"
    if plan["ambulance_from"]:
        db.execute(update(Hospital).where(Hospital.id == plan["ambulance_from"]["id"])
                   .values(ambulances=Hospital.ambulances + 1))


def resolve_sos(db: Session, official: User, sos_id: int) -> SOSRequest:
    """The rescue is finished: free the team and the ambulance. Beds and shelter places stay in use."""
    with LOCK:
        sos = db.get(SOSRequest, sos_id, populate_existing=True)
        if not sos:
            raise LookupError("SOS request not found")
        if sos.status != "DISPATCHED":
            raise Conflict("Only a dispatched request can be marked resolved")
        free_team(db, sos_id)
        sos.status = "RESOLVED"
        drop(db, "REDIRECT", None, sos_id)
        audit(db, "SOS_RESOLVED", {"sos_request_id": sos_id}, official)
        replan(db, f"SOS {sos_id} was resolved")
        db.commit()
    hub.publish("everything")
    return sos
