"""What would happen if a disaster grew? (project objective 5) Reads everything, changes nothing."""
import json

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.tables import Disaster, SOSRequest
from app.services import workflow
from app.services.geo import ROADS, _flooded_lengths, circles_of, in_flood, km


def _picture(db: Session, state: dict, disaster_id: int) -> dict:
    zones = state["zones"]

    def inside(rows):
        return {r["id"] for r in rows if in_flood((r["lat"], r["lon"]), zones)}
    open_sos = list(db.scalars(select(SOSRequest).where(SOSRequest.status.in_(workflow.OPEN_SOS)).order_by(SOSRequest.id)))
    plans = {s.id: workflow.coordinator.orchestrate("SOS_RESPONSE", {**state, "sos": workflow.sos_facts(db, s)}) for s in open_sos}
    zone = next(z for z in zones if z["id"] == disaster_id)
    mine = [workflow.as_dict(s) for s in open_sos if s.disaster_id == disaster_id]
    severity = workflow.coordinator.orchestrate("DISASTER_ASSESSMENT", {**state, "disaster": zone, "open_sos": mine})
    return {"zone": zone, "hospitals": inside(state["hospitals"]), "shelters": inside(state["shelters"]), "plans": plans,
            "severity": severity["findings"]["AssessmentAgent"].get("severity", zone["severity"]),
            "road_km": sum(_flooded_lengths(circles_of(zones)))}


def _key(plan: dict) -> dict:
    return {k: v for k, v in workflow.decision_key(plan).items() if k != "routes"}


def grow(db: Session, disaster_id: int, changes: dict) -> dict:
    state = workflow.shared_state(db)
    if not any(z["id"] == disaster_id for z in state["zones"]):
        raise LookupError("Active disaster not found")
    before = _picture(db, state, disaster_id)
    later = {**state, "zones": [{**z, **changes} if z["id"] == disaster_id else z for z in state["zones"]]}
    after = _picture(db, later, disaster_id)
    lost_hospitals = [h for h in state["hospitals"] if h["id"] in after["hospitals"] - before["hospitals"]]
    lost_shelters = [s for s in state["shelters"] if s["id"] in after["shelters"] - before["shelters"]]
    safe_shelters = [s for s in state["shelters"] if s["id"] not in after["shelters"]]
    moving = sum(s["occupancy"] for s in lost_shelters)
    room = sum(s["capacity"] - s["occupancy"] for s in safe_shelters)
    on_the_way = [sos.id for sos in db.scalars(select(SOSRequest).where(SOSRequest.status == "DISPATCHED").order_by(SOSRequest.id))
                  for at in [workflow.destination(db, sos)]
                  if any(at[p] and at[p]["id"] in after[f"{p}s"] - before[f"{p}s"] for p in ("hospital", "shelter"))]
    centre, radius = (after["zone"]["lat"], after["zone"]["lon"]), after["zone"]["radius_km"]
    edge = sorted(((round(km(centre, (r["lat"], r["lon"])) - radius, 2), r["name"]) for r in state["hospitals"] + safe_shelters
                   if not in_flood((r["lat"], r["lon"]), later["zones"])))
    return {
        "severity": [before["severity"], after["severity"]],
        "hospitals_lost": [{"name": h["name"], "free_beds": h["available_beds"], "free_icu_beds": h["icu_capacity"]} for h in lost_hospitals],
        "shelters_lost": [{"name": s["name"], "people": s["occupancy"]} for s in lost_shelters],
        "people_to_move": moving, "safe_places_free": room, "places_missing": max(0, moving - room),
        "road_km_in_zone": [round(before["road_km"], 1), round(after["road_km"], 1)], "road_km_total": round(sum(ROADS.lengths), 1),
        "plans_changed": [i for i, plan in after["plans"].items() if _key(plan) != _key(before["plans"][i])],
        "new_gaps": [{"sos_request_id": i, "gaps": gaps} for i, plan in after["plans"].items()
                     if (gaps := [g for g in plan["gaps"] if g not in before["plans"][i]["gaps"]])],
        "approved_to_move": on_the_way,
        "next_at_risk": [{"name": name, "km_from_edge": distance} for distance, name in edge[:3]]}
