"""Runs the detection rules on past weather, storms and earthquakes for Visakhapatnam, and writes results/detection_check.md.

From the main folder: backend/.venv/bin/python scripts/check_detection.py [first year] [last year]. It needs the internet and takes about a minute.
"""
import json
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.agents.specialists import CLASSES, LEVELS  # noqa: E402
from app.agents.watch import CITY, STORM_NEAR_KM, WatchAgent, shaking  # noqa: E402
from app.services.external import _get  # noqa: E402
from app.services.geo import km  # noqa: E402

FIRST, LAST = (int(a) for a in (sys.argv[1:] or ("2010", "2025")))
GDACS = "https://www.gdacs.org/gdacsapi/api/"
agent = WatchAgent()


def load(url, **params):
    body = _get(url, 60_000_000, **params)
    return json.loads(body) if body.strip() else {}


def weather():
    hourly = load("https://archive-api.open-meteo.com/v1/archive", latitude=round(CITY[0], 2), longitude=round(CITY[1], 2), start_date=f"{FIRST}-01-01",
                  end_date=f"{LAST}-12-31", hourly="precipitation,wind_gusts_10m", timezone="Asia/Kolkata")["hourly"]
    rain, gust = ([v or 0 for v in hourly[k]] for k in ("precipitation", "wind_gusts_10m"))
    return [(datetime.fromisoformat(t), sum(rain[max(0, i - 23):i + 1]), max(gust[max(0, i - 2):i + 1])) for i, t in enumerate(hourly["time"])]


def storms_on(day: date):
    rows = load(GDACS + "events/geteventlist/SEARCH", eventlist="TC", alertlevel="green;orange;red", fromdate=day - timedelta(days=1), todate=day + timedelta(days=1))
    return [r["properties"] for r in rows.get("features", [])]


def nearest_point(storm):
    """The point of the track nearest to the city. Old tracks have no time for each point."""
    points = [p for f in load(storm["url"]["geometry"]).get("features", []) if f["geometry"]["type"] == "LineString" for p in f["geometry"]["coordinates"]]
    return min(((lat, lon) for lon, lat in points), key=lambda p: km(CITY, p), default=None)


def episodes(rows):
    """Joins hours less than three days apart. One line for each event: start, highest rain, strongest gust, severity, headline."""
    out = []
    for time, rain, gust, finding in rows:
        if out and time - out[-1]["end"] < timedelta(days=3):
            e = out[-1]
            e["end"], e["rain"], e["gust"] = time, max(e["rain"], rain), max(e["gust"], gust)
            e["severity"] = max(e["severity"], finding["severity"], key=LEVELS.index)
        else:
            out.append({"start": time, "end": time, "rain": rain, "gust": gust, "severity": finding["severity"]})
    return out


def main():
    hours = weather()
    windy = sorted({t.date() for t, _, gust in hours if gust >= CLASSES["CYCLONE"][0]})
    with ThreadPoolExecutor(8) as pool:
        by_day = dict(zip(windy, pool.map(storms_on, windy)))
        storms = {p["eventid"]: p for rows in by_day.values() for p in rows}
        places = dict(zip(storms, pool.map(nearest_point, storms.values())))
    near = {i: p for i, p in places.items() if p and km(CITY, p) <= STORM_NEAR_KM}
    found = {"FLOOD": [], "CYCLONE": []}
    names: dict[datetime, str] = {}
    for time, rain, gust in hours:
        if rain < CLASSES["FLOOD"][0] and gust < CLASSES["CYCLONE"][0]:
            continue
        active = [p for p in by_day.get(time.date(), ()) if p["eventid"] in near]
        seen = {"rain_24h_mm": rain, "gust_kmh": gust, "storms": [{"name": p["name"], "lat": near[p["eventid"]][0], "lon": near[p["eventid"]][1]} for p in active]}
        for kind, finding in agent.process({"seen": seen})["found"].items():
            if finding["certain"]:
                found[kind].append((time, rain, gust, finding))
                if active:
                    names[time] = active[0]["name"].replace("Tropical Cyclone ", "").split("-")[0].capitalize()
    quakes = load("https://earthquake.usgs.gov/fdsnws/event/1/query", format="geojson", latitude=CITY[0], longitude=CITY[1], maxradiuskm=500, minmagnitude=3,
                  starttime=f"{FIRST}-01-01", endtime=f"{LAST + 1}-01-01")["features"]
    felt = sorted(((shaking(q["properties"]["mag"], q["geometry"]["coordinates"][2], km(CITY, q["geometry"]["coordinates"][1::-1])), q["properties"]) for q in quakes),
                  key=lambda f: -f[0])
    floods, cyclones = episodes(found["FLOOD"]), episodes(found["CYCLONE"])
    windy_only = len(episodes([(t, r, g, {"severity": "LOW"}) for t, r, g in hours if g >= CLASSES["CYCLONE"][0]]))
    wet = len(episodes([(t, r, g, {"severity": "LOW"}) for t, r, g in hours if r >= CLASSES["FLOOD"][0]]))

    def table(rows):
        return ["| Recorded at (India time) | Storm in GDACS | Most rain in 24 h | Strongest gust | Severity |", "|---|---|---|---|---|"] + [
            f"| {e['start']:%d %b %Y, %H:%M} | {next((n for t, n in names.items() if e['start'] <= t <= e['end']), '-')} | {e['rain']:.0f} mm | {e['gust']:.0f} km/h | {e['severity'].capitalize()} |"
            for e in rows]
    lines = [f"# What the detection rules find in {FIRST} to {LAST}", "",
             f"Made by `scripts/check_detection.py` on {datetime.now(timezone.utc):%d %B %Y}. Every hour of past weather for the centre of Visakhapatnam was given to the same rules that the app uses live.", "",
             f"## Floods recorded: {len(floods)}", "", *table(floods), "", f"Heavy rain (64.5 mm or more in 24 hours) came {wet} times. The other times would only have been watched.", "",
             f"## Cyclones recorded: {len(cyclones)}", "", *table(cyclones), "",
             f"Gusts of 62 km/h or more came {windy_only} times, mostly on summer afternoons. That is why wind alone counts only from 89 km/h.", "",
             f"## Earthquakes recorded: {sum(v >= CLASSES['EARTHQUAKE'][0] for v, _ in felt)}", "",
             f"USGS lists {len(felt)} earthquakes within 500 km. The strongest expected shaking in the city was {felt[0][0]:.1f} on the Mercalli scale "
             f"(M {felt[0][1]['mag']}, {felt[0][1]['place']}, {datetime.fromtimestamp(felt[0][1]['time'] / 1000, timezone.utc):%d %B %Y}). The app records from {CLASSES['EARTHQUAKE'][0]}." if felt else "None listed.", "",
             "## Limits of this check", "",
             "- The archive is calculated by a weather model after the event. Live data can differ, so this shows how the rules behave and not how exact the live data is.",
             "- It uses one point in the city. A short cloudburst over one area can be missed.",
             "- Old storm tracks have no time for each point, so the nearest point of the track was used for the whole storm.",
             "- Official warnings of the past are not available, so floods that need a warning as a second sign are not counted.",
             "- Not every date was compared with flood reports. For Hudhud, Gulab and September 2024, newspapers reported damage or flooding in the city.",
             "- Large fires were not checked, because GDACS has no complete history for India.", ""]
    (ROOT / "results" / "detection_check.md").write_text("\n".join(lines), encoding="utf-8")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
