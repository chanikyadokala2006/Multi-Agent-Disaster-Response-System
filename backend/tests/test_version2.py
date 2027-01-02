import json
from datetime import timedelta
from pathlib import Path

import httpx
import pytest
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from fastapi.testclient import TestClient
from sqlalchemy import func, select, text

from app.config import settings
from app.db import Base, engine
from app.main import app
from app.models.tables import (Alert, AuditLog, Hospital, NewsReport, Recommendation, Shelter, SOSRequest,
                               WeatherReading, now)
from app.services import external, privacy, scenario, spatial
from app.services.geo import Roads, in_flood, km

WEATHER = {"hourly": {"time": ["a", "b", "c"], "precipitation": [10.5, None, 50]}}
RSS = """<?xml version="1.0"?><rss version="2.0"><channel><title>GDACS</title>
<item><title>Green flood alert in India</title><description>Flood in India</description><link>https://www.gdacs.org/r?id=1</link></item>
<item><title>Flood in Ecuador</title><description>x</description><link>https://www.gdacs.org/r?id=2</link></item>
<item><title>Quake on the Southwest Indian Ridge</title><description>x</description><link>https://www.gdacs.org/r?id=3</link></item>
<item><title>India, bad link</title><description>x</description><link>javascript:alert(1)</link></item>
</channel></rss>"""


def decide(client, gov, rec, approve=True, **extra):
    return client.post(f"/api/recommendations/{rec['id']}/decision", json={"approve": approve, "note": "ok", **extra}, headers=gov)


@pytest.fixture
def outside(monkeypatch):
    """Stands in for the internet. Tests never contact the real services."""
    answers, calls = {}, []

    def handle(request):
        calls.append(request)
        answer = answers.get(request.url.host, httpx.Response(503))
        if isinstance(answer, Exception):
            raise answer
        return answer
    fake = httpx.Client(transport=httpx.MockTransport(handle))
    monkeypatch.setattr(external.httpx, "stream", fake.stream)
    answers["calls"] = calls
    return answers


# ---------- redirects ----------

@pytest.fixture
def dispatched(client, gov, flood, send_sos, plans):
    """A patient and family sent to places that are dry at 1.0 km but flooded at 2.8 km."""
    client.patch(f"/api/disasters/{flood['id']}", json={"radius_km": 1.0}, headers=gov)
    others = [s for s in client.get("/api/situation", headers=gov).json()["shelters"] if s["id"] != 1]

    def fill(full):  # while the others are full, Riverbank School is the only choice
        for s in others:
            body = {"capacity": s["capacity"], "occupancy": s["capacity"] if full else s["occupancy"]}
            client.put(f"/api/shelters/{s['id']}", json=body, headers=gov)
    fill(True)
    sos = send_sos(lat=17.746, lon=83.279).json()
    [rec] = plans()
    assert rec["content"]["hospital"]["name"] == "Riverside Hospital"
    assert rec["content"]["shelter"]["name"] == "Riverbank School"
    assert decide(client, gov, rec).status_code == 200
    fill(False)
    return sos


def rise(client, gov, flood):
    client.patch(f"/api/disasters/{flood['id']}", json={"radius_km": 2.8}, headers=gov)


def test_an_approved_place_that_floods_leads_to_a_redirect(client, db, gov, citizen, flood, dispatched, plans):
    assert plans("REDIRECT") == []
    before = {h.name: h.icu_capacity for h in db.scalars(select(Hospital))}
    rise(client, gov, flood)
    [rec] = plans("REDIRECT")
    plan = rec["content"]
    assert plan["from_hospital"]["name"] == "Riverside Hospital" and plan["from_shelter"]["name"] == "Riverbank School"
    assert len(client.get("/api/alerts", headers=citizen).json()) == 1, "no new alert before approval"
    assert decide(client, gov, rec).status_code == 200
    message = client.get("/api/alerts", headers=citizen).json()[0]["message"]
    assert "Do not go to Riverside Hospital" in message and plan["shelter"]["name"] in message
    db.expire_all()
    after = {h.name: h.icu_capacity for h in db.scalars(select(Hospital))}
    assert after["Riverside Hospital"] == before["Riverside Hospital"] + 1
    assert after[plan["hospital"]["name"]] == before[plan["hospital"]["name"]] - 1
    assert db.get(Shelter, 1).occupancy == 10
    assert plans("REDIRECT") == [], "the new places are dry"
    assert client.post(f"/api/sos/{dispatched['id']}/resolve", headers=gov).status_code == 200


def test_a_rejected_redirect_is_not_repeated(client, gov, flood, dispatched, plans):
    rise(client, gov, flood)
    decide(client, gov, plans("REDIRECT")[0], approve=False)
    client.patch(f"/api/disasters/{flood['id']}", json={"water_level_m": 2.2}, headers=gov)
    assert plans("REDIRECT") == []
    sos = client.get("/api/sos", headers=gov).json()[0]
    assert sos["status"] == "DISPATCHED", "rejecting a redirect keeps the original response"


