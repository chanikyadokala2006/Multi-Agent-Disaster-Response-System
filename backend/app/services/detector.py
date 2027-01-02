"""Automatic detection: reads four free public sources, asks the WatchAgent, and records a disaster by itself.

Only the position of the city centre is sent to the sources, never anything about people.
Duplicates: one event is one `Detection`. An open disaster of the same type is used instead of making another, and a
closed one is not opened again unless the signs get worse, or end and come back.
The sources say that something happened in the city, not which streets were hit. So a detected disaster has no danger area
(`area_known` is false) until an official marks it. Until then it blocks no roads, hospitals or shelters.
"""
import json
import logging
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from statistics import median

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents.specialists import LEVELS
from app.agents.watch import CITY, NEEDS, WatchAgent
from app.config import settings
from app.db import SessionLocal
from app.models.tables import Detection, Disaster, SOSRequest, User, WeatherReading, now
from app.services import external, workflow
from app.services.external import ServiceDown
from app.services.geo import in_area, km
from app.services.realtime import hub

log = logging.getLogger(__name__)
EMAIL = "automatic-detection@demo.local"
INDIA = timezone(timedelta(hours=5, minutes=30))
WIDE_KM = 12                       # the whole city, kept as the size until an official marks the danger area
WARNING_BYTES = 40_000_000         # each warning comes with the outline of its districts, so a stormy day is large
agent = WatchAgent()

# ---------- the sources: each returns a part of `seen` and one line for the page ----------


def _json(url: str, **params):
    body = external._get(url, WARNING_BYTES, **params)
    return json.loads(body) if body.strip() else {}  # GDACS answers with nothing at all when it has no event


def weather() -> tuple[dict, str]:
    hourly = _json(settings.WEATHER_URL, latitude=round(CITY[0], 2), longitude=round(CITY[1], 2), hourly="precipitation,wind_gusts_10m",
                   past_hours=24, forecast_hours=25, timeformat="unixtime")["hourly"]
    hours = list(zip(hourly["time"], hourly["precipitation"], hourly["wind_gusts_10m"]))  # each value is for the hour before
    time = now().timestamp()
    past = [h for h in hours if time - 24 * 3600 < h[0] <= time]
    if len(past) < 20 or any(h[1] is None or h[2] is None for h in past):
        raise ValueError("hours are missing")
    rain, gust = sum(h[1] for h in past), max(h[2] for h in past[-3:])
    coming = sum(h[1] or 0 for h in hours if h[0] > time)
    return ({"rain_24h_mm": round(rain, 1), "gust_kmh": gust, "rain_next_24h_mm": round(coming, 1)},
            f"{rain:.0f} mm of rain in the last 24 hours, {coming:.0f} mm expected in the next 24. Gusts up to {gust:.0f} km/h.")


def earthquakes() -> tuple[dict, str]:
    rows = _json("https://earthquake.usgs.gov/fdsnws/event/1/query", format="geojson", latitude=CITY[0], longitude=CITY[1],
                 maxradiuskm=500, minmagnitude=3, starttime=(now() - timedelta(hours=24)).strftime("%Y-%m-%dT%H:%M:%S"))["features"]
    quakes = [{"magnitude": p["mag"], "depth_km": max(0, depth or 0), "lat": lat, "lon": lon, "url": p["url"],
               "time": datetime.fromtimestamp(p["time"] / 1000, timezone.utc)}
              for r in rows if (p := r["properties"])["mag"] is not None and p["type"] == "earthquake" for lon, lat, depth in [r["geometry"]["coordinates"]]]
    return {"quakes": quakes}, f"{len(quakes) or 'No'} {'earthquake' if len(quakes) == 1 else 'earthquakes'} within 500 km in the last 24 hours."


def _gdacs(kinds: str, days: int, **more) -> list[dict]:
    day = now().date()
    rows = _json("https://www.gdacs.org/gdacsapi/api/events/geteventlist/SEARCH", eventlist=kinds, alertlevel="green;orange;red",
                 fromdate=day - timedelta(days=days), todate=day + timedelta(days=1), **more).get("features", [])
    since = now() - timedelta(days=days)
    return [{"name": p["name"], "lat": r["geometry"]["coordinates"][1], "lon": r["geometry"]["coordinates"][0], "url": p["url"]["report"]}
            for r in rows if datetime.fromisoformat((p := r["properties"])["todate"]).replace(tzinfo=timezone.utc) >= since]


def storms_and_fires() -> tuple[dict, str]:
    storms, fires = _gdacs("TC", 1), _gdacs("WF", 2, country="India")  # a storm at sea belongs to no country
    near = [round(km(CITY, (s["lat"], s["lon"]))) for s in storms]
    fire = [round(km(CITY, (f["lat"], f["lon"]))) for f in fires]
    return ({"storms": storms, "fires": fires},
            f"{f'Nearest cyclone: {min(near)} km away.' if near else 'No cyclone is active.'} "
            f"{f'Nearest large fire in India: {min(fire)} km away.' if fire else 'No large fire is burning in India.'}")


