"""Adding many rows from a file."""
import io
import json
import time
from pathlib import Path

import pytest
from openpyxl import Workbook
from sqlalchemy import func, select

from app.models.tables import AuditLog, Disaster, Hospital, NewsReport, PublicMessage, RescueTeam, RoadClosure, Shelter, SOSRequest
from app.services import scenario

HOSPITALS = "Hospital Name;Latitude;Longitude;Beds;ICU;Phone\nNorth Clinic;17.7301;83.3012;1,200;4;123\n"


def send(client, gov, kind, content, filename="data.csv", check=False, **options):
    query = "&".join(f"{k}={v}" for k, v in {"filename": filename, **options}.items())
    data = content.encode() if isinstance(content, str) else content if isinstance(content, bytes) else json.dumps(content).encode()
    return client.post(f"/api/import/{kind}{'/check' if check else ''}?{query}", content=data, headers=gov)


def excel(*rows) -> bytes:
    book, out = Workbook(), io.BytesIO()
    for row in rows:
        book.active.append(row)
    book.save(out)
    return out.getvalue()


def test_a_check_saves_nothing_and_explains_the_file(client, gov, db):
    found = send(client, gov, "hospitals", HOSPITALS, check=True).json()
    assert (found["rows"], found["ready"], found["new"], found["bad"]) == (1, 1, 1, 0)
    assert found["unused"] == ["Phone"] and found["sample"][0]["Free beds"] == 1200
    assert {"field": "Free ambulances", "value": 0, "new": 1, "all": 1} in found["defaults"]
    assert not db.scalar(select(Hospital).where(Hospital.name == "North Clinic"))


@pytest.mark.parametrize("filename, content", [
    ("a.csv", HOSPITALS), ("a.tsv", HOSPITALS.replace("1,200", "1200").replace(";", "\t")), ("a.csv", HOSPITALS.encode("utf-16")),
    ("a.csv", "\ufeff" + HOSPITALS), ("a.json", [{"name": "North Clinic", "lat": 17.7301, "lng": 83.3012, "beds": 1200, "icu": 4}]),
    ("a.json", {"hospitals": [{"name": "North Clinic", "location": {"lat": 17.7301, "lon": 83.3012}, "beds": "1200", "icu": 4}], "other": []}),
    ("a.jsonl", '{"name": "North Clinic", "lat": 17.7301, "lon": 83.3012, "beds": 1200, "icu": 4}\n'),
    ("a.geojson", {"type": "FeatureCollection", "features": [{"type": "Feature", "properties": {"name": "North Clinic", "beds": 1200, "icu": 4},
                                                              "geometry": {"type": "Point", "coordinates": [83.3012, 17.7301]}}]}),
    ("a.json", {"elements": [{"type": "way", "id": 1, "center": {"lat": 17.7301, "lon": 83.3012}, "tags": {"name": "North Clinic", "beds": "1200", "icu": "4"}}]}),
    ("a.xlsx", excel(["Name", "Lat", "Lon", "Beds", "ICU beds"], ["North Clinic", 17.7301, 83.3012, 1200, 4.0]))])
def test_every_file_type_gives_the_same_hospital(client, gov, db, filename, content):
    assert send(client, gov, "hospitals", content, filename).json()["saved"] == 1
    row = db.scalars(select(Hospital).where(Hospital.name == "North Clinic")).one()
    assert (row.lat, row.lon, row.available_beds, row.icu_capacity) == (17.7301, 83.3012, 1200, 4)


@pytest.mark.parametrize("filename, content, says", [
    ("a.csv", "", "empty"), ("a.csv", b"\xff\xfe1", "damaged"), ("a.csv", "name,lat,lon\n", "no rows"), ("a.pdf", "x", "Use a .csv"), ("a.xls", "x", "Old .xls"),
    ("a.json", "{nope", "not valid JSON"), ("a.json", "[1, 2]", "must be an object"), ("a.json", "3", "must be a list"),
    ("a.json", "[" * 100000, "not valid JSON"), ("a.xlsx", b"PK\x03\x04broken", "not a readable Excel"),
    ("a.csv", "colour,size\nred,3\n", "No column was found for: Name"), ("a.csv", "name\n" + "x\n" * 1001, "At most 1000"),
    ("a.geojson", {"features": [{"type": "Feature", "geometry": {"coordinates": [["a"], 3]}}]}, "No column")])