def test_a_redirect_with_no_space_warns_now_and_offers_a_place_later(client, gov, citizen, flood, dispatched, plans):
    for i in (2, 3, 4):
        client.put(f"/api/shelters/{i}", json={"capacity": 10, "occupancy": 10}, headers=gov)
    rise(client, gov, flood)
    [rec] = plans("REDIRECT")
    assert rec["content"]["gaps"] == ["No safe shelter has space"]
    assert decide(client, gov, rec).status_code == 409
    assert decide(client, gov, rec, accept_gaps=True).status_code == 200
    assert "Stay with the rescue team" in client.get("/api/alerts", headers=citizen).json()[0]["message"]
    assert plans("REDIRECT") == [], "do not repeat the same warning"
    client.put("/api/shelters/3", json={"capacity": 100, "occupancy": 10}, headers=gov)
    [rec] = plans("REDIRECT")
    assert rec["content"]["shelter"]["name"] == "College Campus" and not rec["content"]["gaps"]


# ---------- shelters, login limit, retention ----------

def test_only_officials_edit_shelters_and_numbers_must_fit(client, as_role, gov):
    body = {"capacity": 50, "occupancy": 20}
    assert client.put("/api/shelters/1", json=body, headers=as_role("citizen")).status_code == 403
    assert client.put("/api/shelters/1", json={"capacity": 5, "occupancy": 6}, headers=gov).status_code == 422
    assert client.put("/api/shelters/99", json=body, headers=gov).status_code == 404
    assert client.put("/api/shelters/1", json=body, headers=gov).json()["capacity"] == 50


def test_repeated_wrong_passwords_are_blocked_for_that_account_only(client):
    def login(who, password):
        return client.post("/api/auth/login", json={"email": f"{who}@demo.local", "password": password}).status_code
    assert [login("government", "x") for _ in range(6)] == [401] * 5 + [429]
    assert login("government", settings.DEMO_PASSWORD) == 429
    assert login("citizen", settings.DEMO_PASSWORD) == 200


def test_old_finished_requests_lose_their_exact_location(client, db, gov, flood, send_sos, plans):
    for _ in range(2):
        send_sos(note="Blue house")
    decide(client, gov, plans()[0], approve=False)
    db.query(SOSRequest).update({"submitted_at": now() - timedelta(days=31)})
    db.commit()
    assert privacy.anonymise_old_requests(db) == 1
    assert privacy.anonymise_old_requests(db) == 0
    done = db.scalar(select(SOSRequest).where(SOSRequest.status == "REJECTED"))
    waiting = db.scalar(select(SOSRequest).where(SOSRequest.status == "UNDER_REVIEW"))
    assert (done.lat, done.lon, done.note) == (17.73, 83.27, "")
    assert waiting.note == "Blue house", "open requests are never blurred"
    stored = " ".join(db.scalars(select(Recommendation.content).where(Recommendation.sos_request_id == done.id)))
    assert "17.733" not in stored and "path" not in stored
    assert client.get("/api/recommendations?status=REJECTED", headers=gov).status_code == 200


# ---------- outside services ----------

def test_weather_is_saved_and_reused(client, db, gov, outside):
    outside["api.open-meteo.com"] = httpx.Response(200, json=WEATHER)
    assert client.post("/api/weather/refresh", headers=gov).json()["rain_24h_mm"] == 60.5
    client.post("/api/weather/refresh", headers=gov)
    assert len(outside["calls"]) == 1 and db.scalar(select(func.count(WeatherReading.id))) == 1
    sent = dict(outside["calls"][0].url.params)
    assert sent == {"latitude": "17.74", "longitude": "83.28", "hourly": "precipitation", "forecast_hours": "24"}


@pytest.mark.parametrize("answer", [httpx.Response(500), httpx.ConnectTimeout("slow"), httpx.Response(200, text="<html>"),
                                    httpx.Response(200, json={"hourly": {}}), httpx.Response(200, json=[])])
def test_a_broken_weather_service_changes_nothing(client, db, gov, flood, send_sos, plans, outside, answer):
    db.add(WeatherReading(rain_24h_mm=5, source="old"))
    db.query(WeatherReading).update({"fetched_at": now() - timedelta(hours=1)})
    db.commit()
    outside["api.open-meteo.com"] = answer
    assert client.post("/api/weather/refresh", headers=gov).status_code == 502
    assert client.get("/api/weather", headers=gov).json()["rain_24h_mm"] == 5
    assert send_sos().status_code == 201 and len(plans()) == 1


def test_a_request_limit_is_explained(client, gov, outside):
    outside["api.open-meteo.com"] = httpx.Response(429, json={"error": True, "reason": "limit"})
    assert "request limit" in client.post("/api/weather/refresh", headers=gov).json()["detail"]


def test_news_feed_is_filtered_checked_and_not_repeated(client, db, gov, outside):
    outside["www.gdacs.org"] = httpx.Response(200, text=RSS)
    result = client.post("/api/news/refresh", headers=gov).json()
    assert (result["items_read"], result["added"]) == (4, 1)
    assert client.post("/api/news/refresh", headers=gov).json()["added"] == 0
    [report] = db.scalars(select(NewsReport))
    assert report.source == "gdacs.org" and report.verification_status == "CORROBORATED"


