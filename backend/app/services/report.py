"""The situation report for decision-makers (project objective 3), and the numbers that show how the system performs."""
import json
from collections import Counter
from datetime import timedelta
from statistics import median

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.tables import Alert, AuditLog, PublicMessage, Recommendation, RestockOrder, SOSRequest, now
from app.services import supplies, workflow
from app.services.geo import in_flood
from app.services.workflow import in_utc


def strength(zone: dict) -> str:
    if zone["type"] == "EARTHQUAKE":
        return f"magnitude {zone['magnitude']}, "
    return f"water {zone['water_level_m']} m, " if zone["type"] in ("FLOOD", "CYCLONE") else ""


def performance(db: Session, hours: int = 24) -> dict:
    """How fast and how well plans were made and decided (Review 1 evaluation measures)."""
    since = now() - timedelta(hours=hours)
    plans = db.execute(select(SOSRequest.id, SOSRequest.submitted_at, Recommendation).join(
        Recommendation, Recommendation.sos_request_id == SOSRequest.id).where(
        Recommendation.kind == "SOS_RESPONSE", Recommendation.status != "INPUT", SOSRequest.submitted_at > since)
        .order_by(Recommendation.id)).all()
    first: dict[int, float] = {}
    decided, gaps, status = [], 0, Counter()
    for sos_id, sent, rec in plans:
        first.setdefault(sos_id, (in_utc(rec.created_at) - in_utc(sent)).total_seconds())
        status[rec.status] += 1
        if rec.status in ("APPROVED", "REJECTED"):
            decided.append((in_utc(rec.decided_at) - in_utc(sent)).total_seconds())
        if rec.status == "APPROVED" and json.loads(rec.content)["gaps"]:
            gaps += 1
    changed = db.scalar(select(func.count()).select_from(AuditLog).where(AuditLog.action == "PLAN_CHANGED", AuditLog.timestamp > since))
    return {"hours": hours, "requests_planned": len(first), "median_plan_seconds": round(median(first.values()), 2) if first else None,
            "median_decision_seconds": round(median(decided)) if decided else None, "approved": status["APPROVED"],
            "rejected": status["REJECTED"], "approved_with_gaps": gaps, "changed_by_official": changed,
            "replaced_by_agents": status["SUPERSEDED"]}


LISTED = 20


def _more(rows: list) -> list[str]:
    return [f"And {len(rows) - LISTED} more."] if len(rows) > LISTED else []


def _s(n: int, one: str, many: str) -> str:
    return f"{n} {one if n == 1 else many}"


def build(db: Session) -> dict:
    state, brief = workflow.shared_state(db), workflow.overview(db)["brief"]
    requests = list(db.scalars(select(SOSRequest).where(SOSRequest.status.in_((*workflow.OPEN_SOS, "DISPATCHED")))))
    waiting, sent = [r for r in requests if r.status != "DISPATCHED"], [r for r in requests if r.status == "DISPATCHED"]

    def unsafe(row):
        return in_flood((row["lat"], row["lon"]), state["zones"])
    numbers = performance(db)
    alerts = db.scalars(select(Alert).where(Alert.recipient_user_id.is_(None), Alert.issued_at > now() - timedelta(hours=24))
                        .order_by(Alert.id.desc()).limit(5))
    messages = db.scalar(select(func.count()).select_from(PublicMessage).where(PublicMessage.status == "NEW"))
    ordered = db.scalars(select(RestockOrder).where(RestockOrder.status == "ORDERED").order_by(RestockOrder.id))
    free = sum(t["status"] == "AVAILABLE" for t in state["teams"])
    sections = [
        ("Disasters", [f"{z['type'].capitalize()} #{z['id']}{' (test data)' if z['simulated'] else ''}: {z['severity'].lower()} severity, "
                       + (f"{strength(z)}radius {z['radius_km']} km." if z["area_known"] else "danger area not marked yet.")
                       + ("" if z["confirmed"] else " Found automatically, not confirmed by an official.") for z in state["disasters"]] or ["No active disaster."]),
        ("What matters now", [line["text"] for line in brief] or ["Nothing is waiting for a decision."]),
        ("Requests", [f"{_s(len(waiting), 'request waits', 'requests wait')} for a decision, covering {sum(r.people for r in waiting)} people.",
                      f"{_s(len(sent), 'response is', 'responses are')} on the way, covering {sum(r.people for r in sent)} people.",
                      *([f"{_s(messages, 'public message has', 'public messages have')} not been handled."] if messages else [])]),
        ("Rescue teams", [f"{free} of {len(state['teams'])} teams are free: "
                          f"{', '.join(t['name'] for t in state['teams'] if t['status'] == 'AVAILABLE') if free <= LISTED else 'too many to list'}."]),
        ("Hospitals", [f"{h['name']}: {'inside a danger zone, not used. ' if unsafe(h) else ''}free beds {h['available_beds']}, free ICU beds {h['icu_capacity']}, "
                       f"free ambulances {h['ambulances']}, medical kits {h['medical_kits']}." for h in state["hospitals"][:LISTED]] + _more(state["hospitals"])),
        ("Shelters", [f"{s['name']}: {'inside a danger zone, not used. ' if unsafe(s) else ''}{s['occupancy']} people inside, "
                      f"{s['capacity'] - s['occupancy']} of {s['capacity']} places free." for s in state["shelters"][:LISTED]] + _more(state["shelters"])),
        ("Supplies that run out first", [f"{f['item'].capitalize()} at {f['place']}: {f['left']} {f['unit']} left, about {f['hours_left']} hours."
                                         for f in supplies.forecast(state)[:4] if f["hours_left"] is not None]
         + [f"On order: {o.amount} {supplies.UNITS[o.item]} for {o.place}." for o in ordered]),
        ("Closed roads", [f"{c['reason']} ({c['lat']:.4f}, {c['lon']:.4f})" for c in state["closures"]] or ["None reported."]),
        ("Public alerts in the last 24 hours", [a.message for a in alerts] or ["None."]),
        ("How fast we work, last 24 hours", [
            "No requests yet." if not numbers["requests_planned"] else
            f"The agents planned {_s(numbers['requests_planned'], 'request', 'requests')}, usually in {numbers['median_plan_seconds']} seconds.",
            f"Officials approved {numbers['approved']}, rejected {numbers['rejected']} and changed {_s(numbers['changed_by_official'], 'plan', 'plans')}."
            + (f" The usual wait for a decision was {numbers['median_decision_seconds']} seconds." if numbers["median_decision_seconds"] is not None else ""),
            f"{_s(numbers['approved_with_gaps'], 'plan was', 'plans were')} approved with a known gap."])]
    return {"made_at": now(), "sections": [{"title": title, "lines": lines} for title, lines in sections], "performance": numbers}
