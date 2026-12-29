"""Seed data and the controlled flood scenario. Every place, number and message here is simulated.

Places are invented but stand next to real roads, so that routes on the real map make sense.
"""
import threading

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.config import settings
from app.db import SessionLocal
from app.models.tables import (Disaster, Hospital, NewsReport, Recommendation, RescueTeam, SOSRequest, Shelter,
                               SimulationEvent, SimulationRun, User, now)
from app.security import hash_password
from app.services import workflow
from app.services.realtime import hub

HOSPITALS = [  # name, lat, lon, beds, ICU, ambulances, kits
    ("Riverside Hospital", 17.7458, 83.2932, 12, 3, 2, 14),
    ("Hilltop Hospital", 17.7538, 83.2482, 8, 2, 1, 3),
    ("Eastgate Hospital", 17.7119, 83.3148, 5, 1, 2, 9)]
SHELTERS = [  # name, lat, lon, capacity, occupancy
    ("Riverbank School", 17.7439, 83.2622, 60, 10),
    ("Town Hall", 17.7469, 83.3017, 14, 6),
    ("College Campus", 17.7037, 83.2555, 120, 20),
    ("Sports Stadium", 17.7488, 83.3137, 200, 0)]
TEAMS = [("Boat Team 1", 17.750, 83.265, True), ("Boat Team 2", 17.725, 83.300, True),
         ("Boat Team 3", 17.7450, 83.2980, True), ("Road Team 1", 17.7077, 83.2482, False),
         ("Road Team 2", 17.7480, 83.3110, False)]
ACCOUNTS = [("Demo Official", "government@demo.local", "GOVERNMENT"), ("Demo Medic", "medical@demo.local", "MEDICAL"),
            ("Demo Citizen", "citizen@demo.local", "CITIZEN"), ("Demo Viewer", "news@demo.local", "NEWS")]
SIM_EMAIL = "simulated-citizens@demo.local"

FLOOD = dict(type="FLOOD", severity="MEDIUM", lat=17.735, lon=83.275, radius_km=1.2, water_level_m=0.8)


def _sos(lat, lon, kind, severity, people, note):
    return ("sos", dict(lat=lat, lon=lon, emergency_type=kind, severity=severity, people=people, note=note))


TIMELINE = [  # (simulated minute, action, data)
    (0, "flood", FLOOD),
    (5, *_sos(17.733, 83.272, "EVACUATION", "MEDIUM", 4, "Water entering the ground floor")),
    (8, *_sos(17.738, 83.279, "MEDICAL", "HIGH", 2, "Elderly person with breathing trouble")),
    (10, "news", dict(source="District Control Room", content="Water level is 0.8 m near the river bridge.")),
    (15, *_sos(17.731, 83.281, "TRAPPED", "CRITICAL", 3, "Family on a roof, one person injured")),
    (18, *_sos(17.7528, 83.2470, "SUPPLIES", "LOW", 6, "Need drinking water and first aid")),
    (25, "rise", dict(radius_km=2.0, water_level_m=1.9)),
    (28, *_sos(17.742, 83.264, "EVACUATION", "HIGH", 9, "School shelter is taking in water")),
    (30, "news", dict(source="Local social media", content="The dam broke, water is 5 m deep across the city!")),
    (32, *_sos(17.7441, 83.2825, "MEDICAL", "CRITICAL", 1, "Heart patient, road is blocked")),
    (35, "hospital", dict(name="Eastgate Hospital", available_beds=1, icu_capacity=0, ambulances=1)),
    (40, "rise", dict(radius_km=2.8, water_level_m=2.6)),
    (42, *_sos(17.728, 83.268, "TRAPPED", "CRITICAL", 5, "Bus stuck in flood water")),
    (45, *_sos(17.749, 83.270, "EVACUATION", "MEDIUM", 12, "Apartment block without power")),
    (48, "news", dict(source="City blog", content="Riverside Hospital is flooded.")),
    (50, "news", dict(source="Anonymous post", content="Sports Stadium is full, do not go there.")),
    (52, *_sos(17.722, 83.284, "MEDICAL", "MEDIUM", 2, "Cut leg, bleeding has stopped")),
    (55, *_sos(17.739, 83.292, "TRAPPED", "HIGH", 2, "Two people in a stalled car")),
]


def seed(db: Session) -> None:
    if not db.scalar(select(User.id).limit(1)):
        for name, email, role in ACCOUNTS:
            db.add(User(name=name, email=email, role=role, password_hash=hash_password(settings.DEMO_PASSWORD)))
        db.add(User(name="Simulated citizens", email=SIM_EMAIL, role="CITIZEN", password_hash="!"))
    if not db.scalar(select(Hospital.id).limit(1)):
        for row in HOSPITALS:
            db.add(Hospital(**dict(zip(("name", "lat", "lon", "available_beds", "icu_capacity", "ambulances",
                                        "medical_kits"), row))))
        for row in SHELTERS:
            db.add(Shelter(**dict(zip(("name", "lat", "lon", "capacity", "occupancy"), row))))
        for row in TEAMS:
            db.add(RescueTeam(**dict(zip(("name", "lat", "lon", "has_boat"), row))))
    db.commit()


