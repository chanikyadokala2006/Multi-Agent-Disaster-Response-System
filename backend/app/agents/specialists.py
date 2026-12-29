"""The six specialist agents (Chapter 4 class diagram).

Every agent reads the shared state and returns a structured finding. None can write to the
database, so none can issue an alert.
DESIGN GUESS: the agents use fixed rules, not a language model, so results are repeatable and
no API key is needed. The scores and thresholds below are prototype values, not
official emergency standards.
"""
import re
from abc import ABC, abstractmethod

from app.services.geo import in_flood, km, route

SEVERITY_POINTS = {"LOW": 10, "MEDIUM": 30, "HIGH": 50, "CRITICAL": 70}
TYPE_POINTS = {"SUPPLIES": 0, "EVACUATION": 5, "MEDICAL": 15, "TRAPPED": 15}
FLOOD_POINTS = 10
GROUP_POINTS = 5            # groups of five or more
LOW_BEDS, LOW_KITS, LOW_AMBULANCES = 3, 5, 1
NEWS_LEVEL_TOLERANCE_M = 0.75


def level_for(score: int) -> str:
    return "CRITICAL" if score >= 80 else "HIGH" if score >= 55 else "MEDIUM" if score >= 30 else "LOW"


def pos(row: dict) -> tuple:
    return (row["lat"], row["lon"])


def needs_hospital(sos: dict) -> bool:
    return sos["emergency_type"] == "MEDICAL" or (
        sos["severity"] == "CRITICAL" and sos["emergency_type"] != "SUPPLIES")


class Agent(ABC):
    name: str

    @abstractmethod
    def process(self, state: dict) -> dict:
        """Return a finding. `gaps` lists needs that could not be met."""


class RescueAgent(Agent):
    """Scores urgency and picks the nearest suitable team."""
    name = "RescueAgent"

    def process(self, state):
        sos, flooded = state["sos"], in_flood(pos(state["sos"]), state["zones"])
        parts = {f"severity {sos['severity']}": SEVERITY_POINTS[sos["severity"]],
                 f"type {sos['emergency_type']}": TYPE_POINTS[sos["emergency_type"]]}
        if flooded:
            parts["inside flood zone"] = FLOOD_POINTS
        if sos["people"] >= 5:
            parts["group of 5 or more"] = GROUP_POINTS
        score = min(100, sum(parts.values()))
        free = [t for t in state["teams"] if t["status"] == "AVAILABLE" and (t["has_boat"] or not flooded)]
        team = min(free, key=lambda t: km(pos(sos), pos(t)), default=None)
        return {"score": score, "level": level_for(score), "score_parts": parts, "needs_boat": flooded,
                "team": team and {"id": team["id"], "name": team["name"], "has_boat": team["has_boat"],
                                  "distance_km": round(km(pos(sos), pos(team)), 2)},
                "gaps": [] if team else [f"No free rescue team{' with a boat' if flooded else ''}"]}


class MedicalAgent(Agent):
    """Finds the nearest dry hospital with a suitable bed, and an ambulance."""
    name = "MedicalAgent"

    def process(self, state):
        sos, zones = state["sos"], state["zones"]
        if not needs_hospital(sos):
            return {"required": False, "gaps": []}
        gaps, dry = [], [h for h in state["hospitals"] if not in_flood(pos(h), zones)]

        def nearest(rows):
            return min(rows, key=lambda h: route(pos(sos), pos(h), zones)["cost"], default=None)

        bed = "icu_capacity" if sos["severity"] == "CRITICAL" else "available_beds"
        hospital = nearest([h for h in dry if h[bed] > 0])
        if not hospital and bed == "icu_capacity":
            bed, hospital = "available_beds", nearest([h for h in dry if h["available_beds"] > 0])
            if hospital:
                gaps.append("No ICU bed free, using a general bed")
        if not hospital:
            gaps.append("No hospital bed available outside the flood")
        ambulance = None
        if hospital:
            ambulance = hospital if hospital["ambulances"] > 0 else nearest([h for h in dry if h["ambulances"] > 0])
        if not ambulance:
            gaps.append("No ambulance available")
        return {"required": True,
                "hospital": hospital and {"id": hospital["id"], "name": hospital["name"], "bed_field": bed,
                                          "beds_seen": hospital[bed]},
                "ambulance_from": ambulance and {"id": ambulance["id"], "name": ambulance["name"]},
                "route": route(pos(sos), pos(hospital), zones) if hospital else None, "gaps": gaps}


