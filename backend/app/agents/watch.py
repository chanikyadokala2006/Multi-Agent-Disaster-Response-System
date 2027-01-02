"""WatchAgent: decides from outside measurements and warnings whether a disaster has begun.

services/detector.py collects the facts (`state["seen"]`) and saves what this agent finds. Like every agent, it
cannot write to the database or warn the public.

Against false alarms, one weak sign is only watched. A disaster is recorded when a strong value is measured, or when
two sources agree. A source that did not answer is missing from `seen`, and nothing is concluded from that.
Limits for rain and wind: India Meteorological Department, https://rsmcnewdelhi.imd.gov.in/images/pdf/terminology.pdf
results/detection_check.md shows what these rules would have found since 2010.
"""
from datetime import datetime
from math import exp, log, sqrt

from app.agents.specialists import CLASSES, Agent, measured_level
from app.services.geo import AREA, in_area, km

CITY = ((AREA[0] + AREA[2]) / 2, (AREA[1] + AREA[3]) / 2)
NEEDS = {"FLOOD": ("rain_24h_mm",), "CYCLONE": ("gust_kmh", "storms"), "EARTHQUAKE": ("quakes",), "WILDFIRE": ("fires",)}
QUAKE_FELT = 4                            # weaker shaking than this is not worth a note
STORM_NEAR_KM, STORM_WATCH_KM = 300, 500  # DESIGN GUESS
FIRE_WATCH_KM = 30                       # DESIGN GUESS


def shaking(magnitude: float, depth_km: float, distance_km: float) -> float:
    """Expected Mercalli intensity at a distance from an earthquake (Allen, Wald and Worden, 2012).
    It was made for other kinds of ground, so in eastern India it can be wrong by a step or more."""
    far = sqrt(distance_km ** 2 + depth_km ** 2)
    near = -0.209 + 2.042 * exp(magnitude - 5)
    return 2.085 + 1.428 * magnitude - 1.402 * log(sqrt(far ** 2 + near ** 2)) + (0.078 * log(far / 50) if far > 50 else 0)


def _sign(source: str, text: str, url: str | None = None) -> dict:
    return {"source": source, "text": text, "url": url}


class WatchAgent(Agent):
    name = "WatchAgent"

    def process(self, state):
        seen = state["seen"]
        checks = {"FLOOD": self.flood, "CYCLONE": self.cyclone, "EARTHQUAKE": self.earthquake, "WILDFIRE": self.wildfire}
        return {"found": {kind: found for kind, check in checks.items() if (found := check(seen))}, "gaps": []}

    @staticmethod
    def _finding(certain: bool, severity: str, headline: str, signs: list[dict], at=CITY, happened: datetime | None = None) -> dict:
        return {"certain": certain, "severity": severity, "headline": headline, "signs": signs, "lat": at[0], "lon": at[1],
                "happened": happened, "magnitude": 0.0, "measured": 0.0}

    @staticmethod
    def _warnings(seen: dict, kind: str) -> list[dict]:
        return [_sign(w["by"], w["text"], w.get("url")) for w in seen.get("warnings", ()) if w["hazard"] == kind]

    def flood(self, seen):
        rain, warned = seen.get("rain_24h_mm"), self._warnings(seen, "FLOOD")
        level = measured_level("FLOOD", rain or 0)
        if not level and not warned:
            return None
        signs = ([_sign("Open-Meteo", f"{rain:.0f} mm of rain in the last 24 hours", "https://open-meteo.com/")] if level else []) + warned
        headline = f"{rain:.0f} mm of rain fell in 24 hours" if level else "An official rain or flood warning is active"
        return {**self._finding(rain is not None and (rain >= CLASSES["FLOOD"][1] or bool(level and warned)), level or "MEDIUM", headline, signs),
                "measured": rain or 0.0}

    def cyclone(self, seen):
        gust, warned = seen.get("gust_kmh") or 0, self._warnings(seen, "CYCLONE")
        level = measured_level("CYCLONE", gust)
        storm = min(({**s, "km": km(CITY, (s["lat"], s["lon"]))} for s in seen.get("storms", ())), key=lambda s: s["km"], default=None)
        if storm and storm["km"] > STORM_WATCH_KM:
            storm = None
        strong = gust >= CLASSES["CYCLONE"][1]
        if not storm and not warned and not strong:
            return None  # gusts of 62 km/h alone are common here on summer afternoons
        signs = [_sign("GDACS", f"{storm['name']} is {storm['km']:.0f} km from the city", storm.get("url"))] if storm else []
        signs += ([_sign("Open-Meteo", f"Gusts of {gust:.0f} km/h in the city", "https://open-meteo.com/")] if level else []) + warned
        near = bool(storm) and storm["km"] <= STORM_NEAR_KM
        headline = f"{storm['name']} is {storm['km']:.0f} km away" if storm else \
            "Winds have reached storm strength" if strong else "An official cyclone warning is active"
        return {**self._finding(strong or bool(level) and (near or bool(warned)), level or "MEDIUM",
                                headline + (f", with gusts of {gust:.0f} km/h in the city" if level else ""), signs), "measured": float(gust)}

    def earthquake(self, seen):
        felt = []
        for q in seen.get("quakes", ()):
            value = shaking(q["magnitude"], q["depth_km"], km(CITY, (q["lat"], q["lon"])))
            if value >= QUAKE_FELT:
                felt.append((measured_level("EARTHQUAKE", value) is not None, q["time"], value, q))
        if not felt:
            return None
        certain, happened, value, q = max(felt, key=lambda f: f[:2])  # the newest of the dangerous ones, or else the newest
        distance = km(CITY, (q["lat"], q["lon"]))
        text = f"Magnitude {q['magnitude']:.1f}, {distance:.0f} km from the city centre, {q['depth_km']:.0f} km deep"
        at = (q["lat"], q["lon"]) if in_area(q["lat"], q["lon"]) else CITY
        return {**self._finding(certain, measured_level("EARTHQUAKE", value) or "LOW",
                                f"Magnitude {q['magnitude']:.1f} earthquake, {distance:.0f} km from the city centre. "
                                f"{'Damage is possible' if certain else 'People may have felt it, damage is unlikely'}",
                                [_sign("USGS", text, q.get("url"))], at, happened),
                "magnitude": q["magnitude"], "measured": round(value, 1)}

    def wildfire(self, seen):
        fires = [{**f, "km": km(CITY, (f["lat"], f["lon"])), "inside": in_area(f["lat"], f["lon"])} for f in seen.get("fires", ())]
        fire = min((f for f in fires if f["inside"] or f["km"] <= FIRE_WATCH_KM), key=lambda f: (not f["inside"], f["km"]), default=None)
        if not fire:
            return None
        where = "inside the covered area" if fire["inside"] else f"{fire['km']:.0f} km from the city centre, outside the covered area"
        return self._finding(fire["inside"], "MEDIUM", f"Large fire seen from satellites, {where}", [_sign("GDACS", f"{fire['name']}, {where}", fire.get("url"))],
                             (fire["lat"], fire["lon"]) if fire["inside"] else CITY)
