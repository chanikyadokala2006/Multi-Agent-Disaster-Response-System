"""Adds many rows from one file, so that nobody has to type them or rely on the invented sample data.

Reads CSV, TSV, Excel (.xlsx), JSON and GeoJSON. A file is always checked first. The check names every
problem with its row number, and nothing is saved until the official confirms.
"""
import csv
import io
import json
import re
import zipfile
from dataclasses import dataclass
from datetime import datetime, timezone

from openpyxl import load_workbook
from sqlalchemy import delete, func, select, update
from sqlalchemy.orm import Session

from app.models.tables import (AIReview, Disaster, Hospital, NewsReport, PublicMessage, Recommendation, RescueTeam, RestockOrder,
                               RoadClosure, Shelter, SimulationRun, SOSRequest, User)
from app.services import messages, workflow
from app.services.geo import closed_links, in_area

MAX_BYTES, MAX_UNPACKED, MAX_COLUMNS = 5_000_000, 50_000_000, 200
SHOWN_PROBLEMS = 50


class BadFile(ValueError):
    """The file cannot be read at all. The message is shown to the user."""


@dataclass
class Field:
    kind: str                     # text, whole, number, yes or choice
    label: str
    names: tuple = ()             # other column names that mean the same
    low: float = 0
    high: float = 10_000
    choices: tuple = ()
    needed: bool = False
    default: object = None
    example: object = ""


LAT = Field("number", "Latitude", ("latitude", "y"), -90, 90, needed=True, example=17.7301)
LON = Field("number", "Longitude", ("longitude", "lng", "long", "x"), -180, 180, needed=True, example=83.3012)
SEVERITY = Field("choice", "Severity", ("priority", "level"), choices=("LOW", "MEDIUM", "HIGH", "CRITICAL"), needed=True, example="HIGH")


def name(*others: str, example: str) -> Field:
    return Field("text", "Name", ("title", *others), high=100, needed=True, example=example)


KINDS = {
    "hospitals": (1000, {
        "name": name("hospital", "hospital_name", "facility", example="Example Hospital"), "lat": LAT, "lon": LON,
        "available_beds": Field("whole", "Free beds", ("beds", "free_beds", "beds_available"), default=0, example=20),
        "icu_capacity": Field("whole", "Free ICU beds", ("icu", "icu_beds", "free_icu_beds"), default=0, example=4),
        "ambulances": Field("whole", "Free ambulances", ("ambulance", "free_ambulances"), default=0, example=2),
        "medical_kits": Field("whole", "Medical kits", ("kits", "supplies"), default=0, example=15),
        "kits_per_day": Field("number", "Kits used per day", (), high=1000, default=0, example=2),
        "fuel_l": Field("number", "Fuel (litres)", ("fuel", "fuel_litres"), high=100_000, default=0, example=500),
        "fuel_per_day": Field("number", "Fuel used per day (litres)", (), default=0, example=100)}),
    "shelters": (1000, {
        "name": name("shelter", "shelter_name", "facility", example="Example School"), "lat": LAT, "lon": LON,
        "capacity": Field("whole", "Capacity", ("places", "total_capacity", "max_people"), default=0, example=150),
        "occupancy": Field("whole", "People inside", ("people", "occupied", "current_occupancy", "people_inside"), default=0, example=0),
        "water_l": Field("number", "Water (litres)", ("water", "water_litres"), high=1_000_000, default=0, example=2000)}),
    "teams": (1000, {
        "name": name("team", "team_name", example="Example Team"), "lat": LAT, "lon": LON,
        "has_boat": Field("yes", "Has a boat", ("boat",), default=False, example="no")}),
    "disasters": (20, {
        "type": Field("choice", "Type", ("disaster", "disaster_type", "event"), choices=("FLOOD", "CYCLONE", "EARTHQUAKE", "WILDFIRE"),
                      needed=True, example="FLOOD"),
        "severity": SEVERITY, "lat": LAT, "lon": LON,
        "radius_km": Field("number", "Radius (km)", ("radius",), 0.1, 20, needed=True, example=1.5),
        "water_level_m": Field("number", "Water level (m)", ("water_level", "depth_m"), high=20, default=0, example=1.2),
        "magnitude": Field("number", "Magnitude", (), high=10, default=0, example=0)}),
    "closures": (300, {
        "reason": Field("text", "Reason", ("name", "description", "cause"), high=200, needed=True, example="Fallen tree"), "lat": LAT, "lon": LON,
        "radius_km": Field("number", "Radius (km)", ("radius",), 0.02, 1, default=0.1, example=0.1)}),
    "requests": (300, {
        "emergency_type": Field("choice", "Kind of help", ("type", "emergency", "need", "category"),
                                choices=("MEDICAL", "TRAPPED", "EVACUATION", "SUPPLIES"), needed=True, example="TRAPPED"),
        "severity": SEVERITY, "lat": LAT, "lon": LON,
        "people": Field("whole", "People", ("persons", "number_of_people", "count"), 1, 50, default=1, example=3),
        "note": Field("text", "Details", ("details", "description", "message"), high=500, default="", example="Water is on the ground floor")}),
    "messages": (500, {
        "content": Field("text", "Message", ("message", "text", "body", "sms", "tweet"), high=1000, needed=True,
                         example="5 people stuck on the roof near Town Hall, please help"),
        "channel": Field("choice", "Came from", ("source", "from"), choices=("SMS", "CALL", "SOCIAL_MEDIA"), default="SMS", example="SMS")}),
    "news": (500, {
        "source": Field("text", "Source", ("author", "publisher"), high=100, needed=True, example="City news"),
        "content": Field("text", "Report", ("report", "text", "title", "headline", "description"), high=2000, needed=True,
                         example="Water is 1.2 m deep near the river.")})}