def _hazard(alert: dict) -> str | None:
    kind = alert.get("disaster_type", "").lower()
    return "CYCLONE" if "cyclon" in kind else "FLOOD" if "flood" in kind or "rain" in kind else None


def _ended(alert: dict) -> bool:
    try:
        return datetime.strptime(alert["effective_end_time"].replace(" IST", ""), "%a %b %d %H:%M:%S %Y").replace(tzinfo=INDIA) < now()
    except (KeyError, ValueError):
        return False


def official_warnings() -> tuple[dict, str]:
    """Orange and red warnings of the Indian authorities for the city. Yellow ones are too common to count as a sign."""
    alerts = [a for a in _json("https://sachet.ndma.gov.in/cap_public_website/FetchLocationWiseAlerts",
                               lat=round(CITY[0], 2), long=round(CITY[1], 2), radius=10)["alerts"] if not _ended(a)]
    found = [{"hazard": hazard, "by": a.get("alert_source") or "NDMA", "url": "https://sachet.ndma.gov.in/",
              "text": f"{a['severity_color'].capitalize()} warning: {a.get('warning_message') or a['disaster_type']}"[:400]}
             for a in alerts if a.get("severity_color", "").lower() in ("orange", "red") and (hazard := _hazard(a))]
    return {"warnings": found}, (f"{len(found)} serious flood or cyclone {'warning' if len(found) == 1 else 'warnings'} for the city." if found
                                 else "No serious flood or cyclone warning for the city.")


SOURCES = {"Open-Meteo": ("Rain and wind", weather), "USGS": ("Earthquakes", earthquakes),
           "GDACS": ("Cyclones and large fires", storms_and_fires), "NDMA Sachet": ("Official warnings in India", official_warnings)}
_state: dict = {"checked_at": None, "sources": {}}  # kept in memory, because the first check runs when the app starts
_checking = threading.Lock()


def _ask(name: str) -> tuple[dict, dict]:
    try:
        seen, text = SOURCES[name][1]()
        return seen, {"ok": True, "text": text}
    except ServiceDown as error:
        return {}, {"ok": False, "text": str(error)}
    except Exception:
        log.exception("%s sent something unexpected", name)
        return {}, {"ok": False, "text": "Sent an answer that this app does not understand."}


def check() -> None:
    """Ask every source at the same time and act on the answers. Runs every few minutes, and from the button."""
    if not _checking.acquire(blocking=False):
        return  # a check is already running
    try:
        seen: dict = {}
        with ThreadPoolExecutor(len(SOURCES)) as pool:
            for name, (part, reading) in zip(SOURCES, pool.map(_ask, SOURCES)):
                seen.update(part)
                _state["sources"][name] = reading
        with workflow.LOCK, SessionLocal() as db:
            news = apply(db, seen)
            _keep_forecast(db, seen)
            if news:
                workflow.replan(db, " ".join(news))
            db.commit()
        _state["checked_at"] = now()
        hub.publish("everything" if news else "detection", None if news else workflow.GOV)
    finally:
        _checking.release()


def _keep_forecast(db: Session, seen: dict) -> None:
    """The rain forecast also counts when the agents rate a flood, so nobody has to fetch it by hand."""
    if "rain_next_24h_mm" in seen and not external.latest_weather(db, timedelta(minutes=55)):
        db.add(WeatherReading(rain_24h_mm=seen["rain_next_24h_mm"], source="api.open-meteo.com"))


# ---------- from findings to records ----------

def worse(a: str, b: str) -> bool:
    return LEVELS.index(a) > LEVELS.index(b)


def _latest(db: Session, kind: str, simulated: bool) -> Detection | None:
    return db.scalar(select(Detection).where(Detection.type == kind, Detection.simulated == simulated).order_by(Detection.id.desc()).limit(1))