def test_unreadable_files_are_explained(client, gov, filename, content, says):
    answer = send(client, gov, "hospitals", content, filename, check=True)
    assert answer.status_code == 422 and says in answer.json()["detail"]


@pytest.mark.parametrize("row, says", [
    ("X,17.73,83.30,ten,0", 'Free beds must be a number, not "ten"'), ("X,17.73,83.30,-1,0", "between 0 and 10000"),
    ("X,17.73,83.30,nan,0", "between"), ("X,17.73,83.30,inf,0", "between"), ("X,17.73,83.30,1.5,0", "whole number"), (",17.73,83.30,1,0", "Name is missing"),
    ("X,,83.30,1,0", "Latitude is missing"), ("X,83.30,17.73,1,0", "swapped"), ("X,28.61,77.20,1,0", "outside the area"),
    ("Good,17.73,83.30,1,0", "The same as row 2")])
def test_a_bad_row_is_named_and_blocks_saving_until_it_is_skipped(client, gov, db, row, says):
    content = f"name,lat,lon,beds,icu\nGood,17.73,83.30,5,1\n{row}\n"
    found = send(client, gov, "hospitals", content, check=True).json()
    assert found["ready"] == 1 and found["problems"][0]["row"] == 3 and says in found["problems"][0]["text"]
    assert send(client, gov, "hospitals", content).status_code == 422
    assert not db.scalar(select(Hospital).where(Hospital.name == "Good"))
    assert send(client, gov, "hospitals", content, skip_bad=True).json() == {
        "kind": "hospitals", "file": "data.csv", "saved": 1, "updated": 0, "removed": 0, "skipped": 1}


def test_an_update_keeps_what_the_file_does_not_mention(client, gov, db):
    old = db.scalars(select(Hospital)).first()
    name, place, icu = old.name, old.lat, old.icu_capacity
    assert send(client, gov, "hospitals", f"name,beds\n{name.upper()},77\n").json()["updated"] == 1
    db.expire_all()
    row = db.get(Hospital, old.id)
    assert (row.name.lower(), row.lat, row.icu_capacity, row.available_beds) == (name.lower(), place, icu, 77)


def test_replace_removes_sample_places_and_a_test_restores_the_imported_numbers(client, gov, db, flood, send_sos, plans):
    send_sos()
    assert send(client, gov, "hospitals", HOSPITALS, replace=True).json()["removed"] == len(scenario.HOSPITALS)
    assert client.get("/api/import", headers=gov).json()["places"]["hospitals"] == {"total": 1, "sample": 0}
    assert plans()[0]["content"]["hospital"]["name"] == "North Clinic"
    row = db.scalars(select(Hospital)).one()
    row.available_beds = 3
    db.commit()
    scenario._reset(db)
    db.commit()
    db.expire_all()
    assert db.scalars(select(Hospital)).one().available_beds == 1200
    assert client.post("/api/import-sample", headers=gov).status_code == 204
    db.expire_all()
    assert db.scalar(select(func.count()).select_from(Hospital)) == len(scenario.HOSPITALS)
    send_sos(lat=17.74)
    assert plans()[0]["content"]["hospital"]["name"] != "North Clinic"


def test_places_cannot_be_replaced_while_teams_are_on_their_way(client, gov, flood, send_sos, plans):
    send_sos()
    client.post(f"/api/recommendations/{plans()[0]['id']}/decision", json={"approve": True, "accept_gaps": True}, headers=gov)
    assert send(client, gov, "teams", "name,lat,lon\nA,17.73,83.30\n", replace=True).status_code == 409
    assert client.post("/api/import-sample", headers=gov).status_code == 409
    assert send(client, gov, "teams", "name,lat,lon\nA,17.73,83.30\n").status_code == 201