PLACES = {"hospitals": Hospital, "shelters": Shelter, "teams": RescueTeam}


# ---------- reading ----------

def _plain(text: object) -> str:
    return re.sub(r"[^a-z0-9]+", "_", str(text).lower()).strip("_")


def _clean(value: object) -> str:
    """Text without characters that a database cannot store."""
    return str(value).replace("\x00", "").encode("utf-8", "replace").decode().strip()


def _text(data: bytes) -> str:
    if data[:2] in (b"\xff\xfe", b"\xfe\xff"):
        try:
            return data.decode("utf-16")
        except UnicodeDecodeError:
            raise BadFile("The text in this file is damaged. Save it as UTF-8 and try again.") from None
    for encoding in ("utf-8-sig", "cp1252"):  # Excel on Windows often saves the second one
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    raise BadFile("The text in this file cannot be read. Save it as UTF-8 and try again.")


def _table(rows: list[list]) -> list[tuple[int, dict]]:
    """Rows with a header line, as (line number, values)."""
    start = next((i for i, row in enumerate(rows) if any(str(c or "").strip() for c in row)), None)
    if start is None:
        raise BadFile("The file is empty.")
    header = [str(c or "").strip() for c in rows[start]]
    return [(number, dict((h, c) for h, c in zip(header, row) if h)) for number, row in enumerate(rows[start + 1:], start + 2)
            if any(str(c if c is not None else "").strip() for c in row)]


def _csv(data: bytes) -> list[tuple[int, dict]]:
    text = _text(data).replace("\x00", "")
    first = next((line for line in text.splitlines() if line.strip()), "")
    delimiter = max(",;\t|", key=first.count)
    reader, rows = csv.reader(io.StringIO(text, newline=""), delimiter=delimiter), []
    try:
        rows = [row for row in reader]
    except csv.Error as error:
        raise BadFile(f"Line {reader.line_num} cannot be read as CSV: {error}.") from None
    return _table(rows)


def _excel(data: bytes) -> list[tuple[int, dict]]:
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as packed:
            if sum(i.file_size for i in packed.infolist()) > MAX_UNPACKED:
                raise BadFile("This Excel file is too large when unpacked. Save the rows you need as CSV.")
        book = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
        sheet = book.worksheets[0]
        rows = [list(row) for row in sheet.iter_rows(max_row=20_000, max_col=MAX_COLUMNS, values_only=True)]
        book.close()
    except BadFile:
        raise
    except Exception:  # the library raises many kinds of errors for a damaged file
        raise BadFile("This is not a readable Excel file. Save it as .xlsx or CSV and try again.") from None
    return _table(rows)


