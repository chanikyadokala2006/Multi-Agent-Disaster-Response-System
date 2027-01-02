"""The six specialist agents (Chapter 4 class diagram). TriageAgent, in triage.py, is the seventh.

Every agent reads the shared state and returns a structured finding. None can write to the
database, so none can issue an alert.
These fixed rules answer at once and work without an API key. When an AI key is set, the AI team in
reasoning.py makes its own choices (state["sos"]["ai"]), and these rules use a choice only if it is safe:
free, outside every danger zone and large enough. An official's own choice goes through the same check. The scores and thresholds below are prototype values, not
official emergency standards.
"""
import re
from abc import ABC, abstractmethod
from math import ceil, cos, radians

from app.services import supplies
from app.services.geo import in_flood, km, needs_boat, route

SEVERITY_POINTS = {"LOW": 10, "MEDIUM": 30, "HIGH": 50, "CRITICAL": 70}
TYPE_POINTS = {"SUPPLIES": 0, "EVACUATION": 5, "MEDICAL": 15, "TRAPPED": 15}
FLOOD_POINTS = 10
GROUP_POINTS = 5            # groups of five or more
NEAREST = 25               # with more places than this, only the nearest are compared by road
SPARE_BOAT_KM = 5          # on dry land, a boat team goes only if it is this much nearer than a road team
RESTOCK_HOURS, RESTOCK_DAYS = 24, 3  # ask for more when a stock lasts under a day, and order enough for three
LOW_BEDS, LOW_KITS, LOW_AMBULANCES = 3, 5, 1
NEWS_LEVEL_TOLERANCE_M = 0.75


LEVEL_STARTS = {"CRITICAL": 80, "HIGH": 55, "MEDIUM": 30}
LEVELS = ("LOW", "MEDIUM", "HIGH", "CRITICAL")
CLASSES = {  # the measured value from which a disaster is at least MEDIUM, HIGH and CRITICAL. Sources in watch.py
    "FLOOD": (64.5, 115.6, 204.5),  # mm of rain in 24 hours: heavy, very heavy, extremely heavy
    "CYCLONE": (62, 89, 118),       # km/h: cyclonic storm, severe, very severe. We compare the strongest gust
    "EARTHQUAKE": (5, 6, 7.5)}      # shaking in the city on the Mercalli scale. 5 is "felt by nearly everyone"


def measured_level(kind: str, value: float) -> str | None:
    """The severity that a measurement stands for, or None if it is too low to count."""
    return next((level for limit, level in zip(reversed(CLASSES.get(kind, ())), reversed(LEVELS)) if value >= limit), None)


def level_for(score: int) -> str:
    return "CRITICAL" if score >= 80 else "HIGH" if score >= 55 else "MEDIUM" if score >= 30 else "LOW"


def pos(row: dict) -> tuple:
    return (row["lat"], row["lon"])


def treated_on_site(sos: dict) -> bool:
    """Only an official can leave out the hospital. The AI team can suggest it but not do it."""
    return bool(sos.get("ai", {}).get("no_hospital"))


def needs_hospital(sos: dict) -> bool:
    return not treated_on_site(sos) and _medical_need(sos)


def _medical_need(sos: dict) -> bool:
    return sos["emergency_type"] == "MEDICAL" or (
        sos["severity"] == "CRITICAL" and sos["emergency_type"] != "SUPPLIES") or bool(
        sos.get("ai", {}).get("needs_hospital"))


def way(state: dict, place: dict) -> dict:
    """The route from the request to a place."""
    return route(pos(state["sos"]), pos(place), state["zones"], state.get("closures", ()))


def nearest(state: dict, places: list[dict], count: int = NEAREST) -> list[dict]:
    """The nearest places in a straight line. With hundreds of places, working out every route takes too long."""
    if len(places) <= count:
        return places
    here, wanted = pos(state["sos"]), {v for k, v in state["sos"].get("ai", {}).items() if k.endswith("_id")}
    scale = cos(radians(here[0]))  # on a small map this gives the order of km(), much faster
    ranked = sorted(places, key=lambda p: (p["lat"] - here[0]) ** 2 + ((p["lon"] - here[1]) * scale) ** 2)
    return ranked[:count] + [p for p in ranked[count:] if p["id"] in wanted]


def road_gap(path: dict | None, name: str) -> list[str]:
    return [f"The only road to {name} is closed"] if path and path["closed"] else []


