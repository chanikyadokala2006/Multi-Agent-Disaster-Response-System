import json
from functools import lru_cache
from typing import Annotated, Literal

from fastapi import APIRouter, BackgroundTasks, Depends, Header, HTTPException, Path, Query, Request, Response
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from sqlalchemy import or_, select, text, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.agents.specialists import EvacuationAgent
from app.api import limits
from app.config import settings
from app.db import SessionLocal
from app.models.tables import (Alert, AuditLog, Disaster, Hospital, NewsReport, Recommendation, RescueTeam,
                               RestockOrder, RoadClosure, SOSRequest, Shelter, SimulationEvent, SimulationRun, User, now)
from app.security import check_password, close_session, hash_password, open_session, remove_access, user_for_token
from app.services import ai_review, cap, claims, detector, external, importer, messages, report, scenario, spatial, supplies, whatif, workflow
from app.services.geo import AREA, OUTSIDE, ROADS, closed_links, in_area
from app.services.realtime import hub

router = APIRouter()
Severity = Literal["LOW", "MEDIUM", "HIGH", "CRITICAL"]
RowId = Annotated[int, Path(ge=1, le=2**31 - 1)]  # larger numbers do not fit in the database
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


def admin_only(user: Official) -> User:
    if not user.is_admin:
        raise HTTPException(403, "Only an admin can do this")
    return user


Admin = Annotated[User, Depends(admin_only)]
Medic = role("MEDICAL")
Citizen = role("CITIZEN")


