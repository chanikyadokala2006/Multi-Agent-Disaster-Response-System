import json
from functools import lru_cache
from typing import Annotated, Literal

from fastapi import APIRouter, BackgroundTasks, Depends, Header, HTTPException, Query, Request, Response
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import or_, select, text, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.agents.specialists import EvacuationAgent
from app.api import limits
from app.config import settings
from app.db import SessionLocal
from app.models.tables import (Alert, AuditLog, Disaster, Hospital, NewsReport, Recommendation, RescueTeam,
                               SOSRequest, Shelter, SimulationEvent, SimulationRun, User)
from app.security import check_password, close_session, hash_password, open_session, user_for_token
from app.services import ai_review, external, scenario, spatial, workflow
from app.services.geo import ROADS, in_area
from app.services.realtime import hub

router = APIRouter()
Severity = Literal["LOW", "MEDIUM", "HIGH", "CRITICAL"]
Count = Annotated[int, Field(ge=0, le=10000)]


def get_db():
    with SessionLocal() as db:
        yield db


Db = Annotated[Session, Depends(get_db)]


def get_token(authorization: Annotated[str, Header()] = "") -> str:
    return authorization.removeprefix("Bearer ").strip()


def current_user(db: Db, token: Annotated[str, Depends(get_token)]) -> User:
    user = user_for_token(db, token) if token else None
    if not user:
        raise HTTPException(401, "Please log in")
    return user


def role(*allowed: str):
    def check(user: Annotated[User, Depends(current_user)]) -> User:
        if user.role not in allowed:
            raise HTTPException(403, "Your role cannot do this")
        return user
    return Annotated[User, Depends(check)]


AnyUser = Annotated[User, Depends(current_user)]
Official = role("GOVERNMENT")
Medic = role("MEDICAL")
Citizen = role("CITIZEN")