def _reset(db: Session) -> None:
    """Close the previous simulation and restore the starting capacities. History is kept."""
    old = list(db.scalars(select(Disaster.id).where(Disaster.simulated, Disaster.status == "ACTIVE")))
    db.execute(update(SOSRequest).where(SOSRequest.status.in_(("RECEIVED", "UNDER_REVIEW", "DISPATCHED")))
               .values(status="CLOSED"))
    db.execute(update(Recommendation).where(Recommendation.status == "PENDING").values(status="SUPERSEDED"))
    db.execute(update(Disaster).where(Disaster.id.in_(old)).values(status="CLOSED"))
    db.execute(update(RescueTeam).values(status="AVAILABLE"))
    for name, _, _, beds, icu, ambulances, kits in HOSPITALS:
        db.execute(update(Hospital).where(Hospital.name == name).values(
            available_beds=beds, icu_capacity=icu, ambulances=ambulances, medical_kits=kits))
    for name, _, _, capacity, occupancy in SHELTERS:
        db.execute(update(Shelter).where(Shelter.name == name).values(capacity=capacity, occupancy=occupancy))


def start(db: Session, official: User, seconds_per_step: float) -> SimulationRun:
    with workflow.LOCK:
        if db.scalar(select(SimulationRun.id).where(SimulationRun.status == "RUNNING")):
            raise workflow.Conflict("A simulation is already running")
        if db.scalar(select(Disaster.id).where(Disaster.status == "ACTIVE", Disaster.simulated.is_(False))):
            raise workflow.Conflict("Close the active disaster first. A simulation resets hospital and shelter numbers.")
        _reset(db)
        run = SimulationRun(started_by=official.id)
        db.add(run)
        db.flush()
        workflow.audit(db, "SIMULATION_STARTED", {"run_id": run.id}, official)
        db.commit()
    threading.Thread(target=_play, args=(run.id, official.id, seconds_per_step), daemon=True).start()
    return run


_stop = threading.Event()


def _play(run_id: int, official_id: int, delay: float) -> None:
    status = "FINISHED"
    try:
        for index, (minute, action, data) in enumerate(TIMELINE):
            if index and _stop.wait(delay):
                return
            with SessionLocal() as db:
                text = _apply(db, run_id, official_id, action, data)
                db.add(SimulationEvent(run_id=run_id, sim_minute=minute, description=text))
                db.commit()
            hub.publish("everything")
    except Exception:
        workflow.log.exception("Simulation failed")
        status = "FAILED"
    with SessionLocal() as db:
        run = db.get(SimulationRun, run_id)
        run.status, run.finished_at = status, now()
        workflow.audit(db, f"SIMULATION_{status}", {"run_id": run_id})
        db.commit()
    hub.publish("everything")


def _apply(db: Session, run_id: int, official_id: int, action: str, data: dict) -> str:
    run = db.get(SimulationRun, run_id)
    if action == "sos":
        citizen = db.scalars(select(User).where(User.email == SIM_EMAIL)).one()
        sos = workflow.submit_sos(db, citizen, **data)
        workflow.analyse(SessionLocal, f"SOS {sos.id} arrived")
        return f"SOS #{sos.id}: {data['emergency_type']}, {data['severity']}, {data['people']} people. {data['note']}"
    with workflow.LOCK:
        if action == "flood":
            disaster = Disaster(created_by=official_id, simulated=True, **data)
            db.add(disaster)
            db.flush()
            run.disaster_id = disaster.id
            text = f"Flood begins: {data['water_level_m']} m, radius {data['radius_km']} km"
        elif action == "rise":
            db.execute(update(Disaster).where(Disaster.id == run.disaster_id).values(**data))
            text = f"Water rises: {data['water_level_m']} m, radius {data['radius_km']} km"
        elif action == "hospital":
            values = {k: v for k, v in data.items() if k != "name"}
            db.execute(update(Hospital).where(Hospital.name == data["name"]).values(**values))
            text = f"{data['name']} reports " + ", ".join(f"{k.replace('_', ' ')} {v}" for k, v in values.items())
        else:
            report = NewsReport(disaster_id=run.disaster_id, **data)
            db.add(report)
            db.flush()
            workflow.check_news(db, report)
            return f"News from {data['source']}: \"{data['content']}\" marked {report.verification_status}"
        workflow.audit(db, "SIMULATION_EVENT", text)
        workflow.replan(db, text)
        db.commit()
    return text


def stop_all() -> None:
    _stop.set()


def recover(db: Session) -> None:
    """After a restart: close interrupted simulations and analyse any request that was saved but not planned."""
    _stop.clear()
    db.execute(update(SimulationRun).where(SimulationRun.status == "RUNNING")
               .values(status="INTERRUPTED", finished_at=now()))
    db.commit()
    if db.scalar(select(SOSRequest.id).where(SOSRequest.status == "RECEIVED").limit(1)):
        workflow.analyse(SessionLocal, "Recovered after restart")
