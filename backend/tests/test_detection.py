"""Automatic detection: the rules, no false alarms or duplicates, failing sources, and what officials can do."""
import json
from datetime import timedelta

import pytest
from sqlalchemy import select

from app.agents.watch import CITY, WatchAgent, shaking
from app.models.tables import AuditLog, Detection, Disaster, WeatherReading, now
from app.services import detector, external

CALM = {"rain_24h_mm": 0, "gust_kmh": 20, "storms": [], "quakes": [], "fires": [], "warnings": []}
STORM = {"name": "Cyclone Test", "lat": 17.2, "lon": 84.2}  # about 116 km away
RED_RAIN = {"hazard": "FLOOD", "by": "IMD", "text": "Red warning: very heavy rain"}


def quake(magnitude=5.8, lat=17.72, lon=83.29, **more):
    return {"magnitude": magnitude, "depth_km": 10, "lat": lat, "lon": lon, "time": now(), **more}


def seen(**changes):
    return {**CALM, **changes}


@pytest.mark.parametrize("facts, kind, certain, severity", [
    ({"rain_24h_mm": 64}, "FLOOD", None, None),
    ({"rain_24h_mm": 90}, "FLOOD", False, "MEDIUM"),                       # one weak sign is only watched
    ({"warnings": [RED_RAIN]}, "FLOOD", False, "MEDIUM"),
    ({"rain_24h_mm": 90, "warnings": [RED_RAIN]}, "FLOOD", True, "MEDIUM"),  # two sources agree
    ({"rain_24h_mm": 120}, "FLOOD", True, "HIGH"),
    ({"rain_24h_mm": 210}, "FLOOD", True, "CRITICAL"),
    ({"gust_kmh": 80}, "CYCLONE", None, None),                             # a windy summer afternoon
    ({"storms": [STORM]}, "CYCLONE", False, "MEDIUM"),
    ({"storms": [{**STORM, "lat": 10.0}], "gust_kmh": 70}, "CYCLONE", None, None),
    ({"storms": [STORM], "gust_kmh": 70}, "CYCLONE", True, "MEDIUM"),
    ({"gust_kmh": 120}, "CYCLONE", True, "CRITICAL"),
    ({"quakes": [quake(3.5)]}, "EARTHQUAKE", None, None),
    ({"quakes": [quake(4.3)]}, "EARTHQUAKE", False, "LOW"),
    ({"quakes": [quake(5.8)]}, "EARTHQUAKE", True, "HIGH"),
    ({"quakes": [quake(5.8, 14.0, 86.0)]}, "EARTHQUAKE", None, None),      # strong but far away
    ({"fires": [{"name": "Fire", "lat": 17.76, "lon": 83.2}]}, "WILDFIRE", True, "MEDIUM"),
    ({"fires": [{"name": "Fire", "lat": 17.95, "lon": 83.26}]}, "WILDFIRE", False, "MEDIUM"),
    ({"fires": [{"name": "Fire", "lat": 20.0, "lon": 80.0}]}, "WILDFIRE", None, None)])
def test_rules(facts, kind, certain, severity):
    found = WatchAgent().process({"seen": seen(**facts)})["found"]
    assert set(found) <= {kind}
    assert (found[kind]["certain"], found[kind]["severity"]) == (certain, severity) if certain is not None else not found


def test_shaking_falls_with_distance_and_grows_with_magnitude():
    assert shaking(5.8, 10, 5) > shaking(5.8, 10, 60) > shaking(5.8, 10, 300)
    assert shaking(6.5, 10, 50) > shaking(5.5, 10, 50)


def test_a_disaster_is_recorded_once_and_waits_for_an_official(client, db, gov, citizen):
    for _ in range(3):
        detector.apply(db, seen(rain_24h_mm=130))
    db.commit()
    [flood] = client.get("/api/situation", headers=gov).json()["disasters"]
    assert (flood["type"], flood["severity"], flood["confirmed"], flood["area_known"]) == ("FLOOD", "HIGH", False, False)
    assert client.get("/api/situation", headers=citizen).json()["disasters"] == [], "the public sees it after an official agrees"
    assert client.get("/api/alerts", headers=citizen).json() == []
    assert not any(p["flooded"] for p in client.get("/api/situation", headers=gov).json()["hospitals"]), "the place is unknown"
    assert "by itself" in client.get("/api/overview", headers=gov).json()["brief"][0]["text"]
    assert "Found automatically" in client.get("/api/report", headers=gov).json()["sections"][0]["lines"][0]
    [why] = client.get("/api/detection", headers=gov).json()["recorded"]
    assert why["headline"] == "130 mm of rain fell in 24 hours" and why["signs"][0]["source"] == "Open-Meteo"

    assert client.patch(f"/api/disasters/{flood['id']}", json={}, headers=gov).status_code == 200
    [flood] = client.get("/api/situation", headers=citizen).json()["disasters"]
    assert flood["confirmed"] and not flood["area_known"]
    area = {"lat": 17.735, "lon": 83.275, "radius_km": 2, "water_level_m": 1}
    flood = client.patch(f"/api/disasters/{flood['id']}", json=area, headers=gov).json()
    assert flood["area_known"] and flood["lat"] == 17.735 and flood["severity"] == "HIGH"
    assert any(s["flooded"] for s in client.get("/api/situation", headers=gov).json()["shelters"])