class Body(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Place(Body):
    lat: float
    lon: float

    @model_validator(mode="after")
    def on_the_map(self):
        if not in_area(self.lat, self.lon):
            raise ValueError("Location is outside the simulated map area")
        return self


def found(row, what: str):
    if row is None:
        raise HTTPException(404, f"{what} not found")
    return row


def listing(db: Session, query) -> list[dict]:
    return [workflow.as_dict(r) for r in db.scalars(query)]


# ---------- health and accounts ----------

@router.get("/health")
def health(db: Db):
    db.execute(text("SELECT 1"))
    return {"status": "ok", "database": db.get_bind().dialect.name}


class Login(Body):
    email: str = Field(max_length=200)
    password: str = Field(max_length=200)


class Register(Login):
    name: str = Field(min_length=1, max_length=100)
    email: str = Field(max_length=200, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
    password: str = Field(min_length=8, max_length=200)


def signed_in(db: Session, user: User) -> dict:
    token = open_session(db, user)
    db.commit()
    return {"token": token, "name": user.name, "role": user.role}


@router.post("/auth/login")
def login(body: Login, db: Db, http: Request):
    email, address = body.email.lower(), http.client.host if http.client else ""
    if limits.blocked(email, address):
        raise HTTPException(429, "Too many wrong passwords. Try again in five minutes.")
    user = db.scalar(select(User).where(User.email == email))
    if not user or not check_password(body.password, user.password_hash):
        limits.failed(email, address)
        raise HTTPException(401, "Wrong email or password")
    limits.succeeded(email, address)
    return signed_in(db, user)


@router.post("/auth/register", status_code=201)
def register(body: Register, db: Db):
    """Public sign-up always creates a citizen, so nobody can give themselves more access."""
    user = User(name=body.name, email=body.email.lower(), role="CITIZEN", password_hash=hash_password(body.password))
    db.add(user)
    try:
        db.flush()
    except IntegrityError:
        raise HTTPException(409, "This email is already registered") from None
    workflow.audit(db, "USER_REGISTERED", {"user_id": user.id}, user)
    return signed_in(db, user)


@router.post("/auth/logout", status_code=204)
def logout(db: Db, _: AnyUser, token: Annotated[str, Depends(get_token)]):
    close_session(db, token)
    db.commit()


# ---------- shared map data ----------

@router.get("/situation")
def situation(db: Db, user: AnyUser):
    """Facilities and active disasters. Team positions are for officials and medical staff only."""
    data = {"disasters": listing(db, select(Disaster).where(Disaster.status == "ACTIVE")),
            "hospitals": listing(db, select(Hospital).order_by(Hospital.id)),
            "shelters": listing(db, select(Shelter).order_by(Shelter.id))}
    for name, table in (("hospitals", Hospital), ("shelters", Shelter)):
        flooded = spatial.flooded_ids(db, table)
        for place in data[name]:
            place["flooded"] = place["id"] in flooded
    if user.role in ("GOVERNMENT", "MEDICAL"):
        data["teams"] = listing(db, select(RescueTeam).order_by(RescueTeam.id))
    return data


@router.get("/roads")
def roads(_: AnyUser):
    """The road network that routes are calculated on, so the map can show it."""
    return Response(_roads_json(), media_type="application/json")


@lru_cache
def _roads_json() -> str:
    return json.dumps({"source": ROADS.source, "lines": [[ROADS.points[a], ROADS.points[b]] for a, b in ROADS.links]})


@router.get("/alerts")
def alerts(db: Db, user: AnyUser):
    query = select(Alert).order_by(Alert.id.desc()).limit(100)
    if user.role != "GOVERNMENT":  # NFR-12: private alerts only reach their recipient
        query = query.where(or_(Alert.recipient_user_id.is_(None), Alert.recipient_user_id == user.id))
    return listing(db, query)


@router.get("/news")
def news(db: Db, _: AnyUser):
    return listing(db, select(NewsReport).order_by(NewsReport.id.desc()).limit(100))


# ---------- citizen ----------

class NewSOS(Place):
    emergency_type: Literal["MEDICAL", "TRAPPED", "EVACUATION", "SUPPLIES"]
    severity: Severity
    people: int = Field(1, ge=1, le=50)
    note: str = Field("", max_length=500)


@router.post("/sos", status_code=201)
def submit_sos(body: NewSOS, db: Db, user: Citizen, tasks: BackgroundTasks):
    sos = workflow.submit_sos(db, user, **body.model_dump())
    tasks.add_task(workflow.analyse, SessionLocal, f"SOS {sos.id} arrived")
    return workflow.as_dict(sos)


@router.get("/sos")
def list_sos(db: Db, user: role("CITIZEN", "GOVERNMENT")):
    query = select(SOSRequest).order_by(SOSRequest.id.desc()).limit(200)
    if user.role == "CITIZEN":
        query = query.where(SOSRequest.user_id == user.id)
    return listing(db, query)


@router.get("/evacuation")
def evacuation(db: Db, _: Citizen, lat: float, lon: float, people: Annotated[int, Query(ge=1, le=50)] = 1):
    """Nearest suitable shelter and a route. This is guidance, not an official order."""
    if not in_area(lat, lon):
        raise HTTPException(422, "Location is outside the simulated map area")
    state = workflow.shared_state(db, sos={"lat": lat, "lon": lon, "people": people, "severity": "LOW",
                                           "emergency_type": "EVACUATION"})
    return EvacuationAgent().process(state)


# ---------- medical ----------

class Capacity(Body):
    available_beds: Count
    icu_capacity: Count
    ambulances: Count
    medical_kits: Count


@router.put("/hospitals/{hospital_id}")
def update_hospital(hospital_id: int, body: Capacity, db: Db, user: Medic):
    with workflow.LOCK:
        hospital = found(db.get(Hospital, hospital_id, populate_existing=True), "Hospital")
        for field, value in body.model_dump().items():
            setattr(hospital, field, value)
        workflow.audit(db, "HOSPITAL_UPDATED", {"hospital_id": hospital_id, **body.model_dump()}, user)
        db.commit()
    workflow.analyse(SessionLocal, f"{hospital.name} changed its capacity")
    hub.publish("everything")
    return workflow.as_dict(hospital)


# ---------- government ----------

class ShelterNumbers(Body):
    capacity: Count
    occupancy: Count


@router.put("/shelters/{shelter_id}")
def update_shelter(shelter_id: int, body: ShelterNumbers, db: Db, user: Official):
    if body.occupancy > body.capacity:
        raise HTTPException(422, "People inside cannot be more than the capacity")
    with workflow.LOCK:
        shelter = found(db.get(Shelter, shelter_id, populate_existing=True), "Shelter")
        shelter.capacity, shelter.occupancy = body.capacity, body.occupancy
        workflow.audit(db, "SHELTER_UPDATED", {"shelter_id": shelter_id, **body.model_dump()}, user)
        db.commit()
    workflow.analyse(SessionLocal, f"{shelter.name} changed its numbers")
    hub.publish("everything")
    return workflow.as_dict(shelter)


@router.get("/weather")
def weather(db: Db, _: Official):
    reading = external.latest_weather(db)
    return reading and workflow.as_dict(reading)


@router.post("/weather/refresh")
def refresh_weather(db: Db, user: Official):
    reading = workflow.as_dict(external.refresh_weather(db, user))
    workflow.analyse(SessionLocal, "The rain forecast was updated")
    hub.publish("everything")
    return reading


@router.post("/news/refresh")
def refresh_news(db: Db, user: Official):
    result = external.refresh_news(db, user)
    hub.publish("news")
    return result


class NewDisaster(Place):
    type: Literal["FLOOD", "CYCLONE", "EARTHQUAKE", "WILDFIRE"]
    severity: Severity
    radius_km: float = Field(gt=0, le=20)
    water_level_m: float = Field(0, ge=0, le=20)


class DisasterUpdate(Body):
    severity: Severity | None = None
    status: Literal["ACTIVE", "CLOSED"] | None = None
    radius_km: float | None = Field(None, gt=0, le=20)
    water_level_m: float | None = Field(None, ge=0, le=20)


@router.post("/disasters", status_code=201)
def create_disaster(body: NewDisaster, db: Db, user: Official):
    with workflow.LOCK:
        disaster = Disaster(created_by=user.id, **body.model_dump())
        db.add(disaster)
        db.flush()
        workflow.audit(db, "DISASTER_CREATED", {"disaster_id": disaster.id, **body.model_dump()}, user)
        db.commit()
    workflow.analyse(SessionLocal, f"Disaster {disaster.id} was created")
    hub.publish("everything")
    return workflow.as_dict(disaster)


@router.patch("/disasters/{disaster_id}")
def update_disaster(disaster_id: int, body: DisasterUpdate, db: Db, user: Official):
    changes = body.model_dump(exclude_none=True)
    with workflow.LOCK:
        disaster = found(db.get(Disaster, disaster_id, populate_existing=True), "Disaster")
        for field, value in changes.items():
            setattr(disaster, field, value)
        if disaster.status == "CLOSED":
            db.execute(update(Recommendation).where(Recommendation.disaster_id == disaster_id,
                                                    Recommendation.status == "PENDING").values(status="SUPERSEDED"))
        workflow.audit(db, "DISASTER_UPDATED", {"disaster_id": disaster_id, **changes}, user)
        db.commit()
    workflow.analyse(SessionLocal, f"Disaster {disaster_id} was updated")
    hub.publish("everything")
    return workflow.as_dict(disaster)


@router.get("/overview")
def overview(db: Db, _: Official):
    return workflow.overview(db)


@router.get("/ai/status")
def ai_status(db: Db, _: Official):
    return ai_review.status(db)


@router.get("/ai/enabled")
def ai_enabled(_: AnyUser):
    """Citizens are told when an outside AI service reads what they write."""
    return {"enabled": settings.AI_ENABLED, "service": settings.AI_NAME}


class Question(Body):
    question: str = Field(min_length=2, max_length=500)


@router.post("/ai/ask")
def ask_agents(body: Question, _: Official):
    return ai_review.ask(body.question)


@router.get("/recommendations")
def recommendations(db: Db, _: Official, status: Literal["PENDING", "APPROVED", "REJECTED", "SUPERSEDED"] = "PENDING"):
    rows = listing(db, select(Recommendation).where(Recommendation.status == status)
                   .order_by(Recommendation.id.desc()).limit(200))
    for row in rows:
        row["content"] = json.loads(row["content"])
    return sorted(rows, key=lambda r: -r["content"].get("score", 0)) if status == "PENDING" else rows


@router.get("/recommendations/{rec_id}/agents")
def agent_findings(rec_id: int, db: Db, _: Official):
    rows = db.scalars(select(Recommendation).where(Recommendation.parent_id == rec_id).order_by(Recommendation.id))
    return {r.agent_name: json.loads(r.content) for r in rows}


class Decision(Body):
    approve: bool
    note: str = Field("", max_length=500)
    accept_gaps: bool = False


@router.post("/recommendations/{rec_id}/decision")
def decide(rec_id: int, body: Decision, db: Db, user: Official):
    if not body.approve and not body.note:
        raise HTTPException(422, "Please give a reason for the rejection")
    return workflow.decide(db, user, rec_id, body.approve, body.note, body.accept_gaps)


@router.post("/sos/{sos_id}/resolve")
def resolve(sos_id: int, db: Db, user: Official):
    return workflow.as_dict(workflow.resolve_sos(db, user, sos_id))


class NewReport(Body):
    source: str = Field(min_length=1, max_length=100)
    content: str = Field(min_length=1, max_length=2000)


@router.post("/news", status_code=201)
def add_news(body: NewReport, db: Db, user: Official):
    disaster_id = db.scalar(select(Disaster.id).where(Disaster.status == "ACTIVE").order_by(Disaster.id.desc()).limit(1))
    report = NewsReport(disaster_id=disaster_id, **body.model_dump())
    db.add(report)
    db.flush()
    workflow.audit(db, "NEWS_ADDED", {"news_id": report.id}, user)
    workflow.check_news(db, report)
    db.commit()
    hub.publish("news")
    return workflow.as_dict(report)


class NewsVerdict(Body):
    status: Literal["VERIFIED", "FALSE"]


@router.post("/news/{news_id}/verdict")
def news_verdict(news_id: int, body: NewsVerdict, db: Db, user: Official):
    report = found(db.get(NewsReport, news_id), "News report")
    report.verification_status = body.status
    workflow.audit(db, "NEWS_VERDICT", {"news_id": news_id, "status": body.status}, user)
    db.commit()
    hub.publish("news")
    return workflow.as_dict(report)


@router.get("/audit")
def audit_trail(db: Db, _: Official, limit: Annotated[int, Query(ge=1, le=1000)] = 200):
    rows = db.execute(select(AuditLog, User.name).outerjoin(User, User.id == AuditLog.user_id)
                      .order_by(AuditLog.id.desc()).limit(limit))
    return [{**workflow.as_dict(entry), "who": name or "System / agents"} for entry, name in rows]


class StartSimulation(Body):
    seconds_per_step: float = Field(4, ge=0, le=60)


@router.post("/simulations", status_code=201)
def start_simulation(body: StartSimulation, db: Db, user: Official):
    return workflow.as_dict(scenario.start(db, user, body.seconds_per_step))


@router.get("/simulations/latest")
def latest_simulation(db: Db, _: Official):
    run = db.scalar(select(SimulationRun).order_by(SimulationRun.id.desc()).limit(1))
    if not run:
        return None
    events = listing(db, select(SimulationEvent).where(SimulationEvent.run_id == run.id).order_by(SimulationEvent.id))
    return {**workflow.as_dict(run), "events": events, "total_events": len(scenario.TIMELINE)}
