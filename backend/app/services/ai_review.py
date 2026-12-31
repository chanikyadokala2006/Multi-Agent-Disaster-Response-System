"""Runs the AI team in the background, so an official never waits for it.

The rules make a plan at once. The AI team then reviews it, most urgent first. Its choices are checked by
the rules and may replace the plan. Without a key, or if the AI service fails, the rules' plan stays.
"""
import json
import logging
import re
import threading

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.agents import reasoning
from app.agents.llm import BadAnswer, ModelDown
from app.agents.reasoning import LEVELS, ReasoningTeam
from app.config import settings
from app.db import SessionLocal
from app.models.tables import AIReview, NewsReport, PublicMessage, SOSRequest, now
from app.services import workflow
from app.services.realtime import hub

log = logging.getLogger(__name__)
MAX_REVIEWS = 3      # per request, so changing conditions cannot use up a free plan
MAX_NEWS_WAITING = 5  # only the newest reports are read
MAX_MESSAGES_WAITING = 10
team = ReasoningTeam()
_stop = threading.Event()
_status = {"state": "idle", "message": "", "sos_id": None}


def status(db: Session) -> dict:
    tired = db.scalars(select(AIReview.sos_request_id).where(AIReview.sos_request_id.is_not(None))
                       .group_by(AIReview.sos_request_id).having(func.count() >= MAX_REVIEWS))
    return {"enabled": settings.AI_ENABLED, "service": settings.AI_NAME if settings.AI_ENABLED else None,
            **_status, "finished_with": list(tired)}


def _set(state: str, message: str = "", sos_id: int | None = None) -> None:
    new = {"state": state, "message": message, "sos_id": sos_id}
    if new != _status:
        _status.update(new)
        hub.publish("ai", workflow.GOV)


def _count(db: Session, **where) -> int:
    return db.scalar(select(func.count()).select_from(AIReview).filter_by(**where))


def choices_of(answers: dict) -> dict:
    """Only the parts of the answers that a plan can use. 0 means that nothing was suitable."""
    found = {}
    for agent, fields in (("RescueAgent", ("team_id", "priority")), ("MedicalAgent", ("needs_hospital", "hospital_id")),
                          ("EvacuationAgent", ("shelter_id",)), ("ResourceAgent", ("kit_from_id",))):
        found.update({f: answers[agent][f] for f in fields if agent in answers and answers[agent].get(f)})
    return found


def differences(before: dict, after: dict) -> list[str]:
    """What the AI team changed, compared with the rules alone."""
    lines = []
    if before["priority"] != after["priority"]:
        lines.append(f"Priority {after['priority'].lower()} instead of {before['priority'].lower()}")
    for key, label in (("team", "Team"), ("hospital", "Hospital"), ("shelter", "Shelter"), ("kit_from", "Supplies from")):
        old, new = (p[key]["name"] if p[key] else "none" for p in (before, after))
        if old != new:
            lines.append(f"{label}: {new} instead of {old}")
    return lines


def refused(choices: dict, plan: dict, state: dict) -> list[str]:
    """Choices of the AI team that the safety rules did not allow."""
    lines = []
    for field, key, rows in (("team_id", "team", "teams"), ("hospital_id", "hospital", "hospitals"),
                             ("shelter_id", "shelter", "shelters"), ("kit_from_id", "kit_from", "hospitals")):
        wanted = choices.get(field)
        if not wanted or (field == "kit_from_id" and plan[key] is None) or (plan[key] and plan[key]["id"] == wanted):
            continue
        row = next((r for r in state[rows] if r["id"] == wanted), {"name": "An unknown place"})
        spare = key == "team" and row.get("has_boat") and row["status"] == "AVAILABLE" and plan["team"]
        lines.append(f"{row['name']} was suggested but not used, because " + (
            "this place needs no boat and a road team can go" if spare else "it is not free, not safe or not needed"))
    if "priority" in choices and LEVELS.index(choices["priority"]) < LEVELS.index(plan["priority"]):
        lines.append(f"A lower priority ({choices['priority'].lower()}) was suggested but not used")
    return lines


def in_words(plan: dict) -> str:
    """The plan as the coordinator agent reads it before it writes its advice."""
    parts = [f"send {plan['team']['name']}" if plan["team"] else "no team is free"]
    if plan["ambulance_from"]:
        parts.append(f"send an ambulance from {plan['ambulance_from']['name']}")
    parts.append(f"reserve a bed at {plan['hospital']['name']}" if plan["hospital"] else "no hospital")
    if plan["shelter"]:
        parts.append(f"{plan['shelter_people']} people go to {plan['shelter']['name']}")
    if plan["kit_from"]:
        parts.append(f"send a medical kit from {plan['kit_from']['name']}")
    return "; ".join(parts) + "."