def by_road(state: dict, suitable: list[dict], wanted: int | None = None) -> dict | None:
    """The suitable place with the lowest road cost. A road is never shorter than the straight line, so the search
    stops as soon as no place further away can win."""
    best, lowest, here = None, float("inf"), pos(state["sos"])
    if chosen := next((p for p in suitable if p["id"] == wanted), None):
        return chosen
    for place in nearest(state, suitable):
        if len(suitable) > NEAREST and km(here, pos(place)) >= lowest:
            break
        cost = way(state, place)["cost"]
        if cost < lowest:
            best, lowest = place, cost
    return best


def choose(suitable: list[dict], wanted: int | None, cost) -> dict | None:
    """The choice of the official or the AI team if it is among the suitable ones, otherwise the cheapest."""
    return next((r for r in suitable if r["id"] == wanted), None) or min(suitable, key=cost, default=None)


class Agent(ABC):
    name: str

    @abstractmethod
    def process(self, state: dict) -> dict:
        """Return a finding. `gaps` lists needs that could not be met."""


class RescueAgent(Agent):
    """Scores urgency and picks the nearest suitable team, keeping boats free for water."""
    name = "RescueAgent"

    @staticmethod
    def suitable(state):
        boat = needs_boat(pos(state["sos"]), state["zones"])
        return [t for t in state["teams"] if t["status"] == "AVAILABLE" and (t["has_boat"] or not boat)]

    @classmethod
    def by_rules(cls, state):
        """The nearest suitable team. On dry land a boat team counts as SPARE_BOAT_KM further away."""
        here = pos(state["sos"])
        spare = 0 if needs_boat(here, state["zones"]) else SPARE_BOAT_KM
        return min(cls.suitable(state), key=lambda t: km(here, pos(t)) + (spare if t["has_boat"] else 0), default=None)

    @classmethod
    def boats_stay(cls, state) -> bool:
        """True on dry land when a road team is near enough, so that boats stay free for water."""
        team = cls.by_rules(state)
        return bool(team) and not team["has_boat"]

    def process(self, state):
        sos, boat = state["sos"], needs_boat(pos(state["sos"]), state["zones"])
        parts = {f"severity {sos['severity']}": SEVERITY_POINTS[sos["severity"]],
                 f"type {sos['emergency_type']}": TYPE_POINTS[sos["emergency_type"]]}
        if in_flood(pos(sos), state["zones"]):
            parts["inside the danger zone"] = FLOOD_POINTS
        if sos["people"] >= 5:
            parts["group of 5 or more"] = GROUP_POINTS
        ai = sos.get("ai", {})
        raised = LEVEL_STARTS.get(ai.get("priority"), 0) - sum(parts.values())
        if raised > 0:  # the AI team may raise a priority, never lower it
            parts["raised by the AI agents"] = raised
        score = min(100, sum(parts.values()))
        team = self.by_rules(state)
        wanted = next((t for t in self.suitable(state) if t["id"] == ai.get("team_id")), None)
        # The AI may not spend a boat on dry land when a road team can go. An official may.
        if wanted and not (wanted["has_boat"] and self.boats_stay(state) and not ai.get("team_by_official")):
            team = wanted
        return {"score": score, "level": level_for(score), "score_parts": parts, "needs_boat": boat,
                "team": team and {"id": team["id"], "name": team["name"], "has_boat": team["has_boat"],
                                  "distance_km": round(km(pos(sos), pos(team)), 2)},
                "gaps": [] if team else [f"No free rescue team{' with a boat' if boat else ''}"]}


class MedicalAgent(Agent):
    """Finds the nearest safe hospital with a suitable bed, and an ambulance."""
    name = "MedicalAgent"

    @staticmethod
    def suitable(state, bed="available_beds"):
        return [h for h in state["hospitals"] if h[bed] > 0 and not in_flood(pos(h), state["zones"])]

    def process(self, state):
        sos, zones = state["sos"], state["zones"]
        if not needs_hospital(sos):
            return {"required": False, "gaps": []}
        gaps, safe = [], [h for h in state["hospitals"] if not in_flood(pos(h), zones)]

        def best(rows, wanted=None):
            return by_road(state, rows, wanted)

        bed = "icu_capacity" if sos["severity"] == "CRITICAL" else "available_beds"
        wanted = sos.get("ai", {}).get("hospital_id")
        hospital = best(self.suitable(state, bed), wanted)
        if not hospital and bed == "icu_capacity":
            bed, hospital = "available_beds", best(self.suitable(state), wanted)
            if hospital:
                gaps.append("No ICU bed free, using a general bed")
        if not hospital:
            gaps.append("No hospital bed available outside the danger zone")
        ambulance = None
        if hospital:
            ambulance = hospital if hospital["ambulances"] > 0 else best([h for h in safe if h["ambulances"] > 0])
        if not ambulance:
            gaps.append("No ambulance available")
        path = way(state, hospital) if hospital else None
        gaps += road_gap(path, hospital and hospital["name"])
        return {"required": True,
                "hospital": hospital and {"id": hospital["id"], "name": hospital["name"], "bed_field": bed,
                                          "beds_seen": hospital[bed]},
                "ambulance_from": ambulance and {"id": ambulance["id"], "name": ambulance["name"]},
                "route": path, "gaps": gaps}