def _corners(value) -> list:
    """All [longitude, latitude] pairs inside a GeoJSON shape."""
    if isinstance(value, list) and len(value) >= 2 and all(isinstance(v, (int, float)) for v in value[:2]):
        return [value]
    return [pair for part in value for pair in _corners(part)] if isinstance(value, list) else []


def _flat(row: object) -> object:
    """Brings GeoJSON features and OpenStreetMap elements into the same form as a table row."""
    if not isinstance(row, dict):
        return row
    if row.get("type") == "Feature":
        geometry = row.get("geometry") if isinstance(row.get("geometry"), dict) else {}
        pairs = _corners(geometry.get("coordinates"))
        middle = {"lat": (min(p[1] for p in pairs) + max(p[1] for p in pairs)) / 2,
                  "lon": (min(p[0] for p in pairs) + max(p[0] for p in pairs)) / 2} if pairs else {}
        return {**(row["properties"] if isinstance(row.get("properties"), dict) else {}), **middle}
    if isinstance(row.get("tags"), dict):
        return {**row["tags"], **{k: v for k, v in {**row, **(row.get("center") or {})}.items() if k in ("lat", "lon")}}
    inner = next((row[k] for k in ("location", "position", "coordinates") if isinstance(row.get(k), dict)), {})
    return {**row, **{k: v for k, v in inner.items() if k not in row}}


def _json(data: bytes, kind: str) -> list[tuple[int, dict]]:
    text = _text(data)
    try:
        found = json.loads(text)
    except (ValueError, RecursionError):
        try:  # one JSON object on each line
            found = [json.loads(line) for line in text.splitlines() if line.strip()]
        except (ValueError, RecursionError) as error:
            raise BadFile(f"This is not valid JSON: {str(error)[:120]}.") from None
    if isinstance(found, dict):
        lists = {k: v for k, v in found.items() if isinstance(v, list)}
        found = [found] if not lists else lists.get(kind, next(iter(lists.values()), None) if len(lists) == 1 else lists.get("features", lists.get("elements")))
    if not isinstance(found, list):
        raise BadFile(f'The JSON must be a list of rows, or have a list called "{kind}".')
    try:
        rows = [(i, _flat(row)) for i, row in enumerate(found, 1)]
    except (TypeError, ValueError, KeyError, RecursionError):
        raise BadFile("The shapes in this map file cannot be read.") from None
    if any(not isinstance(row, dict) for _, row in rows):
        raise BadFile("Every row in the JSON must be an object with named values.")
    return rows


def read(data: bytes, filename: str, kind: str) -> list[tuple[int, dict]]:
    if not data.strip():
        raise BadFile("The file is empty.")
    ending = filename.lower().rsplit(".", 1)[-1]
    if data[:4] == b"PK\x03\x04":
        rows = _excel(data)
    elif ending == "xls" or data[:4] == b"\xd0\xcf\x11\xe0":
        raise BadFile("Old .xls files cannot be read. Open it in Excel and save it as .xlsx or CSV.")
    elif ending in ("json", "geojson", "jsonl", "ndjson"):
        rows = _json(data, kind)
    elif ending in ("csv", "tsv", "txt"):
        rows = _csv(data)
    else:
        raise BadFile("Use a .csv, .tsv, .xlsx, .json or .geojson file.")
    if not rows:
        raise BadFile("The file has column names but no rows.")
    return [(number, {_clean(column)[:100]: value for column, value in row.items()}) for number, row in rows]


# ---------- checking ----------

def _columns(rows: list[tuple[int, dict]], fields: dict[str, Field]) -> dict[str, str]:
    """Which column fills which field. An exact name wins over a similar one."""
    seen = list(dict.fromkeys(str(c) for _, row in rows for c in row))
    found = {}
    for field, spec in fields.items():
        for wanted in (field, _plain(spec.label), *spec.names):
            column = next((c for c in seen if _plain(c) == wanted and c not in found), None)
            if column:
                found[column] = field
                break
    return found


