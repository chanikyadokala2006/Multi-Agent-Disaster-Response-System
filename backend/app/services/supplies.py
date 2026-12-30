"""When do water, fuel and medical kits run out? (project objective 8)

DESIGN GUESS: 15 litres of water for each person in a shelter each day, the usual humanitarian minimum
(Sphere handbook). Hospitals enter their own daily use of fuel and kits. All stocks here are simulated.
"""
from datetime import datetime, timezone

WATER_PER_PERSON = 15
UNITS = {"water": "litres of water", "fuel": "litres of fuel", "medical kits": "medical kits"}


def _now() -> datetime:
    return datetime.now(timezone.utc)


def left(amount: float, per_day: float, counted_at: datetime | None) -> float:
    """What is left of a stock that was counted some time ago."""
    if counted_at is None:
        return amount
    if counted_at.tzinfo is None:  # SQLite drops the time zone
        counted_at = counted_at.replace(tzinfo=timezone.utc)
    return max(0.0, amount - per_day * (_now() - counted_at).total_seconds() / 86400)


def _line(kind: str, row: dict, item: str, unit: str, pack: int, amount: float, per_day: float) -> dict:
    return {"place_type": kind, "place_id": row["id"], "place": row["name"], "item": item, "unit": unit, "pack": pack,
            "left": round(amount), "per_day": round(per_day, 1), "hours_left": round(amount / per_day * 24) if per_day else None}


def forecast(state: dict) -> list[dict]:
    """One line for each stock, the first to run out first."""
    lines = []
    for h in state["hospitals"]:
        if "fuel_l" in h:
            lines.append(_line("HOSPITAL", h, "fuel", "litres", 50, left(h["fuel_l"], h["fuel_per_day"], h["counted_at"]), h["fuel_per_day"]))
            lines.append(_line("HOSPITAL", h, "medical kits", "kits", 1, h["medical_kits"], h["kits_per_day"]))
    for s in state["shelters"]:
        if "water_l" in s:
            use = s["occupancy"] * WATER_PER_PERSON
            lines.append(_line("SHELTER", s, "water", "litres", 100, left(s["water_l"], use, s["counted_at"]), use))
    return sorted(lines, key=lambda f: (f["hours_left"] is None, f["hours_left"]))


def settle_shelter(shelter) -> None:
    """Take off what was used so far. Call this before the number of people changes."""
    shelter.water_l = round(left(shelter.water_l, shelter.occupancy * WATER_PER_PERSON, shelter.counted_at), 1)
    shelter.counted_at = _now()