def test_it_gets_worse_by_itself_only_until_an_official_has_looked(client, db, gov):
    detector.apply(db, seen(rain_24h_mm=130))
    detector.apply(db, seen(rain_24h_mm=210))
    db.commit()
    [flood] = client.get("/api/situation", headers=gov).json()["disasters"]
    assert flood["severity"] == "CRITICAL"
    client.patch(f"/api/disasters/{flood['id']}", json={"severity": "MEDIUM"}, headers=gov)
    db.expire_all()
    detector.apply(db, seen(rain_24h_mm=220))
    db.commit()
    assert client.get("/api/situation", headers=gov).json()["disasters"][0]["severity"] == "MEDIUM"
    [advice] = [r for r in client.get("/api/recommendations", headers=gov).json() if r["kind"] == "DISASTER_ASSESSMENT"]
    assert advice["content"]["severity"] == "CRITICAL", "the agents recommend it, the official decides"


def close(client, gov, disaster_id):
    assert client.patch(f"/api/disasters/{disaster_id}", json={"status": "CLOSED"}, headers=gov).status_code == 200


def active(db):
    db.expire_all()
    return list(db.scalars(select(Disaster).where(Disaster.status == "ACTIVE")))


def test_a_false_alarm_does_not_come_back_unless_it_gets_worse_or_starts_again(client, db, gov):
    detector.apply(db, seen(rain_24h_mm=130))
    db.commit()
    close(client, gov, active(db)[0].id)
    assert db.scalar(select(AuditLog.id).where(AuditLog.action == "DISASTER_FALSE_ALARM"))
    detector.apply(db, seen(rain_24h_mm=140))
    db.commit()
    assert active(db) == []
    detector.apply(db, seen(rain_24h_mm=210))  # worse than what the official turned down
    db.commit()
    [worse] = active(db)
    close(client, gov, worse.id)
    db.expire_all()
    detector.apply(db, CALM)
    detector.apply(db, seen(rain_24h_mm=130))  # the next storm
    db.commit()
    assert len(active(db)) == 1


def test_a_second_earthquake_is_new_but_a_corrected_one_is_not(client, db, gov):
    first = quake()
    detector.apply(db, seen(quakes=[first]))
    db.commit()
    close(client, gov, active(db)[0].id)
    detector.apply(db, seen(quakes=[{**first, "time": first["time"] + timedelta(seconds=40)}]))
    db.commit()
    assert active(db) == []
    detector.apply(db, seen(quakes=[first, {**first, "time": first["time"] + timedelta(hours=2)}]))
    db.commit()
    assert len(active(db)) == 1


def test_an_official_who_was_faster_keeps_their_record(client, db, gov, flood):
    detector.apply(db, seen(rain_24h_mm=130))
    db.commit()
    [kept] = active(db)
    assert kept.id == flood["id"] and kept.severity == flood["severity"] and kept.area_known
    assert db.scalars(select(Detection)).one().disaster_id == flood["id"]


def test_watching_ends_but_a_silent_source_proves_nothing(client, db):
    def states():
        return [(d.status, d.signs_now) for d in db.scalars(select(Detection))]
    detector.apply(db, seen(storms=[STORM]))
    assert active(db) == [] and states() == [("WATCHING", True)]
    detector.apply(db, {k: v for k, v in CALM.items() if k != "storms"})
    assert states() == [("WATCHING", True)]
    detector.apply(db, CALM)
    assert states() == [("OVER", False)]


def test_calls_for_help_suggest_the_danger_area(client, db, gov, send_sos):
    detector.apply(db, seen(rain_24h_mm=130))
    db.commit()
    for lat, lon in ((17.731, 83.281), (17.733, 83.279)):
        send_sos(lat=lat, lon=lon)
    assert client.get("/api/detection", headers=gov).json()["recorded"][0]["suggested_area"] is None
    send_sos(lat=17.735, lon=83.283)
    area = client.get("/api/detection", headers=gov).json()["recorded"][0]["suggested_area"]
    assert area["calls"] == 3 and (area["lat"], area["lon"]) == (17.733, 83.281) and 0.5 <= area["radius_km"] <= 1


@pytest.mark.parametrize("body", [{"lat": 17.7}, {"lat": 17.7, "lon": 83.3}, {"lat": 10, "lon": 83.3, "radius_km": 1}])
def test_a_danger_area_needs_a_place_on_the_map_and_a_size(client, gov, flood, body):
    assert client.patch(f"/api/disasters/{flood['id']}", json=body, headers=gov).status_code == 422