def test_other_kinds(client, gov, db):
    assert send(client, gov, "shelters", "name,lat,lon,capacity,people\nHall,17.73,83.30,10,20\n", check=True).json()["problems"][0]["text"].startswith("People inside")
    assert send(client, gov, "teams", "team,lat,lon,boat\nBlue,17.73,83.30,Yes\n").status_code == 201
    assert db.scalars(select(RescueTeam).where(RescueTeam.name == "Blue")).one().has_boat
    assert send(client, gov, "disasters", "type,severity,lat,lon,radius,water level,magnitude\nearthquake,High,17.73,83.28,1.5,2,6\n").status_code == 201
    quake = db.scalars(select(Disaster)).one()
    assert (quake.type, quake.water_level_m, quake.magnitude) == ("EARTHQUAKE", 0, 6)
    requests = "type,severity,lat,lon,people\ntrapped,high,17.733,83.272,4\nMedical,Critical,17.74,83.28,1\n"
    assert send(client, gov, "requests", requests).json()["saved"] == 2
    assert send(client, gov, "requests", requests, check=True).json()["problems"][0]["text"] == "Already in the app"
    assert len([r for r in client.get("/api/recommendations?status=PENDING", headers=gov).json() if r["kind"] == "SOS_RESPONSE"]) == 2
    assert send(client, gov, "messages", "message,source\nHelp 3 people stuck,pigeon\n").status_code == 422
    assert send(client, gov, "messages", "message,from\nHelp 3 people stuck on roof,social media\n").status_code == 201
    assert db.scalars(select(PublicMessage)).one().draft
    assert send(client, gov, "news", [{"source": "Blog", "headline": "Magnitude 6.1 earthquake"}], "n.json").status_code == 201
    assert db.scalars(select(NewsReport)).one().verification_status == "CORROBORATED"
    assert db.scalar(select(func.count()).select_from(AuditLog).where(AuditLog.action == "DATA_IMPORTED")) == 5


def test_closures_need_a_road(client, gov, db):
    lat, lon = 17.73, 83.30
    answer = send(client, gov, "closures", f"reason,lat,lon,radius\nTree,{lat},{lon},1\n")
    assert answer.status_code == 201, answer.json()
    assert db.scalars(select(RoadClosure)).one().radius_km == 1


def test_only_officials_can_import_and_large_files_are_refused(client, gov, as_role, citizen):
    for role in (citizen, as_role("medical")):
        assert send(client, role, "hospitals", HOSPITALS).status_code == 403
        assert client.get("/api/import/hospitals/file", headers=role).status_code == 403
    assert send(client, gov, "hospitals", b"x" * 5_000_001).status_code == 413


@pytest.mark.parametrize("kind", ["hospitals", "shelters", "teams", "disasters", "closures", "requests", "messages", "news"])
def test_a_downloaded_file_can_be_added_again(client, gov, kind):
    content = client.get(f"/api/import/{kind}/file", headers=gov).content
    found = send(client, gov, kind, content, check=True).json()
    assert found["bad"] == 0 or kind == "closures", found
    assert found["unused"] == []


def test_downloads_cannot_carry_formulas(client, gov, db):
    send(client, gov, "teams", "name,lat,lon\n=1+1,17.73,83.30\n")
    assert send(client, gov, "teams", '[{"name": "\\ud800\\u0000x", "lat": 17.73, "lon": 83.30}]', "a.json").status_code == 201  # half a character
    content = client.get("/api/import/teams/file", headers=gov).content
    assert b"'=1+1" in content
    assert send(client, gov, "teams", content, check=True).json()["new"] == 0


def test_hundreds_of_rows_stay_fast(client, gov, db, flood):
    grid = [(17.66 + i % 40 * 0.004, 83.15 + i // 40 * 0.008) for i in range(1000)]
    rows = "name,lat,lon,capacity,water\n" + "".join(f"Shelter {i},{a:.4f},{b:.4f},100,1000\n" for i, (a, b) in enumerate(grid))
    assert send(client, gov, "shelters", rows, replace=True).json()["saved"] == 1000
    rows = "type,severity,lat,lon,people,note\n" + "".join(f"evacuation,high,{17.70 + i * 0.0001:.4f},83.29,2,n{i}\n" for i in range(100))
    started = time.time()
    assert send(client, gov, "requests", rows).json()["saved"] == 100
    assert time.time() - started < 30
    assert db.scalar(select(func.count()).select_from(SOSRequest)) == 100 and db.scalar(select(func.count()).select_from(Shelter)) == 1000


@pytest.mark.parametrize("kind, name", [("hospitals", "hospitals"), ("shelters", "schools")])
def test_the_example_files_can_be_used(client, gov, kind, name):
    content = (Path(__file__).parents[2] / "examples" / f"visakhapatnam-{name}.csv").read_bytes()
    found = send(client, gov, kind, content, check=True).json()
    assert found["bad"] == 0 and found["ready"] > 100
    assert found["defaults"][0]["all"] == found["ready"]  # the empty numbers are pointed out
