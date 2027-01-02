"""Several officials share the requests: claiming, and who may add officials."""
from concurrent.futures import ThreadPoolExecutor

import pytest

from app.services import claims


@pytest.fixture
def act(client):
    def call(who, method, path, body=None):
        return client.request(method, "/api" + path, json=body, headers=who)
    return call


@pytest.fixture
def rec(flood, send_sos, plans):
    send_sos()
    return plans()[0]["id"]


def seen(act, who, rec_id):
    return next(r["claim"] for r in act(who, "GET", "/recommendations").json() if r["id"] == rec_id)


def test_a_claimed_request_is_shown_to_everyone_and_only_its_official_can_decide(act, gov, ravi, rec):
    assert seen(act, gov, rec) is None
    assert act(ravi, "POST", f"/recommendations/{rec}/claim").status_code == 204
    assert seen(act, ravi, rec)["mine"] and seen(act, gov, rec) == {"name": "Ravi", "mine": False, "seconds_left": 120}
    for path, body in (("claim", None), ("decision", {"approve": True, "accept_gaps": True}), ("change", {"shelter": 0})):
        refused = act(gov, "POST", f"/recommendations/{rec}/{path}", body)
        assert refused.status_code == 409 and "Ravi is handling this" in refused.json()["detail"]
    assert act(ravi, "POST", f"/recommendations/{rec}/decision", {"approve": True, "accept_gaps": True}).status_code == 200
    assert act(gov, "POST", f"/recommendations/{rec}/claim").status_code == 409  # already decided


def test_a_claim_ends_after_two_minutes_unless_it_is_renewed(act, gov, ravi, rec, monkeypatch):
    clock = [1000.0]
    monkeypatch.setattr(claims.time, "monotonic", lambda: clock[0])
    act(ravi, "POST", f"/recommendations/{rec}/claim")
    clock[0] += 100
    act(ravi, "POST", f"/recommendations/{rec}/claim")  # "I need more time"
    clock[0] += 100
    assert act(gov, "POST", f"/recommendations/{rec}/claim").status_code == 409
    clock[0] += 21
    assert seen(act, gov, rec) is None
    assert act(gov, "POST", f"/recommendations/{rec}/claim").status_code == 204
    assert act(ravi, "POST", f"/recommendations/{rec}/decision", {"approve": False, "note": "x"}).status_code == 409


def test_a_claim_survives_when_the_agents_replace_the_plan(act, gov, ravi, rec, plans):
    act(ravi, "POST", f"/recommendations/{rec}/claim")
    team = next(t["id"] for t in act(ravi, "GET", f"/recommendations/{rec}/options").json()["team"]
                if t["id"] != plans()[0]["content"]["team"]["id"])
    new = act(ravi, "POST", f"/recommendations/{rec}/change", {"team": team}).json()["id"]
    assert new != rec and seen(act, gov, new)["name"] == "Ravi"
    assert act(ravi, "POST", f"/recommendations/{rec}/claim").status_code == 204  # the page still had the old plan


def test_one_request_at_a_time_and_putting_it_back(act, gov, ravi, rec, send_sos, plans):
    send_sos(emergency_type="SUPPLIES", severity="LOW")
    other = next(r["id"] for r in plans() if r["id"] != rec)
    act(ravi, "POST", f"/recommendations/{rec}/claim")
    act(ravi, "POST", f"/recommendations/{other}/claim")
    assert seen(act, gov, rec) is None and seen(act, gov, other)
    act(ravi, "DELETE", "/claim")
    assert seen(act, gov, other) is None
    act(ravi, "POST", f"/recommendations/{rec}/claim")
    act(ravi, "POST", "/auth/logout")
    assert seen(act, gov, rec) is None


def test_two_officials_at_the_same_moment(act, gov, ravi, rec):
    with ThreadPoolExecutor(2) as pool:
        codes = list(pool.map(lambda who: act(who, "POST", f"/recommendations/{rec}/claim").status_code, (gov, ravi)))
    assert sorted(codes) == [204, 409]


def test_only_the_admin_adds_and_removes_officials(act, client, gov, ravi, citizen, rec):
    person = {"name": "Meera", "email": "Meera@example.com", "password": "longenough"}
    for who in (ravi, citizen):
        assert act(who, "POST", "/officials", person).status_code == 403 == act(who, "GET", "/officials").status_code
    assert act(gov, "POST", "/officials", person).status_code == 201
    assert act(gov, "POST", "/officials", person).status_code == 409
    assert act(gov, "POST", "/officials", {**person, "email": "citizen@demo.local"}).status_code == 409
    rows = act(gov, "GET", "/officials").json()
    assert [(r["name"], r["admin"]) for r in rows[1:]] == [("Ravi", False), ("Meera", False)] and rows[0]["admin"]
    assert act(gov, "DELETE", f"/officials/{rows[0]['id']}").status_code == 409  # not yourself

    act(ravi, "POST", f"/recommendations/{rec}/claim")
    assert act(gov, "DELETE", f"/officials/{rows[1]['id']}").status_code == 204
    assert act(ravi, "GET", "/recommendations").status_code == 401 and seen(act, gov, rec) is None
    login = {"email": "ravi@example.com", "password": "longenough"}
    assert client.post("/api/auth/login", json=login).status_code == 401
    assert act(gov, "POST", "/officials", {"name": "Ravi", **login}).status_code == 201  # access given again
    assert client.post("/api/auth/login", json=login).json()["admin"] is False
