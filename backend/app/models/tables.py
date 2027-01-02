"""Tables from the Chapter 4 ER diagram.

Columns or tables marked "GUESS" are not in the ER diagram; the prototype needed them.
Locations are lat/lon numbers. On PostgreSQL, migration 0003 also adds a PostGIS `location`
column that the database keeps in step with them.
"""
from datetime import datetime, timezone

from sqlalchemy import CheckConstraint, DateTime, Float, ForeignKey, String, Text, false, true
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base

ROLES = ("GOVERNMENT", "MEDICAL", "CITIZEN", "NEWS")
SEVERITIES = ("LOW", "MEDIUM", "HIGH", "CRITICAL")
EMERGENCY_TYPES = ("MEDICAL", "TRAPPED", "EVACUATION", "SUPPLIES")


def now() -> datetime:
    return datetime.now(timezone.utc)


def one_of(column: str, values: tuple) -> CheckConstraint:
    return CheckConstraint(f"{column} IN ({', '.join(repr(v) for v in values)})")


class User(Base):
    __tablename__ = "users"
    __table_args__ = (one_of("role", ROLES),)
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(100))
    email: Mapped[str] = mapped_column(String(200), unique=True)
    password_hash: Mapped[str] = mapped_column(String(300))
    role: Mapped[str] = mapped_column(String(20))
    is_admin: Mapped[bool] = mapped_column(default=False, server_default=false())  # GUESS: an official who can add officials


class LoginSession(Base):  # GUESS: stored sessions, so logout really ends access
    __tablename__ = "login_sessions"
    token_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class Disaster(Base):
    __tablename__ = "disasters"
    __table_args__ = (one_of("severity", SEVERITIES), one_of("status", ("ACTIVE", "CLOSED")),
                      CheckConstraint("radius_km > 0"), CheckConstraint("water_level_m >= 0"))
    id: Mapped[int] = mapped_column(primary_key=True)
    type: Mapped[str] = mapped_column(String(40))
    severity: Mapped[str] = mapped_column(String(20))
    lat: Mapped[float]
    lon: Mapped[float]
    status: Mapped[str] = mapped_column(String(20), default="ACTIVE")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    created_by: Mapped[int] = mapped_column(ForeignKey("users.id"))
    radius_km: Mapped[float] = mapped_column(Float, default=1.0)       # GUESS: circular hazard zone
    water_level_m: Mapped[float] = mapped_column(Float, default=0.0)   # GUESS: input for severity
    magnitude: Mapped[float] = mapped_column(Float, default=0.0, server_default="0")  # GUESS: earthquakes only
    simulated: Mapped[bool] = mapped_column(default=False)             # GUESS
    # GUESS: a disaster that the app found by itself. An official confirms it and marks the danger area.
    area_known: Mapped[bool] = mapped_column(default=True, server_default=true())
    confirmed: Mapped[bool] = mapped_column(default=True, server_default=true())
    measured: Mapped[float] = mapped_column(Float, default=0.0, server_default="0")  # rain in mm, gust in km/h or shaking, see agents/watch.py


class Detection(Base):  # GUESS: signs of a disaster in the outside sources, and what became of them
    __tablename__ = "detections"
    __table_args__ = (one_of("severity", SEVERITIES), one_of("status", ("WATCHING", "RECORDED", "OVER")))
    id: Mapped[int] = mapped_column(primary_key=True)
    type: Mapped[str] = mapped_column(String(40), index=True)
    status: Mapped[str] = mapped_column(String(20), default="WATCHING")
    severity: Mapped[str] = mapped_column(String(20))
    headline: Mapped[str] = mapped_column(String(300))
    signs: Mapped[str] = mapped_column(Text)  # JSON: source, text and link of each sign
    signs_now: Mapped[bool] = mapped_column(default=True)
    disaster_id: Mapped[int | None] = mapped_column(ForeignKey("disasters.id"))
    simulated: Mapped[bool] = mapped_column(default=False)
    happened_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))  # earthquakes only
    first_seen: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    last_seen: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class SOSRequest(Base):
    __tablename__ = "sos_requests"
    __table_args__ = (one_of("severity", SEVERITIES), one_of("emergency_type", EMERGENCY_TYPES),
                      one_of("status", ("RECEIVED", "UNDER_REVIEW", "DISPATCHED", "REJECTED", "RESOLVED", "CLOSED")),
                      CheckConstraint("people BETWEEN 1 AND 50"))
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    disaster_id: Mapped[int | None] = mapped_column(ForeignKey("disasters.id"))
    lat: Mapped[float]
    lon: Mapped[float]
    emergency_type: Mapped[str] = mapped_column(String(20))
    severity: Mapped[str] = mapped_column(String(20))
    status: Mapped[str] = mapped_column(String(20), default="RECEIVED")
    submitted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    people: Mapped[int] = mapped_column(default=1)                     # GUESS: needed for shelter space
    note: Mapped[str] = mapped_column(String(500), default="")         # GUESS
    official_choices: Mapped[str] = mapped_column(Text, default="{}", server_default="{}")  # GUESS: an official's own picks
    anonymised: Mapped[bool] = mapped_column(default=False, server_default=false())  # GUESS: see services/privacy.py