class Body(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    @field_validator("*", mode="before")
    @classmethod
    def no_null_characters(cls, value):
        """PostgreSQL cannot store them."""
        if isinstance(value, list):
            return [cls.no_null_characters(v) for v in value]
        return value.replace("\x00", "") if isinstance(value, str) else value


class Place(Body):
    lat: float
    lon: float

    @model_validator(mode="after")
    def on_the_map(self):
        if not in_area(self.lat, self.lon):
            raise ValueError(OUTSIDE)
        return self


def found(row, what: str):
    if row is None:
        raise HTTPException(404, f"{what} not found")
    return row


def newest_disaster(db: Session) -> int | None:
    return db.scalar(select(Disaster.id).where(Disaster.status == "ACTIVE").order_by(Disaster.id.desc()).limit(1))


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
    return {"token": token, "name": user.name, "role": user.role, "admin": user.is_admin}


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
def logout(db: Db, user: AnyUser, token: Annotated[str, Depends(get_token)]):
    close_session(db, token)
    db.commit()
    if user.role == "GOVERNMENT":
        put_back(user)


# ---------- officials ----------

@router.get("/officials")
def officials(db: Db, _: Admin):
    rows = db.scalars(select(User).where(User.role == "GOVERNMENT", User.password_hash != "!").order_by(User.id))
    return [{"id": u.id, "name": u.name, "email": u.email, "admin": u.is_admin} for u in rows]


@router.post("/officials", status_code=201)
def add_official(body: Register, db: Db, admin: Admin):
    """The admin tells the new official their first password. An account whose access was removed is opened again."""
    email = body.email.lower()
    user = db.scalar(select(User).where(User.email == email))
    if user and not (user.role == "GOVERNMENT" and user.password_hash == "!"):
        raise HTTPException(409, "This email is already registered")
    if not user:
        user = User(email=email, role="GOVERNMENT")
        db.add(user)
    user.name, user.password_hash = body.name, hash_password(body.password)
    try:
        db.flush()
    except IntegrityError:
        raise HTTPException(409, "This email is already registered") from None
    workflow.audit(db, "OFFICIAL_ADDED", {"user_id": user.id, "name": user.name}, admin)
    db.commit()
    return {"id": user.id}


@router.delete("/officials/{user_id}", status_code=204)
def remove_official(user_id: RowId, db: Db, admin: Admin):
    user = db.get(User, user_id)
    if not user or user.role != "GOVERNMENT" or user.password_hash == "!":
        raise HTTPException(404, "Official not found")
    if user.id == admin.id:
        raise HTTPException(409, "You cannot remove your own access")
    remove_access(db, user)
    workflow.audit(db, "OFFICIAL_REMOVED", {"user_id": user.id, "name": user.name}, admin)
    db.commit()
    put_back(user)


def put_back(user: User) -> None:
    claims.release(user.id)
    hub.publish("recommendations", workflow.GOV)


# ---------- shared map data ----------

@router.get("/situation")
def situation(db: Db, user: AnyUser):
    """Facilities and active disasters. Team positions are for officials and medical staff only."""
    active = select(Disaster).where(Disaster.status == "ACTIVE")
    if user.role in ("CITIZEN", "NEWS"):  # the app may be wrong, so the public sees a disaster once an official agrees
        active = active.where(Disaster.confirmed)
    data = {"disasters": listing(db, active),
            "hospitals": listing(db, select(Hospital).order_by(Hospital.id)),
            "shelters": listing(db, select(Shelter).order_by(Shelter.id))}
    for name, table in (("hospitals", Hospital), ("shelters", Shelter)):
        flooded = spatial.flooded_ids(db, table)
        for place in data[name]:
            place["flooded"] = place["id"] in flooded
    data["area"] = AREA
    data["closures"] = listing(db, select(RoadClosure).where(RoadClosure.status == "CLOSED").order_by(RoadClosure.id))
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
    return listing(db, select(NewsReport).order_by(NewsReport.id.desc()).limit(500))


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
    query = select(SOSRequest).order_by(SOSRequest.id.desc()).limit(1000)
    if user.role == "CITIZEN":
        query = query.where(SOSRequest.user_id == user.id)
    rows = listing(db, query)
    for row in rows:
        row["official_choices"] = json.loads(row["official_choices"])
        if user.role == "CITIZEN" and row["status"] == "DISPATCHED":  # the way to go, for the citizen's own map
            at = workflow.destination(db, db.get(SOSRequest, row["id"]))
            row["directions"] = [{"to": at[p]["name"], "path": at[f"{p}_route"]["path"]} for p in ("shelter", "hospital")
                                 if at[p] and at[f"{p}_route"] and at[f"{p}_route"].get("path")]
    return rows


@router.get("/evacuation")
def evacuation(db: Db, _: Citizen, lat: float, lon: float, people: Annotated[int, Query(ge=1, le=50)] = 1):
    """Nearest suitable shelter and a route. This is guidance, not an official order."""
    if not in_area(lat, lon):
        raise HTTPException(422, OUTSIDE)
    state = workflow.shared_state(db, sos={"lat": lat, "lon": lon, "people": people, "severity": "LOW",
                                           "emergency_type": "EVACUATION"})
    return EvacuationAgent().process(state)


# ---------- medical ----------

class Capacity(Body):
    available_beds: Count
    icu_capacity: Count
    ambulances: Count
    medical_kits: Count
    fuel_l: float | None = Field(None, ge=0, le=100000)  # left out by older clients
    fuel_per_day: float | None = Field(None, ge=0, le=10000)
    kits_per_day: float | None = Field(None, ge=0, le=1000)


@router.put("/hospitals/{hospital_id}")
def update_hospital(hospital_id: RowId, body: Capacity, db: Db, user: Medic):
    with workflow.LOCK:
        hospital = found(db.get(Hospital, hospital_id, populate_existing=True), "Hospital")
        changes = body.model_dump(exclude_none=True)
        hospital.fuel_l = supplies.left(hospital.fuel_l, hospital.fuel_per_day, hospital.counted_at)
        hospital.counted_at = now()
        for field, value in changes.items():
            setattr(hospital, field, value)
        workflow.audit(db, "HOSPITAL_UPDATED", {"hospital_id": hospital_id, **changes}, user)
        db.commit()
    workflow.analyse(SessionLocal, f"{hospital.name} changed its capacity")
    hub.publish("everything")
    return workflow.as_dict(hospital)


# ---------- government ----------

class ShelterNumbers(Body):
    capacity: Count
    occupancy: Count
    water_l: float | None = Field(None, ge=0, le=1000000)


@router.put("/shelters/{shelter_id}")
def update_shelter(shelter_id: RowId, body: ShelterNumbers, db: Db, user: Official):
    if body.occupancy > body.capacity:
        raise HTTPException(422, "People inside cannot be more than the capacity")
    with workflow.LOCK:
        shelter = found(db.get(Shelter, shelter_id, populate_existing=True), "Shelter")
        supplies.settle_shelter(shelter)
        shelter.capacity, shelter.occupancy = body.capacity, body.occupancy
        if body.water_l is not None:
            shelter.water_l = body.water_l
        workflow.audit(db, "SHELTER_UPDATED", {"shelter_id": shelter_id, **body.model_dump(exclude_none=True)}, user)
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
    magnitude: float = Field(0, ge=0, le=10)


class DisasterUpdate(Body):
    severity: Severity | None = None
    status: Literal["ACTIVE", "CLOSED"] | None = None
    radius_km: float | None = Field(None, gt=0, le=20)
    water_level_m: float | None = Field(None, ge=0, le=20)
    magnitude: float | None = Field(None, ge=0, le=10)
    lat: float | None = None  # with lon: the centre of the danger area
    lon: float | None = None

    @model_validator(mode="after")
    def whole_place(self):
        if (self.lat is None) != (self.lon is None):
            raise ValueError("A place needs both lat and lon")
        if self.lat is not None and not in_area(self.lat, self.lon):
            raise ValueError(OUTSIDE)
        if self.lat is not None and self.radius_km is None:
            raise ValueError("A danger area needs a size")
        return self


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
def update_disaster(disaster_id: RowId, body: DisasterUpdate, db: Db, user: Official):
    changes = body.model_dump(exclude_none=True)
    with workflow.LOCK:
        disaster = found(db.get(Disaster, disaster_id, populate_existing=True), "Disaster")
        false_alarm = not disaster.confirmed and body.status == "CLOSED"
        for field, value in changes.items():
            setattr(disaster, field, value)
        disaster.confirmed = True  # an official has looked at it, so the app no longer changes its severity by itself
        disaster.area_known = disaster.area_known or body.lat is not None
        if disaster.status == "CLOSED":
            db.execute(update(Recommendation).where(Recommendation.disaster_id == disaster_id,
                                                    Recommendation.status == "PENDING").values(status="SUPERSEDED"))
        workflow.audit(db, "DISASTER_FALSE_ALARM" if false_alarm else "DISASTER_UPDATED", {"disaster_id": disaster_id, **changes}, user)
        db.commit()
    workflow.analyse(SessionLocal, f"Disaster {disaster_id} was updated")
    hub.publish("everything")
    return workflow.as_dict(disaster)


@router.get("/detection")
def detection(db: Db, _: Official):
    """What the app watches, what it has found and why."""
    return detector.overview(db)


@router.post("/detection/check")
def check_sources(db: Db, _: Official):
    """Look now, instead of waiting for the next regular check."""
    detector.check()
    return detector.overview(db)


class Growth(Body):
    radius_km: float | None = Field(None, gt=0, le=20)
    water_level_m: float | None = Field(None, ge=0, le=20)
    magnitude: float | None = Field(None, ge=0, le=10)


@router.post("/disasters/{disaster_id}/what-if")
def what_if(disaster_id: RowId, body: Growth, db: Db, _: Official):
    """Shows what a bigger disaster would do. Nothing is saved."""
    return whatif.grow(db, disaster_id, body.model_dump(exclude_none=True))


class NewClosure(Place):
    reason: str = Field(min_length=1, max_length=200)
    radius_km: float = Field(0.1, ge=0.02, le=1)


@router.post("/closures", status_code=201)
def close_road(body: NewClosure, db: Db, user: Official):
    if not closed_links(((body.lat, body.lon, body.radius_km),)):
        raise HTTPException(422, "There is no road here. Click closer to a road.")
    with workflow.LOCK:
        closure = RoadClosure(created_by=user.id, **body.model_dump())
        db.add(closure)
        db.flush()
        workflow.audit(db, "ROAD_CLOSED", {"closure_id": closure.id, **body.model_dump()}, user)
        db.commit()
    workflow.analyse(SessionLocal, f"Road closed: {closure.reason}")
    hub.publish("everything")
    return workflow.as_dict(closure)


@router.post("/closures/{closure_id}/reopen")
def reopen_road(closure_id: RowId, db: Db, user: Official):
    with workflow.LOCK:
        closure = found(db.get(RoadClosure, closure_id, populate_existing=True), "Road closure")
        if closure.status != "CLOSED":
            raise workflow.Conflict("This road is already open")
        closure.status = "REOPENED"
        workflow.audit(db, "ROAD_REOPENED", {"closure_id": closure_id}, user)
        db.commit()
    workflow.analyse(SessionLocal, f"Road reopened: {closure.reason}")
    hub.publish("everything")
    return workflow.as_dict(closure)


# ---------- files ----------

Kind = Literal["hospitals", "shelters", "teams", "disasters", "closures", "requests", "messages", "news"]


async def uploaded(request: Request, _: Official) -> bytes:
    """The file is the whole body. Reading stops as soon as it is too large."""
    data = bytearray()
    async for part in request.stream():
        data += part
        if len(data) > importer.MAX_BYTES:
            raise HTTPException(413, "The file is larger than 5 MB. Split it and try again.")
    return bytes(data)


@router.get("/import")
def import_guide(db: Db, _: Official):
    return {"kinds": importer.guide(), "places": importer.counts(db)}


@router.get("/import/{kind}/file")
def import_example(kind: Kind, db: Db, _: Official):
    return Response(importer.download(db, kind), media_type="text/csv; charset=utf-8")


@router.post("/import/{kind}/check")
def check_file(kind: Kind, db: Db, data: Annotated[bytes, Depends(uploaded)], filename: Annotated[str, Query(max_length=255)]):
    """Shows what would be saved and what is wrong. Nothing is saved."""
    return importer.check(db, kind, data, filename)[0]


@router.post("/import/{kind}", status_code=201)
def import_file(kind: Kind, db: Db, user: Official, data: Annotated[bytes, Depends(uploaded)],
                filename: Annotated[str, Query(max_length=255)], tasks: BackgroundTasks, replace: bool = False, skip_bad: bool = False):
    result = importer.save(db, user, kind, data, filename, replace, skip_bad)
    hub.publish("everything")
    if kind not in ("messages", "news"):
        tasks.add_task(_plan_again, f"{result['saved']} {kind} were added from a file")
    return result


@router.post("/import-sample", status_code=204)
def restore_sample(db: Db, user: Official, tasks: BackgroundTasks):
    importer.restore_sample(db, user)
    hub.publish("everything")
    tasks.add_task(_plan_again, "The sample data was restored")


def _plan_again(reason: str) -> None:
    workflow.analyse(SessionLocal, reason)
    hub.publish("everything")


@router.get("/report")
def situation_report(db: Db, _: Official):
    return report.build(db)


@router.get("/alerts/{alert_id}/cap")
def cap_file(alert_id: RowId, db: Db, _: Official):
    return Response(cap.to_xml(db, alert_id), media_type="application/cap+xml", headers={
        "Content-Disposition": f'attachment; filename="alert-{alert_id}.cap.xml"'})


# ---------- supplies and field orders ----------

@router.get("/supplies")
def supply_forecast(db: Db, _: role("GOVERNMENT", "MEDICAL")):
    return {"forecast": supplies.forecast(workflow.shared_state(db)),
            "orders": listing(db, select(RestockOrder).where(RestockOrder.status == "ORDERED").order_by(RestockOrder.id))}


@router.post("/supplies/orders/{order_id}/delivered")
def delivered(order_id: RowId, db: Db, user: role("GOVERNMENT", "MEDICAL")):
    return workflow.as_dict(workflow.deliver(db, user, order_id))


@router.get("/field-orders")
def field_orders(db: Db, _: role("GOVERNMENT", "MEDICAL")):
    return workflow.field_orders(db)


# ---------- public messages ----------

class NewMessages(Body):
    channel: Literal["SMS", "CALL", "SOCIAL_MEDIA"]
    messages: list[Annotated[str, Field(min_length=1, max_length=1000)]] = Field(min_length=1, max_length=50)


@router.post("/messages", status_code=201)
def add_messages(body: NewMessages, db: Db, user: Official):
    rows = [messages.add(db, body.channel, text).id for text in body.messages]
    workflow.audit(db, "MESSAGES_ADDED", {"message_ids": rows}, user)
    db.commit()
    hub.publish("messages", workflow.GOV)
    return {"ids": rows}


@router.get("/messages")
def list_messages(db: Db, _: Official):
    return messages.listing(db)


@router.post("/messages/{message_id}/request", status_code=201)
def message_to_request(message_id: RowId, body: NewSOS, db: Db, user: Official, tasks: BackgroundTasks):
    sos = messages.make_request(db, user, message_id, **body.model_dump())
    tasks.add_task(workflow.analyse, SessionLocal, f"SOS {sos.id} arrived from a public message")
    hub.publish("messages", workflow.GOV)
    return workflow.as_dict(sos)


@router.post("/messages/{message_id}/dismiss")
def dismiss_message(message_id: RowId, db: Db, user: Official, to_news: bool = False):
    """Not a request for help. It can go to the news agent, which checks its claims."""
    with workflow.LOCK:
        message = messages.take(db, message_id)
        message.status = "SENT_TO_NEWS" if to_news else "DISMISSED"
        workflow.audit(db, "MESSAGE_" + message.status, {"message_id": message_id}, user)
        if to_news:
            news = NewsReport(disaster_id=newest_disaster(db), source=f"Public message #{message_id}", content=message.content)
            db.add(news)
            db.flush()
            workflow.check_news(db, news)
        db.commit()
    hub.publish("everything")
    return {"status": message.status}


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
def recommendations(db: Db, user: Official, status: Literal["PENDING", "APPROVED", "REJECTED", "SUPERSEDED"] = "PENDING"):
    found_rows = db.scalars(select(Recommendation).where(Recommendation.status == status)
                            .order_by(Recommendation.id.desc()).limit(1000 if status == "PENDING" else 200))
    rows = [{**workflow.as_dict(r), "content": json.loads(r.content),
             "claim": claims.shown(claims.key(r), user) if status == "PENDING" else None} for r in found_rows]
    return sorted(rows, key=lambda r: -r["content"].get("score", 0)) if status == "PENDING" else rows


@router.post("/recommendations/{rec_id}/claim", status_code=204)
def claim(rec_id: RowId, db: Db, user: Official):
    """Nobody else can decide on it for two minutes. Calling it again starts the time again."""
    workflow.claim(db, user, rec_id)


@router.delete("/claim", status_code=204)
def release_claim(user: Official):
    put_back(user)


@router.get("/recommendations/{rec_id}/agents")
def agent_findings(rec_id: RowId, db: Db, _: Official):
    rows = db.scalars(select(Recommendation).where(Recommendation.parent_id == rec_id).order_by(Recommendation.id))
    return {r.agent_name: json.loads(r.content) for r in rows}


@router.get("/recommendations/{rec_id}/options")
def plan_options(rec_id: RowId, db: Db, _: Official):
    return workflow.options(db, rec_id)


class PlanChange(Body):
    team: int | None = None
    hospital: int | None = None  # 0 means no hospital and no ambulance
    shelter: int | None = None   # 0 means no shelter
    kit_from: int | None = None


@router.post("/recommendations/{rec_id}/change")
def change_plan(rec_id: RowId, body: PlanChange, db: Db, user: Official):
    wanted = body.model_dump(exclude_none=True)
    if not wanted:
        raise HTTPException(422, "Choose at least one change")
    return workflow.change_plan(db, user, rec_id, wanted)


class Decision(Body):
    approve: bool
    note: str = Field("", max_length=500)
    accept_gaps: bool = False


@router.post("/recommendations/{rec_id}/decision")
def decide(rec_id: RowId, body: Decision, db: Db, user: Official):
    if not body.approve and not body.note:
        raise HTTPException(422, "Please give a reason for the rejection")
    return workflow.decide(db, user, rec_id, body.approve, body.note, body.accept_gaps)


@router.post("/sos/{sos_id}/resolve")
def resolve(sos_id: RowId, db: Db, user: Official):
    return workflow.as_dict(workflow.resolve_sos(db, user, sos_id))


class NewReport(Body):
    source: str = Field(min_length=1, max_length=100)
    content: str = Field(min_length=1, max_length=2000)


@router.post("/news", status_code=201)
def add_news(body: NewReport, db: Db, user: Official):
    news = NewsReport(disaster_id=newest_disaster(db), **body.model_dump())
    db.add(news)
    db.flush()
    workflow.audit(db, "NEWS_ADDED", {"news_id": news.id}, user)
    workflow.check_news(db, news)
    db.commit()
    hub.publish("news")
    return workflow.as_dict(news)


class NewsVerdict(Body):
    status: Literal["VERIFIED", "FALSE"]


@router.post("/news/{news_id}/verdict")
def news_verdict(news_id: RowId, body: NewsVerdict, db: Db, user: Official):
    news = found(db.get(NewsReport, news_id), "News report")
    news.verification_status = body.status
    workflow.audit(db, "NEWS_VERDICT", {"news_id": news_id, "status": body.status}, user)
    db.commit()
    hub.publish("news")
    return workflow.as_dict(news)


@router.get("/audit")
def audit_trail(db: Db, _: Official, limit: Annotated[int, Query(ge=1, le=1000)] = 200):
    rows = db.execute(select(AuditLog, User.name).outerjoin(User, User.id == AuditLog.user_id)
                      .order_by(AuditLog.id.desc()).limit(limit))
    return [{**workflow.as_dict(entry), "who": name or "System / agents"} for entry, name in rows]


class StartSimulation(Body):
    seconds_per_step: float = Field(4, ge=0, le=60)
    scenario: Literal["HUDHUD_2014", "GULAB_2021", "FLOOD", "EARTHQUAKE", "WILDFIRE"] = "FLOOD"


@router.post("/simulations", status_code=201)
def start_simulation(body: StartSimulation, db: Db, user: Official):
    return workflow.as_dict(scenario.start(db, user, body.seconds_per_step, body.scenario))


@router.post("/simulations/end")
def end_simulation(db: Db, user: Official):
    return scenario.end(db, user)


@router.get("/simulations/latest")
def latest_simulation(db: Db, _: Official):
    run = db.scalar(select(SimulationRun).order_by(SimulationRun.id.desc()).limit(1))
    if not run:
        return None
    events = listing(db, select(SimulationEvent).where(SimulationEvent.run_id == run.id).order_by(SimulationEvent.id))
    events = [{**e, **scenario.label(run.scenario, i)} for i, e in enumerate(events)]
    return {**workflow.as_dict(run), "events": events, "total_events": len(scenario.SCENARIOS[run.scenario])}
