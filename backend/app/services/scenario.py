"""Seed data and the controlled test scenarios. Every place, number and message here is simulated.
The two scenarios that replay real disasters are in real_events.py.

Places are invented but stand next to real roads, so that routes on the real map make sense.
"""
import json
import threading
from datetime import datetime, timezone

from sqlalchemy import or_, select, update
from sqlalchemy.orm import Session

from app.config import settings
from app.db import SessionLocal
from app.models.tables import (Detection, Disaster, Hospital, NewsReport, PublicMessage, Recommendation, RescueTeam, RestockOrder,
                               RoadClosure, SOSRequest, Shelter, SimulationEvent, SimulationRun, User, now)
from app.security import hash_password
from app.services import detector, messages, real_events, workflow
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

FUEL = {"Riverside Hospital": 600, "Hilltop Hospital": 300, "Eastgate Hospital": 480}  # litres at the start
WATER = {"Riverbank School": 1500, "Town Hall": 200, "College Campus": 3000, "Sports Stadium": 2500}

FLOOD = dict(type="FLOOD", severity="MEDIUM", lat=17.735, lon=83.275, radius_km=1.2, water_level_m=0.8)


def _sos(lat, lon, kind, severity, people, note):
    return ("sos", dict(lat=lat, lon=lon, emergency_type=kind, severity=severity, people=people, note=note))


