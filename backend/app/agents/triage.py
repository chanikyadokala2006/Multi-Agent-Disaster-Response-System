"""TriageAgent: turns a message in someone's own words into a draft SOS request (project objective 7).

These rules read English only. With an AI key, reasoning.read_message also reads other languages.
The draft is never sent on its own: an official checks it, adds what is missing and confirms it.
"""
import re

from app.agents.specialists import Agent

WORD_NUMBERS = {w: n for n, w in enumerate("one two three four five six seven eight nine ten eleven twelve".split(), 1)}
NUMBER = r"(\d{1,3}|" + "|".join(WORD_NUMBERS) + ")"
PERSON = (r"(?:people|persons?|adults?|child(?:ren)?|kids?|men|man|women|woman|patients?|members?|villagers|students|workers|"
          r"elderly|injured|babies|baby|family members)")
TYPES = (  # the first match wins
    ("TRAPPED", r"trapped|stuck|strand(?:ed|ing)|on (?:the|a|our|my) roof|rooftop|rubble|collapsed|can(?:'|no)?t get out|cannot get out|surrounded by"),
    ("MEDICAL", r"injur|bleed|hurt|wound|unconscious|breath|heart|chest pain|pregnan|labou?r pain|ambulance|doctor|burns?\b|"
                r"fracture|broken (?:leg|arm)|insulin|dialysis|seizure|sick|fever"),
    ("SUPPLIES", r"drinking water|(?:need|out of|no|send|short of) (?:some )?(?:food|water|medicine|milk|blankets|supplies)|hungry|thirsty|"
                 r"\bfood\b|blankets|medicines?\b|first aid|running out of"),
    ("EVACUATION", r"evacuat|shelter|leave (?:our|the|my) (?:house|home)|water (?:is )?(?:entering|coming|rising)|rescue|homeless|"
                   r"fire (?:is )?(?:near|close|coming)|move us|pick us up"))
CRITICAL = (r"unconscious|not breathing|can(?:'|no)?t breathe|cannot breathe|heart attack|chest pain|drowning|dying|severe(?:ly)? (?:bleed|injur|burn)|"
            r"bleeding (?:badly|heavily|a lot)|critical|life.threatening")
HIGH = r"trapped|injur|bleed|elderly|old (?:man|woman|people)|child|kid|baby|pregnan|rising fast|rubble|breath|urgent|roof"
ASKS = r"\bhelp\b|\bsos\b|please send|save us|rescue|emergency|\bneed\b|urgent"
DENIED = r"\b(?:no one|nobody|none|not|no|isn't|aren't)\s+(?:\w+\s+){0,2}?(?:hurt|injur\w*|trapped|stuck|bleeding|sick)"


class TriageAgent(Agent):
    """Finds out whether a message asks for help, what kind, how serious, how many people and where."""
    name = "TriageAgent"

    def process(self, state):
        text = re.sub(DENIED, " ", state["message"].lower().replace("\u2019", "'"))
        kind = next((k for k, pattern in TYPES if re.search(pattern, text)), None)
        asks = bool(re.search(ASKS, text)) or kind in ("TRAPPED", "MEDICAL")
        place = self._place(text, state)
        people = self._people(text)
        severity = ("CRITICAL" if re.search(CRITICAL, text) else "HIGH" if re.search(HIGH, text)
                    else "LOW" if kind == "SUPPLIES" else "MEDIUM")
        missing = [label for label, value in (("place", place), ("number of people", people), ("kind of help", kind)) if not value]
        return {"asks_for_help": bool(kind and asks), "emergency_type": kind or "EVACUATION", "severity": severity,
                "people": min(people or 1, 50), "place": place, "missing": missing, "gaps": []}

    @staticmethod
    def _people(text: str) -> int | None:
        found = re.findall(NUMBER + r"\s+(?:\w+\s+)?" + PERSON + r"\b", text) or re.findall(
            r"(?:we are|family of|group of|there are|us)\s+" + NUMBER + r"\b", text)
        return sum(WORD_NUMBERS.get(n) or int(n) for n in found) or None

    @staticmethod
    def _place(text: str, state: dict) -> dict | None:
        numbers = re.search(r"(\d{1,2}\.\d{3,})\s*[,; ]\s*(\d{2,3}\.\d{3,})", text)
        if numbers:
            return {"lat": float(numbers.group(1)), "lon": float(numbers.group(2)), "name": "the coordinates in the message"}
        for row in state["hospitals"] + state["shelters"]:
            if row["name"].lower() in text:
                return {"lat": row["lat"], "lon": row["lon"], "name": f"near {row['name']}"}
        return None