def disagreements(answers: dict, plan: dict) -> list[dict]:
    """Help that the plan sends although an agent said it is not needed. The rules never let the AI take help away."""
    lines = []
    medical, evacuation = answers.get("MedicalAgent", {}), answers.get("EvacuationAgent", {})
    if plan["hospital"] and medical.get("needs_hospital") is False:
        lines.append({"about": "hospital", "text": "The AI medical agent thinks that no hospital is needed. The plan still includes one"
                      + (" and an ambulance" if plan["ambulance_from"] else "") + ", because only you may take help away."})
    if plan["shelter"] and evacuation.get("shelter_id") == 0:
        lines.append({"about": "shelter", "text": "The AI evacuation agent chose no shelter. The plan still includes one, because only you may take help away."})
    return lines


NAME = re.compile(r"\b(?:[A-Z]\w+ )+(?:Team(?: \d+)?|Hospital|School|Hall|Campus|Stadium|Shelter)\b")


def names_fit(text: str, plan: dict) -> bool:
    """False if the text names a team or place that is not in the plan, such as an invented "Medical Team"."""
    known = [plan[k]["name"] for k in ("team", "ambulance_from", "hospital", "shelter", "kit_from") if plan[k]]
    return all(any(name in found for name in known) for found in NAME.findall(text))


def _next_sos(db: Session) -> SOSRequest | None:
    waiting = [(json.loads(r.content), r.sos_request_id) for r in workflow.pending(db, kind="SOS_RESPONSE")]
    for plan, sos_id in sorted(waiting, key=lambda w: (-w[0]["score"], w[1])):
        if not plan.get("ai") and not plan.get("chosen_by_official") and _count(db, sos_request_id=sos_id) < MAX_REVIEWS:
            return db.get(SOSRequest, sos_id)
    return None


def _open(db: Session, *status) -> list[dict]:
    return [workflow.as_dict(s) for s in db.scalars(select(SOSRequest).where(SOSRequest.status.in_(status)).order_by(SOSRequest.id))]


def review_sos() -> bool:
    """Review the most urgent plan the AI team has not seen. Returns False if there is none."""
    with workflow.LOCK, SessionLocal() as db:
        sos = _next_sos(db)
        if not sos:
            return False
        sos_id, facts = sos.id, workflow.as_dict(sos)
        state = {**workflow.shared_state(db), "sos": facts, "waiting": _open(db, *workflow.OPEN_SOS)}
    state["plan"] = lambda answers: in_words(workflow.coordinator.orchestrate(
        "SOS_RESPONSE", {**state, "sos": {**facts, "ai": choices_of(answers)}}))
    _set("working", sos_id=sos_id)
    failure, result = "", {"agents": {}}
    try:
        result = team.review(state)  # slow, so the lock is not held
    except BadAnswer as error:
        failure = str(error)
    with workflow.LOCK, SessionLocal() as db:
        sos = db.get(SOSRequest, sos_id)
        review = AIReview(sos_request_id=sos_id, model=settings.AI_NAME, status="FAILED" if failure else "DONE")
        if failure:
            review.content = json.dumps({"error": failure})
        else:
            fresh, choices = workflow.shared_state(db), choices_of(result["agents"])
            facts = workflow.as_dict(sos)
            plain = workflow.coordinator.orchestrate("SOS_RESPONSE", {**fresh, "sos": facts})
            plan = workflow.coordinator.orchestrate("SOS_RESPONSE", {**fresh, "sos": {**facts, "ai": choices}})
            review.content = json.dumps({
                "choices": choices, "basis": workflow.basis(plan), "ai": {
                    "service": settings.AI_NAME, "summary": result["summary"] if names_fit(result["summary"], plan) else "",
                    "disagrees": disagreements(result["agents"], plan), "changed": differences(plain, plan),
                    "refused": refused(choices, plan, fresh),
                    "agents": {n: {k: a[k] for k in ("question", "tools", "reason")} for n, a in result["agents"].items()}}})
        db.add(review)
        workflow.audit(db, "AI_REVIEW_FAILED" if failure else "AI_REVIEW", {
            "sos_request_id": sos_id, "model": settings.AI_NAME,
            **({"error": failure} if failure else {"changed": json.loads(review.content)["ai"]["changed"],
                                                   "refused": json.loads(review.content)["ai"]["refused"],
                                                   "disagrees": json.loads(review.content)["ai"]["disagrees"]})})
        db.flush()
        if sos.status in workflow.OPEN_SOS and not failure:
            workflow.plan_sos(db, sos, "The AI agents reviewed the plan")
        db.commit()
    hub.publish("recommendations", workflow.GOV)
    return True