FLOOD_TIMELINE = [  # (simulated minute, action, data)
    (0, "start", FLOOD),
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

EARTHQUAKE_TIMELINE = [
    (0, "observe", dict(quakes=[dict(magnitude=5.8, depth_km=10, lat=17.722, lon=83.292, time=datetime(2000, 1, 1, tzinfo=timezone.utc))])),
    (1, "start", dict(type="EARTHQUAKE", severity="MEDIUM", lat=17.722, lon=83.292, radius_km=1.6, water_level_m=0, magnitude=5.8)),
    (2, "news", dict(source="District Control Room", content="Earthquake of magnitude 5.8 felt across the city.")),
    (4, *_sos(17.7215, 83.2905, "TRAPPED", "CRITICAL", 4, "Building collapsed, people under the rubble")),
    (6, "message", dict(channel="SMS", content="Please help, 3 people injured and bleeding near Eastgate Hospital, wall fell down")),
    (9, "road", dict(lat=17.7300, lon=83.3000, radius_km=0.25, reason="Bridge damaged by the earthquake")),
    (12, *_sos(17.7260, 83.2850, "MEDICAL", "HIGH", 2, "Broken leg and a head wound")),
    (15, "hospital", dict(name="Riverside Hospital", available_beds=3, icu_capacity=1, ambulances=1)),
    (18, "news", dict(source="Anonymous post", content="Magnitude 8.5 quake is coming tonight, leave the city!")),
    (20, "message", dict(channel="SOCIAL_MEDIA", content="Felt the shaking here too, everyone in my street is fine, nobody injured")),
    (24, "rise", dict(radius_km=2.3, magnitude=6.3)),
    (27, *_sos(17.7340, 83.2960, "EVACUATION", "HIGH", 8, "Cracks in the walls, afraid to stay inside")),
    (30, *_sos(17.7155, 83.3010, "TRAPPED", "CRITICAL", 2, "Two workers stuck in a lift")),
    (34, "road", dict(lat=17.7450, lon=83.2850, radius_km=0.2, reason="Rubble on the road")),
    (38, "news", dict(source="City blog", content="Town Hall has collapsed.")),
    (42, *_sos(17.7120, 83.2800, "MEDICAL", "MEDIUM", 1, "Cut by broken glass")),
]

FIRE_TIMELINE = [
    (0, "start", dict(type="WILDFIRE", severity="MEDIUM", lat=17.752, lon=83.256, radius_km=0.6, water_level_m=0)),
    (3, *_sos(17.7505, 83.2570, "EVACUATION", "HIGH", 6, "Fire is close to our houses")),
    (6, "message", dict(channel="CALL", content="Old woman cannot breathe because of the smoke, two people near Hilltop Hospital, send an ambulance")),
    (8, "news", dict(source="District Control Room", content="Fire on the hillside, smoke is moving towards the city.")),
    (11, "road", dict(lat=17.7500, lon=83.2700, radius_km=0.2, reason="Closed by the police because of smoke")),
    (15, "rise", dict(radius_km=1.3)),
    (18, *_sos(17.7470, 83.2520, "MEDICAL", "CRITICAL", 1, "Severe burns")),
    (22, "news", dict(source="Local social media", content="Hilltop Hospital is on fire!")),
    (25, "news", dict(source="Anonymous post", content="Sports Stadium is burning.")),
    (28, *_sos(17.7440, 83.2600, "EVACUATION", "MEDIUM", 14, "School hostel wants to leave")),
    (33, "rise", dict(radius_km=2.0)),
    (36, *_sos(17.7400, 83.2480, "TRAPPED", "HIGH", 3, "Car stopped on the hill road, fire below us")),
    (40, *_sos(17.7350, 83.2600, "SUPPLIES", "LOW", 10, "Need masks and first aid")),
]


def _steps(events: list[real_events.Event]) -> list[tuple]:
    """A real timeline in the same form as the written ones, in minutes since its first event."""
    return [(int((e.when - events[0].when).total_seconds() // 60), e.action, e.data) for e in events]


REAL = {"HUDHUD_2014": real_events.HUDHUD, "GULAB_2021": real_events.GULAB}
SCENARIOS = {**{kind: _steps(events) for kind, events in REAL.items()},
             "FLOOD": FLOOD_TIMELINE, "EARTHQUAKE": EARTHQUAKE_TIMELINE, "WILDFIRE": FIRE_TIMELINE}


def label(kind: str, index: int) -> dict:
    """Says whether an event of a scenario is real or invented, and where it comes from."""
    events = REAL.get(kind, ())
    return events[index].label() if index < len(events) else real_events.INVENTED


def seed(db: Session) -> None:
    if not db.scalar(select(User.id).limit(1)):
        for name, email, role in ACCOUNTS:
            db.add(User(name=name, email=email, role=role, password_hash=hash_password(settings.DEMO_PASSWORD),
                        is_admin=role == "GOVERNMENT"))
        db.add(User(name="Simulated citizens", email=SIM_EMAIL, role="CITIZEN", password_hash="!"))
    if not db.scalar(select(User.id).where(User.email == messages.SENDER_EMAIL)):
        db.add(User(name="Public messages", email=messages.SENDER_EMAIL, role="CITIZEN", password_hash="!"))
    if not db.scalar(select(User.id).where(User.email == detector.EMAIL)):
        db.add(User(name="Automatic detection", email=detector.EMAIL, role="CITIZEN", password_hash="!"))
    if not db.scalar(select(Hospital.id).limit(1)):
        add_places(db)
    db.commit()


def add_places(db: Session) -> None:
    """The invented sample data. Imported files can replace it, see importer.py."""
    for row in HOSPITALS:
        db.add(Hospital(**dict(zip(("name", "lat", "lon", "available_beds", "icu_capacity", "ambulances",
                                    "medical_kits"), row))))
    for row in SHELTERS:
        db.add(Shelter(**dict(zip(("name", "lat", "lon", "capacity", "occupancy"), row))))
    for row in TEAMS:
        db.add(RescueTeam(**dict(zip(("name", "lat", "lon", "has_boat"), row))))
    db.flush()
    _fill_stocks(db)


def _fill_stocks(db: Session) -> None:
    for name, litres in FUEL.items():
        db.execute(update(Hospital).where(Hospital.name == name, Hospital.start_values.is_(None)).values(fuel_l=litres, counted_at=now()))
    for name, litres in WATER.items():
        db.execute(update(Shelter).where(Shelter.name == name, Shelter.start_values.is_(None)).values(water_l=litres, counted_at=now()))


def _close_test_records(db: Session) -> None:
    db.execute(update(Disaster).where(Disaster.simulated, Disaster.status == "ACTIVE").values(status="CLOSED"))
    db.execute(update(Detection).where(Detection.simulated, Detection.signs_now).values(signs_now=False))
    db.execute(update(Detection).where(Detection.simulated, Detection.status == "WATCHING").values(status="OVER"))
    db.execute(update(RoadClosure).where(RoadClosure.simulated, RoadClosure.status == "CLOSED").values(status="REOPENED"))
    db.execute(update(PublicMessage).where(PublicMessage.simulated, PublicMessage.status == "NEW").values(status="DISMISSED"))


def _reset(db: Session) -> None:
    """Close the previous simulation and restore the starting capacities. History is kept."""
    db.execute(update(SOSRequest).where(SOSRequest.status.in_(("RECEIVED", "UNDER_REVIEW", "DISPATCHED")))
               .values(status="CLOSED"))
    db.execute(update(Recommendation).where(Recommendation.status == "PENDING").values(status="SUPERSEDED"))
    db.execute(update(RescueTeam).values(status="AVAILABLE"))
    _close_test_records(db)
    db.execute(update(RestockOrder).where(RestockOrder.status == "ORDERED").values(status="CANCELLED"))
    _fill_stocks(db)
    for name, _, _, beds, icu, ambulances, kits in HOSPITALS:
        db.execute(update(Hospital).where(Hospital.name == name, Hospital.start_values.is_(None)).values(
            available_beds=beds, icu_capacity=icu, ambulances=ambulances, medical_kits=kits))
    for name, _, _, capacity, occupancy in SHELTERS:
        db.execute(update(Shelter).where(Shelter.name == name, Shelter.start_values.is_(None)).values(capacity=capacity, occupancy=occupancy))
    for table in (Hospital, Shelter):  # imported places go back to the numbers in their file
        for place in db.scalars(select(table).where(table.start_values.is_not(None))):
            for field, value in json.loads(place.start_values).items():
                setattr(place, field, value)
            place.counted_at = now()


def _real_requests(db: Session) -> list[int]:
    """Open requests that do not belong to a test, so a test must not close them."""
    tests = select(Disaster.id).where(Disaster.simulated)
    return list(db.scalars(select(SOSRequest.id).join(User, User.id == SOSRequest.user_id).where(
        SOSRequest.status.in_((*workflow.OPEN_SOS, "DISPATCHED")), User.email != SIM_EMAIL,
        SOSRequest.id.not_in(select(PublicMessage.sos_request_id).where(PublicMessage.simulated, PublicMessage.sos_request_id.is_not(None))),
        or_(SOSRequest.disaster_id.is_(None), SOSRequest.disaster_id.not_in(tests))).order_by(SOSRequest.id)))


def start(db: Session, official: User, seconds_per_step: float, kind: str = "FLOOD") -> SimulationRun:
    with workflow.LOCK:
        if db.scalar(select(SimulationRun.id).where(SimulationRun.status == "RUNNING")):
            raise workflow.Conflict("A simulation is already running")
        if db.scalar(select(Disaster.id).where(Disaster.status == "ACTIVE", Disaster.simulated.is_(False))):
            raise workflow.Conflict("Close the active disaster first. A simulation resets hospital and shelter numbers.")
        if real := _real_requests(db):
            raise workflow.Conflict(f"Finish SOS {', '.join(f'#{i}' for i in real[:5])} first. A simulation would close "
                                    f"{'it' if len(real) == 1 else 'them'}.")
        _reset(db)
        run = SimulationRun(started_by=official.id, scenario=kind)
        db.add(run)
        db.flush()
        workflow.audit(db, "SIMULATION_STARTED", {"run_id": run.id}, official)
        db.commit()
    global _player
    _stop.clear()
    _player = threading.Thread(target=_play, args=(run.id, official.id, seconds_per_step, SCENARIOS[kind]), daemon=True)
    _player.start()
    return run


def end(db: Session, official: User) -> dict:
    """Stop the events and clear what the test left behind. Real disasters and requests are never touched."""
    with _ending:
        db.rollback()  # do not hold a view of the data while the last event is being saved
        if db.scalar(select(SimulationRun.id).where(SimulationRun.status == "RUNNING")):
            _stop.set()
            if _player:
                _player.join(30)  # an event is saved whole or not at all
                if _player.is_alive():
                    raise workflow.Conflict("The last event is still being worked on. Try again in a moment.")
        with workflow.LOCK:
            db.expire_all()
            run = db.scalar(select(SimulationRun).order_by(SimulationRun.id.desc()).limit(1))
            running = run is not None and run.status == "RUNNING"
            if not running and not db.scalar(select(Disaster.id).where(Disaster.simulated, Disaster.status == "ACTIVE")):
                raise workflow.Conflict("No test is active.")
            if running:
                run.status, run.finished_at = "STOPPED", now()
            real = _real_requests(db)
            mixed = bool(real) or db.scalar(select(Disaster.id).where(Disaster.status == "ACTIVE", Disaster.simulated.is_(False))) is not None
            if mixed:  # the current numbers belong to real work too, so only the test's own records go
                for sos in db.scalars(select(SOSRequest).where(
                        SOSRequest.status.in_((*workflow.OPEN_SOS, "DISPATCHED")), SOSRequest.id.not_in(real))).all():
                    if sos.status == "DISPATCHED":
                        workflow.free_team(db, sos.id)
                    sos.status = "CLOSED"
                    db.execute(update(Recommendation).where(Recommendation.sos_request_id == sos.id, Recommendation.status == "PENDING")
                               .values(status="SUPERSEDED"))
                _close_test_records(db)
            else:
                _reset(db)
            db.execute(update(Recommendation).where(Recommendation.status == "PENDING", Recommendation.disaster_id.in_(
                select(Disaster.id).where(Disaster.simulated))).values(status="SUPERSEDED"))
            workflow.audit(db, "SIMULATION_STOPPED", {"run_id": run and run.id, "numbers_restored": not mixed}, official)
            if mixed:  # otherwise nothing is open, and the app is back at its start
                workflow.replan(db, "The test was ended")
            db.commit()
    hub.publish("everything")
    return {"numbers_restored": not mixed, "requests_kept": len(real)}


_ending = threading.Lock()
_stop = threading.Event()
_player: threading.Thread | None = None


def _play(run_id: int, official_id: int, delay: float, timeline: list) -> None:
    status = "FINISHED"
    try:
        for index, (minute, action, data) in enumerate(timeline):
            if _stop.wait(delay if index else 0):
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


def _size(data: dict) -> str:
    parts = [f"{data['water_level_m']} m of water"] if data.get("water_level_m") else []
    parts += [f"magnitude {data['magnitude']}"] if data.get("magnitude") else []
    return ", ".join([*parts, f"radius {data['radius_km']} km"])


def _apply(db: Session, run_id: int, official_id: int, action: str, data: dict) -> str:
    run = db.get(SimulationRun, run_id)
    if action == "sos":
        citizen = db.scalars(select(User).where(User.email == SIM_EMAIL)).one()
        sos = workflow.submit_sos(db, citizen, **data)
        workflow.analyse(SessionLocal, f"SOS {sos.id} arrived")
        return f"SOS #{sos.id}: {data['emergency_type']}, {data['severity']}, {data['people']} people. {data['note']}"
    with workflow.LOCK:
        if action == "observe":  # what the outside sources showed at this time, judged by the same rules as live data
            news = detector.apply(db, {"storms": [], "fires": [], "quakes": [], **data}, simulated=True)
            text = "Automatic check: " + (" ".join(news) or "no change.")
        elif action == "start":
            disaster = db.scalar(select(Disaster).where(Disaster.simulated, Disaster.status == "ACTIVE", Disaster.type == data["type"])
                                 .order_by(Disaster.id.desc()).limit(1))
            if disaster:  # the detector has found it, and now it is known where it is
                for field, value in {**data, "severity": disaster.severity, "area_known": True, "confirmed": True}.items():
                    setattr(disaster, field, value)
                text = f"The danger area is marked: {_size(data)}"
            else:
                disaster = Disaster(created_by=official_id, simulated=True, **data)
                db.add(disaster)
                text = f"{data['type'].capitalize()} begins: {_size(data)}"
            db.flush()
            run.disaster_id = disaster.id
        elif action == "another":  # a second place hit by the same event
            db.add(Disaster(created_by=official_id, simulated=True, **data))
            text = f"{data['type'].capitalize()} in a second place: {_size(data)}"
        elif action in ("rise", "change"):
            db.execute(update(Disaster).where(Disaster.id == run.disaster_id).values(**data))
            text = f"The danger zone {'grows' if action == 'rise' else 'changes'}: {_size(data)}"
        elif action == "hospital":
            values = {k: v for k, v in data.items() if k != "name"}
            db.execute(update(Hospital).where(Hospital.name == data["name"]).values(**values))
            text = f"{data['name']} reports " + ", ".join(f"{k.replace('_', ' ')} {v}" for k, v in values.items())
        elif action == "road":
            db.add(RoadClosure(created_by=official_id, simulated=True, **data))
            text = f"Road closed: {data['reason']}"
        elif action == "message":
            messages.add(db, **data, simulated=True)
            return f"Public message ({data['channel'].replace('_', ' ').lower()}): \"{data['content']}\""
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
    """Called when the app stops. Waits a moment, so that an event is saved whole or not at all."""
    _stop.set()
    if _player:
        _player.join(5)


def recover(db: Session) -> None:
    """After a restart: close interrupted simulations and analyse any request that was saved but not planned."""
    _stop.clear()
    db.execute(update(SimulationRun).where(SimulationRun.status == "RUNNING")
               .values(status="INTERRUPTED", finished_at=now()))
    db.commit()
    if db.scalar(select(SOSRequest.id).where(SOSRequest.status == "RECEIVED").limit(1)):
        workflow.analyse(SessionLocal, "Recovered after restart")