# ---------- reading the sources. The answers have the shape that the real services sent on 2 January 2027 ----------

def answers(monkeypatch, **by_host):
    def fake(url, limit=0, **params):
        for part, answer in by_host.items():
            if part in url:
                if isinstance(answer, Exception):
                    raise answer
                found = answer(params) if callable(answer) else answer
                return found if isinstance(found, bytes) else json.dumps(found).encode()
        raise AssertionError(url)
    monkeypatch.setattr(external, "_get", fake)


def hourly(rain, gust, hours=49):
    hour = int(now().timestamp()) // 3600 * 3600
    return {"hourly": {"time": [hour + 3600 * i for i in range(-24, hours - 24)], "precipitation": [rain] * hours, "wind_gusts_10m": [gust] * hours}}


def usgs(magnitude):
    return {"features": [{"properties": {"mag": magnitude, "time": int(now().timestamp() * 1000), "url": "https://earthquake.usgs.gov/x", "type": "earthquake"},
                          "geometry": {"coordinates": [83.29, 17.72, 10]}}]}


def gdacs(params):
    if params["eventlist"] == "WF":
        return b""  # GDACS sends an empty answer when there is nothing
    rows = [("New", 17.2, 84.2, now()), ("Old", 17.7, 83.3, now() - timedelta(days=3))]
    return {"features": [{"properties": {"name": n, "todate": t.strftime("%Y-%m-%dT%H:%M:%S"), "url": {"report": "https://www.gdacs.org/x"}},
                          "geometry": {"coordinates": [lon, lat]}} for n, lat, lon, t in rows]}


def sachet(kind, colour, hours=5):
    end = (now() + timedelta(hours=hours)).astimezone(detector.INDIA).strftime("%a %b %d %H:%M:%S IST %Y")
    return {"alerts": [{"disaster_type": kind, "severity_color": colour, "effective_end_time": end, "alert_source": "IMD", "warning_message": "Rain"}]}


def test_a_check_reads_every_source_and_records(client, db, gov, monkeypatch):
    answers(monkeypatch, **{"open-meteo": hourly(3, 70), "usgs": usgs(4.3), "gdacs": gdacs, "sachet": sachet("Very Heavy Rain", "red")})
    shown = client.post("/api/detection/check", headers=gov).json()
    assert [s["ok"] for s in shown["sources"]] == [True] * 4 and shown["checked_at"]
    assert {(r["type"], r["severity"]) for r in shown["recorded"]} == {("FLOOD", "MEDIUM"), ("CYCLONE", "MEDIUM")}
    assert [r["type"] for r in shown["watching"]] == ["EARTHQUAKE"]
    [cyclone] = [r for r in shown["recorded"] if r["type"] == "CYCLONE"]
    assert cyclone["headline"].startswith("New is "), "an old storm is ignored"
    assert db.scalars(select(WeatherReading)).one().rain_24h_mm == 72


@pytest.mark.parametrize("warning", [sachet("Very Heavy Rain", "yellow"), sachet("Dense Fog", "red"), sachet("Flood", "red", hours=-1)])
def test_mild_other_and_old_warnings_do_not_count(client, monkeypatch, warning):
    answers(monkeypatch, sachet=warning)
    assert detector.official_warnings()[0] == {"warnings": []}


def test_failing_sources_are_shown_and_the_others_still_work(client, db, gov, monkeypatch):
    answers(monkeypatch, **{"open-meteo": {"hourly": {"time": [], "precipitation": [], "wind_gusts_10m": []}}, "usgs": usgs(5.8),
                            "gdacs": external.ServiceDown("Could not reach www.gdacs.org."), "sachet": b"<html>busy</html>"})
    shown = client.post("/api/detection/check", headers=gov).json()
    assert [s["ok"] for s in shown["sources"]] == [False, True, False, False]
    assert [r["type"] for r in shown["recorded"]] == ["EARTHQUAKE"]
    assert [round(d.lat, 2) for d in active(db)] == [17.72]


def test_only_officials_see_and_start_checks(client, citizen):
    assert client.get("/api/detection", headers=citizen).status_code == 403
    assert client.post("/api/detection/check", headers=citizen).status_code == 403


def test_the_city_centre_is_the_middle_of_the_map():
    assert CITY == pytest.approx((17.74, 83.26))


def test_a_test_scenario_never_touches_real_detections(client, db, gov):
    detector.apply(db, seen(rain_24h_mm=130), simulated=True)
    db.commit()
    assert client.post("/api/simulations/end", headers=gov).status_code == 200
    assert active(db) == []
    detector.apply(db, seen(rain_24h_mm=90))
    assert [d.status for d in db.scalars(select(Detection).order_by(Detection.id))] == ["RECORDED", "WATCHING"]