def _value(raw: object, spec: Field):
    """The value in the right type. Raises ValueError with a message for the user."""
    text = _clean(raw)
    if spec.kind == "text":
        if re.match(r"'[=+\-@]", text):  # added by our own download, see _cell
            text = text[1:]
        if len(text) > spec.high:
            raise ValueError(f"is longer than {int(spec.high)} characters")
        return text
    if spec.kind == "yes":
        if _plain(text) in ("yes", "y", "true", "1", "1_0"):
            return True
        if _plain(text) in ("no", "n", "false", "0", "0_0"):
            return False
        raise ValueError(f'must be yes or no, not "{text[:40]}"')
    if spec.kind == "choice":
        choice = _plain(text).upper()
        if choice not in spec.choices:
            raise ValueError(f'must be one of {", ".join(c.replace("_", " ").lower() for c in spec.choices)}, not "{text[:40]}"')
        return choice
    try:
        number = float(re.sub(r"(?<=\d),(?=\d{3}(\D|$))", "", text))
    except ValueError:
        raise ValueError(f'must be a number, not "{text[:40]}"') from None
    if spec.kind == "whole" and number == number and abs(number) != float("inf") and number != int(number):
        raise ValueError(f"must be a whole number, not {text[:40]}")
    if not spec.low <= number <= spec.high:  # also refuses NaN
        raise ValueError(f"must be between {spec.low:g} and {spec.high:g}, not {text[:40]}")
    return int(number) if spec.kind == "whole" else number


def _problem(kind: str, row: dict) -> str | None:
    """Rules that need more than one value."""
    if "lat" in row and "lon" in row:
        if not in_area(row["lat"], row["lon"]):
            swapped = in_area(row["lon"], row["lat"])
            return "Latitude and longitude seem to be swapped" if swapped else \
                "The place is outside the area that the app covers, which is part of Visakhapatnam"
        if kind == "closures" and not closed_links(((row["lat"], row["lon"], row["radius_km"]),)):
            return "There is no road at this place"
    if kind == "shelters" and row["occupancy"] > row["capacity"]:
        return "People inside cannot be more than the capacity"
    return None


def _tidy(kind: str, row: dict) -> dict:
    """A water level belongs only to water, and a magnitude only to an earthquake."""
    if kind == "disasters":
        water = row["type"] in ("FLOOD", "CYCLONE")
        return {**row, "water_level_m": row["water_level_m"] if water else 0, "magnitude": row["magnitude"] if row["type"] == "EARTHQUAKE" else 0}
    return row


def _key(row: dict, fields: dict) -> str:
    return json.dumps({f: row[f] for f in fields}, sort_keys=True)


def _saved(db: Session, kind: str, fields: dict) -> set[str]:
    """What is in the app now, so that adding the same file twice does not double everything."""
    current = {"disasters": select(Disaster).where(Disaster.status == "ACTIVE"), "closures": select(RoadClosure).where(RoadClosure.status == "CLOSED"),
               "requests": select(SOSRequest).where(SOSRequest.status != "RESOLVED"),
               "messages": select(PublicMessage).where(PublicMessage.status == "NEW"), "news": select(NewsReport)}
    return {_key({f: getattr(r, f) for f in fields}, fields) for r in db.scalars(current[kind])} if kind in current else set()


