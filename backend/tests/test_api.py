import pytest
from sqlalchemy import select
from starlette.websockets import WebSocketDisconnect

from app.models.tables import LoginSession, User
from app.security import check_password, hash_password


def test_passwords_and_tokens_are_not_stored_in_plain_text(client, db, gov):
    user = db.scalar(select(User).where(User.role == "GOVERNMENT"))
    assert "demo1234" not in user.password_hash and hash_password("a") != hash_password("a")
    assert not check_password("", "!") and not check_password("!", "!")
    token = gov["Authorization"].split()[1]
    assert token not in list(db.scalars(select(LoginSession.token_hash)))


def test_login_logout(client, gov):
    assert client.post("/api/auth/login", json={"email": "government@demo.local", "password": "no"}).status_code == 401
    assert client.get("/api/audit", headers=gov).status_code == 200
    client.post("/api/auth/logout", headers=gov)
    assert client.get("/api/audit", headers=gov).status_code == 401


def test_sign_up_cannot_choose_a_role(client):
    body = {"name": "A", "email": "a@example.com", "password": "longenough"}
    assert client.post("/api/auth/register", json={**body, "role": "GOVERNMENT"}).status_code == 422
    assert client.post("/api/auth/register", json=body).json()["role"] == "CITIZEN"
    assert client.post("/api/auth/register", json=body).status_code == 409


ALL = {"government", "medical", "citizen", "news"}


@pytest.mark.parametrize("method, path, body, allowed", [
    ("GET", "/api/situation", None, ALL), ("GET", "/api/alerts", None, ALL), ("GET", "/api/news", None, ALL),
    ("GET", "/api/recommendations", None, {"government"}), ("GET", "/api/audit", None, {"government"}),
    ("GET", "/api/simulations/latest", None, {"government"}), ("GET", "/api/sos", None, {"government", "citizen"}),
    ("GET", "/api/evacuation?lat=17.73&lon=83.27", None, {"citizen"}),
    ("POST", "/api/news", {"source": "x", "content": "y"}, {"government"}),
    ("PUT", "/api/hospitals/1", {"available_beds": 1, "icu_capacity": 1, "ambulances": 1, "medical_kits": 1}, {"medical"}),
    ("POST", "/api/sos", {"lat": 17.73, "lon": 83.27, "emergency_type": "TRAPPED", "severity": "HIGH"}, {"citizen"})])
def test_each_role_reaches_only_its_functions(client, as_role, method, path, body, allowed):
    assert client.request(method, path, json=body).status_code == 401
    for name in ALL:
        code = client.request(method, path, json=body, headers=as_role(name)).status_code
        assert (code < 300) if name in allowed else (code == 403), f"{name} got {code}"


@pytest.mark.parametrize("bad", [{"lat": 40.0}, {"severity": "HUGE"}, {"people": 0}, {"people": 51},
                                 {"emergency_type": "X"}, {"extra": 1}, {"lat": None}])
def test_invalid_sos_is_refused(client, citizen, send_sos, bad):
    assert send_sos(**bad).status_code == 422
    assert client.get("/api/sos", headers=citizen).json() == []


def test_citizens_cannot_see_each_other(client, gov, flood, send_sos, plans):
    send_sos()
    client.post(f"/api/recommendations/{plans()[0]['id']}/decision", json={"approve": True}, headers=gov)
    body = {"name": "B", "email": "b@example.com", "password": "longenough"}
    other = {"Authorization": "Bearer " + client.post("/api/auth/register", json=body).json()["token"]}
    assert client.get("/api/sos", headers=other).json() == []
    assert client.get("/api/alerts", headers=other).json() == []
    assert "teams" not in client.get("/api/situation", headers=other).json()


def test_everyone_is_told_which_shelters_are_flooded(client, citizen, flood):
    rows = client.get("/api/situation", headers=citizen).json()["shelters"]
    assert [s["name"] for s in rows if s["flooded"]] == ["Riverbank School"]


def test_negative_capacity_is_refused(client, as_role):
    body = {"available_beds": -1, "icu_capacity": 1, "ambulances": 1, "medical_kits": 1}
    assert client.put("/api/hospitals/1", json=body, headers=as_role("medical")).status_code == 422


def test_news_verdict_is_human(client, gov, as_role):
    report = client.post("/api/news", json={"source": "x", "content": "y"}, headers=gov).json()
    url = f"/api/news/{report['id']}/verdict"
    assert report["verification_status"] == "UNVERIFIED"
    assert client.post(url, json={"status": "VERIFIED"}, headers=as_role("news")).status_code == 403
    assert client.post(url, json={"status": "VERIFIED"}, headers=gov).json()["verification_status"] == "VERIFIED"


def test_live_updates_need_a_login_and_reach_the_official(client, gov, flood, send_sos):
    with client.websocket_connect("/ws") as ws:
        ws.send_text("wrong")
        with pytest.raises(WebSocketDisconnect):
            ws.receive_json()
    with client.websocket_connect("/ws") as ws:
        ws.send_text(gov["Authorization"].split()[1])
        assert ws.receive_json() == {"changed": "everything"}
        send_sos()
        assert {ws.receive_json()["changed"], ws.receive_json()["changed"]} == {"sos", "recommendations"}


def test_odd_input_is_refused_not_a_crash(client, gov, citizen):
    headers = {**citizen, "Content-Type": "application/json"}
    for number in ("NaN", "Infinity", "1e400"):
        body = '{"lat": %s, "lon": 83.27, "emergency_type": "TRAPPED", "severity": "LOW"}' % number
        assert client.post("/api/sos", content=body, headers=headers).status_code == 422
    assert client.post("/api/sos/999999999999999999999/resolve", headers=gov).status_code == 422
    assert client.post("/api/news", json={"source": "a", "content": "b\x00c"}, headers=gov).json()["content"] == "bc"


def test_an_sos_is_accepted_everywhere_the_map_covers(client, gov, citizen, send_sos, plans):
    """17.7730, 83.2182 was refused in version 3 although the map showed it."""
    assert send_sos(lat=17.7730, lon=83.2182).status_code == 201
    assert plans()[0]["content"]["team"]
    south, west, north, east = client.get("/api/situation", headers=citizen).json()["area"]
    assert send_sos(lat=south, lon=west).status_code == send_sos(lat=north, lon=east).status_code == 201
    refused = send_sos(lat=28.6139, lon=77.2090)
    assert refused.status_code == 422 and "outside the area" in refused.text and "simulat" not in refused.text