@pytest.mark.parametrize("body", ["not xml", '<!DOCTYPE a [<!ENTITY x "y">]><rss><channel><item><title>&x; India</title></item></channel></rss>'])
def test_unsafe_or_broken_feeds_are_refused(client, db, gov, outside, body):
    outside["www.gdacs.org"] = httpx.Response(200, text=body)
    assert client.post("/api/news/refresh", headers=gov).status_code == 502
    assert db.scalar(select(func.count(NewsReport.id))) == 0


def test_outside_services_are_for_officials(client, as_role):
    for path in ("/api/weather/refresh", "/api/news/refresh"):
        assert client.post(path, headers=as_role("citizen")).status_code == 403


# ---------- database ----------

def test_migrations_match_the_models(client):
    def ours(_, name, kind, reflected, __):
        return not (kind == "table" and reflected and name not in Base.metadata.tables) and "location" not in (name or "")
    with engine.connect() as connection:
        context = MigrationContext.configure(connection, opts={"include_object": ours, "compare_type": True})
        assert compare_metadata(context, Base.metadata) == []


def test_a_database_from_the_first_version_is_upgraded(client, db, gov):
    if engine.dialect.name != "sqlite":
        pytest.skip("The first version was delivered with SQLite")
    client.post("/api/news", json={"source": "old", "content": "kept"}, headers=gov)
    with engine.begin() as connection:  # turn the file back into what version 1 created
        for statement in ("DROP TABLE detections", "DROP TABLE ai_reviews", "DROP TABLE restock_orders", "DROP TABLE public_messages", "DROP TABLE road_closures",
                          "DROP TABLE weather_readings", "DROP TABLE alembic_version", "DROP INDEX ix_news_reports_url",
                          "ALTER TABLE news_reports DROP COLUMN url", "ALTER TABLE sos_requests DROP COLUMN anonymised",
                          *(f"ALTER TABLE {table} DROP COLUMN {name}" for table, name in (
                              ("disasters", "magnitude"), ("sos_requests", "official_choices"), ("hospitals", "kits_per_day"),
                              ("hospitals", "fuel_l"), ("hospitals", "fuel_per_day"), ("hospitals", "counted_at"),
                              ("shelters", "water_l"), ("shelters", "counted_at"), ("hospitals", "start_values"), ("shelters", "start_values"),
                              ("rescue_teams", "start_values"), ("simulation_runs", "scenario"), ("users", "is_admin"),
                              ("disasters", "area_known"), ("disasters", "confirmed"), ("disasters", "measured")))):
            connection.execute(text(statement))
    with TestClient(app):
        assert db.scalar(select(NewsReport.content)) == "kept"
        assert db.scalar(select(func.count(AuditLog.id))) > 0


def test_postgis_and_python_agree(client, db, gov, flood):
    if engine.dialect.name == "postgresql":
        assert db.scalar(text("SELECT count(*) FROM shelters WHERE ST_Y(location::geometry) = lat")) == 4
    for radius in (0.5, 1.6, 2.0, 2.8, 5):
        client.patch(f"/api/disasters/{flood['id']}", json={"radius_km": radius}, headers=gov)
        db.expire_all()
        zone = [{**flood, "radius_km": radius}]
        for table in (Hospital, Shelter):
            expected = {f.id for f in db.scalars(select(table)) if in_flood((f.lat, f.lon), zone)}
            assert spatial.flooded_ids(db, table) == expected
    assert spatial.nearest_disaster_id(db, 17.7, 83.3) == flood["id"]


def test_alerts_still_need_an_approved_recommendation(client, db, gov, flood, dispatched, plans):
    rise(client, gov, flood)
    decide(client, gov, plans("REDIRECT")[0])
    for alert in db.scalars(select(Alert)):
        assert db.get(Recommendation, alert.recommendation_id).status == "APPROVED" and alert.authorized_by


def test_road_file_format(tmp_path, monkeypatch):
    path = tmp_path / "roads.json"
    path.write_text(json.dumps({"points": [[17.7, 83.24], [17.71, 83.24], [17.71, 83.25]], "links": [[0, 1], [1, 2]]}))
    monkeypatch.setattr(settings, "ROADS_FILE", path)
    roads = Roads.load()
    assert roads.source == "OpenStreetMap" and roads.near[1] == [(0, 0), (2, 1)]


def test_scenario_places_stand_next_to_real_roads():
    data = json.loads((Path(__file__).resolve().parents[1] / "data" / "roads.json").read_text(encoding="utf-8"))
    places = [row[1:3] for row in scenario.HOSPITALS + scenario.SHELTERS + scenario.TEAMS]
    places += [(d["lat"], d["lon"]) for timeline in scenario.SCENARIOS.values() for _, action, d in timeline if action in ("sos", "road")]
    for place in places:
        assert min(km(place, tuple(p)) for p in data["points"]) < 0.2, place