def review_news() -> bool:
    with SessionLocal() as db:
        newest = db.scalars(select(NewsReport).where(NewsReport.verification_status.in_(("UNVERIFIED", "CORROBORATED", "DISPUTED")))
                            .order_by(NewsReport.id.desc()).limit(MAX_NEWS_WAITING)).all()
        report = next((r for r in newest if not _count(db, news_id=r.id)), None)
        if not report:
            return False
        news_id, facts, before, reasons = report.id, workflow.as_dict(report), report.verification_status, report.reasons
        state = workflow.shared_state(db)
    _set("working")
    failure = ""
    try:
        found = reasoning.check_claims(facts, state, before, reasons)
    except BadAnswer as error:
        failure = str(error)
    with SessionLocal() as db:
        report = db.get(NewsReport, news_id)
        db.add(AIReview(news_id=news_id, model=settings.AI_NAME, status="FAILED" if failure else "DONE",
                        content=json.dumps({"error": failure} if failure else found)))
        # An official's verdict always wins, and a conflict that the rules proved cannot be talked away
        if not failure and report.verification_status == before:
            if before != "DISPUTED":
                report.verification_status = found["status"]
            report.reasons = f"{reasons}; AI agent: {found['reason']}"
            workflow.audit(db, "AI_NEWS_CHECK", {"news_id": news_id, "status": report.verification_status, "said": found["status"]})
        db.commit()
    hub.publish("news")
    return True


def review_message() -> bool:
    """Read the newest public message that waits. The draft stays a draft: only an official can make it a request."""
    with SessionLocal() as db:
        waiting = db.scalars(select(PublicMessage).where(PublicMessage.status == "NEW").order_by(PublicMessage.id.desc())
                             .limit(MAX_MESSAGES_WAITING)).all()
        message = next((m for m in waiting if not _count(db, message_id=m.id)), None)
        if not message:
            return False
        message_id, content, draft = message.id, message.content, json.loads(message.draft)
        state = workflow.shared_state(db)
    _set("working")
    places = {p["name"]: p for p in state["hospitals"] + state["shelters"]}
    failure, found = "", {}
    try:
        found = reasoning.read_message(content, draft, list(places))
    except BadAnswer as error:
        failure = str(error)
    with SessionLocal() as db:
        message = db.get(PublicMessage, message_id)
        db.add(AIReview(message_id=message_id, model=settings.AI_NAME, status="FAILED" if failure else "DONE",
                        content=json.dumps({"error": failure} if failure else found)))
        if not failure and message.status == "NEW":
            place = draft["place"]
            if not place and (known := places.get(found["place_name"])):
                place = {"lat": known["lat"], "lon": known["lon"], "name": f"near {known['name']}"}
            people = min(max(found["people"], 0), 50)
            message.draft = json.dumps({
                **draft, "asks_for_help": found["asks_for_help"] or draft["asks_for_help"], "emergency_type": found["emergency_type"],
                "severity": max(found["severity"], draft["severity"], key=LEVELS.index), "people": people or draft["people"],
                "place": place, "place_words": found["place_name"], "summary": found["summary"], "read_by": settings.AI_NAME,
                "missing": [m for m in draft["missing"] if m != "kind of help" and not (m == "place" and place)
                            and not (m == "number of people" and people)]})
            workflow.audit(db, "AI_MESSAGE_READ", {"message_id": message_id, "model": settings.AI_NAME})
        db.commit()
    hub.publish("messages", workflow.GOV)
    return True


def ask(question: str) -> dict:
    if not settings.AI_ENABLED:
        raise workflow.Conflict("Questions need an AI key. The README explains how to add one.")
    with SessionLocal() as db:
        state = {**workflow.shared_state(db), "waiting": _open(db, *workflow.OPEN_SOS), "dispatched": _open(db, "DISPATCHED")}
        plans = sorted((json.loads(r.content) | {"kind": r.kind, "sos": r.sos_request_id} for r in workflow.pending(db)),
                       key=lambda p: -p.get("score", 0))
    short = [{"kind": p["kind"], "sos": p["sos"], "priority": p.get("priority"), "not_covered": p["gaps"],
              **{k: p[k]["name"] for k in ("team", "hospital", "shelter") if p.get(k)}} for p in plans]
    return reasoning.answer_question(question, state, short)


def _loop() -> None:
    pause = 1.0
    while not _stop.wait(pause):
        try:
            busy = review_sos() or review_message() or review_news()
            _set("idle")
            pause = 0.1 if busy else 1.0
        except ModelDown as error:
            _set("error", str(error))
            pause = min(900.0, max(error.wait, 20.0, pause * 2 if pause >= 20 else 0))
        except Exception:
            log.exception("The AI review failed")
            _set("error", "The AI review stopped because of an error in this program. The rules still work.")
            pause = 60.0


def start() -> threading.Thread | None:
    if not settings.AI_ENABLED:
        return None
    _stop.clear()
    thread = threading.Thread(target=_loop, daemon=True, name="ai-review")
    thread.start()
    return thread


def stop() -> None:
    _stop.set()