def apply(db: Session, seen: dict, simulated: bool = False) -> list[str]:
    """Save what the agent found. Returns one line for each change. The caller holds the lock and commits."""
    found, news = agent.process({"seen": seen})["found"], []
    for kind, needs in NEEDS.items():
        row, name = _latest(db, kind, simulated), kind.lower()
        disaster = db.get(Disaster, row.disaster_id) if row and row.disaster_id else None
        active = disaster is not None and disaster.status == "ACTIVE"
        value = {"FLOOD": seen.get("rain_24h_mm"), "CYCLONE": seen.get("gust_kmh")}.get(kind)
        if active and value is not None:
            disaster.measured = value  # the AssessmentAgent reads it and may recommend another severity
        finding = found.get(kind)
        if not finding:
            if row and row.signs_now and all(n in seen for n in needs):  # a silent source does not mean that it is over
                row.signs_now = False
                if row.status == "WATCHING":
                    row.status = "OVER"
                news.append(f"The signs of a {name} have ended.")
                workflow.audit(db, "DETECTION_SIGNS_ENDED", {"detection_id": row.id, "type": kind})
            continue
        happened, severity = finding["happened"], finding["severity"]
        if row and not active:
            again = finding["certain"] and disaster is not None and (worse(severity, row.severity) or (
                happened and row.happened_at and happened - workflow.in_utc(row.happened_at) > timedelta(minutes=10)))
            if not row.signs_now or again:
                row = None  # a new event
        if row is None:
            row = Detection(type=kind, severity=severity, headline="", signs="[]", simulated=simulated)
            db.add(row)
            if not finding["certain"]:
                news.append(f"Watching for a {name}. {finding['headline']}.")
                workflow.audit(db, "DETECTION_WATCHING", {"type": kind, "headline": finding["headline"]})
        elif disaster is not None and not active:
            row.last_seen = now()  # an official has closed it, and it has not become worse
            continue
        row.headline, row.signs, row.signs_now, row.last_seen = finding["headline"], json.dumps(finding["signs"]), True, now()
        row.happened_at = happened or row.happened_at
        before, row.severity = row.severity, severity if worse(severity, row.severity) or not active else row.severity
        db.flush()
        if finding["certain"] and not active:
            news.append(_record(db, row, finding))
        elif active and worse(severity, before):
            if not disaster.confirmed and worse(severity, disaster.severity):  # later, the agents recommend it and an official decides
                workflow.audit(db, "DISASTER_UPDATED", {"disaster_id": disaster.id, "severity": severity, "before": disaster.severity, "by": agent.name})
                disaster.severity = severity
            news.append(f"The {name} has become more serious. {finding['headline']}.")
    return news


def _record(db: Session, row: Detection, finding: dict) -> str:
    row.status = "RECORDED"
    disaster = db.scalar(select(Disaster).where(Disaster.status == "ACTIVE", Disaster.type == row.type, Disaster.simulated == row.simulated)
                         .order_by(Disaster.id.desc()).limit(1))
    if disaster:  # an official was faster
        row.disaster_id = disaster.id
        disaster.measured = finding["measured"]
        workflow.audit(db, "DETECTION_MATCHED", {"detection_id": row.id, "disaster_id": disaster.id, "headline": row.headline})
        return f"The sources now show the {row.type.lower()} too. {finding['headline']}."
    disaster = Disaster(type=row.type, severity=row.severity, lat=finding["lat"], lon=finding["lon"], radius_km=WIDE_KM, area_known=False,
                        confirmed=False, magnitude=finding["magnitude"], measured=finding["measured"], simulated=row.simulated,
                        created_by=db.scalars(select(User.id).where(User.email == EMAIL)).one())
    db.add(disaster)
    db.flush()
    row.disaster_id = disaster.id
    workflow.audit(db, "DISASTER_DETECTED", {"disaster_id": disaster.id, "type": row.type, "severity": row.severity,
                                             "signs": [s["source"] for s in finding["signs"]], "headline": row.headline, "agent": agent.name})
    return f"{row.type.capitalize()} found and recorded automatically. {finding['headline']}."


def suggested_area(db: Session, disaster: Disaster) -> dict | None:
    """Where people call for help from. Three calls are enough for a first circle, which an official checks."""
    calls = [(s.lat, s.lon) for s in db.scalars(select(SOSRequest).where(
        SOSRequest.disaster_id == disaster.id, SOSRequest.emergency_type != "SUPPLIES", SOSRequest.status != "REJECTED"))]
    if len(calls) < 3:
        return None
    centre = (round(median(c[0] for c in calls), 5), round(median(c[1] for c in calls), 5))
    away = sorted(km(centre, c) for c in calls)
    return {"lat": centre[0], "lon": centre[1], "radius_km": round(min(5, max(0.5, away[int((len(away) - 1) * 0.8)] + 0.3)), 1), "calls": len(calls)} \
        if in_area(*centre) else None


def overview(db: Session) -> dict:
    """What the page shows: the sources, what is being watched, and why each open disaster was recorded."""
    def shown(row: Detection) -> dict:
        disaster = db.get(Disaster, row.disaster_id) if row.disaster_id else None
        open_now = disaster is not None and disaster.status == "ACTIVE"
        return {**workflow.as_dict(row), "signs": json.loads(row.signs), "open": open_now,
                "suggested_area": suggested_area(db, disaster) if open_now and not disaster.area_known else None}
    rows = [shown(r) for r in db.scalars(select(Detection).order_by(Detection.id.desc()).limit(30))]
    return {"minutes": settings.DETECT_MINUTES, "checked_at": _state["checked_at"],
            "sources": [{"name": name, "watches": watches, **_state["sources"].get(name, {"ok": None, "text": "Not checked yet."})}
                        for name, (watches, _) in SOURCES.items()],
            "watching": [r for r in rows if r["status"] == "WATCHING"], "recorded": [r for r in rows if r["open"]]}