class EvacuationAgent(Agent):
    """Finds the lowest-cost route to a dry shelter with room for the whole group."""
    name = "EvacuationAgent"

    def process(self, state):
        sos, zones = state["sos"], state["zones"]
        people = 0 if sos["emergency_type"] == "SUPPLIES" else sos["people"] - needs_hospital(sos)
        if people <= 0:
            return {"required": False, "people": 0, "gaps": []}
        options = [(route(pos(sos), pos(s), zones), s) for s in state["shelters"]
                   if s["capacity"] - s["occupancy"] >= people and not in_flood(pos(s), zones)]
        path, shelter = min(options, key=lambda o: o[0]["cost"], default=(None, None))
        return {"required": True, "people": people,
                "shelter": shelter and {"id": shelter["id"], "name": shelter["name"],
                                        "free_places_seen": shelter["capacity"] - shelter["occupancy"]},
                "route": path, "gaps": [] if shelter else [f"No dry shelter has room for {people}"]}


class ResourceAgent(Agent):
    """Flags shortages, picks a kit source for supply requests, and suggests one transfer per item."""
    name = "ResourceAgent"
    LIMITS = {"medical_kits": LOW_KITS, "ambulances": LOW_AMBULANCES}

    def process(self, state):
        zones = state["zones"]
        dry = [h for h in state["hospitals"] if not in_flood(pos(h), zones)]
        shortages = [f"{h['name']}: {label} {h[field]}" for h in dry for field, label, limit in (
            ("available_beds", "beds", LOW_BEDS), ("medical_kits", "medical kits", LOW_KITS),
            ("ambulances", "ambulances", LOW_AMBULANCES)) if h[field] < limit]
        transfers = []
        for field, limit in self.LIMITS.items():
            short = min(dry, key=lambda h: h[field], default=None)
            donor = max(dry, key=lambda h: h[field], default=None)
            if short and short[field] < limit:
                amount = (donor[field] - short[field]) // 2
                if amount > 0 and donor[field] - amount >= limit:
                    transfers.append({"item": field, "amount": amount, "from_id": donor["id"], "from": donor["name"],
                                      "to_id": short["id"], "to": short["name"]})
        result = {"shortages": shortages, "transfers": transfers, "gaps": []}
        sos = state.get("sos")
        if sos and sos["emergency_type"] == "SUPPLIES":
            source = min((h for h in dry if h["medical_kits"] > 0), key=lambda h: km(pos(sos), pos(h)), default=None)
            result["kit_from"] = source and {"id": source["id"], "name": source["name"]}
            if not source:
                result["gaps"].append("No medical kits available")
        return result


class AssessmentAgent(Agent):
    """Recommends a disaster severity from water level, flooded area and open SOS requests."""
    name = "AssessmentAgent"

    def process(self, state):
        d, open_sos = state["disaster"], state["open_sos"]
        critical = sum(s["severity"] == "CRITICAL" for s in open_sos)
        parts = {"water level": min(40, round(d["water_level_m"] * 13)),
                 "flood radius": min(25, round(d["radius_km"] * 8)),
                 "open SOS requests": min(20, len(open_sos) * 2),
                 "critical SOS requests": min(15, critical * 5)}
        if state.get("rain_24h_mm") is not None and not d["simulated"]:  # real weather never changes a simulation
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
    OFFICIAL_SOURCES = {"district control room", "state disaster authority", "gdacs.org"}

    def process(self, state):
        text, checks, conflicts = state["news"]["content"], [], []
        lower, disaster = text.lower(), state.get("disaster")
        level = re.search(r"(?<!magnitude )\b(\d+(?:\.\d+)?)\s*(?:m|metres|meters)\b", lower)
        if level and disaster:
            claimed, known = float(level.group(1)), disaster["water_level_m"]
            ok = abs(claimed - known) <= NEWS_LEVEL_TOLERANCE_M
            (checks if ok else conflicts).append(f"Claims {claimed} m of water, records show {known} m")
        for row in state["shelters"] + state["hospitals"]:
            if row["name"].lower() not in lower:
                continue
            wet = in_flood(pos(row), state["zones"])
            if re.search(r"\b(flooded|under water|submerged)\b", lower):
                (checks if wet else conflicts).append(
                    f"Says {row['name']} is flooded, records show it is {'inside' if wet else 'outside'} the flood zone")
            if "capacity" in row and re.search(r"\bfull\b", lower):
                full = row["occupancy"] >= row["capacity"]
                (checks if full else conflicts).append(
                    f"Says {row['name']} is full, records show {row['occupancy']} of {row['capacity']} places used")
        if state["news"]["source"].lower() in self.OFFICIAL_SOURCES:
            checks.append("Source is on the official list")
        status = "DISPUTED" if conflicts else "CORROBORATED" if checks else "UNVERIFIED"
        return {"status": status, "claimed_level_m": float(level.group(1)) if level else None,
                "reasons": conflicts + checks or ["No claim could be compared with system records"], "gaps": []}


ALL_AGENTS = (AssessmentAgent, RescueAgent, MedicalAgent, EvacuationAgent, ResourceAgent, NewsAgent)