class EvacuationAgent(Agent):
    """Finds the lowest-cost route to a safe shelter with room for the whole group."""
    name = "EvacuationAgent"

    @staticmethod
    def suitable(state, people):
        return [s for s in state["shelters"]
                if s["capacity"] - s["occupancy"] >= people and not in_flood(pos(s), state["zones"])]

    def process(self, state):
        sos = state["sos"]
        stays = treated_on_site(sos) and not in_flood(pos(sos), state["zones"])  # nobody stays in a danger zone
        people = 0 if sos["emergency_type"] == "SUPPLIES" else sos["people"] - (needs_hospital(sos) or stays)
        if people <= 0 or sos.get("ai", {}).get("no_shelter"):  # no_shelter: left out by an official
            return {"required": False, "people": 0, "gaps": []}
        shelter = by_road(state, self.suitable(state, people), sos.get("ai", {}).get("shelter_id"))
        path = way(state, shelter) if shelter else None
        return {"required": True, "people": people,
                "shelter": shelter and {"id": shelter["id"], "name": shelter["name"],
                                        "free_places_seen": shelter["capacity"] - shelter["occupancy"]},
                "route": path, "gaps": road_gap(path, shelter["name"]) if shelter else [f"No safe shelter has room for {people}"]}


class ResourceAgent(Agent):
    """Flags shortages, picks a kit source for supply requests, suggests one transfer per item, and
    forecasts when water, fuel and medical kits run out."""
    name = "ResourceAgent"

    @staticmethod
    def suitable(state):
        return [h for h in state["hospitals"] if h["medical_kits"] > 0 and not in_flood(pos(h), state["zones"])]
    LIMITS = {"medical_kits": LOW_KITS, "ambulances": LOW_AMBULANCES}

    def process(self, state):
        zones = state["zones"]
        safe = [h for h in state["hospitals"] if not in_flood(pos(h), zones)]
        shortages = [f"{h['name']}: {label} {h[field]}" for h in (nearest(state, safe) if state.get("sos") else safe) for field, label, limit in (
            ("available_beds", "beds", LOW_BEDS), ("medical_kits", "medical kits", LOW_KITS),
            ("ambulances", "ambulances", LOW_AMBULANCES)) if h[field] < limit]
        transfers = []
        for field, limit in self.LIMITS.items():
            short = min(safe, key=lambda h: h[field], default=None)
            donor = max(safe, key=lambda h: h[field], default=None)
            if short and short[field] < limit:
                amount = (donor[field] - short[field]) // 2
                if amount > 0 and donor[field] - amount >= limit:
                    transfers.append({"item": field, "amount": amount, "from_id": donor["id"], "from": donor["name"],
                                      "to_id": short["id"], "to": short["name"]})
        result = {"shortages": shortages, "transfers": transfers, "gaps": []}
        sos = state.get("sos")
        if not sos:
            result["forecast"] = supplies.forecast(state)
            on_the_way = state.get("ordered", set())
            result["orders"] = [
                {**{k: f[k] for k in ("place_type", "place_id", "place", "item", "unit", "hours_left")},
                 "amount": ceil(f["per_day"] * RESTOCK_DAYS / f["pack"]) * f["pack"]}
                for f in result["forecast"] if f["hours_left"] is not None and f["hours_left"] < RESTOCK_HOURS
                and (f["place_type"], f["place_id"], f["item"]) not in on_the_way]
        elif sos["emergency_type"] == "SUPPLIES" or treated_on_site(sos):
            source = choose(self.suitable(state), sos.get("ai", {}).get("kit_from_id"),
                            lambda h: km(pos(sos), pos(h)))
            result["kit_from"] = source and {"id": source["id"], "name": source["name"]}
            if not source:
                result["gaps"].append("No medical kits available")
        return result