def check(db: Session, kind: str, data: bytes, filename: str) -> tuple[dict, list[dict]]:
    """Returns a summary for the user, and the rows that can be saved."""
    limit, fields = KINDS[kind]
    rows = read(data, filename, kind)
    if len(rows) > limit:
        raise BadFile(f"The file has {len(rows)} rows. At most {limit} can be added at a time, so split the file.")
    columns = _columns(rows, fields)
    table = PLACES.get(kind)
    existing = {r.name.lower(): r for r in db.scalars(select(table))} if table else {}
    lost = [f for f, spec in fields.items() if spec.needed and f not in columns.values()]
    if lost and not (table and "name" not in lost):  # places that exist already need only a name
        raise BadFile(f"No column was found for: {', '.join(fields[f].label for f in lost)}. "
                      f"The columns in the file are: {', '.join(list(dict.fromkeys(str(c) for _, r in rows for c in r))[:15])}.")
    good, problems, seen, saved = [], [], {}, _saved(db, kind, fields)
    for number, raw in rows:
        row, wrong = {}, []
        for column, field in columns.items():
            cell = raw.get(column)
            if cell is None or not _clean(cell):
                continue
            try:
                row[field] = _value(cell, fields[field])
            except ValueError as error:
                wrong.append(f"{fields[field].label} {error}")
        old = existing.get(row.get("name", "").lower())
        if not wrong:
            wrong += [f"{fields[f].label} is missing" for f in fields if fields[f].needed and f not in row and not (old and f != "name")]
        if not wrong:
            full = {f: row[f] if f in row else getattr(old, f) if old else fields[f].default for f in fields}
            full = _tidy(kind, full)
            key = row["name"].lower() if table else _key(full, fields)
            if key in seen:
                wrong.append(f"The same as row {seen[key]}")
            elif key in saved:
                wrong.append("Already in the app")
            elif issue := _problem(kind, full):
                wrong.append(issue)
            else:
                seen[key] = number
                good.append({**full, "_given": sorted(row), "_id": old and old.id})
        if wrong:
            problems.append({"row": number, "text": ". ".join(wrong)})
    unused = [str(c) for c in dict.fromkeys(str(c) for _, row in rows for c in row) if c not in columns]
    return {
        "rows": len(rows), "ready": len(good), "new": sum(not r["_id"] for r in good), "updated": sum(bool(r["_id"]) for r in good),
        "bad": len(problems), "problems": problems[:SHOWN_PROBLEMS],
        "columns": [{"column": c, "field": fields[f].label} for c, f in columns.items()], "unused": unused[:30],
        # Never silent about a number that nobody gave. A replaced place loses its old numbers, so all rows are counted too
        "defaults": [{"field": s.label, "value": _cell(s.default), "new": sum(not r["_id"] for r in lack), "all": len(lack)}
                     for f, s in fields.items() if not s.needed for lack in [[r for r in good if f not in r["_given"]]] if lack],
        "sample": [{fields[f].label: _cell(r[f]) for f in fields} for r in good[:5]]}, good


# ---------- saving ----------

def _start_values(row: dict, fields: dict) -> str:
    return json.dumps({f: row[f] for f in fields if f not in ("name", "lat", "lon", "has_boat")})


def _clear(db: Session, kind: str) -> int:
    """Remove all places of one kind. Plans and AI choices that point to them are dropped and made again."""
    if db.scalar(select(SOSRequest.id).where(SOSRequest.status == "DISPATCHED").limit(1)):
        raise workflow.Conflict("Teams are on their way to people. Mark those requests as resolved before you replace this data.")
    waiting = select(SOSRequest.id).where(SOSRequest.status.in_(workflow.OPEN_SOS))
    db.execute(update(Recommendation).where(Recommendation.status == "PENDING").values(status="SUPERSEDED"))
    db.execute(delete(AIReview).where(AIReview.sos_request_id.in_(waiting)))
    db.execute(update(SOSRequest).where(SOSRequest.status.in_(workflow.OPEN_SOS)).values(official_choices="{}"))
    place = {"hospitals": "HOSPITAL", "shelters": "SHELTER"}.get(kind)
    db.execute(update(RestockOrder).where(RestockOrder.place_type == place, RestockOrder.status == "ORDERED").values(status="CANCELLED"))
    return db.execute(delete(PLACES[kind])).rowcount


def _no_test_running(db: Session) -> None:
    if db.scalar(select(SimulationRun.id).where(SimulationRun.status == "RUNNING")):
        raise workflow.Conflict("Wait until the test scenario has finished.")


