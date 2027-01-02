"""Each test run uses a temporary SQLite file, or TEST_DATABASE_URL if set (its tables are erased)."""
import os
import tempfile

os.environ["DATABASE_URL"] = os.environ.get("TEST_DATABASE_URL") or f"sqlite:///{tempfile.mkdtemp()}/test.db"
os.environ["ROADS_FILE"] = "none"  # tests use the simulated roads, so results do not depend on map updates

os.environ["DETECT_MINUTES"] = "0"  # tests never call the outside sources
os.environ["AI_API_KEY"] = ""  # tests never call a real AI service

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.api import limits
from app.config import settings
from app.db import Base, SessionLocal, engine
from app.main import app
from app.services import claims


@pytest.fixture
def client():
    Base.metadata.drop_all(engine)
    with engine.begin() as connection:
        connection.execute(text("DROP TABLE IF EXISTS alembic_version"))
    limits._failures.clear()
    claims._claims.clear()
    with TestClient(app) as c:
        yield c


@pytest.fixture
def db(client):
    with SessionLocal() as session:
        yield session


@pytest.fixture
def as_role(client):
    def login(name: str) -> dict:
        body = {"email": f"{name}@demo.local", "password": settings.DEMO_PASSWORD}
        return {"Authorization": "Bearer " + client.post("/api/auth/login", json=body).json()["token"]}
    return login


@pytest.fixture
def gov(as_role):
    return as_role("government")


@pytest.fixture
def ravi(client, gov):
    """A second official, added by the admin."""
    login = {"email": "ravi@example.com", "password": "longenough"}
    assert client.post("/api/officials", json={"name": "Ravi", **login}, headers=gov).status_code == 201
    return {"Authorization": "Bearer " + client.post("/api/auth/login", json=login).json()["token"]}


@pytest.fixture
def citizen(as_role):
    return as_role("citizen")


@pytest.fixture
def flood(client, gov):
    body = {"type": "FLOOD", "severity": "MEDIUM", "lat": 17.735, "lon": 83.275, "radius_km": 2.0, "water_level_m": 1.9}
    return client.post("/api/disasters", json=body, headers=gov).json()


@pytest.fixture
def send_sos(client, citizen):
    def send(**changes):
        body = {"lat": 17.733, "lon": 83.272, "emergency_type": "MEDICAL", "severity": "CRITICAL", "people": 3, **changes}
        return client.post("/api/sos", json=body, headers=citizen)
    return send


@pytest.fixture
def plans(client, gov):
    def get(kind="SOS_RESPONSE", status="PENDING"):
        rows = client.get(f"/api/recommendations?status={status}", headers=gov).json()
        return [r for r in rows if r["kind"] == kind]
    return get