class Hospital(Base):
    __tablename__ = "hospitals"
    __table_args__ = tuple(CheckConstraint(f"{c} >= 0") for c in
                           ("available_beds", "icu_capacity", "ambulances", "medical_kits"))
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(100))
    lat: Mapped[float]
    lon: Mapped[float]
    available_beds: Mapped[int]
    icu_capacity: Mapped[int]    # treated as ICU beds free now
    ambulances: Mapped[int]      # treated as ambulances free now
    medical_kits: Mapped[int]    # GUESS: "supplies" in FR-06
    kits_per_day: Mapped[float] = mapped_column(Float, default=2, server_default="2")  # GUESS: normal daily use
    fuel_l: Mapped[float] = mapped_column(Float, default=600, server_default="600")    # GUESS: generator fuel at `counted_at`
    fuel_per_day: Mapped[float] = mapped_column(Float, default=120, server_default="120")
    counted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    start_values: Mapped[str | None] = mapped_column(Text)  # GUESS: JSON, set for imported rows only. A test restores them


class Shelter(Base):
    __tablename__ = "shelters"
    __table_args__ = (CheckConstraint("occupancy >= 0 AND occupancy <= capacity"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    disaster_id: Mapped[int | None] = mapped_column(ForeignKey("disasters.id"))
    name: Mapped[str] = mapped_column(String(100))
    lat: Mapped[float]
    lon: Mapped[float]
    capacity: Mapped[int]
    occupancy: Mapped[int]
    water_l: Mapped[float] = mapped_column(Float, default=2000, server_default="2000")  # GUESS: water at `counted_at`
    counted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    start_values: Mapped[str | None] = mapped_column(Text)  # GUESS: JSON, set for imported rows only. A test restores them


class RescueTeam(Base):  # GUESS: FR-05 mentions rescue resources, the ER diagram has no table
    __tablename__ = "rescue_teams"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(100))
    lat: Mapped[float]
    lon: Mapped[float]
    has_boat: Mapped[bool]
    status: Mapped[str] = mapped_column(String(20), default="AVAILABLE")  # or DEPLOYED
    start_values: Mapped[str | None] = mapped_column(Text)  # GUESS: JSON, set for imported rows only. A test restores them


class RoadClosure(Base):  # GUESS: roadblocks (project objective 6). Every road within the radius is closed.
    __tablename__ = "road_closures"
    __table_args__ = (one_of("status", ("CLOSED", "REOPENED")),)
    id: Mapped[int] = mapped_column(primary_key=True)
    lat: Mapped[float]
    lon: Mapped[float]
    radius_km: Mapped[float] = mapped_column(Float, default=0.1)
    reason: Mapped[str] = mapped_column(String(200))
    status: Mapped[str] = mapped_column(String(20), default="CLOSED")
    created_by: Mapped[int] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    simulated: Mapped[bool] = mapped_column(default=False)


class PublicMessage(Base):  # GUESS: an SMS, call note or post that is not a request yet (project objective 7)
    __tablename__ = "public_messages"
    __table_args__ = (one_of("status", ("NEW", "REQUEST_MADE", "SENT_TO_NEWS", "DISMISSED")),)
    id: Mapped[int] = mapped_column(primary_key=True)
    channel: Mapped[str] = mapped_column(String(20))  # SMS, CALL or SOCIAL_MEDIA
    content: Mapped[str] = mapped_column(Text)
    draft: Mapped[str] = mapped_column(Text)  # JSON from the triage agent
    status: Mapped[str] = mapped_column(String(20), default="NEW", index=True)
    sos_request_id: Mapped[int | None] = mapped_column(ForeignKey("sos_requests.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    simulated: Mapped[bool] = mapped_column(default=False)


class RestockOrder(Base):  # GUESS: supplies an official has ordered (project objective 8)
    __tablename__ = "restock_orders"
    __table_args__ = (one_of("status", ("ORDERED", "DELIVERED", "CANCELLED")),)
    id: Mapped[int] = mapped_column(primary_key=True)
    recommendation_id: Mapped[int] = mapped_column(ForeignKey("recommendations.id"))
    place_type: Mapped[str] = mapped_column(String(20))  # HOSPITAL or SHELTER
    place_id: Mapped[int]
    place: Mapped[str] = mapped_column(String(100))
    item: Mapped[str] = mapped_column(String(20))
    amount: Mapped[int]
    status: Mapped[str] = mapped_column(String(20), default="ORDERED")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    delivered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class NewsReport(Base):
    __tablename__ = "news_reports"
    __table_args__ = (one_of("verification_status",
                             ("PENDING", "UNVERIFIED", "CORROBORATED", "DISPUTED", "VERIFIED", "FALSE")),)
    id: Mapped[int] = mapped_column(primary_key=True)
    disaster_id: Mapped[int | None] = mapped_column(ForeignKey("disasters.id"))
    source: Mapped[str] = mapped_column(String(100))
    content: Mapped[str] = mapped_column(Text)
    verification_status: Mapped[str] = mapped_column(String(20), default="PENDING")
    reasons: Mapped[str] = mapped_column(Text, default="")  # GUESS: shows why the agent chose it
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    url: Mapped[str | None] = mapped_column(String(500), unique=True, index=True)  # GUESS: set for outside news only


class WeatherReading(Base):  # GUESS: keeps the last known forecast if the weather service fails
    __tablename__ = "weather_readings"
    id: Mapped[int] = mapped_column(primary_key=True)
    rain_24h_mm: Mapped[float]
    source: Mapped[str] = mapped_column(String(100))
    fetched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class Recommendation(Base):
    """One row per specialist (status INPUT) plus one combined coordinator row (PENDING).

    The ER diagram says one row per agent; the sequence diagram says one combined row.
    Storing both satisfies both. Only PENDING rows can be approved.
    """
    __tablename__ = "recommendations"
    __table_args__ = (one_of("status", ("INPUT", "PENDING", "APPROVED", "REJECTED", "SUPERSEDED")),)
    id: Mapped[int] = mapped_column(primary_key=True)
    sos_request_id: Mapped[int | None] = mapped_column(ForeignKey("sos_requests.id"), index=True)
    disaster_id: Mapped[int | None] = mapped_column(ForeignKey("disasters.id"))  # GUESS
    parent_id: Mapped[int | None] = mapped_column(ForeignKey("recommendations.id"))  # GUESS
    kind: Mapped[str] = mapped_column(String(30))  # GUESS: SOS_RESPONSE, REDIRECT, DISASTER_ASSESSMENT, REALLOCATION, RESTOCK
    agent_name: Mapped[str] = mapped_column(String(40))
    content: Mapped[str] = mapped_column(Text)  # JSON
    status: Mapped[str] = mapped_column(String(20), index=True)
    approved_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"))  # who decided
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))  # GUESS
    decision_note: Mapped[str] = mapped_column(String(500), default="")  # GUESS


class AIReview(Base):  # GUESS: what the AI team said about a request or a news report, and what it chose
    __tablename__ = "ai_reviews"
    id: Mapped[int] = mapped_column(primary_key=True)
    sos_request_id: Mapped[int | None] = mapped_column(ForeignKey("sos_requests.id"), index=True)
    news_id: Mapped[int | None] = mapped_column(ForeignKey("news_reports.id"), index=True)
    message_id: Mapped[int | None] = mapped_column(ForeignKey("public_messages.id"), index=True)
    model: Mapped[str] = mapped_column(String(100))
    status: Mapped[str] = mapped_column(String(20))  # DONE or FAILED
    content: Mapped[str] = mapped_column(Text)  # JSON
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class Alert(Base):
    __tablename__ = "alerts"
    id: Mapped[int] = mapped_column(primary_key=True)
    # unique: a recommendation leads to at most one alert
    recommendation_id: Mapped[int] = mapped_column(ForeignKey("recommendations.id"), unique=True)
    authorized_by: Mapped[int] = mapped_column(ForeignKey("users.id"))  # NOT NULL: no alert without a person
    message: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(20), default="ISSUED")
    issued_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    # GUESS: SOS alerts go only to the requester (NFR-12); empty means public
    recipient_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))


class AuditLog(Base):
    __tablename__ = "audit_logs"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))  # empty = agents or system
    action: Mapped[str] = mapped_column(String(60))
    details: Mapped[str] = mapped_column(Text)
    timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class SimulationRun(Base):  # GUESS: FR-16 asks for recorded timelines
    __tablename__ = "simulation_runs"
    id: Mapped[int] = mapped_column(primary_key=True)
    started_by: Mapped[int] = mapped_column(ForeignKey("users.id"))
    disaster_id: Mapped[int | None] = mapped_column(ForeignKey("disasters.id"))
    status: Mapped[str] = mapped_column(String(20), default="RUNNING")
    scenario: Mapped[str] = mapped_column(String(20), default="FLOOD", server_default="FLOOD")
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class SimulationEvent(Base):
    __tablename__ = "simulation_events"
    id: Mapped[int] = mapped_column(primary_key=True)
    run_id: Mapped[int] = mapped_column(ForeignKey("simulation_runs.id"))
    sim_minute: Mapped[int]
    description: Mapped[str] = mapped_column(Text)
    timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