def save(db: Session, official: User, kind: str, data: bytes, filename: str, replace: bool, skip_bad: bool) -> dict:
    with workflow.LOCK:
        db.expire_all()
        summary, rows = check(db, kind, data, filename)
        if not rows:
            raise BadFile("No row in this file can be used. Nothing was saved.")
        if summary["bad"] and not skip_bad:
            raise BadFile(f"{summary['bad']} rows have problems. Nothing was saved.")
        _no_test_running(db)
        fields, removed = KINDS[kind][1], 0
        clean = [{f: r[f] for f in fields} for r in rows]
        if table := PLACES.get(kind):
            if replace:
                if any(not {"lat", "lon"} <= set(r["_given"]) for r in rows):
                    raise BadFile("To replace the current data, every row needs a latitude and a longitude.")
                # a row that updates an old place may lean on its values, but the old place goes away
                clean = [{f: r[f] if f in r["_given"] else fields[f].default for f in fields} for r in rows]
                removed = _clear(db, kind)
            counted = {} if kind == "teams" else {"counted_at": datetime.now(timezone.utc)}
            for row, info in zip(clean, rows):
                old = None if replace else info["_id"] and db.get(table, info["_id"])
                stock = {"hospitals": "fuel_l", "shelters": "water_l"}.get(kind)
                keep_count = old and stock not in info["_given"]
                values = {**row, "start_values": _start_values(row, fields), **({} if keep_count else counted)}
                if keep_count and stock:
                    values.pop(stock)
                if old:
                    for field, value in values.items():
                        setattr(old, field, value)
                else:
                    db.add(table(**values))
        elif kind == "disasters":
            db.add_all(Disaster(created_by=official.id, **row) for row in clean)
        elif kind == "closures":
            db.add_all(RoadClosure(created_by=official.id, **row) for row in clean)
        elif kind == "requests":
            sender = db.scalars(select(User).where(User.email == messages.SENDER_EMAIL)).one()
            workflow.add_requests(db, sender, clean)
        elif kind == "messages":
            messages.add_many(db, clean)
        else:
            workflow.add_news(db, clean)
        result = {"kind": kind, "file": _clean(filename)[:200], "saved": len(clean), "updated": 0 if replace else summary["updated"],
                  "removed": removed, "skipped": summary["bad"]}
        workflow.audit(db, "DATA_IMPORTED", result, official)
        db.commit()
    return result


def counts(db: Session) -> dict:
    """How many places there are, and how many are still the invented ones."""
    return {kind: {"total": db.scalar(select(func.count()).select_from(table)),
                   "sample": db.scalar(select(func.count()).select_from(table).where(table.start_values.is_(None)))}
            for kind, table in PLACES.items()}


def restore_sample(db: Session, official: User) -> None:
    from app.services import scenario  # here, because scenario imports the services
    with workflow.LOCK:
        _no_test_running(db)
        removed = {kind: _clear(db, kind) for kind in PLACES}
        db.flush()
        scenario.add_places(db)
        workflow.audit(db, "SAMPLE_DATA_RESTORED", {"removed": removed}, official)
        db.commit()


# ---------- files to start from ----------

def _cell(value: object) -> object:
    if isinstance(value, bool):
        return "yes" if value else "no"
    if isinstance(value, str) and value[:1] in ("=", "+", "-", "@"):
        return "'" + value  # stops a spreadsheet from running it as a formula
    return "" if value is None else value


def download(db: Session, kind: str) -> str:
    """The current places, ready to edit and add again. For other kinds, one example row."""
    fields, out = KINDS[kind][1], io.StringIO()
    writer = csv.writer(out)
    writer.writerow(fields)
    rows = db.scalars(select(PLACES[kind]).order_by(PLACES[kind].id)).all() if kind in PLACES else []
    writer.writerows([_cell(getattr(r, f)) for f in fields] for r in rows)
    if not rows:
        writer.writerow([_cell(s.example) for s in fields.values()])
    return "\ufeff" + out.getvalue()  # the mark tells Excel that the text is UTF-8


def guide() -> dict:
    return {kind: {"limit": limit, "fields": [{"name": f, "label": s.label, "needed": s.needed, "example": _cell(s.example),
                                               "choices": [c.replace("_", " ").lower() for c in s.choices]} for f, s in fields.items()]}
            for kind, (limit, fields) in KINDS.items()}