class AssessmentAgent(Agent):
    """Recommends a disaster severity from its size, its strength and the open SOS requests.

    DESIGN GUESS: strength is the water level for a flood or cyclone, and the magnitude for an earthquake.
    A fire has no strength in this prototype, so its size counts more.
    """
    name = "AssessmentAgent"

    @staticmethod
    def strength(d):
        level, usual = measured_level(d.get("type", "FLOOD"), d.get("measured", 0)), AssessmentAgent._by_size(d)
        # What the outside sources measured counts, if it says more than the size of the danger area
        return {"measured strength": LEVEL_STARTS[level]} if level and LEVEL_STARTS[level] > sum(usual.values()) else usual

    @staticmethod
    def _by_size(d):
        size = min(25, round(d["radius_km"] * 8))
        match d.get("type", "FLOOD"):
            case "EARTHQUAKE":
                return {"magnitude": max(0, min(45, round((d["magnitude"] - 4) * 15))), "affected radius": size}
            case "WILDFIRE":
                return {"fire radius": min(65, round(d["radius_km"] * 25))}
        return {"water level": min(40, round(d["water_level_m"] * 13)), "flood radius": size}

    def process(self, state):
        d, open_sos = state["disaster"], state["open_sos"]
        critical = sum(s["severity"] == "CRITICAL" for s in open_sos)
        parts = {**self.strength(d),
                 "open SOS requests": min(20, len(open_sos) * 2),
                 "critical SOS requests": min(15, critical * 5)}
        if state.get("rain_24h_mm") is not None and not d["simulated"] \
                and d.get("type", "FLOOD") in ("FLOOD", "CYCLONE"):  # real weather never changes a simulation
            parts["rain forecast"] = min(10, round(state["rain_24h_mm"] / 10))
        score = min(100, sum(parts.values()))
        flooded = [r["name"] for r in state["hospitals"] + state["shelters"] if in_flood(pos(r), state["zones"])]
        return {"score": score, "severity": level_for(score), "score_parts": parts,
                "current_severity": d["severity"], "flooded_facilities": flooded, "gaps": []}


class NewsAgent(Agent):
    """Extracts claims and compares them with system records.

    It never returns VERIFIED or FALSE: only a government user can set those (Chapter 3.10).
    """
    name = "NewsAgent"
    DAMAGE = (  # words, disaster types that can cause it, the claim, the zone
        (r"\b(flooded|under water|submerged)\b", ("FLOOD", "CYCLONE"), "is flooded", "the flood zone"),
        (r"\b(collapsed|in ruins|destroyed)\b", ("EARTHQUAKE", "CYCLONE"), "is damaged", "the damaged area"),
        (r"\b(on fire|burning|burnt down|burned down|in flames)\b", ("WILDFIRE",), "is on fire", "the fire zone"))
    OFFICIAL_SOURCES = {"district control room", "state disaster authority", "gdacs.org",
                        "india meteorological department"}

    def process(self, state):
        text, checks, conflicts = state["news"]["content"], [], []
        lower, disaster = text.lower(), state.get("disaster")
        shake = re.search(r"\bmagnitude (?:of )?(\d+(?:\.\d+)?)", lower)
        if shake and disaster and disaster.get("type") == "EARTHQUAKE":
            claimed, known = float(shake.group(1)), disaster["magnitude"]
            (checks if abs(claimed - known) <= 0.3 else conflicts).append(
                f"Claims magnitude {claimed}, records show {known}")
        level = re.search(r"(?<!magnitude )\b(\d+(?:\.\d+)?)\s*(?:m|metres|meters)\b", lower)
        if level and disaster and disaster.get("type", "FLOOD") in ("FLOOD", "CYCLONE"):
            claimed, known = float(level.group(1)), disaster["water_level_m"]
            ok = abs(claimed - known) <= NEWS_LEVEL_TOLERANCE_M
            (checks if ok else conflicts).append(f"Claims {claimed} m of water, records show {known} m")
        for row in state["shelters"] + state["hospitals"]:
            if row["name"].lower() not in lower:
                continue
            for pattern, kinds, claim, zone in self.DAMAGE:
                if re.search(pattern, lower):
                    hit = in_flood(pos(row), [z for z in state["zones"] if z.get("type", "FLOOD") in kinds])
                    (checks if hit else conflicts).append(
                        f"Says {row['name']} {claim}, records show it is {'inside' if hit else 'outside'} {zone}")
            if "capacity" in row and re.search(r"\bfull\b", lower):
                full = row["occupancy"] >= row["capacity"]
                (checks if full else conflicts).append(
                    f"Says {row['name']} is full, records show {row['occupancy']} of {row['capacity']} places used")
        if state["news"]["source"].lower().split(",")[0] in self.OFFICIAL_SOURCES:
            checks.append("Source is on the official list")
        status = "DISPUTED" if conflicts else "CORROBORATED" if checks else "UNVERIFIED"
        return {"status": status, "claimed_level_m": float(level.group(1)) if level else None,
                "reasons": conflicts + checks or ["No claim could be compared with system records"], "gaps": []}


ALL_AGENTS = (AssessmentAgent, RescueAgent, MedicalAgent, EvacuationAgent, ResourceAgent, NewsAgent)
